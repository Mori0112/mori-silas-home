from __future__ import annotations

import shutil
import tempfile
import unittest
from pathlib import Path

from app.api.database import DatastoreNotReadyError
from app.db.connection import connect_database
from app.db.message_authority import TURN_ATTEMPT_INTERRUPTED, TurnRepository
from app.db.migrator import MIGRATIONS_DIR, initialize_database, upgrade_database
from app.db.repositories import DEFAULT_SESSION_ID
from app.main import create_app


class DatabaseReadinessTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        self.temporary_directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary_directory.cleanup)
        self.database_path = Path(self.temporary_directory.name) / "home.sqlite3"

    async def test_startup_rejects_a_missing_database_without_creating_it(self) -> None:
        app = create_app(self.database_path)

        with self.assertRaises(DatastoreNotReadyError):
            async with app.router.lifespan_context(app):
                self.fail("startup should not succeed")

        self.assertFalse(self.database_path.exists())

    async def test_startup_rejects_an_unmigrated_database(self) -> None:
        self.database_path.touch()
        app = create_app(self.database_path)

        with self.assertRaises(DatastoreNotReadyError):
            async with app.router.lifespan_context(app):
                self.fail("startup should not succeed")

    async def test_startup_rejects_database_still_at_0001_without_upgrading(
        self,
    ) -> None:
        initial_only = Path(self.temporary_directory.name) / "initial-only"
        initial_only.mkdir()
        shutil.copy2(
            MIGRATIONS_DIR / "0001_initial.sql",
            initial_only / "0001_initial.sql",
        )
        initialize_database(self.database_path, migrations_dir=initial_only)
        app = create_app(self.database_path)

        with self.assertRaises(DatastoreNotReadyError):
            async with app.router.lifespan_context(app):
                self.fail("startup should not succeed")

        connection = connect_database(self.database_path)
        self.addCleanup(connection.close)
        self.assertEqual(
            connection.execute(
                "SELECT MAX(version) FROM schema_migrations"
            ).fetchone()[0],
            1,
        )
        self.assertIsNone(
            connection.execute(
                """
                SELECT 1
                FROM sqlite_master
                WHERE type = 'table' AND name = 'session_settings'
                """
            ).fetchone()
        )

    async def test_startup_rejects_database_still_at_0002_without_upgrading(
        self,
    ) -> None:
        through_settings = Path(self.temporary_directory.name) / "through-settings"
        through_settings.mkdir()
        for name in ("0001_initial.sql", "0002_session_settings.sql"):
            shutil.copy2(MIGRATIONS_DIR / name, through_settings / name)
        initialize_database(self.database_path, migrations_dir=through_settings)
        app = create_app(self.database_path)

        with self.assertRaises(DatastoreNotReadyError):
            async with app.router.lifespan_context(app):
                self.fail("startup should not succeed")

        connection = connect_database(self.database_path)
        self.addCleanup(connection.close)
        self.assertEqual(
            connection.execute("SELECT MAX(version) FROM schema_migrations").fetchone()[0],
            2,
        )
        self.assertIsNone(
            connection.execute(
                "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'turns'"
            ).fetchone()
        )

    async def test_startup_rejects_database_still_at_0003_without_upgrading(
        self,
    ) -> None:
        through_message_authority = (
            Path(self.temporary_directory.name) / "through-message-authority"
        )
        through_message_authority.mkdir()
        for name in (
            "0001_initial.sql",
            "0002_session_settings.sql",
            "0003_message_authority.sql",
        ):
            shutil.copy2(
                MIGRATIONS_DIR / name,
                through_message_authority / name,
            )
        initialize_database(
            self.database_path,
            migrations_dir=through_message_authority,
        )
        app = create_app(self.database_path)

        with self.assertRaises(DatastoreNotReadyError):
            async with app.router.lifespan_context(app):
                self.fail("startup should not succeed")

        connection = connect_database(self.database_path)
        self.addCleanup(connection.close)
        self.assertEqual(
            connection.execute("SELECT MAX(version) FROM schema_migrations").fetchone()[0],
            3,
        )
        self.assertIsNone(
            connection.execute(
                "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'mind_subjects'"
            ).fetchone()
        )

    async def test_startup_rejects_a_database_without_the_default_session(self) -> None:
        upgrade_database(self.database_path)
        app = create_app(self.database_path)

        with self.assertRaisesRegex(
            DatastoreNotReadyError,
            "default Home session",
        ):
            async with app.router.lifespan_context(app):
                self.fail("startup should not succeed")

    async def test_startup_accepts_an_explicitly_initialized_database(self) -> None:
        initialize_database(self.database_path)
        app = create_app(self.database_path)

        async with app.router.lifespan_context(app):
            self.assertEqual(app.state.database_path, self.database_path.resolve())

    async def test_startup_allows_missing_canonical_subject_without_repair(self) -> None:
        initialize_database(self.database_path)
        connection = connect_database(self.database_path)
        try:
            connection.execute("DELETE FROM mind_subjects")
        finally:
            connection.close()
        app = create_app(self.database_path)

        async with app.router.lifespan_context(app):
            self.assertEqual(app.state.database_path, self.database_path.resolve())

        connection = connect_database(self.database_path)
        self.addCleanup(connection.close)
        self.assertEqual(
            connection.execute("SELECT COUNT(*) FROM mind_subjects").fetchone()[0],
            0,
        )

    async def test_startup_allows_canonical_subject_key_corruption_without_repair(
        self,
    ) -> None:
        initialize_database(self.database_path)
        connection = connect_database(self.database_path)
        try:
            connection.execute(
                "UPDATE mind_subjects SET subject_key = 'not-silas'"
            )
        finally:
            connection.close()
        app = create_app(self.database_path)

        async with app.router.lifespan_context(app):
            self.assertEqual(app.state.database_path, self.database_path.resolve())

        connection = connect_database(self.database_path)
        self.addCleanup(connection.close)
        self.assertEqual(
            connection.execute(
                "SELECT subject_key FROM mind_subjects"
            ).fetchone()[0],
            "not-silas",
        )

    async def test_startup_allows_canonical_subject_id_corruption_without_repair(
        self,
    ) -> None:
        initialize_database(self.database_path)
        connection = connect_database(self.database_path)
        try:
            connection.execute(
                "UPDATE mind_subjects SET id = '00000000-0000-5000-8000-000000000001'"
            )
        finally:
            connection.close()
        app = create_app(self.database_path)

        async with app.router.lifespan_context(app):
            self.assertEqual(app.state.database_path, self.database_path.resolve())

        connection = connect_database(self.database_path)
        self.addCleanup(connection.close)
        self.assertEqual(
            connection.execute("SELECT id FROM mind_subjects").fetchone()[0],
            "00000000-0000-5000-8000-000000000001",
        )

    async def test_startup_recovers_expired_pending_turns(self) -> None:
        initialize_database(self.database_path)
        connection = connect_database(self.database_path)
        try:
            started = TurnRepository(connection).begin(
                session_id=DEFAULT_SESSION_ID,
                client_turn_id="startup-expired",
                kind="submit",
                request_hash="c" * 64,
                mori_messages=(),
                regenerate_from_message_id=None,
                expected_message_version=None,
                now_ms=1,
                attempt_ttl_ms=1,
            )
        finally:
            connection.close()

        app = create_app(self.database_path)
        async with app.router.lifespan_context(app):
            connection = connect_database(self.database_path)
            try:
                row = connection.execute(
                    "SELECT status, error_code FROM turns WHERE id = ?",
                    (started.snapshot.turn.id,),
                ).fetchone()
            finally:
                connection.close()

        self.assertEqual(row["status"], "failed")
        self.assertEqual(row["error_code"], TURN_ATTEMPT_INTERRUPTED)

    async def test_startup_rejects_a_migration_checksum_mismatch(self) -> None:
        initialize_database(self.database_path)
        connection = connect_database(self.database_path)
        try:
            connection.execute(
                "UPDATE schema_migrations SET checksum = 'tampered' WHERE version = 1"
            )
        finally:
            connection.close()

        app = create_app(self.database_path)
        with self.assertRaises(DatastoreNotReadyError):
            async with app.router.lifespan_context(app):
                self.fail("startup should not succeed")

    async def test_startup_rejects_an_unknown_migration_version(self) -> None:
        initialize_database(self.database_path)
        connection = connect_database(self.database_path)
        try:
            connection.execute(
                """
                INSERT INTO schema_migrations (
                    version, name, checksum, applied_at_ms
                ) VALUES (5, 'unknown', 'unknown', 5)
                """
            )
        finally:
            connection.close()

        app = create_app(self.database_path)
        with self.assertRaises(DatastoreNotReadyError):
            async with app.router.lifespan_context(app):
                self.fail("startup should not succeed")


if __name__ == "__main__":
    unittest.main()
