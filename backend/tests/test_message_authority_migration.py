from __future__ import annotations

import shutil
import tempfile
import unittest
from pathlib import Path

from app.db.connection import connect_database
from app.db.migrator import (
    MIGRATIONS_DIR,
    MigrationError,
    initialize_database,
    upgrade_database,
)


class MessageAuthorityMigrationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary_directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary_directory.cleanup)
        self.root = Path(self.temporary_directory.name)
        self.database_path = self.root / "home.sqlite3"

    def _initialize_at_0002(self) -> None:
        migrations = self.root / "through-0002"
        migrations.mkdir()
        for name in ("0001_initial.sql", "0002_session_settings.sql"):
            shutil.copy2(MIGRATIONS_DIR / name, migrations / name)
        initialize_database(self.database_path, migrations_dir=migrations)

    def test_0002_upgrade_preserves_existing_message_states_and_adds_authority_fields(self) -> None:
        self._initialize_at_0002()
        connection = connect_database(self.database_path)
        try:
            session_id = connection.execute("SELECT id FROM sessions").fetchone()[0]
            rows = (
                ("target", None, "mori", "text", "target", "sent", 1, None, None, None),
                ("reply", "target", "silas", "text", "reply", "sent", 1, None, None, None),
                ("favorite", None, "mori", "text", "favorite", "sent", 1, None, None, None),
                ("recalled", None, "mori", "text", "", "recalled", 0, "private original", 20, None),
                ("deleted", None, "mori", "text", "deleted private", "sent", 0, None, None, 30),
            )
            for index, row in enumerate(rows, start=1):
                connection.execute(
                    """
                    INSERT INTO messages (
                        id, session_id, reply_to_id, role, type, content, status,
                        is_favorite, original_content, recalled_at_ms,
                        deleted_at_ms, delete_reason, created_at_ms, updated_at_ms
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        row[0], session_id, row[1], row[2], row[3], row[4], row[5],
                        row[6], row[7], row[8], row[9],
                        "user" if row[9] is not None else None,
                        index, index,
                    ),
                )
        finally:
            connection.close()

        result = upgrade_database(self.database_path)

        self.assertEqual(result.applied_versions, (3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18))
        connection = connect_database(self.database_path)
        self.addCleanup(connection.close)
        stored = connection.execute(
            """
            SELECT id, reply_to_id, is_favorite, original_content,
                   recalled_at_ms, deleted_at_ms, delete_reason, turn_id, version
            FROM messages ORDER BY id
            """
        ).fetchall()
        self.assertEqual(len(stored), 5)
        self.assertTrue(all(row["turn_id"] is None for row in stored))
        self.assertTrue(all(row["version"] == 1 for row in stored))
        by_id = {row["id"]: row for row in stored}
        self.assertEqual(by_id["reply"]["reply_to_id"], "target")
        self.assertEqual(by_id["favorite"]["is_favorite"], 1)
        self.assertEqual(by_id["recalled"]["original_content"], "private original")
        self.assertEqual(by_id["recalled"]["recalled_at_ms"], 20)
        self.assertEqual(by_id["deleted"]["deleted_at_ms"], 30)
        self.assertEqual(by_id["deleted"]["delete_reason"], "user")
        self.assertEqual(connection.execute("PRAGMA foreign_keys").fetchone()[0], 1)
        indexes = {
            row["name"]
            for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type = 'index'"
            )
        }
        self.assertTrue(
            {"turns_session_status", "turns_pending_expiry", "messages_turn_order"}.issubset(indexes)
        )

    def test_failed_0003_rolls_back_turns_columns_indexes_and_version(self) -> None:
        self._initialize_at_0002()
        broken = self.root / "broken"
        broken.mkdir()
        for name in ("0001_initial.sql", "0002_session_settings.sql"):
            shutil.copy2(MIGRATIONS_DIR / name, broken / name)
        (broken / "0003_message_authority.sql").write_text(
            """
            CREATE TABLE turns (id TEXT PRIMARY KEY);
            ALTER TABLE messages ADD COLUMN version INTEGER NOT NULL DEFAULT 1;
            INSERT INTO missing_table (id) VALUES (1);
            """,
            encoding="utf-8",
        )

        with self.assertRaisesRegex(MigrationError, "0003_message_authority failed"):
            upgrade_database(self.database_path, migrations_dir=broken)

        connection = connect_database(self.database_path)
        self.addCleanup(connection.close)
        self.assertIsNone(
            connection.execute(
                "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'turns'"
            ).fetchone()
        )
        columns = {row["name"] for row in connection.execute("PRAGMA table_info(messages)")}
        self.assertNotIn("version", columns)
        self.assertEqual(
            connection.execute("SELECT MAX(version) FROM schema_migrations").fetchone()[0],
            2,
        )


if __name__ == "__main__":
    unittest.main()
