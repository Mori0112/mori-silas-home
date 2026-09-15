from __future__ import annotations

import tempfile
import unittest
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest import mock

from app.db.connection import connect_database
from app.db.message_authority import MoriMessageInput, TurnRepository
from app.db.migrator import initialize_database
from app.db.repositories import DEFAULT_SESSION_ID, MessageRepository
from app.whole_mind.identity import (
    CANONICAL_SILAS_SUBJECT_ID,
    SubjectId,
    SubjectNotFoundError,
)
from app.whole_mind.raw_evidence import (
    CurrentUseEligibility,
    HomeTurnSubmitMoriMessageSourceRef,
    RawEvidenceAdmissionError,
    RawEvidenceHeadInvariantError,
    RawEvidenceId,
)
from app.whole_mind.raw_evidence_repository import RawEvidenceRepository


class RawEvidenceRepositoryTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary_directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary_directory.cleanup)
        self.database_path = Path(self.temporary_directory.name) / "home.sqlite3"
        initialize_database(self.database_path)
        self.connection = connect_database(self.database_path)
        self.addCleanup(self.connection.close)
        self.repository = RawEvidenceRepository(self.connection)

    def _begin_message(
        self,
        *,
        client_turn_id: str,
        client_id: str,
        content: str = "same text",
        message_type: str = "text",
    ):
        result = TurnRepository(self.connection).begin(
            session_id=DEFAULT_SESSION_ID,
            client_turn_id=client_turn_id,
            kind="submit",
            request_hash=(client_turn_id.replace("-", "") * 2)[:64],
            mori_messages=(
                MoriMessageInput(
                    client_id=client_id,
                    type=message_type,
                    content=content,
                    reply_to_id=None,
                    group_id=None,
                    metadata={"source": "test"},
                ),
            ),
            regenerate_from_message_id=None,
            expected_message_version=None,
            now_ms=100,
        )
        return result.snapshot.mori_messages[0]

    def _admit(self, message, *, timestamp: int = 200):
        return self.repository.admit_home_turn_message(
            subject_id=CANONICAL_SILAS_SUBJECT_ID,
            source_ref=HomeTurnSubmitMoriMessageSourceRef.from_database(message.id),
            ingested_at_ms=timestamp,
        )

    def test_one_accepted_occurrence_creates_one_canonical_evidence(self) -> None:
        message = self._begin_message(
            client_turn_id="11111111-1111-4111-8111-111111111111",
            client_id="client-1",
        )

        evidence = self._admit(message)
        reread = self.repository.get_by_id(evidence.id)

        self.assertIs(type(evidence.id), RawEvidenceId)
        self.assertEqual(reread, evidence)
        self.assertEqual(evidence.subject_id, CANONICAL_SILAS_SUBJECT_ID)
        self.assertEqual(evidence.source_ref.to_database(), message.id)
        self.assertEqual(evidence.current_head_version, 1)
        self.assertEqual(
            evidence.current_use_eligibility,
            CurrentUseEligibility.ELIGIBLE,
        )
        self.assertEqual(
            self.connection.execute(
                "SELECT COUNT(*) FROM mind_raw_evidence"
            ).fetchone()[0],
            1,
        )
        self.assertEqual(len(self.repository.validity_events(evidence.id)), 1)

    def test_exact_replay_converges_on_the_same_evidence(self) -> None:
        message = self._begin_message(
            client_turn_id="22222222-2222-4222-8222-222222222222",
            client_id="client-2",
        )
        first = self._admit(message)

        second = self._admit(message, timestamp=300)

        self.assertEqual(second.id, first.id)
        self.assertEqual(second.current_head_version, 1)
        self.assertEqual(len(self.repository.validity_events(first.id)), 1)

    def test_corrupt_source_discriminator_cannot_hide_existing_evidence(self) -> None:
        for column in ("source_owner", "source_kind"):
            with self.subTest(column=column):
                message = self._begin_message(
                    client_turn_id=str(uuid.uuid4()),
                    client_id=str(uuid.uuid4()),
                )
                evidence = self._admit(message)
                before = dict(
                    self.connection.execute(
                        "SELECT * FROM mind_raw_evidence WHERE id = ?",
                        (evidence.id.to_database(),),
                    ).fetchone()
                )
                self.connection.execute("PRAGMA ignore_check_constraints = ON")
                try:
                    self.connection.execute(
                        f"UPDATE mind_raw_evidence SET {column} = 'restore-corrupt' WHERE id = ?",
                        (evidence.id.to_database(),),
                    )
                finally:
                    self.connection.execute("PRAGMA ignore_check_constraints = OFF")
                corrupted = dict(
                    self.connection.execute(
                        "SELECT * FROM mind_raw_evidence WHERE id = ?",
                        (evidence.id.to_database(),),
                    ).fetchone()
                )

                with self.assertRaises(RawEvidenceHeadInvariantError):
                    self._admit(message, timestamp=300)

                rows = self.connection.execute(
                    """
                    SELECT * FROM mind_raw_evidence
                    WHERE subject_id = ? AND source_message_id = ?
                    """,
                    (CANONICAL_SILAS_SUBJECT_ID.to_database(), message.id),
                ).fetchall()
                self.assertEqual(len(rows), 1)
                self.assertEqual(dict(rows[0]), corrupted)
                self.assertNotEqual(dict(rows[0]), before)

    def test_same_source_reference_remains_distinct_across_subjects(self) -> None:
        message = self._begin_message(
            client_turn_id=str(uuid.uuid4()),
            client_id=str(uuid.uuid4()),
        )
        first = self._admit(message)
        other_subject = SubjectId(uuid.uuid4())
        self.connection.execute(
            "INSERT INTO mind_subjects (id, subject_key, created_at_ms) VALUES (?, ?, 1)",
            (other_subject.to_database(), "other-subject"),
        )

        second = self.repository.admit_home_turn_message(
            subject_id=other_subject,
            source_ref=HomeTurnSubmitMoriMessageSourceRef.from_database(message.id),
            ingested_at_ms=300,
        )

        self.assertNotEqual(first.id, second.id)
        self.assertEqual(
            self.connection.execute(
                "SELECT COUNT(*) FROM mind_raw_evidence WHERE source_message_id = ?",
                (message.id,),
            ).fetchone()[0],
            2,
        )

    def test_concurrent_exact_replay_converges(self) -> None:
        message = self._begin_message(
            client_turn_id="33333333-3333-4333-8333-333333333333",
            client_id="client-3",
        )
        source_ref = HomeTurnSubmitMoriMessageSourceRef.from_database(message.id)

        def admit() -> str:
            connection = connect_database(self.database_path, timeout_seconds=2.0)
            try:
                return RawEvidenceRepository(connection).admit_home_turn_message(
                    subject_id=CANONICAL_SILAS_SUBJECT_ID,
                    source_ref=source_ref,
                    ingested_at_ms=200,
                ).id.to_database()
            finally:
                connection.close()

        with ThreadPoolExecutor(max_workers=2) as executor:
            ids = list(executor.map(lambda _: admit(), range(2)))

        self.assertEqual(ids[0], ids[1])
        self.assertEqual(
            self.connection.execute(
                "SELECT COUNT(*) FROM mind_raw_evidence"
            ).fetchone()[0],
            1,
        )
        self.assertEqual(
            self.connection.execute(
                "SELECT COUNT(*) FROM mind_raw_evidence_validity_events"
            ).fetchone()[0],
            1,
        )

    def test_same_text_in_distinct_messages_stays_distinct(self) -> None:
        first_message = self._begin_message(
            client_turn_id="44444444-4444-4444-8444-444444444444",
            client_id="client-4",
        )
        second_message = self._begin_message(
            client_turn_id="55555555-5555-4555-8555-555555555555",
            client_id="client-5",
        )

        first = self._admit(first_message)
        second = self._admit(second_message)

        self.assertNotEqual(first.id, second.id)
        self.assertNotEqual(first.source_ref, second.source_ref)

    def test_link_source_is_inside_the_exact_v1_scope(self) -> None:
        message = self._begin_message(
            client_turn_id="56565656-5656-4565-8565-565656565656",
            client_id="client-link",
            content="https://example.invalid/",
            message_type="link",
        )

        evidence = self._admit(message)

        self.assertEqual(evidence.source_message_type, "link")

    def test_failed_turn_and_retry_keep_one_message_occurrence_evidence(self) -> None:
        message = self._begin_message(
            client_turn_id="57575757-5757-4575-8575-575757575757",
            client_id="client-failed-turn",
        )
        turns = TurnRepository(self.connection)
        turns.fail(message.turn_id, 1, "PROVIDER_FAILED", now_ms=200)

        first = self._admit(message, timestamp=300)
        turns.retry(
            DEFAULT_SESSION_ID,
            "57575757-5757-4575-8575-575757575757",
            1,
            now_ms=400,
        )
        replay = self._admit(message, timestamp=500)

        self.assertEqual(replay.id, first.id)
        self.assertEqual(
            self.connection.execute(
                "SELECT COUNT(*) FROM mind_raw_evidence"
            ).fetchone()[0],
            1,
        )

    def test_failure_after_initial_writes_rolls_back_evidence_and_event(self) -> None:
        message = self._begin_message(
            client_turn_id="58585858-5858-4585-8585-585858585858",
            client_id="client-crash-window",
        )

        with mock.patch.object(
            self.repository,
            "_synchronize_validated",
            side_effect=RuntimeError("simulated crash before commit"),
        ):
            with self.assertRaisesRegex(RuntimeError, "simulated crash"):
                self._admit(message)

        self._assert_evidence_tables_empty()
        recovered = self._admit(message, timestamp=300)
        self.assertEqual(recovered.current_head_version, 1)

    def test_first_admission_with_missing_source_creates_nothing(self) -> None:
        missing = HomeTurnSubmitMoriMessageSourceRef(
            uuid.UUID("66666666-6666-4666-8666-666666666666")
        )

        with self.assertRaises(RawEvidenceAdmissionError):
            self.repository.admit_home_turn_message(
                subject_id=CANONICAL_SILAS_SUBJECT_ID,
                source_ref=missing,
                ingested_at_ms=200,
            )

        self._assert_evidence_tables_empty()

    def test_first_admission_with_corrupt_source_creates_nothing(self) -> None:
        message = self._begin_message(
            client_turn_id="77777777-7777-4777-8777-777777777777",
            client_id="client-7",
        )
        self.connection.execute(
            "UPDATE messages SET metadata_json = '{bad' WHERE id = ?",
            (message.id,),
        )

        with self.assertRaises(RawEvidenceAdmissionError):
            self._admit(message)

        self._assert_evidence_tables_empty()

    def test_unknown_subject_fails_before_any_evidence_write(self) -> None:
        message = self._begin_message(
            client_turn_id="88888888-8888-4888-8888-888888888888",
            client_id="client-8",
        )
        unknown_subject = SubjectId(
            uuid.UUID("99999999-9999-4999-8999-999999999999")
        )

        with self.assertRaises(SubjectNotFoundError):
            self.repository.admit_home_turn_message(
                subject_id=unknown_subject,
                source_ref=HomeTurnSubmitMoriMessageSourceRef.from_database(
                    message.id
                ),
                ingested_at_ms=200,
            )

        self._assert_evidence_tables_empty()

    def test_standalone_mori_message_is_outside_the_source_scope(self) -> None:
        message = MessageRepository(self.connection).create_idempotent(
            session_id=DEFAULT_SESSION_ID,
            role="mori",
            message_type="text",
            content="standalone",
            status="sent",
            client_id="standalone-client",
            created_at_ms=100,
        ).message

        with self.assertRaises(RawEvidenceAdmissionError):
            self._admit(message)

        self._assert_evidence_tables_empty()

    def test_silas_and_nudge_sources_are_outside_the_source_scope(self) -> None:
        for column, value in (("role", "silas"), ("type", "nudge")):
            with self.subTest(column=column):
                message = self._begin_message(
                    client_turn_id=str(uuid.uuid4()),
                    client_id=str(uuid.uuid4()),
                )
                self.connection.execute(
                    f"UPDATE messages SET {column} = ? WHERE id = ?",
                    (value, message.id),
                )

                with self.assertRaises(RawEvidenceAdmissionError):
                    self._admit(message)

        self._assert_evidence_tables_empty()

    def test_regenerate_turn_source_is_outside_the_source_scope(self) -> None:
        message = self._begin_message(
            client_turn_id="aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa",
            client_id="client-regenerate",
        )
        self.connection.execute("PRAGMA ignore_check_constraints = ON")
        try:
            self.connection.execute(
                "UPDATE turns SET kind = 'regenerate' WHERE id = ?",
                (message.turn_id,),
            )
        finally:
            self.connection.execute("PRAGMA ignore_check_constraints = OFF")

        with self.assertRaises(RawEvidenceAdmissionError):
            self._admit(message)

        self._assert_evidence_tables_empty()

    def test_repository_exposes_no_arbitrary_trusted_payload_writer(self) -> None:
        self.assertFalse(hasattr(self.repository, "create"))
        self.assertFalse(hasattr(self.repository, "insert"))
        self.assertFalse(hasattr(self.repository, "admit_payload"))
        self.assertFalse(hasattr(self.repository, "set_validity"))

    def _assert_evidence_tables_empty(self) -> None:
        self.assertEqual(
            self.connection.execute(
                "SELECT COUNT(*) FROM mind_raw_evidence"
            ).fetchone()[0],
            0,
        )
        self.assertEqual(
            self.connection.execute(
                "SELECT COUNT(*) FROM mind_raw_evidence_validity_events"
            ).fetchone()[0],
            0,
        )


if __name__ == "__main__":
    unittest.main()
