from __future__ import annotations

import shutil
import sqlite3
import tempfile
import unittest
import uuid
from pathlib import Path

from app.db.connection import connect_database
from app.db.migrator import MIGRATIONS_DIR, initialize_database, upgrade_database


class RawEvidenceMigrationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary_directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary_directory.cleanup)
        self.root = Path(self.temporary_directory.name)
        self.database_path = self.root / "home.sqlite3"

    def _initialize_through_0004(self) -> None:
        migrations = self.root / "through-0004"
        migrations.mkdir()
        for name in (
            "0001_initial.sql",
            "0002_session_settings.sql",
            "0003_message_authority.sql",
            "0004_whole_mind_subject_identity.sql",
        ):
            shutil.copy2(MIGRATIONS_DIR / name, migrations / name)
        initialize_database(self.database_path, migrations_dir=migrations)

    @staticmethod
    def _insert_current_evidence(
        connection: sqlite3.Connection,
        evidence_id: str,
    ) -> str:
        subject_id = connection.execute("SELECT id FROM mind_subjects").fetchone()[0]
        fingerprint = "b" * 64
        connection.execute(
            """
            INSERT INTO mind_raw_evidence (
                id, record_contract_version, subject_id, source_owner,
                source_kind, source_message_id, source_session_id,
                source_turn_id, source_client_id, source_turn_request_hash,
                source_message_type, observed_actor, provenance_kind,
                source_time_ms, ingested_at_ms,
                fingerprint_contract_version, source_fingerprint,
                historical_existence, current_source_lifecycle,
                current_use_eligibility, revalidation_state, effect_force,
                current_head_version, head_updated_at_ms
            ) VALUES (?, 'whole-mind-raw-evidence-record-v1', ?,
                'home_message_authority',
                'home_turn_submit_mori_text_link_v1', ?, ?, ?, 'client', ?,
                'text', 'home_asserted_mori_role',
                'home_server_accepted_message', 1, 2,
                'home-turn-submit-mori-message-fingerprint-v1', ?,
                'occurred', 'current', 'eligible', 'not_required',
                'not_applicable', 1, 2)
            """,
            (
                evidence_id,
                subject_id,
                str(uuid.uuid4()),
                str(uuid.uuid4()),
                str(uuid.uuid4()),
                "a" * 64,
                fingerprint,
            ),
        )
        return fingerprint

    @staticmethod
    def _insert_validity_event(
        connection: sqlite3.Connection,
        evidence_id: str,
        *,
        transition_kind: str,
        validation_result: str,
        source_event_at_ms: int | None,
        source_delete_reason: str | None,
        observed_fingerprint: str | None,
        from_head_version: int,
        to_head_version: int,
        from_source_lifecycle: str | None,
        to_source_lifecycle: str,
        from_use_eligibility: str | None,
        to_use_eligibility: str,
        from_revalidation_state: str | None,
        to_revalidation_state: str,
    ) -> None:
        connection.execute(
            """
            INSERT INTO mind_raw_evidence_validity_events (
                id, event_contract_version, evidence_id,
                logical_transition_key, transition_kind,
                source_validation_result, source_event_at_ms,
                source_delete_reason, observed_source_fingerprint,
                from_head_version, to_head_version,
                from_source_lifecycle, to_source_lifecycle,
                from_use_eligibility, to_use_eligibility,
                from_revalidation_state, to_revalidation_state,
                effect_force, recorded_at_ms
            ) VALUES (?, 'whole-mind-evidence-validity-event-v1', ?, ?, ?, ?,
                ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'not_applicable', 10)
            """,
            (
                str(uuid.uuid4()),
                evidence_id,
                "wm-evidence-validity-v1:" + uuid.uuid4().hex * 2,
                transition_kind,
                validation_result,
                source_event_at_ms,
                source_delete_reason,
                observed_fingerprint,
                from_head_version,
                to_head_version,
                from_source_lifecycle,
                to_source_lifecycle,
                from_use_eligibility,
                to_use_eligibility,
                from_revalidation_state,
                to_revalidation_state,
            ),
        )

    def test_0004_database_upgrades_explicitly_to_two_empty_evidence_tables(
        self,
    ) -> None:
        self._initialize_through_0004()

        result = upgrade_database(self.database_path)

        self.assertEqual(result.applied_versions, (5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18))
        self.assertEqual(result.current_version, 18)
        connection = connect_database(self.database_path)
        self.addCleanup(connection.close)
        tables = {
            row["name"]
            for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
            )
        }
        self.assertIn("mind_raw_evidence", tables)
        self.assertIn("mind_raw_evidence_validity_events", tables)
        self.assertEqual(
            connection.execute("SELECT COUNT(*) FROM mind_raw_evidence").fetchone()[0],
            0,
        )
        self.assertEqual(
            connection.execute(
                "SELECT COUNT(*) FROM mind_raw_evidence_validity_events"
            ).fetchone()[0],
            0,
        )

    def test_repeated_upgrade_is_idempotent(self) -> None:
        first = initialize_database(self.database_path)
        second = upgrade_database(self.database_path)

        self.assertEqual(first.applied_versions, (1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18))
        self.assertEqual(second.applied_versions, ())
        self.assertEqual(second.current_version, 18)

    def test_evidence_has_only_the_subject_lifecycle_foreign_key(self) -> None:
        initialize_database(self.database_path)
        connection = connect_database(self.database_path)
        self.addCleanup(connection.close)

        evidence_foreign_keys = connection.execute(
            "PRAGMA foreign_key_list(mind_raw_evidence)"
        ).fetchall()
        event_foreign_keys = connection.execute(
            "PRAGMA foreign_key_list(mind_raw_evidence_validity_events)"
        ).fetchall()

        self.assertEqual(
            {(row["table"], row["from"], row["to"], row["on_delete"])
             for row in evidence_foreign_keys},
            {("mind_subjects", "subject_id", "id", "RESTRICT")},
        )
        self.assertEqual(
            {(row["table"], row["from"], row["to"], row["on_delete"])
             for row in event_foreign_keys},
            {("mind_raw_evidence", "evidence_id", "id", "RESTRICT")},
        )
        self.assertTrue(
            {"messages", "turns", "sessions"}.isdisjoint(
                row["table"] for row in evidence_foreign_keys
            )
        )

    def test_subject_and_event_delete_are_restricted(self) -> None:
        initialize_database(self.database_path)
        connection = connect_database(self.database_path)
        self.addCleanup(connection.close)
        subject_id = connection.execute("SELECT id FROM mind_subjects").fetchone()[0]
        evidence_id = "11111111-1111-4111-8111-111111111111"
        event_id = "22222222-2222-4222-8222-222222222222"
        connection.execute(
            """
            INSERT INTO mind_raw_evidence (
                id, record_contract_version, subject_id, source_owner,
                source_kind, source_message_id, source_session_id,
                source_turn_id, source_client_id, source_turn_request_hash,
                source_message_type, observed_actor, provenance_kind,
                source_time_ms, ingested_at_ms,
                fingerprint_contract_version, source_fingerprint,
                historical_existence, current_source_lifecycle,
                current_use_eligibility, revalidation_state, effect_force,
                current_head_version, head_updated_at_ms
            ) VALUES (?, 'whole-mind-raw-evidence-record-v1', ?,
                'home_message_authority',
                'home_turn_submit_mori_text_link_v1',
                '33333333-3333-4333-8333-333333333333',
                '44444444-4444-4444-8444-444444444444',
                '55555555-5555-4555-8555-555555555555',
                'client', ?, 'text', 'home_asserted_mori_role',
                'home_server_accepted_message', 1, 2,
                'home-turn-submit-mori-message-fingerprint-v1', ?,
                'occurred', 'current', 'eligible', 'not_required',
                'not_applicable', 1, 2)
            """,
            (evidence_id, subject_id, "a" * 64, "b" * 64),
        )
        connection.execute(
            """
            INSERT INTO mind_raw_evidence_validity_events (
                id, event_contract_version, evidence_id,
                logical_transition_key, transition_kind,
                source_validation_result, source_event_at_ms,
                observed_source_fingerprint, from_head_version,
                to_head_version, to_source_lifecycle,
                to_use_eligibility, to_revalidation_state,
                effect_force, recorded_at_ms
            ) VALUES (?, 'whole-mind-evidence-validity-event-v1', ?, ?,
                'admission_current', 'verified', 1, ?, 0, 1,
                'current', 'eligible', 'not_required', 'not_applicable', 2)
            """,
            (
                event_id,
                evidence_id,
                "wm-evidence-validity-v1:" + "c" * 64,
                "b" * 64,
            ),
        )

        with self.assertRaises(sqlite3.IntegrityError):
            connection.execute("DELETE FROM mind_subjects WHERE id = ?", (subject_id,))
        with self.assertRaises(sqlite3.IntegrityError):
            connection.execute("DELETE FROM mind_raw_evidence WHERE id = ?", (evidence_id,))

    def test_state_checks_reject_a_boolean_style_invalid_head(self) -> None:
        initialize_database(self.database_path)
        connection = connect_database(self.database_path)
        self.addCleanup(connection.close)
        subject_id = connection.execute("SELECT id FROM mind_subjects").fetchone()[0]

        with self.assertRaises(sqlite3.IntegrityError):
            connection.execute(
                """
                INSERT INTO mind_raw_evidence (
                    id, record_contract_version, subject_id, source_owner,
                    source_kind, source_message_id, source_session_id,
                    source_turn_id, source_client_id, source_turn_request_hash,
                    source_message_type, observed_actor, provenance_kind,
                    source_time_ms, ingested_at_ms,
                    fingerprint_contract_version, source_fingerprint,
                    historical_existence, current_source_lifecycle,
                    current_use_eligibility, revalidation_state, effect_force,
                    current_head_version, head_updated_at_ms
                ) VALUES (
                    '11111111-1111-4111-8111-111111111111',
                    'whole-mind-raw-evidence-record-v1', ?,
                    'home_message_authority',
                    'home_turn_submit_mori_text_link_v1',
                    '22222222-2222-4222-8222-222222222222',
                    '33333333-3333-4333-8333-333333333333',
                    '44444444-4444-4444-8444-444444444444',
                    'client', ?, 'text', 'home_asserted_mori_role',
                    'home_server_accepted_message', 1, 2,
                    'home-turn-submit-mori-message-fingerprint-v1', ?,
                    'occurred', 'recalled', 'eligible', 'not_required',
                    'not_applicable', 1, 2)
                """,
                (subject_id, "a" * 64, "b" * 64),
            )

    def test_event_specific_checks_reject_invalid_timestamp_and_fingerprint_shapes(
        self,
    ) -> None:
        initialize_database(self.database_path)
        connection = connect_database(self.database_path)
        self.addCleanup(connection.close)
        fingerprint = "b" * 64
        cases = (
            (
                "admission requires source time",
                dict(
                    transition_kind="admission_current",
                    validation_result="verified",
                    source_event_at_ms=None,
                    source_delete_reason=None,
                    observed_fingerprint=fingerprint,
                    from_head_version=0,
                    to_head_version=1,
                    from_source_lifecycle=None,
                    to_source_lifecycle="current",
                    from_use_eligibility=None,
                    to_use_eligibility="eligible",
                    from_revalidation_state=None,
                    to_revalidation_state="not_required",
                ),
            ),
            (
                "recall requires observed fingerprint",
                dict(
                    transition_kind="source_recall_withdrawal",
                    validation_result="verified",
                    source_event_at_ms=3,
                    source_delete_reason=None,
                    observed_fingerprint=None,
                    from_head_version=1,
                    to_head_version=2,
                    from_source_lifecycle="current",
                    to_source_lifecycle="recalled",
                    from_use_eligibility="eligible",
                    to_use_eligibility="ineligible",
                    from_revalidation_state="not_required",
                    to_revalidation_state="not_required",
                ),
            ),
            (
                "delete requires source time",
                dict(
                    transition_kind="source_delete_current_use_blocked",
                    validation_result="verified",
                    source_event_at_ms=None,
                    source_delete_reason="privacy",
                    observed_fingerprint=fingerprint,
                    from_head_version=1,
                    to_head_version=2,
                    from_source_lifecycle="current",
                    to_source_lifecycle="soft_deleted",
                    from_use_eligibility="eligible",
                    to_use_eligibility="ineligible",
                    from_revalidation_state="not_required",
                    to_revalidation_state="not_required",
                ),
            ),
            (
                "missing forbids fabricated source time",
                dict(
                    transition_kind="source_missing_quarantined",
                    validation_result="missing",
                    source_event_at_ms=3,
                    source_delete_reason=None,
                    observed_fingerprint=None,
                    from_head_version=1,
                    to_head_version=2,
                    from_source_lifecycle="current",
                    to_source_lifecycle="missing",
                    from_use_eligibility="eligible",
                    to_use_eligibility="quarantined",
                    from_revalidation_state="not_required",
                    to_revalidation_state="pending",
                ),
            ),
            (
                "fingerprint mismatch requires observed fingerprint",
                dict(
                    transition_kind="source_fingerprint_mismatch_quarantined",
                    validation_result="fingerprint_mismatch",
                    source_event_at_ms=None,
                    source_delete_reason=None,
                    observed_fingerprint=None,
                    from_head_version=1,
                    to_head_version=2,
                    from_source_lifecycle="current",
                    to_source_lifecycle="fingerprint_mismatch",
                    from_use_eligibility="eligible",
                    to_use_eligibility="quarantined",
                    from_revalidation_state="not_required",
                    to_revalidation_state="pending",
                ),
            ),
            (
                "structure corruption forbids observed fingerprint",
                dict(
                    transition_kind="source_fingerprint_mismatch_quarantined",
                    validation_result="structure_corrupt",
                    source_event_at_ms=None,
                    source_delete_reason=None,
                    observed_fingerprint=fingerprint,
                    from_head_version=1,
                    to_head_version=2,
                    from_source_lifecycle="current",
                    to_source_lifecycle="fingerprint_mismatch",
                    from_use_eligibility="eligible",
                    to_use_eligibility="quarantined",
                    from_revalidation_state="not_required",
                    to_revalidation_state="pending",
                ),
            ),
        )

        for label, event in cases:
            with self.subTest(label=label):
                evidence_id = str(uuid.uuid4())
                self._insert_current_evidence(connection, evidence_id)
                with self.assertRaises(sqlite3.IntegrityError):
                    self._insert_validity_event(connection, evidence_id, **event)


if __name__ == "__main__":
    unittest.main()
