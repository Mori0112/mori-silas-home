import sqlite3
import tempfile
import unittest
import uuid
from pathlib import Path

from app.db.connection import connect_database
from app.db.migrator import initialize_database
from app.db.repositories import (
    DEFAULT_SESSION_ID,
    MessageIdempotencyConflictError,
    MessageRepository,
    SessionRepository,
)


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
        again = self.sessions.ensure_default(now_ms=2)

        self.assertEqual(again.id, self.session.id)
        self.assertEqual(again.id, DEFAULT_SESSION_ID)
        self.assertEqual(
            self.connection.execute("SELECT COUNT(*) FROM sessions").fetchone()[0],
            1,
        )

    def test_default_session_id_is_stable_across_fresh_databases(self) -> None:
        second_path = (
            Path(self.temporary_directory.name) / "second-home.sqlite3"
        )
        initialize_database(second_path)
        second_connection = connect_database(second_path)
        self.addCleanup(second_connection.close)
        second = SessionRepository(second_connection).ensure_default(now_ms=2)

        self.assertEqual(self.session.id, second.id)
        self.assertEqual(second.id, DEFAULT_SESSION_ID)
        self.assertEqual(uuid.UUID(second.id).version, 5)
        self.assertIsNone(second.last_message_at_ms)
        self.assertIsNone(second.archived_at_ms)
        self.assertEqual(
            second_connection.execute(
                "SELECT COUNT(*) FROM messages"
            ).fetchone()[0],
            0,
        )

    def test_client_id_and_same_payload_make_creation_idempotent(self) -> None:
        first = self.messages.create(
            session_id=self.session.id,
            client_id="client-1",
            role="mori",
            message_type="text",
            content="first",
            status="sending",
            metadata={"b": 2, "a": 1},
            created_at_ms=10,
            message_id="message-1",
        )
        second = self.messages.create(
            session_id=self.session.id,
            client_id="client-1",
            role="mori",
            message_type="text",
            content="first",
            status="sent",
            metadata={"a": 1, "b": 2},
            created_at_ms=20,
            message_id="message-2",
        )

        self.assertEqual(second.id, first.id)
        self.assertEqual(second.content, "first")
        self.assertEqual(second.status, "sending")
        self.assertEqual(second.created_at_ms, 10)
        self.assertEqual(
            self.connection.execute("SELECT COUNT(*) FROM messages").fetchone()[0],
            1,
        )

    def test_client_id_and_different_content_raise_conflict(self) -> None:
        self.messages.create(
            session_id=self.session.id,
            client_id="client-content-conflict",
            role="mori",
            message_type="text",
            content="original private message",
            created_at_ms=10,
            message_id="message-1",
        )

        with self.assertRaises(MessageIdempotencyConflictError) as caught:
            self.messages.create(
                session_id=self.session.id,
                client_id="client-content-conflict",
                role="mori",
                message_type="text",
                content="different private message",
                created_at_ms=20,
                message_id="message-2",
            )

        self.assertIn("conflicting fields: content", str(caught.exception))
        self.assertNotIn("different private message", str(caught.exception))
        stored = self.connection.execute(
            "SELECT id, content FROM messages WHERE client_id = ?",
            ("client-content-conflict",),
        ).fetchone()
        self.assertEqual(
            (stored["id"], stored["content"]),
            ("message-1", "original private message"),
        )

    def test_client_id_conflict_checks_every_semantic_payload_field(self) -> None:
        reply_target = self.messages.create(
            session_id=self.session.id,
            role="mori",
            message_type="text",
            content="reply target",
            created_at_ms=5,
            message_id="reply-target",
        )
        base_payload = {
            "role": "mori",
            "message_type": "text",
            "content": "same content",
            "reply_to_id": None,
            "group_id": None,
            "is_favorite": False,
            "original_content": None,
            "metadata": {"source": "composer"},
        }
        variants = {
            "role": {"role": "silas"},
            "type": {"message_type": "link"},
            "content": {"content": "changed"},
            "reply_to_id": {"reply_to_id": reply_target.id},
            "group_id": {"group_id": "group-1"},
            "is_favorite": {"is_favorite": True},
            "original_content": {"original_content": "before edit"},
            "metadata_json": {"metadata": {"source": "retry"}},
        }

        for index, (field, change) in enumerate(variants.items(), start=1):
            with self.subTest(field=field):
                client_id = f"client-{field}"
                self.messages.create(
                    session_id=self.session.id,
                    client_id=client_id,
                    created_at_ms=100 + index,
                    message_id=f"message-{field}",
                    **base_payload,
                )
                changed_payload = {**base_payload, **change}
                with self.assertRaisesRegex(
                    MessageIdempotencyConflictError,
                    f"conflicting fields: {field}",
                ):
                    self.messages.create(
                        session_id=self.session.id,
                        client_id=client_id,
                        created_at_ms=200 + index,
                        message_id=f"retry-{field}",
                        **changed_payload,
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
