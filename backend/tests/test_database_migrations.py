import contextlib
import io
import shutil
import sqlite3
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from app.db.connection import backup_database, connect_database
from app.db.migrator import (
    MIGRATIONS_DIR,
    MigrationError,
    initialize_database,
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

        self.assertEqual(result.applied_versions, (1,))
        self.assertEqual(result.current_version, 1)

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
            {"schema_migrations", "sessions", "messages"},
        )
        self.assertTrue(
            {
                "messages_session_client_id_unique",
                "messages_session_page",
                "messages_session_deleted_page",
                "messages_reply_to",
                "messages_favorites",
            }.issubset(indexes)
        )
        self.assertEqual(
            connection.execute("SELECT COUNT(*) FROM sessions").fetchone()[0],
            1,
        )
        migration_record = connection.execute(
            """
            SELECT version, name
            FROM schema_migrations
            """
        ).fetchone()
        self.assertEqual(
            (migration_record["version"], migration_record["name"]),
            (1, "initial"),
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

        self.assertEqual(first.applied_versions, (1,))
        self.assertEqual(second.applied_versions, ())

        connection = connect_database(self.database_path)
        self.addCleanup(connection.close)
        self.assertEqual(
            connection.execute("SELECT COUNT(*) FROM schema_migrations").fetchone()[0],
            1,
        )
        self.assertEqual(
            connection.execute("SELECT COUNT(*) FROM sessions").fetchone()[0],
            1,
        )

    def test_modified_applied_migration_is_rejected(self) -> None:
        migrations = self.root / "migrations"
        shutil.copytree(MIGRATIONS_DIR, migrations)
        initialize_database(self.database_path, migrations_dir=migrations)

        initial = migrations / "0001_initial.sql"
        initial.write_text(
            initial.read_text(encoding="utf-8") + "\n-- changed after apply\n",
            encoding="utf-8",
        )

        with self.assertRaisesRegex(MigrationError, "Checksum mismatch"):
            upgrade_database(self.database_path, migrations_dir=migrations)

    def test_failed_migration_rolls_back_without_advancing_version(self) -> None:
        migrations = self.root / "migrations"
        shutil.copytree(MIGRATIONS_DIR, migrations)
        initialize_database(self.database_path, migrations_dir=migrations)
        (migrations / "0002_broken.sql").write_text(
            """
            CREATE TABLE should_rollback (id INTEGER PRIMARY KEY);
            INSERT INTO table_that_does_not_exist (id) VALUES (1);
            """,
            encoding="utf-8",
        )

        with self.assertRaisesRegex(MigrationError, "0002_broken failed"):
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
            1,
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

        self.assertEqual(sorted(results), [(), (1,)])
        connection = connect_database(self.database_path)
        self.addCleanup(connection.close)
        self.assertEqual(
            connection.execute("SELECT COUNT(*) FROM schema_migrations").fetchone()[0],
            1,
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
        self.assertIn("version 0001", output.getvalue())
        self.assertTrue(self.database_path.exists())


if __name__ == "__main__":
    unittest.main()
