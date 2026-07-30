from __future__ import annotations

import asyncio
import sqlite3
import tempfile
import unittest
import uuid
from pathlib import Path
from unittest import mock

from pydantic import ValidationError

from app.api.body_limit import MAX_REQUEST_BODY_BYTES
from app.api.cursor import SQLITE_MAX_INTEGER, encode_message_cursor
from app.api.models import MessageCreateRequest
from app.db.connection import connect_database, connect_existing_database
from app.db.migrator import initialize_database
from app.db.repositories import DEFAULT_SESSION_ID, MessageRepository
from app.main import create_app
from tests.asgi import request


def error_code(response: dict) -> str:
    return response["error"]["code"]


class MessageApiTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        self.temporary_directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary_directory.cleanup)
        self.database_path = Path(self.temporary_directory.name) / "home.sqlite3"
        initialize_database(self.database_path)
        self.app = create_app(self.database_path)
        self.session_id = DEFAULT_SESSION_ID

    async def create_message(
        self,
        *,
        client_id: str = "client-1",
        content: str = "第一条",
        message_type: str = "text",
        reply_to_id: str | None = None,
        metadata: dict | None = None,
    ) -> tuple[int, dict]:
        body = {
            "client_id": client_id,
            "type": message_type,
            "content": content,
            "metadata": metadata or {},
        }
        if reply_to_id is not None:
            body["reply_to_id"] = reply_to_id
        return await request(
            self.app,
            "POST",
            f"/api/sessions/{self.session_id}/messages",
            body,
        )

    async def test_lists_only_the_default_home_session(self) -> None:
        connection = connect_database(self.database_path)
        self.addCleanup(connection.close)
        connection.execute(
            """
            INSERT INTO sessions (
                id, kind, title, created_at_ms, updated_at_ms
            ) VALUES (?, 'home', 'not exposed yet', 2, 2)
            """,
            (str(uuid.uuid4()),),
        )

        status, response = await request(self.app, "GET", "/api/sessions")

        self.assertEqual(status, 200)
        self.assertEqual(response["data"]["default_session_id"], self.session_id)
        self.assertEqual(len(response["data"]["items"]), 1)
        self.assertEqual(response["data"]["items"][0]["id"], self.session_id)

    async def test_create_persists_a_server_owned_mori_message(self) -> None:
        status, response = await self.create_message(
            metadata={"source": "composer"},
        )

        self.assertEqual(status, 201)
        self.assertFalse(response["data"]["replayed"])
        message = response["data"]["message"]
        self.assertEqual(message["role"], "mori")
        self.assertEqual(message["status"], "sent")
        self.assertEqual(uuid.UUID(message["id"]).version, 4)
        self.assertIsInstance(message["created_at_ms"], int)
        connection = connect_database(self.database_path)
        self.addCleanup(connection.close)
        stored = MessageRepository(connection).get(message["id"])
        self.assertIsNotNone(stored)
        self.assertEqual(stored.content, "第一条")

    async def test_identical_retry_returns_original_message_with_http_200(self) -> None:
        first_status, first = await self.create_message(
            client_id="stable-client-id",
            metadata={"b": 2, "a": 1},
        )
        second_status, second = await self.create_message(
            client_id="stable-client-id",
            metadata={"a": 1, "b": 2},
        )

        self.assertEqual(first_status, 201)
        self.assertEqual(second_status, 200)
        self.assertTrue(second["data"]["replayed"])
        self.assertEqual(
            second["data"]["message"]["id"],
            first["data"]["message"]["id"],
        )
        self.assertEqual(
            second["data"]["message"]["created_at_ms"],
            first["data"]["message"]["created_at_ms"],
        )

    async def test_concurrent_identical_requests_create_one_message(self) -> None:
        results = await asyncio.gather(
            self.create_message(client_id="concurrent-client"),
            self.create_message(client_id="concurrent-client"),
        )

        self.assertEqual(sorted(status for status, _ in results), [200, 201])
        self.assertEqual(
            len(
                {
                    response["data"]["message"]["id"]
                    for _, response in results
                }
            ),
            1,
        )
        connection = connect_database(self.database_path)
        self.addCleanup(connection.close)
        count = connection.execute(
            "SELECT COUNT(*) FROM messages WHERE client_id = ?",
            ("concurrent-client",),
        ).fetchone()[0]
        self.assertEqual(count, 1)

    async def test_different_retry_is_a_private_409_conflict(self) -> None:
        await self.create_message(
            client_id="conflict-client-id",
            content="original private content",
        )
        status, response = await self.create_message(
            client_id="conflict-client-id",
            content="different private content",
        )

        self.assertEqual(status, 409)
        self.assertEqual(error_code(response), "MESSAGE_IDEMPOTENCY_CONFLICT")
        serialized = str(response)
        self.assertNotIn("original private content", serialized)
        self.assertNotIn("different private content", serialized)

    async def test_request_validation_rejects_unsafe_message_shapes(self) -> None:
        cases = (
            {
                "client_id": "client-image",
                "type": "image",
                "content": "data:image/png;base64,private",
            },
            {"client_id": "client-blank", "type": "text", "content": " \n "},
            {
                "client_id": "client-role",
                "type": "text",
                "content": "hello",
                "role": "silas",
            },
            {
                "client_id": "client-id",
                "type": "text",
                "content": "hello",
                "message_id": str(uuid.uuid4()),
            },
            {
                "client_id": "x" * 129,
                "type": "text",
                "content": "hello",
            },
        )
        for body in cases:
            with self.subTest(body=body):
                status, response = await request(
                    self.app,
                    "POST",
                    f"/api/sessions/{self.session_id}/messages",
                    body,
                )
                self.assertEqual(status, 422)
                self.assertEqual(error_code(response), "VALIDATION_ERROR")

    async def test_metadata_size_and_depth_are_bounded(self) -> None:
        too_deep: object = "value"
        for _ in range(9):
            too_deep = {"next": too_deep}
        cases = (
            {"metadata": too_deep},
            {"metadata": {"large": "x" * 16_385}},
        )
        for index, extra in enumerate(cases):
            with self.subTest(index=index):
                status, response = await request(
                    self.app,
                    "POST",
                    f"/api/sessions/{self.session_id}/messages",
                    {
                        "client_id": f"bounded-{index}",
                        "type": "text",
                        "content": "hello",
                        **extra,
                    },
                )
                self.assertEqual(status, 422)
                self.assertEqual(error_code(response), "VALIDATION_ERROR")

    def test_extreme_metadata_nesting_is_rejected_without_recursion(self) -> None:
        too_deep: object = "value"
        for _ in range(2_000):
            too_deep = {"next": too_deep}

        with self.assertRaises(ValidationError):
            MessageCreateRequest.model_validate(
                {
                    "client_id": "extreme-depth",
                    "type": "text",
                    "content": "hello",
                    "metadata": too_deep,
                }
            )

    async def test_oversized_request_body_is_rejected_privately(self) -> None:
        private_marker = b"private-oversized-content"
        request_body = (
            b'{"client_id":"oversized","type":"text","content":"'
            + private_marker
            + b"x" * MAX_REQUEST_BODY_BYTES
            + b'"}'
        )

        status, response = await request(
            self.app,
            "POST",
            f"/api/sessions/{self.session_id}/messages",
            request_body,
        )

        self.assertEqual(status, 413)
        self.assertEqual(error_code(response), "PAYLOAD_TOO_LARGE")
        self.assertNotIn(private_marker.decode(), str(response))

    async def test_valid_missing_session_and_invalid_path_have_distinct_errors(self) -> None:
        status, response = await request(
            self.app,
            "GET",
            f"/api/sessions/{uuid.uuid4()}/messages",
        )
        self.assertEqual(status, 404)
        self.assertEqual(error_code(response), "SESSION_NOT_FOUND")

        status, response = await request(
            self.app,
            "GET",
            "/api/sessions/not-a-uuid/messages",
        )
        self.assertEqual(status, 422)
        self.assertEqual(error_code(response), "VALIDATION_ERROR")

    async def test_reply_target_errors_are_specific(self) -> None:
        status, response = await self.create_message(
            client_id="missing-reply",
            reply_to_id=str(uuid.uuid4()),
        )
        self.assertEqual(status, 404)
        self.assertEqual(error_code(response), "REPLY_TARGET_NOT_FOUND")

        connection = connect_database(self.database_path)
        self.addCleanup(connection.close)
        other_session_id = str(uuid.uuid4())
        connection.execute(
            """
            INSERT INTO sessions (
                id, kind, title, created_at_ms, updated_at_ms
            ) VALUES (?, 'home', 'other', 2, 2)
            """,
            (other_session_id,),
        )
        other_message = MessageRepository(connection).create(
            session_id=other_session_id,
            role="mori",
            message_type="text",
            content="other",
        )
        status, response = await self.create_message(
            client_id="cross-session-reply",
            reply_to_id=other_message.id,
        )
        self.assertEqual(status, 409)
        self.assertEqual(error_code(response), "REPLY_TARGET_SESSION_MISMATCH")

    async def test_latest_first_page_is_returned_in_display_order(self) -> None:
        connection = connect_database(self.database_path)
        self.addCleanup(connection.close)
        repository = MessageRepository(connection)
        ids = [
            "00000000-0000-4000-8000-000000000001",
            "00000000-0000-4000-8000-000000000002",
            "00000000-0000-4000-8000-000000000003",
        ]
        for message_id in ids:
            repository.create(
                session_id=self.session_id,
                role="mori",
                message_type="text",
                content=message_id,
                message_id=message_id,
                created_at_ms=10,
            )

        status, first = await request(
            self.app,
            "GET",
            f"/api/sessions/{self.session_id}/messages?limit=2",
        )
        self.assertEqual(status, 200)
        self.assertTrue(first["data"]["has_more"])
        self.assertIsNotNone(first["data"]["next_cursor"])
        self.assertEqual(
            [item["id"] for item in first["data"]["items"]],
            [ids[1], ids[2]],
        )

        repository.create(
            session_id=self.session_id,
            role="mori",
            message_type="text",
            content="new",
            message_id="00000000-0000-4000-8000-000000000004",
            created_at_ms=20,
        )
        status, second = await request(
            self.app,
            "GET",
            (
                f"/api/sessions/{self.session_id}/messages?limit=2"
                f"&cursor={first['data']['next_cursor']}"
            ),
        )
        self.assertEqual(status, 200)
        self.assertFalse(second["data"]["has_more"])
        self.assertEqual(
            [item["id"] for item in second["data"]["items"]],
            [ids[0]],
        )

    async def test_invalid_and_unsupported_cursors_return_400(self) -> None:
        for cursor in (
            "not-base64!",
            "eyJ2IjoyLCJjcmVhdGVkX2F0X21zIjoxLCJpZCI6IngifQ",
            "x" * 513,
        ):
            with self.subTest(cursor=cursor):
                status, response = await request(
                    self.app,
                    "GET",
                    (
                        f"/api/sessions/{self.session_id}/messages"
                        f"?cursor={cursor}"
                    ),
                )
                self.assertEqual(status, 400)
                self.assertEqual(error_code(response), "INVALID_CURSOR")

    async def test_cursor_timestamp_must_fit_sqlite_integer(self) -> None:
        message_id = "00000000-0000-4000-8000-000000000001"
        oversized_cursor = encode_message_cursor(
            SQLITE_MAX_INTEGER + 1,
            message_id,
        )

        status, response = await request(
            self.app,
            "GET",
            (
                f"/api/sessions/{self.session_id}/messages"
                f"?cursor={oversized_cursor}"
            ),
        )

        self.assertEqual(status, 400)
        self.assertEqual(error_code(response), "INVALID_CURSOR")
        self.assertNotIn(str(SQLITE_MAX_INTEGER + 1), str(response))

        boundary_cursor = encode_message_cursor(
            SQLITE_MAX_INTEGER,
            message_id,
        )
        boundary_status, boundary_response = await request(
            self.app,
            "GET",
            (
                f"/api/sessions/{self.session_id}/messages"
                f"?cursor={boundary_cursor}"
            ),
        )
        self.assertEqual(boundary_status, 200)
        self.assertEqual(boundary_response["data"]["items"], [])

    async def test_limit_out_of_range_returns_422(self) -> None:
        for limit in (0, 101):
            with self.subTest(limit=limit):
                status, response = await request(
                    self.app,
                    "GET",
                    f"/api/sessions/{self.session_id}/messages?limit={limit}",
                )
                self.assertEqual(status, 422)
                self.assertEqual(error_code(response), "VALIDATION_ERROR")

    async def test_soft_delete_is_idempotent_and_hidden_from_listing(self) -> None:
        _, created = await self.create_message()
        message_id = created["data"]["message"]["id"]
        path = f"/api/sessions/{self.session_id}/messages/{message_id}"

        first_status, first = await request(self.app, "DELETE", path)
        second_status, second = await request(self.app, "DELETE", path)

        self.assertEqual(first_status, 200)
        self.assertEqual(second_status, 200)
        self.assertEqual(first["data"]["delete_reason"], "user")
        self.assertEqual(
            second["data"]["deleted_at_ms"],
            first["data"]["deleted_at_ms"],
        )
        _, listing = await request(
            self.app,
            "GET",
            f"/api/sessions/{self.session_id}/messages",
        )
        self.assertEqual(listing["data"]["items"], [])

    async def test_deleting_a_reply_target_preserves_the_reference(self) -> None:
        _, parent = await self.create_message(
            client_id="parent-client",
            content="parent",
        )
        parent_id = parent["data"]["message"]["id"]
        _, reply = await self.create_message(
            client_id="reply-client",
            content="reply",
            reply_to_id=parent_id,
        )

        await request(
            self.app,
            "DELETE",
            f"/api/sessions/{self.session_id}/messages/{parent_id}",
        )
        _, listing = await request(
            self.app,
            "GET",
            f"/api/sessions/{self.session_id}/messages",
        )

        self.assertEqual(len(listing["data"]["items"]), 1)
        self.assertEqual(
            listing["data"]["items"][0]["id"],
            reply["data"]["message"]["id"],
        )
        self.assertEqual(listing["data"]["items"][0]["reply_to_id"], parent_id)

    async def test_delete_is_scoped_to_the_session(self) -> None:
        _, created = await self.create_message()
        message_id = created["data"]["message"]["id"]
        other_session_id = str(uuid.uuid4())
        connection = connect_database(self.database_path)
        self.addCleanup(connection.close)
        connection.execute(
            """
            INSERT INTO sessions (
                id, kind, title, created_at_ms, updated_at_ms
            ) VALUES (?, 'home', 'other', 2, 2)
            """,
            (other_session_id,),
        )

        status, response = await request(
            self.app,
            "DELETE",
            f"/api/sessions/{other_session_id}/messages/{message_id}",
        )

        self.assertEqual(status, 404)
        self.assertEqual(error_code(response), "MESSAGE_NOT_FOUND")
        self.assertIsNone(MessageRepository(connection).get(message_id).deleted_at_ms)

    async def test_missing_runtime_database_returns_503_without_recreating_it(self) -> None:
        self.database_path.unlink()

        status, response = await request(
            self.app,
            "GET",
            f"/api/sessions/{self.session_id}/messages",
        )

        self.assertEqual(status, 503)
        self.assertEqual(error_code(response), "DATASTORE_UNAVAILABLE")
        self.assertFalse(self.database_path.exists())

    async def test_runtime_sqlite_errors_return_generic_503(self) -> None:
        with mock.patch(
            "app.api.routes.MessageRepository.list_for_session",
            side_effect=sqlite3.OperationalError("private database path and SQL"),
        ):
            status, response = await request(
                self.app,
                "GET",
                f"/api/sessions/{self.session_id}/messages",
            )

        self.assertEqual(status, 503)
        self.assertEqual(error_code(response), "DATASTORE_UNAVAILABLE")
        self.assertNotIn("private database path", str(response))

    async def test_runtime_connection_errors_return_generic_503(self) -> None:
        with mock.patch(
            "app.api.database.connect_existing_database",
            side_effect=RuntimeError("private database path and WAL mode"),
        ):
            status, response = await request(
                self.app,
                "GET",
                f"/api/sessions/{self.session_id}/messages",
            )

        self.assertEqual(status, 503)
        self.assertEqual(error_code(response), "DATASTORE_UNAVAILABLE")
        self.assertNotIn("private database path", str(response))

    async def test_request_connection_is_closed_after_success(self) -> None:
        real_connection = connect_existing_database(
            self.database_path,
            check_same_thread=False,
        )

        class TrackedConnection:
            def __init__(self) -> None:
                self.closed = False

            def __getattr__(self, name: str):
                return getattr(real_connection, name)

            def close(self) -> None:
                self.closed = True
                real_connection.close()

        tracked = TrackedConnection()
        with mock.patch(
            "app.api.database.connect_existing_database",
            return_value=tracked,
        ):
            status, _ = await request(
                self.app,
                "GET",
                f"/api/sessions/{self.session_id}/messages",
            )

        self.assertEqual(status, 200)
        self.assertTrue(tracked.closed)


if __name__ == "__main__":
    unittest.main()
