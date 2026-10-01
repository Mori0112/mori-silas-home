from __future__ import annotations

import shutil
import sqlite3
import tempfile
import unittest
import uuid
from pathlib import Path

from app.db.connection import connect_database
from app.db.migrator import MIGRATIONS_DIR, initialize_database, upgrade_database
from app.db.repositories import DEFAULT_SESSION_ID
from app.whole_mind.identity import (
    CANONICAL_SILAS_SUBJECT_ID,
    CANONICAL_SILAS_SUBJECT_KEY,
    SUBJECT_ID_NAMESPACE,
    SUBJECT_ID_NAMESPACE_NAME,
    SubjectId,
    SubjectIdentityInvariantError,
    SubjectIdentityRepository,
    SubjectNotFoundError,
)


EXPECTED_SILAS_SUBJECT_ID = "32b560e2-bc75-5a41-b3d2-0b34b7e87250"


class SubjectIdContractTests(unittest.TestCase):
    def test_canonical_silas_subject_id_derivation_is_locked(self) -> None:
        expected_namespace = uuid.uuid5(
            uuid.NAMESPACE_URL,
            "https://mori-silas.invalid/whole-mind/subjects",
        )
        expected_id = uuid.uuid5(expected_namespace, "silas")

        self.assertEqual(
            SUBJECT_ID_NAMESPACE_NAME,
            "https://mori-silas.invalid/whole-mind/subjects",
        )
        self.assertEqual(SUBJECT_ID_NAMESPACE, expected_namespace)
        self.assertEqual(str(expected_id), EXPECTED_SILAS_SUBJECT_ID)
        self.assertEqual(
            CANONICAL_SILAS_SUBJECT_ID.to_database(),
            EXPECTED_SILAS_SUBJECT_ID,
        )
        self.assertNotEqual(
            CANONICAL_SILAS_SUBJECT_ID.to_database(),
            DEFAULT_SESSION_ID,
        )

    def test_subject_id_has_an_explicit_runtime_database_boundary(self) -> None:
        with self.assertRaises(TypeError):
            SubjectId(EXPECTED_SILAS_SUBJECT_ID)  # type: ignore[arg-type]
        with self.assertRaises(ValueError):
            SubjectId.from_database(EXPECTED_SILAS_SUBJECT_ID.upper())

        parsed = SubjectId.from_database(EXPECTED_SILAS_SUBJECT_ID)
        self.assertEqual(parsed, CANONICAL_SILAS_SUBJECT_ID)
        self.assertEqual(parsed.to_database(), EXPECTED_SILAS_SUBJECT_ID)


class SubjectIdentityRepositoryTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary_directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary_directory.cleanup)
        self.root = Path(self.temporary_directory.name)
        self.database_path = self.root / "home.sqlite3"
        initialize_database(self.database_path)
        self.connection = connect_database(self.database_path)
        self.addCleanup(self.connection.close)
        self.repository = SubjectIdentityRepository(self.connection)

    def test_resolve_and_get_return_the_same_canonical_typed_subject(self) -> None:
        resolved = self.repository.resolve_silas()
        by_id = self.repository.get_by_id(CANONICAL_SILAS_SUBJECT_ID)
        by_key = self.repository.get_by_subject_key(CANONICAL_SILAS_SUBJECT_KEY)

        self.assertEqual(resolved, by_id)
        self.assertEqual(resolved, by_key)
        self.assertIs(type(resolved.id), SubjectId)
        self.assertEqual(resolved.subject_key, "silas")
        self.assertEqual(resolved.created_at_ms, 1789056000000)

    def test_unknown_typed_id_and_key_fail_closed(self) -> None:
        unknown = SubjectId(uuid.UUID("00000000-0000-5000-8000-000000000001"))

        with self.assertRaises(SubjectNotFoundError):
            self.repository.get_by_id(unknown)
        with self.assertRaises(SubjectNotFoundError):
            self.repository.get_by_subject_key("unknown")

    def test_session_identity_cannot_alias_subject_at_the_owner_api(self) -> None:
        with self.assertRaises(TypeError):
            self.repository.get_by_id(DEFAULT_SESSION_ID)  # type: ignore[arg-type]

        session_as_typed_subject = SubjectId.from_database(DEFAULT_SESSION_ID)
        with self.assertRaises(SubjectNotFoundError):
            self.repository.get_by_id(session_as_typed_subject)

    def test_repository_exposes_no_arbitrary_subject_creation_api(self) -> None:
        self.assertFalse(hasattr(self.repository, "create"))
        self.assertFalse(hasattr(self.repository, "insert"))
        self.assertFalse(hasattr(self.repository, "delete"))
        self.assertFalse(hasattr(self.repository, "rename"))

    def test_new_session_does_not_create_a_new_subject(self) -> None:
        self.connection.execute(
            """
            INSERT INTO sessions (id, kind, title, created_at_ms, updated_at_ms)
            VALUES ('another-session', 'home', 'Another', 1, 1)
            """
        )

        self.assertEqual(
            self.connection.execute("SELECT COUNT(*) FROM sessions").fetchone()[0],
            2,
        )
        self.assertEqual(
            self.connection.execute("SELECT COUNT(*) FROM mind_subjects").fetchone()[0],
            1,
        )
        self.assertEqual(
            self.repository.resolve_silas().id,
            CANONICAL_SILAS_SUBJECT_ID,
        )

    def test_resolve_silas_requires_no_chat_session_argument(self) -> None:
        subject = self.repository.resolve_silas()

        self.assertEqual(subject.id, CANONICAL_SILAS_SUBJECT_ID)

    def test_resolve_silas_fails_closed_when_canonical_row_is_missing(self) -> None:
        self.connection.execute("DELETE FROM mind_subjects")

        with self.assertRaises(SubjectNotFoundError):
            self.repository.resolve_silas()

        self.assertEqual(
            self.connection.execute("SELECT COUNT(*) FROM mind_subjects").fetchone()[0],
            0,
        )

    def test_resolve_silas_fails_closed_when_canonical_key_is_corrupt(self) -> None:
        self.connection.execute(
            "UPDATE mind_subjects SET subject_key = 'not-silas'"
        )

        with self.assertRaises(SubjectNotFoundError):
            self.repository.resolve_silas()

        self.assertEqual(
            self.connection.execute(
                "SELECT subject_key FROM mind_subjects"
            ).fetchone()[0],
            "not-silas",
        )

    def test_resolve_silas_fails_closed_when_canonical_id_is_mismatched(self) -> None:
        mismatched_id = "00000000-0000-5000-8000-000000000001"
        self.connection.execute(
            "UPDATE mind_subjects SET id = ?",
            (mismatched_id,),
        )

        with self.assertRaises(SubjectIdentityInvariantError):
            self.repository.resolve_silas()

        self.assertEqual(
            self.connection.execute("SELECT id FROM mind_subjects").fetchone()[0],
            mismatched_id,
        )

    def test_resolve_silas_fails_closed_when_canonical_id_is_invalid(self) -> None:
        invalid_id = "xxxxxxxx-xxxx-xxxx-xxxx-xxxxxxxxxxxx"
        self.connection.execute(
            "UPDATE mind_subjects SET id = ?",
            (invalid_id,),
        )

        with self.assertRaises(SubjectIdentityInvariantError):
            self.repository.resolve_silas()

        self.assertEqual(
            self.connection.execute("SELECT id FROM mind_subjects").fetchone()[0],
            invalid_id,
        )


class SubjectIdentityMigrationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary_directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary_directory.cleanup)
        self.root = Path(self.temporary_directory.name)
        self.database_path = self.root / "home.sqlite3"

    def test_existing_0003_database_upgrades_without_changing_home_data(self) -> None:
        through_0003 = self.root / "through-0003"
        through_0003.mkdir()
        for name in (
            "0001_initial.sql",
            "0002_session_settings.sql",
            "0003_message_authority.sql",
        ):
            shutil.copy2(MIGRATIONS_DIR / name, through_0003 / name)
        initialize_database(self.database_path, migrations_dir=through_0003)

        connection = connect_database(self.database_path)
        try:
            connection.execute(
                """
                INSERT INTO turns (
                    id, session_id, client_turn_id, kind, request_hash, status,
                    attempt_no, attempt_started_at_ms, attempt_expires_at_ms,
                    created_at_ms, updated_at_ms
                ) VALUES (?, ?, ?, 'submit', ?, 'pending', 1, 10, 100, 10, 10)
                """,
                ("preserved-turn", DEFAULT_SESSION_ID, "preserved-client-turn", "a" * 64),
            )
            connection.execute(
                """
                INSERT INTO messages (
                    id, session_id, client_id, role, type, content, status,
                    created_at_ms, updated_at_ms, turn_id, version
                ) VALUES (?, ?, ?, 'mori', 'text', 'preserved', 'sent', 11, 11, ?, 1)
                """,
                (
                    "preserved-message",
                    DEFAULT_SESSION_ID,
                    "preserved-client-message",
                    "preserved-turn",
                ),
            )
            before = {
                "session": dict(connection.execute("SELECT * FROM sessions").fetchone()),
                "turn": dict(connection.execute("SELECT * FROM turns").fetchone()),
                "message": dict(connection.execute("SELECT * FROM messages").fetchone()),
            }
        finally:
            connection.close()

        result = upgrade_database(self.database_path)

        self.assertEqual(result.applied_versions, (4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18))
        connection = connect_database(self.database_path)
        self.addCleanup(connection.close)
        after = {
            "session": dict(connection.execute("SELECT * FROM sessions").fetchone()),
            "turn": dict(connection.execute("SELECT * FROM turns").fetchone()),
            "message": dict(connection.execute("SELECT * FROM messages").fetchone()),
        }
        self.assertEqual(after["turn"].pop("execution_protocol"), "home-v1")
        self.assertEqual(after, before)
        self.assertEqual(
            tuple(
                connection.execute(
                    "SELECT id, subject_key FROM mind_subjects"
                ).fetchall()[0]
            ),
            (EXPECTED_SILAS_SUBJECT_ID, CANONICAL_SILAS_SUBJECT_KEY),
        )
        self.assertEqual(
            connection.execute("SELECT COUNT(*) FROM mind_raw_evidence").fetchone()[0],
            0,
        )


if __name__ == "__main__":
    unittest.main()
