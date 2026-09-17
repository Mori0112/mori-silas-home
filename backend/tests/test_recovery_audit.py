from __future__ import annotations

import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from app.db.connection import connect_database
from app.db.message_authority import MoriMessageInput, TurnRepository
from app.db.repositories import DEFAULT_SESSION_ID, MessageRepository
from app.recovery.audit import RecoveryAuditError, audit_database
from recovery_test_support import (
    create_authoritative_recovery_database,
    create_clean_test_checkout,
)


class RecoveryAuditTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.database = self.root / "home.sqlite3"
        self.identities = create_authoritative_recovery_database(self.database)
        _, self.revision_evidence = create_clean_test_checkout(self.root)

    def audit(self):
        return audit_database(
            self.database, repository_revision=self.revision_evidence
        )

    def test_full_current_recovery_set_passes_with_prepared_and_settled_state(self) -> None:
        audit = self.audit()
        self.assertEqual(audit.counts["whole_mind_raw_evidence"], 1)
        self.assertEqual(audit.counts["whole_mind_validity_events"], 1)
        self.assertEqual(audit.counts["whole_mind_admission_epochs"], 1)
        self.assertEqual(audit.counts["whole_mind_admission_obligations"], 2)

    def test_migration_checksum_mismatch_fails_closed(self) -> None:
        connection = connect_database(self.database)
        try:
            connection.execute(
                "UPDATE schema_migrations SET checksum = ? WHERE version = 6",
                ("0" * 64,),
            )
        finally:
            connection.close()
        with self.assertRaises(RecoveryAuditError):
            self.audit()

    def test_foreign_key_violation_fails_closed(self) -> None:
        connection = sqlite3.connect(self.database)
        try:
            connection.execute("PRAGMA foreign_keys = OFF")
            connection.execute(
                "UPDATE messages SET session_id = 'missing-session' WHERE id = ?",
                (self.identities["message_id"],),
            )
            connection.commit()
        finally:
            connection.close()
        with self.assertRaises(RecoveryAuditError):
            self.audit()

    def test_raw_evidence_head_corruption_fails_owner_readback(self) -> None:
        connection = connect_database(self.database)
        try:
            connection.execute("PRAGMA ignore_check_constraints = ON")
            connection.execute(
                "UPDATE mind_raw_evidence SET current_head_version = 9 WHERE id = ?",
                (self.identities["evidence_id"],),
            )
        finally:
            connection.close()
        with self.assertRaises(RecoveryAuditError):
            self.audit()

    def test_obligation_manifest_corruption_fails_owner_readback(self) -> None:
        connection = connect_database(self.database)
        try:
            connection.execute("PRAGMA ignore_check_constraints = ON")
            connection.execute(
                """
                UPDATE mind_evidence_admission_obligations
                SET settlement_manifest_digest = ?
                WHERE id = ?
                """,
                ("f" * 64, self.identities["settled_obligation_id"]),
            )
        finally:
            connection.close()
        with self.assertRaises(RecoveryAuditError):
            self.audit()

    def test_schema_attestation_rejects_extra_trigger_index_and_view(self) -> None:
        statements = (
            "CREATE TRIGGER hostile_trigger AFTER INSERT ON sessions BEGIN UPDATE sessions SET title = 'x' WHERE id = NEW.id; END",
            "CREATE INDEX hostile_index ON sessions(title)",
            "CREATE VIEW hostile_view AS SELECT id FROM sessions",
        )
        for index, statement in enumerate(statements):
            with self.subTest(statement=statement):
                database = self.root / f"schema-extra-{index}.sqlite3"
                create_authoritative_recovery_database(database)
                connection = connect_database(database)
                try:
                    connection.execute(statement)
                finally:
                    connection.close()
                with self.assertRaises(RecoveryAuditError):
                    audit_database(
                        database, repository_revision=self.revision_evidence
                    )

    def test_schema_attestation_runs_before_owner_readback(self) -> None:
        connection = connect_database(self.database)
        try:
            connection.execute("CREATE VIEW hostile_early_view AS SELECT 1")
        finally:
            connection.close()
        with patch(
            "app.recovery.audit.SessionRepository.audit_recovery_state",
            side_effect=AssertionError("owner readback must not run"),
        ):
            with self.assertRaises(RecoveryAuditError):
                self.audit()

    def test_schema_attestation_does_not_hide_sqlite_foreign_names(self) -> None:
        statements = (
            "CREATE TRIGGER sqliteForeignTrigger AFTER INSERT ON sessions BEGIN SELECT 1; END",
            "CREATE VIEW sqliteForeignView AS SELECT id FROM sessions",
            "CREATE INDEX sqliteForeignIndex ON sessions(title)",
            "CREATE TABLE sqliteForeignTable(value TEXT)",
        )
        for index, statement in enumerate(statements):
            with self.subTest(statement=statement):
                database = self.root / f"sqlite-foreign-{index}.sqlite3"
                create_authoritative_recovery_database(database)
                connection = connect_database(database)
                try:
                    connection.execute(statement)
                finally:
                    connection.close()
                with self.assertRaises(RecoveryAuditError):
                    audit_database(
                        database, repository_revision=self.revision_evidence
                    )

    def test_schema_attestation_rejects_removed_index_and_altered_constraint(self) -> None:
        removed = self.root / "schema-missing-index.sqlite3"
        create_authoritative_recovery_database(removed)
        connection = connect_database(removed)
        try:
            connection.execute("DROP INDEX messages_session_client_id_unique")
        finally:
            connection.close()
        with self.assertRaises(RecoveryAuditError):
            audit_database(removed, repository_revision=self.revision_evidence)

        altered = self.root / "schema-altered.sqlite3"
        create_authoritative_recovery_database(altered)
        connection = sqlite3.connect(altered)
        try:
            connection.execute("PRAGMA writable_schema = ON")
            connection.execute(
                """
                UPDATE sqlite_schema
                SET sql = replace(sql, "'system'", "'system2'")
                WHERE type = 'table' AND name = 'messages'
                """
            )
            connection.commit()
        finally:
            connection.close()
        with self.assertRaises(RecoveryAuditError):
            audit_database(altered, repository_revision=self.revision_evidence)

    def test_owner_produced_out_of_order_session_timestamp_is_recoverable(self) -> None:
        connection = connect_database(self.database)
        try:
            messages = MessageRepository(connection)
            session_created_at = connection.execute(
                "SELECT created_at_ms FROM sessions WHERE id = ?",
                (DEFAULT_SESSION_ID,),
            ).fetchone()[0]
            messages.create(
                session_id=DEFAULT_SESSION_ID,
                role="mori",
                message_type="text",
                content="later",
                created_at_ms=session_created_at + 100,
            )
            messages.create(
                session_id=DEFAULT_SESSION_ID,
                role="mori",
                message_type="text",
                content="older owner write",
                created_at_ms=max(0, session_created_at - 1),
            )
        finally:
            connection.close()
        self.audit()

    def test_prepared_request_hash_conflict_remains_recoverable_history(self) -> None:
        connection = connect_database(self.database)
        try:
            TurnRepository(connection).begin(
                session_id=DEFAULT_SESSION_ID,
                client_turn_id=self.identities["prepared_client_turn_id"],
                kind="submit",
                request_hash="b" * 64,
                mori_messages=(
                    MoriMessageInput(
                        client_id="conflicting-recovery-request",
                        type="text",
                        content="conflict remains unresolved history",
                        reply_to_id=None,
                        group_id=None,
                        metadata={},
                    ),
                ),
                regenerate_from_message_id=None,
                expected_message_version=None,
                now_ms=9_100_000_000_000,
            )
        finally:
            connection.close()
        self.audit()


if __name__ == "__main__":
    unittest.main()
