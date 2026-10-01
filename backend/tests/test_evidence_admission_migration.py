from __future__ import annotations

import shutil
import sqlite3
import tempfile
import unittest
import uuid
from pathlib import Path

from app.db.connection import connect_database, immediate_transaction
from app.db.migrator import MIGRATIONS_DIR, initialize_database, upgrade_database
from app.db.repositories import DEFAULT_SESSION_ID
from app.whole_mind.evidence_admission import (
    AdmissionEpochAuthorization,
    AdmissionSourceScope,
    CANONICAL_DEFAULT_HOME_SESSION_ID,
    RuntimeConfigurationGenerationRef,
)
from app.whole_mind.evidence_admission_repository import EvidenceAdmissionRepository
from app.whole_mind.identity import SubjectIdentityRepository


class EvidenceAdmissionMigrationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary_directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary_directory.cleanup)
        self.root = Path(self.temporary_directory.name)
        self.database_path = self.root / "home.sqlite3"

    def _initialize_through_0005(self) -> None:
        migrations = self.root / "through-0005"
        migrations.mkdir()
        for version in range(1, 6):
            source = next(MIGRATIONS_DIR.glob(f"{version:04d}_*.sql"))
            shutil.copy2(source, migrations / source.name)
        initialize_database(self.database_path, migrations_dir=migrations)

    def _insert_epoch(
        self,
        connection: sqlite3.Connection,
        *,
        epoch_id: str,
        subject_id: str,
        fingerprint: str,
        generation: str = "opaque-generation",
        lifecycle: str = "current",
        owner_version: int = 1,
        successor: str | None = None,
    ) -> None:
        connection.execute(
            """
            INSERT INTO mind_evidence_admission_epochs (
                id, record_contract_version, subject_id, source_scope,
                covered_session_id,
                epoch_key_fingerprint_contract_version,
                epoch_key_fingerprint,
                runtime_configuration_generation_contract_version,
                runtime_configuration_generation,
                lifecycle, owner_version, created_at_ms,
                superseded_at_ms, superseded_by_epoch_id
            ) VALUES (?, 'whole-mind-evidence-admission-epoch-v1', ?,
                'home_turn_submit_accepted_mori_message_v1', ?,
                'whole-mind-admission-epoch-key-fingerprint-v1', ?,
                'whole-mind-runtime-configuration-generation-ref-v1',
                ?, ?, ?, 1, ?, ?)
            """,
            (
                epoch_id,
                subject_id,
                DEFAULT_SESSION_ID,
                fingerprint,
                generation,
                lifecycle,
                owner_version,
                2 if lifecycle == "superseded" else None,
                successor,
            ),
        )

    def test_0005_upgrades_explicitly_to_two_empty_admission_tables(self) -> None:
        self._initialize_through_0005()

        result = upgrade_database(self.database_path)

        self.assertEqual(result.applied_versions, (6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18))
        self.assertEqual(result.current_version, 18)
        connection = connect_database(self.database_path)
        self.addCleanup(connection.close)
        tables = {
            row["name"]
            for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
            )
        }
        self.assertIn("mind_evidence_admission_epochs", tables)
        self.assertIn("mind_evidence_admission_obligations", tables)
        self.assertEqual(
            connection.execute(
                "SELECT COUNT(*) FROM mind_evidence_admission_epochs"
            ).fetchone()[0],
            0,
        )
        self.assertEqual(
            connection.execute(
                "SELECT COUNT(*) FROM mind_evidence_admission_obligations"
            ).fetchone()[0],
            0,
        )

    def test_a2_has_only_same_owner_and_subject_foreign_keys(self) -> None:
        initialize_database(self.database_path)
        connection = connect_database(self.database_path)
        self.addCleanup(connection.close)

        epoch_fks = connection.execute(
            "PRAGMA foreign_key_list(mind_evidence_admission_epochs)"
        ).fetchall()
        obligation_fks = connection.execute(
            "PRAGMA foreign_key_list(mind_evidence_admission_obligations)"
        ).fetchall()
        tables = {row["table"] for row in epoch_fks + obligation_fks}

        self.assertEqual(
            tables,
            {"mind_subjects", "mind_evidence_admission_epochs"},
        )
        self.assertTrue({"messages", "turns", "sessions", "mind_raw_evidence"}.isdisjoint(tables))

    def test_client_turn_integrity_lookup_has_a_dedicated_index(self) -> None:
        initialize_database(self.database_path)
        connection = connect_database(self.database_path)
        self.addCleanup(connection.close)

        indexes = {
            row["name"]
            for row in connection.execute(
                "PRAGMA index_list(mind_evidence_admission_obligations)"
            )
        }

        self.assertIn(
            "mind_evidence_admission_obligations_client_turn_integrity",
            indexes,
        )

    def test_v1_scope_rejects_an_arbitrary_session_in_both_tables(self) -> None:
        initialize_database(self.database_path)
        connection = connect_database(self.database_path)
        self.addCleanup(connection.close)
        subject_id = connection.execute("SELECT id FROM mind_subjects").fetchone()[0]

        with self.assertRaises(sqlite3.IntegrityError):
            connection.execute(
                """
                INSERT INTO mind_evidence_admission_epochs (
                    id, record_contract_version, subject_id, source_scope,
                    covered_session_id,
                    epoch_key_fingerprint_contract_version,
                    epoch_key_fingerprint,
                    runtime_configuration_generation_contract_version,
                    runtime_configuration_generation,
                    lifecycle, owner_version, created_at_ms
                ) VALUES (?, 'whole-mind-evidence-admission-epoch-v1', ?,
                    'home_turn_submit_accepted_mori_message_v1', ?,
                    'whole-mind-admission-epoch-key-fingerprint-v1', ?,
                    'whole-mind-runtime-configuration-generation-ref-v1',
                    'generation', 'current', 1, 1)
                """,
                (str(uuid.uuid4()), subject_id, str(uuid.uuid4()), "a" * 64),
            )

    def test_generation_is_opaque_but_nonempty_and_bounded(self) -> None:
        initialize_database(self.database_path)
        connection = connect_database(self.database_path)
        self.addCleanup(connection.close)
        subject_id = connection.execute("SELECT id FROM mind_subjects").fetchone()[0]

        for index, generation in enumerate(("", "x" * 257), start=1):
            with self.subTest(generation_length=len(generation)):
                with self.assertRaises(sqlite3.IntegrityError):
                    self._insert_epoch(
                        connection,
                        epoch_id=str(uuid.UUID(int=index)),
                        subject_id=subject_id,
                        fingerprint=f"{index:064x}",
                        generation=generation,
                    )

    def test_watermark_check_rejects_each_partial_null_pair(self) -> None:
        initialize_database(self.database_path)
        connection = connect_database(self.database_path)
        self.addCleanup(connection.close)
        subject_id = connection.execute("SELECT id FROM mind_subjects").fetchone()[0]
        epoch_id = str(uuid.uuid4())
        self._insert_epoch(
            connection,
            epoch_id=epoch_id,
            subject_id=subject_id,
            fingerprint="9" * 64,
        )

        for assignment in (
            "start_watermark_created_at_ms = 1, start_watermark_message_id = NULL",
            "start_watermark_created_at_ms = NULL, start_watermark_message_id = '11111111-1111-4111-8111-111111111111'",
        ):
            with self.subTest(assignment=assignment):
                with self.assertRaises(sqlite3.IntegrityError):
                    connection.execute(
                        f"UPDATE mind_evidence_admission_epochs SET {assignment} WHERE id = ?",
                        (epoch_id,),
                    )

    def test_settled_check_rejects_each_missing_mandatory_field(self) -> None:
        initialize_database(self.database_path)
        connection = connect_database(self.database_path)
        self.addCleanup(connection.close)
        subject_id = connection.execute("SELECT id FROM mind_subjects").fetchone()[0]
        epoch_id = str(uuid.uuid4())
        self._insert_epoch(
            connection,
            epoch_id=epoch_id,
            subject_id=subject_id,
            fingerprint="8" * 64,
        )
        obligation_id = str(uuid.uuid4())
        connection.execute(
            """
            INSERT INTO mind_evidence_admission_obligations (
                id, record_contract_version, epoch_id, subject_id,
                source_scope, covered_session_id, client_turn_id,
                request_hash_contract_version, request_hash,
                expected_mori_message_count, state, current_version,
                created_at_ms, head_updated_at_ms
            ) VALUES (?, 'whole-mind-evidence-admission-obligation-v1', ?, ?,
                'home_turn_submit_accepted_mori_message_v1', ?, ?,
                'home-turn-submit-request-hash-v1', ?, 1,
                'prepared', 1, 1, 1)
            """,
            (
                obligation_id,
                epoch_id,
                subject_id,
                DEFAULT_SESSION_ID,
                str(uuid.uuid4()),
                "7" * 64,
            ),
        )
        valid = {
            "settled_home_turn_id": str(uuid.uuid4()),
            "settled_home_turn_created_at_ms": 2,
            "settlement_manifest_contract_version": (
                "whole-mind-evidence-admission-settlement-manifest-v1"
            ),
            "settlement_manifest_digest": "6" * 64,
            "settled_message_count": 1,
            "settled_at_ms": 3,
        }
        for missing in valid:
            with self.subTest(missing=missing):
                values = {**valid, missing: None}
                with self.assertRaises(sqlite3.IntegrityError):
                    connection.execute(
                        """
                        UPDATE mind_evidence_admission_obligations
                        SET state = 'settled', current_version = 2,
                            head_updated_at_ms = 3,
                            settled_home_turn_id = ?,
                            settled_home_turn_created_at_ms = ?,
                            settlement_manifest_contract_version = ?,
                            settlement_manifest_digest = ?,
                            settled_message_count = ?, settled_at_ms = ?
                        WHERE id = ?
                        """,
                        (*values.values(), obligation_id),
                    )
                self.assertEqual(
                    connection.execute(
                        "SELECT state FROM mind_evidence_admission_obligations WHERE id = ?",
                        (obligation_id,),
                    ).fetchone()[0],
                    "prepared",
                )

    def test_obligation_scope_rejects_an_arbitrary_session(self) -> None:
        initialize_database(self.database_path)
        connection = connect_database(self.database_path)
        self.addCleanup(connection.close)
        subject_id = connection.execute("SELECT id FROM mind_subjects").fetchone()[0]
        epoch_id = str(uuid.uuid4())
        self._insert_epoch(
            connection,
            epoch_id=epoch_id,
            subject_id=subject_id,
            fingerprint="c" * 64,
        )

        with self.assertRaises(sqlite3.IntegrityError):
            connection.execute(
                """
                INSERT INTO mind_evidence_admission_obligations (
                    id, record_contract_version, epoch_id, subject_id,
                    source_scope, covered_session_id, client_turn_id,
                    request_hash_contract_version, request_hash,
                    expected_mori_message_count, state, current_version,
                    created_at_ms, head_updated_at_ms
                ) VALUES (?, 'whole-mind-evidence-admission-obligation-v1', ?, ?,
                    'home_turn_submit_accepted_mori_message_v1', ?, ?,
                    'home-turn-submit-request-hash-v1', ?, 1,
                    'prepared', 1, 1, 1)
                """,
                (
                    str(uuid.uuid4()),
                    epoch_id,
                    subject_id,
                    str(uuid.uuid4()),
                    str(uuid.uuid4()),
                    "d" * 64,
                ),
            )

    def test_composite_successor_fk_rejects_cross_subject_link(self) -> None:
        initialize_database(self.database_path)
        connection = connect_database(self.database_path)
        self.addCleanup(connection.close)
        subject_one = connection.execute("SELECT id FROM mind_subjects").fetchone()[0]
        subject_two = str(uuid.uuid4())
        connection.execute(
            "INSERT INTO mind_subjects (id, subject_key, created_at_ms) VALUES (?, 'other', 1)",
            (subject_two,),
        )
        first = str(uuid.uuid4())
        second = str(uuid.uuid4())
        self._insert_epoch(
            connection,
            epoch_id=first,
            subject_id=subject_one,
            fingerprint="a" * 64,
        )
        self._insert_epoch(
            connection,
            epoch_id=second,
            subject_id=subject_two,
            fingerprint="b" * 64,
        )

        connection.execute("BEGIN IMMEDIATE")
        try:
            connection.execute(
                """
                UPDATE mind_evidence_admission_epochs
                SET lifecycle = 'superseded', owner_version = 2,
                    superseded_at_ms = 2, superseded_by_epoch_id = ?
                WHERE id = ?
                """,
                (second, first),
            )
            with self.assertRaises(sqlite3.IntegrityError):
                connection.commit()
        finally:
            if connection.in_transaction:
                connection.rollback()

    def test_owned_commit_failure_rolls_back_before_connection_reuse(self) -> None:
        initialize_database(self.database_path)
        connection = connect_database(self.database_path)
        self.addCleanup(connection.close)
        subject = SubjectIdentityRepository(connection).resolve_silas()
        repository = EvidenceAdmissionRepository(connection)
        current = repository.create_or_replay_epoch(
            authorization=AdmissionEpochAuthorization(
                subject.id,
                AdmissionSourceScope.HOME_TURN_SUBMIT_ACCEPTED_MORI_MESSAGE_V1,
                CANONICAL_DEFAULT_HOME_SESSION_ID,
                RuntimeConfigurationGenerationRef("generation-before-failure"),
            ),
            admission_epoch_key="before-commit-failure",
            created_at_ms=1,
        )
        missing_successor = str(uuid.uuid4())

        with self.assertRaises(sqlite3.IntegrityError):
            with immediate_transaction(connection):
                connection.execute(
                    """
                    UPDATE mind_evidence_admission_epochs
                    SET lifecycle = 'superseded', owner_version = 2,
                        superseded_at_ms = 2, superseded_by_epoch_id = ?
                    WHERE id = ?
                    """,
                    (missing_successor, current.id.to_database()),
                )

        self.assertFalse(connection.in_transaction)
        restored = repository.get_epoch(current.id)
        self.assertEqual(restored.lifecycle.value, "current")
        self.assertIsNone(restored.superseded_by_epoch_id)
        self.assertEqual(connection.execute("PRAGMA foreign_key_check").fetchall(), [])

        successor = repository.create_or_replay_epoch(
            authorization=AdmissionEpochAuthorization(
                subject.id,
                AdmissionSourceScope.HOME_TURN_SUBMIT_ACCEPTED_MORI_MESSAGE_V1,
                CANONICAL_DEFAULT_HOME_SESSION_ID,
                RuntimeConfigurationGenerationRef("generation-after-failure"),
            ),
            admission_epoch_key="after-commit-failure",
            expected_current_fence=current.fence(),
            created_at_ms=3,
        )
        self.assertFalse(connection.in_transaction)
        self.assertEqual(repository.get_epoch(successor.id), successor)


if __name__ == "__main__":
    unittest.main()
