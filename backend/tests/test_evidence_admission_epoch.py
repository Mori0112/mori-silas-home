from __future__ import annotations

import tempfile
import threading
import unittest
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from app.db.connection import connect_database
from app.db.migrator import initialize_database
from app.db.repositories import DEFAULT_SESSION_ID, MessageRepository
from app.whole_mind.evidence_admission import (
    AdmissionEpochAuthorization,
    AdmissionEpochLifecycle,
    AdmissionSourceScope,
    CANONICAL_DEFAULT_HOME_SESSION_ID,
    EvidenceAdmissionConflictError,
    EvidenceAdmissionInvariantError,
    EvidenceAdmissionOutOfScopeError,
    EvidenceAdmissionStaleFenceError,
    RuntimeConfigurationGenerationRef,
)
from app.whole_mind.evidence_admission_repository import (
    EvidenceAdmissionRepository,
)
from app.whole_mind.identity import SubjectIdentityRepository


class EvidenceAdmissionEpochTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary_directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary_directory.cleanup)
        self.database_path = Path(self.temporary_directory.name) / "home.sqlite3"
        initialize_database(self.database_path)
        self.connection = connect_database(self.database_path)
        self.addCleanup(self.connection.close)
        self.subject = SubjectIdentityRepository(self.connection).resolve_silas()
        self.repository = EvidenceAdmissionRepository(self.connection)

    def authorization(self, generation: str = "generation-a") -> AdmissionEpochAuthorization:
        return AdmissionEpochAuthorization(
            subject_id=self.subject.id,
            source_scope=AdmissionSourceScope.HOME_TURN_SUBMIT_ACCEPTED_MORI_MESSAGE_V1,
            covered_session_id=CANONICAL_DEFAULT_HOME_SESSION_ID,
            runtime_configuration_generation=RuntimeConfigurationGenerationRef(generation),
        )

    def test_empty_session_epoch_has_an_empty_watermark(self) -> None:
        epoch = self.repository.create_or_replay_epoch(
            authorization=self.authorization(),
            admission_epoch_key="episode-1",
            created_at_ms=10,
        )

        self.assertIsNone(epoch.start_watermark_created_at_ms)
        self.assertIsNone(epoch.start_watermark_message_id)
        self.assertEqual(epoch.lifecycle, AdmissionEpochLifecycle.CURRENT)

    def test_watermark_uses_all_messages_and_text_id_tie_break(self) -> None:
        messages = MessageRepository(self.connection)
        low = "11111111-1111-4111-8111-111111111111"
        high = "eeeeeeee-eeee-4eee-8eee-eeeeeeeeeeee"
        messages.create(
            session_id=DEFAULT_SESSION_ID,
            role="silas",
            message_type="image",
            content="",
            message_id=low,
            created_at_ms=50,
        )
        messages.create(
            session_id=DEFAULT_SESSION_ID,
            role="system",
            message_type="file",
            content="",
            message_id=high,
            created_at_ms=50,
        )
        self.connection.execute(
            "UPDATE messages SET deleted_at_ms = 51, delete_reason = 'test' WHERE id = ?",
            (high,),
        )

        epoch = self.repository.create_or_replay_epoch(
            authorization=self.authorization(),
            admission_epoch_key="episode-2",
            created_at_ms=60,
        )

        self.assertEqual(epoch.start_watermark_created_at_ms, 50)
        self.assertEqual(epoch.start_watermark_message_id, high)

    def test_epoch_replay_is_exact_and_changed_generation_conflicts(self) -> None:
        first = self.repository.create_or_replay_epoch(
            authorization=self.authorization("wmcfg-v1:" + "a" * 64),
            admission_epoch_key="episode-3",
            created_at_ms=1,
        )
        replay = self.repository.create_or_replay_epoch(
            authorization=self.authorization("wmcfg-v1:" + "a" * 64),
            admission_epoch_key="episode-3",
            created_at_ms=99,
        )

        self.assertEqual(first, replay)
        with self.assertRaises(EvidenceAdmissionConflictError):
            self.repository.create_or_replay_epoch(
                authorization=self.authorization("another-format"),
                admission_epoch_key="episode-3",
            )

    def test_current_epoch_replay_and_new_obligation_require_canonical_subject(self) -> None:
        epoch = self.repository.create_or_replay_epoch(
            authorization=self.authorization(),
            admission_epoch_key="subject-authority",
        )
        self.connection.execute("PRAGMA foreign_keys = OFF")
        try:
            self.connection.execute("DELETE FROM mind_subjects")
        finally:
            self.connection.execute("PRAGMA foreign_keys = ON")

        with self.assertRaises(EvidenceAdmissionInvariantError):
            self.repository.create_or_replay_epoch(
                authorization=self.authorization(),
                admission_epoch_key="subject-authority",
            )
        with self.assertRaises(EvidenceAdmissionInvariantError):
            self.repository.create_or_replay_obligation(
                epoch_fence=epoch.fence(),
                client_turn_id=uuid.uuid4(),
                request_hash="a" * 64,
                expected_mori_message_count=1,
            )
        self.assertEqual(
            self.connection.execute(
                "SELECT COUNT(*) FROM mind_evidence_admission_obligations"
            ).fetchone()[0],
            0,
        )

    def test_malformed_persisted_epoch_fails_closed_locally(self) -> None:
        epoch = self.repository.create_or_replay_epoch(
            authorization=self.authorization(),
            admission_epoch_key="corrupt-epoch",
        )
        self.connection.execute("PRAGMA ignore_check_constraints = ON")
        try:
            self.connection.execute(
                """
                UPDATE mind_evidence_admission_epochs
                SET runtime_configuration_generation = ''
                WHERE id = ?
                """,
                (epoch.id.to_database(),),
            )
        finally:
            self.connection.execute("PRAGMA ignore_check_constraints = OFF")

        with self.assertRaises(EvidenceAdmissionInvariantError):
            self.repository.get_epoch(epoch.id)

    def test_new_key_supersedes_current_and_old_key_cannot_reactivate(self) -> None:
        first = self.repository.create_or_replay_epoch(
            authorization=self.authorization(),
            admission_epoch_key="episode-4",
            created_at_ms=1,
        )
        second = self.repository.create_or_replay_epoch(
            authorization=self.authorization("generation-b"),
            admission_epoch_key="episode-5",
            expected_current_fence=first.fence(),
            created_at_ms=2,
        )

        old = self.repository.get_epoch(first.id)
        self.assertEqual(old.lifecycle, AdmissionEpochLifecycle.SUPERSEDED)
        self.assertEqual(old.owner_version, 2)
        self.assertEqual(old.superseded_by_epoch_id, second.id)
        with self.assertRaises(EvidenceAdmissionStaleFenceError):
            self.repository.create_or_replay_epoch(
                authorization=self.authorization(),
                admission_epoch_key="episode-4",
            )

    def test_epoch_creation_fails_closed_for_session_integrity_corruption(self) -> None:
        corruptions = (
            "DELETE FROM sessions WHERE id = '1ae8d3af-f948-5171-b094-e5b3aa06cede'",
            "UPDATE sessions SET archived_at_ms = 1 WHERE id = '1ae8d3af-f948-5171-b094-e5b3aa06cede'",
            "UPDATE sessions SET last_message_at_ms = 1 WHERE id = '1ae8d3af-f948-5171-b094-e5b3aa06cede'",
        )
        for index, statement in enumerate(corruptions):
            with self.subTest(statement=statement):
                path = Path(self.temporary_directory.name) / f"corrupt-{index}.sqlite3"
                initialize_database(path)
                connection = connect_database(path)
                try:
                    subject = SubjectIdentityRepository(connection).resolve_silas()
                    connection.execute(statement)
                    repository = EvidenceAdmissionRepository(connection)
                    authorization = AdmissionEpochAuthorization(
                        subject.id,
                        AdmissionSourceScope.HOME_TURN_SUBMIT_ACCEPTED_MORI_MESSAGE_V1,
                        CANONICAL_DEFAULT_HOME_SESSION_ID,
                        RuntimeConfigurationGenerationRef("generation"),
                    )
                    with self.assertRaises(
                        (EvidenceAdmissionInvariantError, EvidenceAdmissionOutOfScopeError)
                    ):
                        repository.create_or_replay_epoch(
                            authorization=authorization,
                            admission_epoch_key=f"bad-{index}",
                        )
                    self.assertEqual(
                        connection.execute(
                            "SELECT COUNT(*) FROM mind_evidence_admission_epochs"
                        ).fetchone()[0],
                        0,
                    )
                finally:
                    connection.close()

    def test_epoch_creation_detects_null_behind_and_ahead_timeline_values(self) -> None:
        cases = (None, 9, 11)
        for index, last_message_at_ms in enumerate(cases):
            with self.subTest(last_message_at_ms=last_message_at_ms):
                path = Path(self.temporary_directory.name) / f"timeline-{index}.sqlite3"
                initialize_database(path)
                connection = connect_database(path)
                try:
                    MessageRepository(connection).create(
                        session_id=DEFAULT_SESSION_ID,
                        role="mori",
                        message_type="text",
                        content="accepted",
                        created_at_ms=10,
                    )
                    connection.execute(
                        "UPDATE sessions SET last_message_at_ms = ? WHERE id = ?",
                        (last_message_at_ms, DEFAULT_SESSION_ID),
                    )
                    subject = SubjectIdentityRepository(connection).resolve_silas()
                    repository = EvidenceAdmissionRepository(connection)
                    with self.assertRaises(EvidenceAdmissionInvariantError):
                        repository.create_or_replay_epoch(
                            authorization=AdmissionEpochAuthorization(
                                subject.id,
                                AdmissionSourceScope.HOME_TURN_SUBMIT_ACCEPTED_MORI_MESSAGE_V1,
                                CANONICAL_DEFAULT_HOME_SESSION_ID,
                                RuntimeConfigurationGenerationRef("generation"),
                            ),
                            admission_epoch_key=f"timeline-bad-{index}",
                        )
                finally:
                    connection.close()

    def test_concurrent_same_key_converges(self) -> None:
        barrier = threading.Barrier(2)

        def create(_: int) -> str:
            connection = connect_database(self.database_path)
            try:
                subject = SubjectIdentityRepository(connection).resolve_silas()
                authorization = AdmissionEpochAuthorization(
                    subject.id,
                    AdmissionSourceScope.HOME_TURN_SUBMIT_ACCEPTED_MORI_MESSAGE_V1,
                    CANONICAL_DEFAULT_HOME_SESSION_ID,
                    RuntimeConfigurationGenerationRef("concurrent-generation"),
                )
                barrier.wait()
                return EvidenceAdmissionRepository(connection).create_or_replay_epoch(
                    authorization=authorization,
                    admission_epoch_key="concurrent-same",
                ).id.to_database()
            finally:
                connection.close()

        with ThreadPoolExecutor(max_workers=2) as executor:
            identifiers = list(executor.map(create, range(2)))

        self.assertEqual(len(set(identifiers)), 1)

    def test_concurrent_different_keys_one_fence_wins(self) -> None:
        initial = self.repository.create_or_replay_epoch(
            authorization=self.authorization(),
            admission_epoch_key="initial",
        )
        barrier = threading.Barrier(2)

        def replace(key: str) -> str:
            connection = connect_database(self.database_path)
            try:
                subject = SubjectIdentityRepository(connection).resolve_silas()
                authorization = AdmissionEpochAuthorization(
                    subject.id,
                    AdmissionSourceScope.HOME_TURN_SUBMIT_ACCEPTED_MORI_MESSAGE_V1,
                    CANONICAL_DEFAULT_HOME_SESSION_ID,
                    RuntimeConfigurationGenerationRef(key),
                )
                barrier.wait()
                try:
                    EvidenceAdmissionRepository(connection).create_or_replay_epoch(
                        authorization=authorization,
                        admission_epoch_key=key,
                        expected_current_fence=initial.fence(),
                    )
                except EvidenceAdmissionStaleFenceError:
                    return "stale"
                return "created"
            finally:
                connection.close()

        with ThreadPoolExecutor(max_workers=2) as executor:
            results = list(executor.map(replace, ("replacement-a", "replacement-b")))

        self.assertEqual(sorted(results), ["created", "stale"])


if __name__ == "__main__":
    unittest.main()
