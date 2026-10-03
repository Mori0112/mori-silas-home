import contextlib
import io
import shutil
import sqlite3
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest import mock

from app.db.connection import backup_database, connect_database
from app.db.migrator import (
    MIGRATIONS_DIR,
    MigrationError,
    initialize_database,
    load_migrations,
    main,
    upgrade_database,
)


class DatabaseMigrationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary_directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary_directory.cleanup)
        self.root = Path(self.temporary_directory.name)
        self.database_path = self.root / "home.sqlite3"

    def test_fresh_database_upgrades_and_creates_default_session(self) -> None:
        self.assertFalse(self.database_path.exists())

        result = initialize_database(self.database_path)

        self.assertEqual(result.applied_versions, tuple(range(1, 29)))
        self.assertEqual(result.current_version, 28)

        connection = connect_database(self.database_path)
        self.addCleanup(connection.close)
        tables = {
            row["name"]
            for row in connection.execute(
                """
                SELECT name
                FROM sqlite_master
                WHERE type = 'table'
                """
            )
        }
        indexes = {
            row["name"]
            for row in connection.execute(
                """
                SELECT name
                FROM sqlite_master
                WHERE type = 'index' AND name NOT LIKE 'sqlite_%'
                """
            )
        }

        self.assertEqual(
            tables,
            {
                "schema_migrations",
                "sessions",
                "messages",
                "session_settings",
                "turns",
                "mind_subjects",
                "mind_raw_evidence",
                "mind_raw_evidence_validity_events",
                "mind_evidence_admission_epochs",
                "mind_evidence_admission_obligations",
                "mind_evidence_admission_epoch_disablements",
                "mind_evidence_admission_home_acceptances",
                "mind_evidence_source_lineage",
                "mind_dependency_manifests",
                "mind_dependency_edges",
                "mind_dependency_obligations",
                "mind_dependency_revalidations",
                "mind_cause_receipts",
                "mind_cause_revocations",
                "mind_budget_events",
                "mind_budget_heads",
                "mind_scene_events",
                "mind_scenes",
                "mind_scene_inputs",
                "mind_subjective_commits",
                "mind_decisions",
                "mind_decision_scope_events",
                "mind_decision_uses",
                "mind_intents",
                "mind_actions",
                "mind_outbox_events",
                "mind_action_outcomes",
                "mind_capability_scope_events",
                "mind_pending_scope_effects",
                "mind_provisional_constraints",
                "mind_constraint_resolutions",
                "mind_memory_versions",
                "mind_memory_heads",
                "mind_memory_candidates",
                "mind_memory_candidate_events",
                "mind_memory_candidate_heads",
                "mind_memory_uses",
                "home_reply_acceptances",
                "mind_reply_bindings",
                "mind_formation_materials",
                "mind_formation_work",
                "mind_formation_pages",
                "mind_formation_opportunities",
                "mind_formation_coverage",
                "mind_formation_results",
                "mind_formation_uses",
                "mind_recall_requests",
                "mind_recall_events",
                "mind_context_calls",
                "mind_context_uses",
                "home_history_revision",
                "mind_context_revision",
                "mind_context_checks",
                "mind_context_check_edges",
                "mind_context_rechecks",
                "home_recent_changes",
                "mind_recent_coverage",
                "mind_recent_edges",
                "mind_recent_pending_coverage",
                "mind_recent_restrictions",
                "mind_recent_walk",
                "mind_recent_closed",
                "mind_recent_owner_coverage",
                "mind_recent_basis_changes",
                "sqlite_sequence",
            },
        )
        self.assertTrue(
            {
                "messages_session_client_id_unique",
                "messages_session_page",
                "messages_session_deleted_page",
                "messages_reply_to",
                "messages_favorites",
                "turns_session_status",
                "turns_pending_expiry",
                "messages_turn_order",
                "messages_session_search",
            }.issubset(indexes)
        )
        self.assertEqual(
            connection.execute("SELECT COUNT(*) FROM sessions").fetchone()[0],
            1,
        )
        migration_records = connection.execute(
            """
            SELECT version, name
            FROM schema_migrations
            ORDER BY version
            """
        ).fetchall()
        self.assertEqual(
            [
                (record["version"], record["name"])
                for record in migration_records
            ],
            [
                (1, "initial"),
                (2, "session_settings"),
                (3, "message_authority"),
                (4, "whole_mind_subject_identity"),
                (5, "whole_mind_raw_evidence"),
                (6, "whole_mind_evidence_admission"),
                (7, "admission_epoch_disablement"),
                (8, "admission_home_acceptance"),
                (9, "evidence_source_lineage"),
                (10, "dependency_integrity"),
                (11, "cause_receipt"),
                (12, "budget_runtime"),
                (13, "scene_runtime"),
                (14, "subjective_commit"),
                (15, "action_runtime"),
                (16, "memory_core"),
                (17, "memory_formation"),
                (18, "recall"),
                (19, "context"),
                (20, "context_checks"),
                (21, "recent_disclosure"),
                (22, "recent_owner_coverage"),
                (23, "recent_basis"),
                (24, "recent_lookup"),
                (25, "recent_lookup_affinity"),
                (26, "recent_pending"),
                (27, "context_profile"),
                (28, "context_search"),
            ],
        )
        self.assertEqual(
            connection.execute("PRAGMA foreign_keys").fetchone()[0],
            1,
        )
        self.assertEqual(
            connection.execute("PRAGMA journal_mode").fetchone()[0],
            "wal",
        )

    def test_repeated_upgrade_is_idempotent(self) -> None:
        first = initialize_database(self.database_path)
        second = initialize_database(self.database_path)

        self.assertEqual(first.applied_versions, tuple(range(1, 29)))
        self.assertEqual(second.applied_versions, ())

        connection = connect_database(self.database_path)
        self.addCleanup(connection.close)
        self.assertEqual(
            connection.execute("SELECT COUNT(*) FROM schema_migrations").fetchone()[0],
            28,
        )
        self.assertEqual(
            connection.execute("SELECT COUNT(*) FROM sessions").fetchone()[0],
            1,
        )

    def test_database_at_0001_upgrades_without_changing_existing_data(self) -> None:
        initial_only = self.root / "initial-only"
        initial_only.mkdir()
        shutil.copy2(
            MIGRATIONS_DIR / "0001_initial.sql",
            initial_only / "0001_initial.sql",
        )
        initialize_database(self.database_path, migrations_dir=initial_only)

        connection = connect_database(self.database_path)
        try:
            session_id = connection.execute(
                "SELECT id FROM sessions"
            ).fetchone()[0]
            connection.execute(
                """
                INSERT INTO messages (
                    id,
                    session_id,
                    role,
                    type,
                    content,
                    status,
                    created_at_ms,
                    updated_at_ms
                ) VALUES ('preserved-message', ?, 'mori', 'text', '保留', 'sent', 1, 1)
                """,
                (session_id,),
            )
        finally:
            connection.close()

        result = upgrade_database(self.database_path)

        self.assertEqual(result.applied_versions, tuple(range(2, 29)))
        connection = connect_database(self.database_path)
        self.addCleanup(connection.close)
        self.assertEqual(
            connection.execute("SELECT COUNT(*) FROM sessions").fetchone()[0],
            1,
        )
        self.assertEqual(
            connection.execute(
                "SELECT content FROM messages WHERE id = 'preserved-message'"
            ).fetchone()[0],
            "保留",
        )
        self.assertIsNotNone(
            connection.execute(
                """
                SELECT 1
                FROM sqlite_master
                WHERE type = 'table' AND name = 'session_settings'
                """
            ).fetchone()
        )

    def test_failed_0002_migration_rolls_back_table_and_record(self) -> None:
        initial_only = self.root / "initial-only"
        initial_only.mkdir()
        shutil.copy2(
            MIGRATIONS_DIR / "0001_initial.sql",
            initial_only / "0001_initial.sql",
        )
        initialize_database(self.database_path, migrations_dir=initial_only)

        broken = self.root / "broken-0002"
        shutil.copytree(initial_only, broken)
        (broken / "0002_session_settings.sql").write_text(
            """
            CREATE TABLE session_settings (id INTEGER PRIMARY KEY);
            INSERT INTO table_that_does_not_exist (id) VALUES (1);
            """,
            encoding="utf-8",
        )

        with self.assertRaisesRegex(
            MigrationError,
            "0002_session_settings failed",
        ):
            upgrade_database(self.database_path, migrations_dir=broken)

        connection = connect_database(self.database_path)
        self.addCleanup(connection.close)
        self.assertIsNone(
            connection.execute(
                """
                SELECT 1
                FROM sqlite_master
                WHERE type = 'table' AND name = 'session_settings'
                """
            ).fetchone()
        )
        self.assertEqual(
            connection.execute(
                "SELECT MAX(version) FROM schema_migrations"
            ).fetchone()[0],
            1,
        )

    def test_modified_applied_migration_is_rejected(self) -> None:
        migrations = self.root / "migrations"
        shutil.copytree(MIGRATIONS_DIR, migrations)
        initialize_database(self.database_path, migrations_dir=migrations)

        settings = migrations / "0002_session_settings.sql"
        settings.write_text(
            settings.read_text(encoding="utf-8") + "\n-- changed after apply\n",
            encoding="utf-8",
        )

        with self.assertRaisesRegex(MigrationError, "Checksum mismatch"):
            upgrade_database(self.database_path, migrations_dir=migrations)

    def test_applied_migration_gap_is_rejected_before_backfill(self) -> None:
        migrations = self.root / "migrations"
        shutil.copytree(MIGRATIONS_DIR, migrations)
        initialize_database(self.database_path, migrations_dir=migrations)
        (migrations / "0029_missing.sql").write_text(
            "CREATE TABLE missing_version_was_run (id INTEGER PRIMARY KEY);\n",
            encoding="utf-8",
        )
        (migrations / "0030_recorded.sql").write_text(
            "CREATE TABLE recorded_version (id INTEGER PRIMARY KEY);\n",
            encoding="utf-8",
        )
        recorded = load_migrations(migrations)[29]

        connection = connect_database(self.database_path)
        try:
            connection.execute(
                """
                INSERT INTO schema_migrations (
                    version,
                    name,
                    checksum,
                    applied_at_ms
                ) VALUES (?, ?, ?, ?)
                """,
                (recorded.version, recorded.name, recorded.checksum, 20),
            )
        finally:
            connection.close()

        with self.assertRaisesRegex(
            MigrationError,
            "history is not consecutive from 0001",
        ):
            upgrade_database(self.database_path, migrations_dir=migrations)

        connection = connect_database(self.database_path)
        self.addCleanup(connection.close)
        self.assertEqual(
            [
                row["version"]
                for row in connection.execute(
                    "SELECT version FROM schema_migrations ORDER BY version"
                )
            ],
            list(range(1, 29)) + [30],
        )
        self.assertIsNone(
            connection.execute(
                """
                SELECT 1
                FROM sqlite_master
                WHERE type = 'table' AND name = 'missing_version_was_run'
                """
            ).fetchone()
        )

    def test_history_starting_at_version_two_is_rejected(self) -> None:
        migrations = self.root / "migrations"
        shutil.copytree(MIGRATIONS_DIR, migrations)
        initialize_database(self.database_path, migrations_dir=migrations)
        second = load_migrations(migrations)[1]

        connection = connect_database(self.database_path)
        try:
            connection.execute("DELETE FROM schema_migrations")
            connection.execute(
                """
                INSERT INTO schema_migrations (
                    version,
                    name,
                    checksum,
                    applied_at_ms
                ) VALUES (?, ?, ?, ?)
                """,
                (second.version, second.name, second.checksum, 2),
            )
        finally:
            connection.close()

        with self.assertRaisesRegex(
            MigrationError,
            "history is not consecutive from 0001",
        ):
            upgrade_database(self.database_path, migrations_dir=migrations)

        connection = connect_database(self.database_path)
        self.addCleanup(connection.close)
        self.assertEqual(
            [
                row["version"]
                for row in connection.execute(
                    "SELECT version FROM schema_migrations ORDER BY version"
                )
            ],
            [2],
        )

    def test_consecutive_applied_history_upgrades_normally(self) -> None:
        migrations = self.root / "migrations"
        shutil.copytree(MIGRATIONS_DIR, migrations)
        initialize_database(self.database_path, migrations_dir=migrations)
        (migrations / "0029_next.sql").write_text(
            "CREATE TABLE second_version (id INTEGER PRIMARY KEY);\n",
            encoding="utf-8",
        )

        result = upgrade_database(self.database_path, migrations_dir=migrations)
        repeated = upgrade_database(self.database_path, migrations_dir=migrations)

        self.assertEqual(result.applied_versions, (29,))
        self.assertEqual(repeated.applied_versions, ())
        connection = connect_database(self.database_path)
        self.addCleanup(connection.close)
        self.assertEqual(
            [
                row["version"]
                for row in connection.execute(
                    "SELECT version FROM schema_migrations ORDER BY version"
                )
            ],
            list(range(1, 30)),
        )
        self.assertIsNotNone(
            connection.execute(
                """
                SELECT 1
                FROM sqlite_master
                WHERE type = 'table' AND name = 'second_version'
                """
            ).fetchone()
        )

    def test_failed_migration_rolls_back_without_advancing_version(self) -> None:
        migrations = self.root / "migrations"
        shutil.copytree(MIGRATIONS_DIR, migrations)
        initialize_database(self.database_path, migrations_dir=migrations)
        (migrations / "0029_broken.sql").write_text(
            """
            CREATE TABLE should_rollback (id INTEGER PRIMARY KEY);
            INSERT INTO table_that_does_not_exist (id) VALUES (1);
            """,
            encoding="utf-8",
        )

        with self.assertRaisesRegex(MigrationError, "0029_broken failed"):
            upgrade_database(self.database_path, migrations_dir=migrations)

        connection = connect_database(self.database_path)
        self.addCleanup(connection.close)
        self.assertIsNone(
            connection.execute(
                """
                SELECT name
                FROM sqlite_master
                WHERE type = 'table' AND name = 'should_rollback'
                """
            ).fetchone()
        )
        self.assertEqual(
            connection.execute(
                "SELECT MAX(version) FROM schema_migrations"
            ).fetchone()[0],
            28,
        )

    def test_failed_initial_migration_rolls_back_every_initial_table(self) -> None:
        migrations = self.root / "broken-initial"
        shutil.copytree(MIGRATIONS_DIR, migrations)
        initial = migrations / "0001_initial.sql"
        initial.write_text(
            initial.read_text(encoding="utf-8")
            + "\nINSERT INTO table_that_does_not_exist (id) VALUES (1);\n",
            encoding="utf-8",
        )

        with self.assertRaisesRegex(MigrationError, "0001_initial failed"):
            upgrade_database(self.database_path, migrations_dir=migrations)

        connection = connect_database(self.database_path)
        self.addCleanup(connection.close)
        tables = {
            row["name"]
            for row in connection.execute(
                """
                SELECT name
                FROM sqlite_master
                WHERE type = 'table'
                """
            )
        }
        self.assertTrue(
            {"schema_migrations", "sessions", "messages"}.isdisjoint(tables)
        )

    def test_concurrent_upgrades_use_independent_connections(self) -> None:
        barrier = threading.Barrier(2)

        def run_upgrade() -> tuple[int, ...]:
            barrier.wait()
            return initialize_database(
                self.database_path,
                timeout_seconds=2.0,
            ).applied_versions

        with ThreadPoolExecutor(max_workers=2) as executor:
            results = list(executor.map(lambda _: run_upgrade(), range(2)))

        self.assertEqual(sorted(results), [(), tuple(range(1, 29))])
        connection = connect_database(self.database_path)
        self.addCleanup(connection.close)
        self.assertEqual(
            connection.execute("SELECT COUNT(*) FROM schema_migrations").fetchone()[0],
            28,
        )
        self.assertEqual(
            connection.execute("SELECT COUNT(*) FROM sessions").fetchone()[0],
            1,
        )

    def test_online_backup_is_valid_and_can_be_reopened(self) -> None:
        initialize_database(self.database_path)
        connection = connect_database(self.database_path)
        try:
            session_id = connection.execute("SELECT id FROM sessions").fetchone()[0]
            connection.execute(
                """
                INSERT INTO messages (
                    id,
                    session_id,
                    role,
                    type,
                    content,
                    status,
                    created_at_ms,
                    updated_at_ms
                ) VALUES ('message-1', ?, 'mori', 'text', 'hello', 'sent', 1, 1)
                """,
                (session_id,),
            )
        finally:
            connection.close()

        backup_path = backup_database(
            self.database_path,
            self.root / "backups" / "home.sqlite3",
        )
        restored = initialize_database(backup_path)

        self.assertEqual(restored.applied_versions, ())
        backup = connect_database(backup_path)
        self.addCleanup(backup.close)
        self.assertEqual(backup.execute("PRAGMA integrity_check").fetchone()[0], "ok")
        self.assertEqual(
            backup.execute("SELECT content FROM messages").fetchone()[0],
            "hello",
        )

    def test_backup_rejects_missing_source_without_creating_it(self) -> None:
        source_path = self.root / "missing-source" / "home.sqlite3"
        backup_path = self.root / "backups" / "home.sqlite3"

        with self.assertRaisesRegex(FileNotFoundError, "source does not exist"):
            backup_database(source_path, backup_path)

        self.assertFalse(source_path.exists())
        self.assertFalse(source_path.parent.exists())
        self.assertFalse(Path(f"{source_path}-wal").exists())
        self.assertFalse(Path(f"{source_path}-shm").exists())
        self.assertFalse(backup_path.exists())

    def test_backup_rejects_directory_source(self) -> None:
        source_path = self.root / "source-directory"
        source_path.mkdir()

        with self.assertRaisesRegex(ValueError, "source must be a regular file"):
            backup_database(source_path, self.root / "backup.sqlite3")

        self.assertTrue(source_path.is_dir())
        self.assertFalse((self.root / "backup.sqlite3").exists())

    def test_backup_rejects_unreadable_source(self) -> None:
        initialize_database(self.database_path)

        with mock.patch(
            "app.db.connection.Path.open",
            side_effect=PermissionError("permission denied"),
        ):
            with self.assertRaisesRegex(PermissionError, "source is not readable"):
                backup_database(
                    self.database_path,
                    self.root / "backup.sqlite3",
                )

        self.assertFalse((self.root / "backup.sqlite3").exists())

    def test_backup_rejects_same_source_and_destination(self) -> None:
        initialize_database(self.database_path)
        original = self.database_path.read_bytes()

        with self.assertRaisesRegex(ValueError, "must be different files"):
            backup_database(self.database_path, self.database_path)

        self.assertEqual(self.database_path.read_bytes(), original)
        connection = connect_database(self.database_path)
        self.addCleanup(connection.close)
        self.assertEqual(connection.execute("PRAGMA integrity_check").fetchone()[0], "ok")

    def test_failed_backup_preserves_existing_good_backup(self) -> None:
        initialize_database(self.database_path)
        backup_path = backup_database(
            self.database_path,
            self.root / "backups" / "home.sqlite3",
        )
        existing = backup_path.read_bytes()

        with mock.patch(
            "app.db.connection._copy_and_validate_backup",
            side_effect=RuntimeError("artificial backup failure"),
        ):
            with self.assertRaisesRegex(RuntimeError, "artificial backup failure"):
                backup_database(self.database_path, backup_path)

        self.assertEqual(backup_path.read_bytes(), existing)
        self.assertEqual(
            [path for path in backup_path.parent.iterdir()],
            [backup_path],
        )

    def test_upgrade_command_uses_explicit_database_path(self) -> None:
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            exit_code = main(
                [
                    "upgrade",
                    "--database-path",
                    str(self.database_path),
                ]
            )

        self.assertEqual(exit_code, 0)
        self.assertIn("version 0028", output.getvalue())
        self.assertTrue(self.database_path.exists())


if __name__ == "__main__":
    unittest.main()
