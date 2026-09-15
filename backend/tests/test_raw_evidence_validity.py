from __future__ import annotations

import tempfile
import unittest
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from app.db.connection import connect_database
from app.db.message_authority import MoriMessageInput, TurnRepository
from app.db.migrator import initialize_database
from app.db.repositories import DEFAULT_SESSION_ID, MessageRepository
from app.whole_mind.identity import CANONICAL_SILAS_SUBJECT_ID
from app.whole_mind.raw_evidence import (
    CurrentUseEligibility,
    HomeTurnSubmitMoriMessageSourceRef,
    RawEvidenceHeadInvariantError,
    RawEvidenceNotCurrentError,
    RawEvidenceStaleHeadError,
    RevalidationState,
    SourceLifecycle,
    SourceValidationResult,
    ValidityTransitionKind,
)
from app.whole_mind.raw_evidence_repository import RawEvidenceRepository


class RawEvidenceValidityTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary_directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary_directory.cleanup)
        self.database_path = Path(self.temporary_directory.name) / "home.sqlite3"
        initialize_database(self.database_path)
        self.connection = connect_database(self.database_path)
        self.addCleanup(self.connection.close)
        self.repository = RawEvidenceRepository(self.connection)
        result = TurnRepository(self.connection).begin(
            session_id=DEFAULT_SESSION_ID,
            client_turn_id="11111111-1111-4111-8111-111111111111",
            kind="submit",
            request_hash="a" * 64,
            mori_messages=(
                MoriMessageInput(
                    client_id="validity-client",
                    type="text",
                    content="accepted occurrence",
                    reply_to_id=None,
                    group_id=None,
                    metadata={},
                ),
            ),
            regenerate_from_message_id=None,
            expected_message_version=None,
            now_ms=100,
        )
        self.message = result.snapshot.mori_messages[0]
        self.reference = HomeTurnSubmitMoriMessageSourceRef.from_database(
            self.message.id
        )

    def _admit(self, *, ingested_at_ms: int = 200):
        return self.repository.admit_home_turn_message(
            subject_id=CANONICAL_SILAS_SUBJECT_ID,
            source_ref=self.reference,
            ingested_at_ms=ingested_at_ms,
        )

    def test_initial_admission_creates_event_and_current_head_atomically(self) -> None:
        evidence = self._admit()
        events = self.repository.validity_events(evidence.id)

        self.assertEqual(len(events), 1)
        self.assertEqual(
            events[0].transition_kind,
            ValidityTransitionKind.ADMISSION_CURRENT,
        )
        self.assertEqual(events[0].from_head_version, 0)
        self.assertEqual(events[0].to_head_version, 1)
        self.assertEqual(evidence.current_source_lifecycle, SourceLifecycle.CURRENT)
        self.assertEqual(
            self.repository.require_current_use(evidence.id),
            evidence,
        )

    def test_admission_replay_after_recall_syncs_once_and_blocks_current_use(self) -> None:
        evidence = self._admit()
        MessageRepository(self.connection).recall_for_session(
            DEFAULT_SESSION_ID,
            self.message.id,
            expected_version=self.message.version,
            recalled_at_ms=300,
        )

        replayed = self._admit()
        replayed_again = self._admit()
        events = self.repository.validity_events(evidence.id)

        self.assertEqual(replayed.id, evidence.id)
        self.assertEqual(replayed_again.id, evidence.id)
        self.assertEqual(replayed.current_head_version, 2)
        self.assertEqual(
            replayed.current_source_lifecycle,
            SourceLifecycle.RECALLED,
        )
        self.assertEqual(
            replayed.current_use_eligibility,
            CurrentUseEligibility.INELIGIBLE,
        )
        self.assertEqual(
            [event.transition_kind for event in events],
            [
                ValidityTransitionKind.ADMISSION_CURRENT,
                ValidityTransitionKind.SOURCE_RECALL_WITHDRAWAL,
            ],
        )
        with self.assertRaises(RawEvidenceNotCurrentError):
            self.repository.require_current_use(evidence.id)

    def test_current_use_gate_synchronizes_a_new_recall_before_allowing_use(
        self,
    ) -> None:
        evidence = self._admit()
        MessageRepository(self.connection).recall_for_session(
            DEFAULT_SESSION_ID,
            self.message.id,
            expected_version=self.message.version,
            recalled_at_ms=300,
        )

        with self.assertRaises(RawEvidenceNotCurrentError):
            self.repository.require_current_use(evidence.id)

        synchronized = self.repository.get_by_id(evidence.id)
        self.assertEqual(
            synchronized.current_source_lifecycle,
            SourceLifecycle.RECALLED,
        )
        self.assertEqual(synchronized.current_head_version, 2)
        self.assertEqual(len(self.repository.validity_events(evidence.id)), 2)

    def test_admission_replay_after_soft_delete_syncs_once(self) -> None:
        evidence = self._admit()
        MessageRepository(self.connection).soft_delete_for_session(
            DEFAULT_SESSION_ID,
            self.message.id,
            reason="privacy",
            deleted_at_ms=300,
        )

        replayed = self._admit()
        replayed_again = self._admit()

        self.assertEqual(replayed.id, evidence.id)
        self.assertEqual(replayed_again.current_head_version, 2)
        self.assertEqual(
            replayed.current_source_lifecycle,
            SourceLifecycle.SOFT_DELETED,
        )
        events = self.repository.validity_events(evidence.id)
        self.assertEqual(len(events), 2)
        self.assertEqual(
            events[-1].transition_kind,
            ValidityTransitionKind.SOURCE_DELETE_CURRENT_USE_BLOCKED,
        )
        self.assertEqual(events[-1].source_delete_reason, "privacy")

    def test_first_admission_of_recalled_then_deleted_source_records_ordered_history(
        self,
    ) -> None:
        messages = MessageRepository(self.connection)
        recalled, _ = messages.recall_for_session(
            DEFAULT_SESSION_ID,
            self.message.id,
            expected_version=self.message.version,
            recalled_at_ms=250,
        )
        messages.soft_delete_for_session(
            DEFAULT_SESSION_ID,
            self.message.id,
            reason="user",
            deleted_at_ms=300,
        )

        evidence = self._admit()
        events = self.repository.validity_events(evidence.id)

        self.assertEqual(recalled.original_content, "accepted occurrence")
        self.assertEqual(evidence.current_head_version, 3)
        self.assertEqual(
            [event.transition_kind for event in events],
            [
                ValidityTransitionKind.ADMISSION_CURRENT,
                ValidityTransitionKind.SOURCE_RECALL_WITHDRAWAL,
                ValidityTransitionKind.SOURCE_DELETE_CURRENT_USE_BLOCKED,
            ],
        )

    def test_favorite_change_creates_no_validity_event(self) -> None:
        evidence = self._admit()
        MessageRepository(self.connection).set_favorite_for_session(
            DEFAULT_SESSION_ID,
            self.message.id,
            is_favorite=True,
            expected_version=self.message.version,
            updated_at_ms=300,
        )

        synchronized = self.repository.synchronize_source_validity(
            evidence.id,
            expected_head_version=1,
            observed_at_ms=400,
        )

        self.assertEqual(synchronized.current_head_version, 1)
        self.assertEqual(len(self.repository.validity_events(evidence.id)), 1)

    def test_missing_source_quarantines_but_preserves_historical_evidence(self) -> None:
        evidence = self._admit()
        self.connection.execute(
            "DELETE FROM messages WHERE id = ?",
            (self.message.id,),
        )

        synchronized = self.repository.synchronize_source_validity(
            evidence.id,
            expected_head_version=1,
            observed_at_ms=300,
        )
        repeated = self.repository.synchronize_source_validity(
            evidence.id,
            expected_head_version=2,
            observed_at_ms=400,
        )

        self.assertEqual(repeated.id, evidence.id)
        self.assertEqual(synchronized.current_head_version, 2)
        self.assertEqual(synchronized.current_source_lifecycle, SourceLifecycle.MISSING)
        self.assertEqual(
            synchronized.current_use_eligibility,
            CurrentUseEligibility.QUARANTINED,
        )
        self.assertEqual(synchronized.revalidation_state, RevalidationState.PENDING)
        self.assertEqual(len(self.repository.validity_events(evidence.id)), 2)
        self.assertEqual(synchronized.historical_existence, "occurred")
        event = self.repository.validity_events(evidence.id)[-1]
        self.assertIsNone(event.source_event_at_ms)
        self.assertEqual(event.recorded_at_ms, 300)

    def test_fingerprint_mismatch_quarantines_without_overwriting_fingerprint(self) -> None:
        evidence = self._admit()
        self.connection.execute(
            "UPDATE messages SET content = 'mutated' WHERE id = ?",
            (self.message.id,),
        )

        synchronized = self.repository.synchronize_source_validity(
            evidence.id,
            expected_head_version=1,
            observed_at_ms=300,
        )

        self.assertEqual(
            synchronized.current_source_lifecycle,
            SourceLifecycle.FINGERPRINT_MISMATCH,
        )
        self.assertEqual(
            synchronized.current_use_eligibility,
            CurrentUseEligibility.QUARANTINED,
        )
        self.assertEqual(synchronized.source_fingerprint, evidence.source_fingerprint)
        event = self.repository.validity_events(evidence.id)[-1]
        self.assertEqual(
            event.source_validation_result,
            SourceValidationResult.FINGERPRINT_MISMATCH,
        )
        self.assertIsNone(event.source_event_at_ms)
        self.assertEqual(event.recorded_at_ms, 300)
        self.assertNotEqual(event.observed_source_fingerprint, evidence.source_fingerprint)

    def test_corrupt_existing_source_quarantines_as_structure_corrupt(self) -> None:
        evidence = self._admit()
        self.connection.execute(
            "UPDATE messages SET metadata_json = '{bad' WHERE id = ?",
            (self.message.id,),
        )

        synchronized = self.repository.synchronize_source_validity(
            evidence.id,
            expected_head_version=1,
            observed_at_ms=300,
        )
        event = self.repository.validity_events(evidence.id)[-1]

        self.assertEqual(
            synchronized.current_use_eligibility,
            CurrentUseEligibility.QUARANTINED,
        )
        self.assertEqual(
            event.source_validation_result,
            SourceValidationResult.STRUCTURE_CORRUPT,
        )
        self.assertIsNone(event.source_event_at_ms)
        self.assertEqual(event.recorded_at_ms, 300)
        self.assertIsNone(event.observed_source_fingerprint)

    def test_identical_transition_replay_accepts_its_original_expected_head(
        self,
    ) -> None:
        evidence = self._admit()
        MessageRepository(self.connection).recall_for_session(
            DEFAULT_SESSION_ID,
            self.message.id,
            expected_version=self.message.version,
            recalled_at_ms=300,
        )
        advanced = self.repository.synchronize_source_validity(
            evidence.id,
            expected_head_version=1,
            observed_at_ms=400,
        )

        replayed = self.repository.synchronize_source_validity(
            evidence.id,
            expected_head_version=1,
            observed_at_ms=500,
        )

        self.assertEqual(advanced.current_head_version, 2)
        self.assertEqual(replayed, advanced)
        self.assertEqual(len(self.repository.validity_events(evidence.id)), 2)

    def test_concurrent_identical_transition_attempts_both_converge(
        self,
    ) -> None:
        evidence = self._admit()
        MessageRepository(self.connection).recall_for_session(
            DEFAULT_SESSION_ID,
            self.message.id,
            expected_version=self.message.version,
            recalled_at_ms=300,
        )

        def synchronize() -> str:
            connection = connect_database(self.database_path, timeout_seconds=2.0)
            try:
                synchronized = RawEvidenceRepository(
                    connection
                ).synchronize_source_validity(
                    evidence.id,
                    expected_head_version=1,
                    observed_at_ms=400,
                )
                return f"success:{synchronized.current_head_version}"
            finally:
                connection.close()

        with ThreadPoolExecutor(max_workers=2) as executor:
            outcomes = list(executor.map(lambda _: synchronize(), range(2)))

        self.assertEqual(outcomes, ["success:2", "success:2"])
        self.assertEqual(len(self.repository.validity_events(evidence.id)), 2)

    def test_different_transition_with_stale_expected_head_is_rejected(self) -> None:
        evidence = self._admit()
        messages = MessageRepository(self.connection)
        recalled, _ = messages.recall_for_session(
            DEFAULT_SESSION_ID,
            self.message.id,
            expected_version=self.message.version,
            recalled_at_ms=300,
        )
        self.repository.synchronize_source_validity(
            evidence.id,
            expected_head_version=1,
            observed_at_ms=400,
        )
        messages.soft_delete_for_session(
            DEFAULT_SESSION_ID,
            self.message.id,
            reason="privacy",
            deleted_at_ms=500,
        )

        with self.assertRaises(RawEvidenceStaleHeadError):
            self.repository.synchronize_source_validity(
                evidence.id,
                expected_head_version=1,
                observed_at_ms=600,
            )

        unchanged = self.repository.get_by_id(evidence.id)
        self.assertEqual(recalled.version, self.message.version + 1)
        self.assertEqual(unchanged.current_head_version, 2)
        self.assertEqual(len(self.repository.validity_events(evidence.id)), 2)

    def test_head_updated_time_never_regresses(self) -> None:
        evidence = self._admit(ingested_at_ms=500)
        messages = MessageRepository(self.connection)
        recalled, _ = messages.recall_for_session(
            DEFAULT_SESSION_ID,
            self.message.id,
            expected_version=self.message.version,
            recalled_at_ms=600,
        )
        recalled_evidence = self.repository.synchronize_source_validity(
            evidence.id,
            expected_head_version=1,
            observed_at_ms=900,
        )
        messages.soft_delete_for_session(
            DEFAULT_SESSION_ID,
            self.message.id,
            reason="privacy",
            deleted_at_ms=700,
        )

        deleted_evidence = self.repository.synchronize_source_validity(
            evidence.id,
            expected_head_version=2,
            observed_at_ms=800,
        )

        self.assertEqual(recalled.version, self.message.version + 1)
        self.assertEqual(deleted_evidence.current_head_version, 3)
        self.assertEqual(recalled_evidence.head_updated_at_ms, 900)
        self.assertEqual(deleted_evidence.head_updated_at_ms, 900)

    def test_deleted_event_count_mismatch_fails_closed(self) -> None:
        evidence = self._admit()
        self.connection.execute(
            "DELETE FROM mind_raw_evidence_validity_events WHERE evidence_id = ?",
            (evidence.id.to_database(),),
        )

        with self.assertRaises(RawEvidenceHeadInvariantError):
            self.repository.get_by_id(evidence.id)

    def test_event_version_gap_fails_closed(self) -> None:
        evidence = self._admit()
        MessageRepository(self.connection).recall_for_session(
            DEFAULT_SESSION_ID,
            self.message.id,
            expected_version=self.message.version,
            recalled_at_ms=300,
        )
        self.repository.synchronize_source_validity(
            evidence.id,
            expected_head_version=1,
            observed_at_ms=400,
        )
        self.connection.execute(
            """
            UPDATE mind_raw_evidence_validity_events
            SET from_head_version = 2, to_head_version = 3
            WHERE evidence_id = ? AND to_head_version = 2
            """,
            (evidence.id.to_database(),),
        )

        with self.assertRaises(RawEvidenceHeadInvariantError):
            self.repository.get_by_id(evidence.id)

    def test_event_from_state_mismatch_fails_closed(self) -> None:
        evidence = self._admit()
        MessageRepository(self.connection).recall_for_session(
            DEFAULT_SESSION_ID,
            self.message.id,
            expected_version=self.message.version,
            recalled_at_ms=300,
        )
        self.repository.synchronize_source_validity(
            evidence.id,
            expected_head_version=1,
            observed_at_ms=400,
        )
        self.connection.execute(
            """
            UPDATE mind_raw_evidence_validity_events
            SET from_source_lifecycle = 'recalled'
            WHERE evidence_id = ? AND to_head_version = 2
            """,
            (evidence.id.to_database(),),
        )

        with self.assertRaises(RawEvidenceHeadInvariantError):
            self.repository.get_by_id(evidence.id)

    def test_event_beyond_current_head_fails_closed(self) -> None:
        evidence = self._admit()
        MessageRepository(self.connection).recall_for_session(
            DEFAULT_SESSION_ID,
            self.message.id,
            expected_version=self.message.version,
            recalled_at_ms=300,
        )
        self.repository.synchronize_source_validity(
            evidence.id,
            expected_head_version=1,
            observed_at_ms=400,
        )
        self.connection.execute(
            "UPDATE mind_raw_evidence SET current_head_version = 1 WHERE id = ?",
            (evidence.id.to_database(),),
        )

        with self.assertRaises(RawEvidenceHeadInvariantError):
            self.repository.get_by_id(evidence.id)

    def test_invalid_first_event_kind_fails_closed_after_controlled_corruption(
        self,
    ) -> None:
        evidence = self._admit()
        self.connection.execute("PRAGMA ignore_check_constraints = ON")
        try:
            self.connection.execute(
                """
                UPDATE mind_raw_evidence_validity_events
                SET transition_kind = 'source_recall_withdrawal'
                WHERE evidence_id = ? AND to_head_version = 1
                """,
                (evidence.id.to_database(),),
            )
        finally:
            self.connection.execute("PRAGMA ignore_check_constraints = OFF")

        with self.assertRaises(RawEvidenceHeadInvariantError):
            self.repository.get_by_id(evidence.id)

    def test_corrupt_head_event_disagreement_fails_closed(self) -> None:
        evidence = self._admit()
        self.connection.execute(
            """
            UPDATE mind_raw_evidence
            SET current_head_version = 2
            WHERE id = ?
            """,
            (evidence.id.to_database(),),
        )

        with self.assertRaises(RawEvidenceHeadInvariantError):
            self.repository.get_by_id(evidence.id)

    def test_enum_valid_but_semantically_invalid_events_fail_closed(self) -> None:
        corruptions = (
            ("source_validation_result", "missing"),
            ("source_event_at_ms", None),
            ("source_delete_reason", "not-allowed"),
            ("to_source_lifecycle", "recalled"),
            ("to_use_eligibility", "ineligible"),
            ("to_revalidation_state", "pending"),
        )
        for index, (column, value) in enumerate(corruptions):
            with self.subTest(column=column):
                path = Path(self.temporary_directory.name) / f"semantic-{index}.sqlite3"
                initialize_database(path)
                connection = connect_database(path)
                try:
                    repository = RawEvidenceRepository(connection)
                    result = TurnRepository(connection).begin(
                        session_id=DEFAULT_SESSION_ID,
                        client_turn_id=str(uuid.uuid4()),
                        kind="submit",
                        request_hash="b" * 64,
                        mori_messages=(
                            MoriMessageInput(
                                client_id=f"semantic-{index}",
                                type="text",
                                content="accepted",
                                reply_to_id=None,
                                group_id=None,
                                metadata={},
                            ),
                        ),
                        regenerate_from_message_id=None,
                        expected_message_version=None,
                        now_ms=100,
                    )
                    message = result.snapshot.mori_messages[0]
                    evidence = repository.admit_home_turn_message(
                        subject_id=CANONICAL_SILAS_SUBJECT_ID,
                        source_ref=HomeTurnSubmitMoriMessageSourceRef.from_database(message.id),
                        ingested_at_ms=200,
                    )
                    connection.execute("PRAGMA ignore_check_constraints = ON")
                    try:
                        connection.execute(
                            f"""
                            UPDATE mind_raw_evidence_validity_events
                            SET {column} = ? WHERE evidence_id = ?
                            """,
                            (value, evidence.id.to_database()),
                        )
                    finally:
                        connection.execute("PRAGMA ignore_check_constraints = OFF")

                    with self.assertRaises(RawEvidenceHeadInvariantError):
                        repository.get_by_id(evidence.id)
                    with self.assertRaises(RawEvidenceHeadInvariantError):
                        repository.require_current_use(evidence.id)
                finally:
                    connection.close()

    def test_malformed_transition_key_and_optional_fields_fail_closed(self) -> None:
        corruptions = (
            ("logical_transition_key", "wm-evidence-validity-v1:not-a-digest"),
            ("observed_source_fingerprint", "z" * 64),
            ("source_delete_reason", ""),
        )
        for index, (column, value) in enumerate(corruptions):
            with self.subTest(column=column):
                path = Path(self.temporary_directory.name) / f"shape-{index}.sqlite3"
                initialize_database(path)
                connection = connect_database(path)
                try:
                    repository = RawEvidenceRepository(connection)
                    result = TurnRepository(connection).begin(
                        session_id=DEFAULT_SESSION_ID,
                        client_turn_id=str(uuid.uuid4()),
                        kind="submit",
                        request_hash="c" * 64,
                        mori_messages=(
                            MoriMessageInput(
                                client_id=f"shape-{index}",
                                type="text",
                                content="accepted",
                                reply_to_id=None,
                                group_id=None,
                                metadata={},
                            ),
                        ),
                        regenerate_from_message_id=None,
                        expected_message_version=None,
                        now_ms=100,
                    )
                    message = result.snapshot.mori_messages[0]
                    evidence = repository.admit_home_turn_message(
                        subject_id=CANONICAL_SILAS_SUBJECT_ID,
                        source_ref=HomeTurnSubmitMoriMessageSourceRef.from_database(message.id),
                        ingested_at_ms=200,
                    )
                    connection.execute("PRAGMA ignore_check_constraints = ON")
                    try:
                        connection.execute(
                            f"UPDATE mind_raw_evidence_validity_events SET {column} = ? WHERE evidence_id = ?",
                            (value, evidence.id.to_database()),
                        )
                    finally:
                        connection.execute("PRAGMA ignore_check_constraints = OFF")
                    with self.assertRaises(RawEvidenceHeadInvariantError):
                        repository.get_by_id(evidence.id)
                finally:
                    connection.close()


if __name__ == "__main__":
    unittest.main()
