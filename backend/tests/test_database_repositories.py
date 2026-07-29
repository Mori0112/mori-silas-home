import sqlite3
import tempfile
import unittest
from pathlib import Path

from app.db.connection import connect_database
from app.db.migrator import initialize_database
from app.db.repositories import MessageRepository, SessionRepository


class DatabaseRepositoryTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary_directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary_directory.cleanup)
        self.database_path = Path(self.temporary_directory.name) / "home.sqlite3"
        initialize_database(self.database_path)
        self.connection = connect_database(self.database_path)
        self.addCleanup(self.connection.close)
        self.sessions = SessionRepository(self.connection)
        self.messages = MessageRepository(self.connection)
        self.session = self.sessions.ensure_default(now_ms=1)

    def test_default_session_initialization_is_idempotent(self) -> None:
        again = self.sessions.ensure_default(now_ms=2, session_id="ignored")

        self.assertEqual(again.id, self.session.id)
        self.assertEqual(
            self.connection.execute("SELECT COUNT(*) FROM sessions").fetchone()[0],
            1,
        )

    def test_client_id_makes_message_creation_idempotent(self) -> None:
        first = self.messages.create(
            session_id=self.session.id,
            client_id="client-1",
            role="mori",
            message_type="text",
            content="first",
            created_at_ms=10,
            message_id="message-1",
        )
        second = self.messages.create(
            session_id=self.session.id,
            client_id="client-1",
            role="mori",
            message_type="text",
            content="retry should not replace the first",
            created_at_ms=20,
            message_id="message-2",
        )

        self.assertEqual(second.id, first.id)
        self.assertEqual(second.content, "first")
        self.assertEqual(
            self.connection.execute("SELECT COUNT(*) FROM messages").fetchone()[0],
            1,
        )

    def test_foreign_keys_and_reply_session_are_enforced(self) -> None:
        with self.assertRaises(sqlite3.IntegrityError):
            self.messages.create(
                session_id="missing-session",
                role="mori",
                message_type="text",
                content="orphan",
                created_at_ms=10,
            )

        parent = self.messages.create(
            session_id=self.session.id,
            role="mori",
            message_type="text",
            content="parent",
            created_at_ms=20,
            message_id="parent",
        )
        reply = self.messages.create(
            session_id=self.session.id,
            role="silas",
            message_type="text",
            content="reply",
            reply_to_id=parent.id,
            created_at_ms=21,
            message_id="reply",
        )
        self.assertEqual(reply.reply_to_id, parent.id)

        self.connection.execute(
            """
            INSERT INTO sessions (
                id, kind, title, created_at_ms, updated_at_ms
            ) VALUES ('other-session', 'home', '', 30, 30)
            """
        )
        with self.assertRaisesRegex(ValueError, "different session"):
            self.messages.create(
                session_id="other-session",
                role="silas",
                message_type="text",
                reply_to_id=parent.id,
                created_at_ms=31,
            )

    def test_invalid_message_enum_is_rejected(self) -> None:
        with self.assertRaises(sqlite3.IntegrityError):
            self.messages.create(
                session_id=self.session.id,
                role="mori",
                message_type="date-divider",
                created_at_ms=10,
            )

    def test_soft_deleted_messages_are_hidden_by_default(self) -> None:
        created = self.messages.create(
            session_id=self.session.id,
            role="mori",
            message_type="text",
            content="delete me",
            created_at_ms=10,
            message_id="message-1",
        )

        deleted = self.messages.soft_delete(
            created.id,
            reason="regenerated",
            deleted_at_ms=20,
        )

        self.assertIsNotNone(deleted)
        self.assertEqual(deleted.deleted_at_ms, 20)
        self.assertEqual(deleted.delete_reason, "regenerated")
        self.assertEqual(self.messages.list_for_session(self.session.id), ())
        self.assertEqual(
            [message.id for message in self.messages.list_for_session(
                self.session.id,
                include_deleted=True,
            )],
            ["message-1"],
        )

    def test_pagination_is_stable_when_timestamps_match(self) -> None:
        for message_id in ("message-a", "message-b", "message-c"):
            self.messages.create(
                session_id=self.session.id,
                role="mori",
                message_type="text",
                content=message_id,
                created_at_ms=10,
                message_id=message_id,
            )

        first_page = self.messages.list_for_session(self.session.id, limit=2)
        second_page = self.messages.list_for_session(
            self.session.id,
            limit=2,
            before=(first_page[-1].created_at_ms, first_page[-1].id),
        )

        self.assertEqual(
            [message.id for message in first_page],
            ["message-c", "message-b"],
        )
        self.assertEqual(
            [message.id for message in second_page],
            ["message-a"],
        )

    def test_metadata_round_trips_as_an_object(self) -> None:
        message = self.messages.create(
            session_id=self.session.id,
            role="system",
            message_type="nudge",
            metadata={"nudge": {"from": "Mori", "to": "Silas"}},
            created_at_ms=10,
        )

        self.assertEqual(
            message.metadata,
            {"nudge": {"from": "Mori", "to": "Silas"}},
        )


if __name__ == "__main__":
    unittest.main()
