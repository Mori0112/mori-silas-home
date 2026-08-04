from __future__ import annotations

import asyncio
import sqlite3
import tempfile
import threading
import unittest
import uuid
from pathlib import Path
from unittest import mock

from app.db.connection import connect_database
from app.db.message_authority import ProviderMessage, TurnRepository
from app.db.migrator import initialize_database
from app.db.repositories import DEFAULT_SESSION_ID, MessageRepository
from app.main import create_app
from app.turn_service import FixedTurnProvider
from tests.asgi import request


class RecordingProvider:
    def __init__(self, output=None, *, error: Exception | None = None, callback=None):
        self.output = output or (
            {"role": "silas", "type": "text", "content": "回复", "metadata": {}},
        )
        self.error = error
        self.callback = callback
        self.calls = []

    def generate(self, context, *, kind):
        self.calls.append((tuple(context), kind))
        if self.callback is not None:
            self.callback()
        if self.error is not None:
            raise self.error
        return self.output


def error_code(response: dict) -> str:
    return response["error"]["code"]


class TurnApiTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        self.temporary_directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary_directory.cleanup)
        self.database_path = Path(self.temporary_directory.name) / "home.sqlite3"
        initialize_database(self.database_path)
        self.provider = RecordingProvider()
        self.app = create_app(self.database_path, turn_provider=self.provider)
        self.session_id = DEFAULT_SESSION_ID

    def turn_body(self, *, client_turn_id=None, content="第一条", messages=None):
        return {
            "client_turn_id": client_turn_id or str(uuid.uuid4()),
            "kind": "submit",
            "mori_messages": messages or [
                {
                    "client_id": str(uuid.uuid4()),
                    "type": "text",
                    "content": content,
                    "reply_to_id": None,
                    "group_id": None,
                    "metadata": {},
                }
            ],
            "regenerate_from_message_id": None,
            "expected_message_version": None,
        }

    async def post_turn(self, body):
        return await request(
            self.app,
            "POST",
            f"/api/sessions/{self.session_id}/turns",
            body,
        )

    async def test_submit_creates_server_id_and_persists_ordered_batches(self) -> None:
        self.provider.output = (
            {"role": "silas", "type": "text", "content": "回复一", "metadata": {}},
            {"role": "silas", "type": "link", "content": "https://example.test", "metadata": {}},
        )
        client_turn_id = str(uuid.uuid4())
        body = self.turn_body(
            client_turn_id=client_turn_id,
            messages=[
                {"client_id": "m-1", "type": "text", "content": "一", "metadata": {}},
                {"client_id": "m-2", "type": "link", "content": "https://m.test", "metadata": {}},
            ],
        )

        status, response = await self.post_turn(body)

        self.assertEqual(status, 201)
        data = response["data"]
        self.assertEqual(data["turn"]["client_turn_id"], client_turn_id)
        self.assertNotEqual(data["turn"]["id"], client_turn_id)
        self.assertEqual(uuid.UUID(data["turn"]["id"]).version, 4)
        self.assertEqual(data["turn"]["status"], "completed")
        self.assertEqual(data["turn"]["attempt_no"], 1)
        self.assertEqual([item["client_id"] for item in data["mori_messages"]], ["m-1", "m-2"])
        self.assertEqual([item["content"] for item in data["silas_messages"]], ["回复一", "https://example.test"])
        timestamps = [
            item["created_at_ms"]
            for item in data["mori_messages"] + data["silas_messages"]
        ]
        self.assertEqual(timestamps, sorted(timestamps))
        self.assertEqual(len(set(timestamps)), len(timestamps))
        self.assertTrue(all(item["turn_id"] == data["turn"]["id"] for item in data["mori_messages"] + data["silas_messages"]))

    async def test_identical_replay_and_payload_conflict(self) -> None:
        body = self.turn_body(client_turn_id=str(uuid.uuid4()))
        first_status, first = await self.post_turn(body)
        replay_status, replay = await self.post_turn(body)
        changed = {**body, "mori_messages": [{**body["mori_messages"][0], "content": "不同正文"}]}
        conflict_status, conflict = await self.post_turn(changed)

        self.assertEqual(first_status, 201)
        self.assertEqual(replay_status, 200)
        self.assertTrue(replay["data"]["replayed"])
        self.assertEqual(replay["data"]["turn"]["id"], first["data"]["turn"]["id"])
        self.assertEqual(len(self.provider.calls), 1)
        self.assertEqual(conflict_status, 409)
        self.assertEqual(error_code(conflict), "TURN_IDEMPOTENCY_CONFLICT")
        self.assertNotIn("不同正文", str(conflict))

    async def _assert_duplicate_client_ids_rejected(self, contents) -> None:
        body = self.turn_body(
            messages=[
                {
                    "client_id": "duplicate-in-turn",
                    "type": "text",
                    "content": content,
                    "metadata": {},
                }
                for content in contents
            ],
        )

        status, response = await self.post_turn(body)

        self.assertEqual(status, 422)
        self.assertEqual(error_code(response), "VALIDATION_ERROR")
        self.assertEqual(self.provider.calls, [])
        connection = connect_database(self.database_path)
        try:
            self.assertEqual(connection.execute("SELECT COUNT(*) FROM turns").fetchone()[0], 0)
            self.assertEqual(
                connection.execute(
                    "SELECT COUNT(*) FROM messages WHERE client_id = ?",
                    ("duplicate-in-turn",),
                ).fetchone()[0],
                0,
            )
        finally:
            connection.close()

    async def test_duplicate_client_ids_with_identical_messages_are_rejected(self) -> None:
        await self._assert_duplicate_client_ids_rejected(("重复正文", "重复正文"))

    async def test_duplicate_client_ids_with_different_messages_are_rejected(self) -> None:
        await self._assert_duplicate_client_ids_rejected(("第一条", "第二条"))

    async def test_provider_failure_keeps_mori_and_returns_identified_failed_turn(self) -> None:
        private = "Mori 的私人正文"
        self.app.state.turn_provider = RecordingProvider(error=RuntimeError("provider private output"))
        body = self.turn_body(content=private)

        status, response = await self.post_turn(body)

        self.assertEqual(status, 201)
        data = response["data"]
        self.assertEqual(data["turn"]["status"], "failed")
        self.assertEqual(data["turn"]["error_code"], "PROVIDER_UNAVAILABLE")
        self.assertEqual(data["mori_messages"][0]["content"], private)
        self.assertEqual(data["silas_messages"], [])
        self.assertIn("id", data["turn"])
        self.assertIn("client_turn_id", data["turn"])
        self.assertNotIn("provider private output", str(response))

    async def test_invalid_provider_nudge_becomes_private_contract_failure(self) -> None:
        self.app.state.turn_provider = RecordingProvider(
            output=({"role": "silas", "type": "nudge", "content": "private", "metadata": {}},)
        )
        status, response = await self.post_turn(self.turn_body())
        self.assertEqual(status, 201)
        self.assertEqual(response["data"]["turn"]["status"], "failed")
        self.assertEqual(response["data"]["turn"]["error_code"], "RESPONSE_CONTRACT_ERROR")
        self.assertEqual(response["data"]["silas_messages"], [])
        self.assertNotIn("private", str(response))

    async def test_deep_provider_metadata_becomes_private_contract_failure(self) -> None:
        nested = {}
        for _ in range(10):
            nested = {"next": nested}
        self.app.state.turn_provider = RecordingProvider(
            output=({"role": "silas", "type": "text", "content": "ok", "metadata": nested},)
        )
        status, response = await self.post_turn(self.turn_body())
        self.assertEqual(status, 201)
        self.assertEqual(response["data"]["turn"]["status"], "failed")
        self.assertEqual(response["data"]["turn"]["error_code"], "RESPONSE_CONTRACT_ERROR")
        self.assertEqual(response["data"]["silas_messages"], [])

    async def test_nudge_is_independent_and_not_consumed_by_fixed_provider(self) -> None:
        nudge_status, nudge = await request(
            self.app,
            "POST",
            f"/api/sessions/{self.session_id}/messages",
            {"client_id": "nudge-1", "type": "nudge", "content": "拍了拍", "metadata": {}},
        )
        status, response = await self.post_turn(self.turn_body())

        self.assertEqual(nudge_status, 201)
        self.assertIsNone(nudge["data"]["message"]["turn_id"])
        self.assertEqual(status, 201)
        context = self.provider.calls[0][0]
        self.assertNotIn("nudge", [message.type for message in context])
        self.assertEqual(len(response["data"]["silas_messages"]), 1)

    async def test_turn_rejects_nudge_and_client_owned_silas(self) -> None:
        body = self.turn_body()
        body["mori_messages"][0]["type"] = "nudge"
        status, response = await self.post_turn(body)
        self.assertEqual(status, 400)
        self.assertEqual(error_code(response), "MESSAGE_TYPE_NOT_SUPPORTED")

        body = self.turn_body()
        body["mori_messages"][0]["role"] = "silas"
        status, response = await self.post_turn(body)
        self.assertEqual(status, 422)
        self.assertEqual(error_code(response), "VALIDATION_ERROR")

    async def test_second_transaction_failure_returns_pending_identity(self) -> None:
        body = self.turn_body()
        with mock.patch(
            "app.turn_service.TurnRepository.complete",
            side_effect=sqlite3.OperationalError("private sql path"),
        ):
            status, response = await self.post_turn(body)

        self.assertEqual(status, 202)
        self.assertEqual(response["data"]["turn"]["status"], "pending")
        self.assertTrue(response["data"]["recovery_required"])
        self.assertIn("id", response["data"]["turn"])
        self.assertNotIn("private sql path", str(response))

        replay_status, replay = await self.post_turn(body)
        self.assertEqual(replay_status, 202)
        self.assertTrue(replay["data"]["replayed"])
        self.assertTrue(replay["data"]["recovery_required"])
        self.assertEqual(replay["data"]["turn"]["id"], response["data"]["turn"]["id"])
        self.assertEqual(len(self.provider.calls), 1)

    async def test_context_read_database_failure_returns_pending_identity(self) -> None:
        body = self.turn_body()
        with mock.patch(
            "app.turn_service.TurnRepository.provider_context",
            side_effect=sqlite3.OperationalError("private context query"),
        ):
            status, response = await self.post_turn(body)

        self.assertEqual(status, 202)
        self.assertEqual(response["data"]["turn"]["status"], "pending")
        self.assertTrue(response["data"]["recovery_required"])
        self.assertEqual(len(response["data"]["mori_messages"]), 1)
        self.assertEqual(response["data"]["silas_messages"], [])
        self.assertEqual(self.provider.calls, [])
        self.assertNotIn("private context query", str(response))

    async def test_database_failure_before_turn_returns_private_503_without_resource(self) -> None:
        with mock.patch(
            "app.turn_service.TurnRepository.begin",
            side_effect=sqlite3.OperationalError("secret database path"),
        ):
            status, response = await self.post_turn(self.turn_body())
        self.assertEqual(status, 503)
        self.assertEqual(error_code(response), "DATASTORE_UNAVAILABLE")
        self.assertIsNone(response["data"])
        self.assertNotIn("secret database path", str(response))

    async def test_failure_marking_database_error_returns_pending_identity(self) -> None:
        self.app.state.turn_provider = RecordingProvider(error=RuntimeError("private provider"))
        with mock.patch(
            "app.turn_service.TurnRepository.fail",
            side_effect=sqlite3.OperationalError("private failure write"),
        ):
            status, response = await self.post_turn(self.turn_body())
        self.assertEqual(status, 202)
        self.assertEqual(response["data"]["turn"]["status"], "pending")
        self.assertTrue(response["data"]["recovery_required"])
        self.assertIn("id", response["data"]["turn"])
        self.assertNotIn("private provider", str(response))
        self.assertNotIn("private failure write", str(response))

    def _advance_current_turn_to_second_pending_attempt(self, client_turn_id: str) -> None:
        connection = connect_database(self.database_path)
        try:
            repository = TurnRepository(connection)
            snapshot = repository.get_and_recover(self.session_id, client_turn_id)
            repository.fail(
                snapshot.turn.id,
                1,
                "PROVIDER_UNAVAILABLE",
            )
            retry = repository.retry(self.session_id, client_turn_id, 1)
            self.assertEqual(retry.snapshot.turn.status, "pending")
            self.assertEqual(retry.snapshot.turn.attempt_no, 2)
        finally:
            connection.close()

    def _assert_second_attempt_remains_pending(self, client_turn_id: str) -> None:
        connection = connect_database(self.database_path)
        try:
            row = connection.execute(
                """
                SELECT status, attempt_no, error_code, completed_at_ms,
                    failed_at_ms, canceled_at_ms
                FROM turns WHERE client_turn_id = ?
                """,
                (client_turn_id,),
            ).fetchone()
            self.assertIsNotNone(row)
            self.assertEqual(row["status"], "pending")
            self.assertEqual(row["attempt_no"], 2)
            self.assertIsNone(row["error_code"])
            self.assertIsNone(row["completed_at_ms"])
            self.assertIsNone(row["failed_at_ms"])
            self.assertIsNone(row["canceled_at_ms"])
        finally:
            connection.close()

    async def test_late_provider_exception_returns_newer_pending_attempt_for_recovery(self) -> None:
        body = self.turn_body()

        def advance_attempt() -> None:
            self._advance_current_turn_to_second_pending_attempt(body["client_turn_id"])

        provider = RecordingProvider(
            error=RuntimeError("late private provider failure"),
            callback=advance_attempt,
        )
        self.app.state.turn_provider = provider

        status, response = await self.post_turn(body)

        self.assertEqual(status, 202)
        self.assertEqual(response["data"]["turn"]["attempt_no"], 2)
        self.assertEqual(response["data"]["turn"]["status"], "pending")
        self.assertTrue(response["data"]["recovery_required"])
        self.assertEqual(response["data"]["silas_messages"], [])
        self.assertNotIn("late private provider failure", str(response))
        self._assert_second_attempt_remains_pending(body["client_turn_id"])

    async def test_late_invalid_provider_output_returns_newer_pending_attempt_for_recovery(self) -> None:
        body = self.turn_body()

        def advance_attempt() -> None:
            self._advance_current_turn_to_second_pending_attempt(body["client_turn_id"])

        provider = RecordingProvider(
            output=(
                {
                    "role": "silas",
                    "type": "nudge",
                    "content": "invalid late private output",
                    "metadata": {},
                },
            ),
            callback=advance_attempt,
        )
        self.app.state.turn_provider = provider

        status, response = await self.post_turn(body)

        self.assertEqual(status, 202)
        self.assertEqual(response["data"]["turn"]["attempt_no"], 2)
        self.assertEqual(response["data"]["turn"]["status"], "pending")
        self.assertTrue(response["data"]["recovery_required"])
        self.assertEqual(response["data"]["silas_messages"], [])
        self.assertNotIn("invalid late private output", str(response))
        self._assert_second_attempt_remains_pending(body["client_turn_id"])

    async def test_get_recovers_expired_pending_and_retry_advances_attempt(self) -> None:
        self.app.state.turn_provider = RecordingProvider(error=RuntimeError("down"))
        body = self.turn_body()
        _, failed = await self.post_turn(body)
        self.app.state.turn_provider = FixedTurnProvider()
        retry_status, retried = await request(
            self.app,
            "POST",
            f"/api/sessions/{self.session_id}/turns/{body['client_turn_id']}/retry",
            {"expected_attempt_no": 1},
        )
        self.assertEqual(retry_status, 200)
        self.assertEqual(retried["data"]["turn"]["status"], "completed")
        self.assertEqual(retried["data"]["turn"]["attempt_no"], 2)
        self.assertEqual(len(retried["data"]["mori_messages"]), 1)

        connection = connect_database(self.database_path)
        try:
            connection.execute(
                """
                UPDATE turns SET status = 'pending', error_code = NULL,
                    failed_at_ms = NULL, completed_at_ms = NULL, attempt_started_at_ms = 1,
                    attempt_expires_at_ms = 1, updated_at_ms = 1
                WHERE client_turn_id = ?
                """,
                (body["client_turn_id"],),
            )
        finally:
            connection.close()
        get_status, recovered = await request(
            self.app,
            "GET",
            f"/api/sessions/{self.session_id}/turns/{body['client_turn_id']}",
        )
        self.assertEqual(get_status, 200)
        self.assertEqual(recovered["data"]["turn"]["status"], "failed")
        self.assertEqual(recovered["data"]["turn"]["error_code"], "TURN_ATTEMPT_INTERRUPTED")

    async def test_cancel_is_idempotent_and_late_completion_is_discarded(self) -> None:
        connection = connect_database(self.database_path)
        self.addCleanup(connection.close)
        repository = TurnRepository(connection)
        body = self.turn_body()
        begin = repository.begin(
            session_id=self.session_id,
            client_turn_id=body["client_turn_id"],
            kind="submit",
            request_hash="a" * 64,
            mori_messages=(),
            regenerate_from_message_id=None,
            expected_message_version=None,
            now_ms=10,
        )
        canceled, replayed = repository.cancel(self.session_id, body["client_turn_id"], 1, now_ms=11)
        repeated, repeated_flag = repository.cancel(self.session_id, body["client_turn_id"], 1, now_ms=12)
        late = repository.complete(
            begin.snapshot.turn.id,
            1,
            (ProviderMessage(type="text", content="late private", metadata={}),),
            now_ms=13,
        )
        self.assertFalse(replayed)
        self.assertTrue(repeated_flag)
        self.assertEqual(canceled.turn.status, "canceled")
        self.assertEqual(repeated.turn.status, "canceled")
        self.assertFalse(late.applied)
        self.assertEqual(late.snapshot.silas_messages, ())

    async def test_late_first_attempt_cannot_override_second_attempt(self) -> None:
        connection = connect_database(self.database_path)
        self.addCleanup(connection.close)
        repository = TurnRepository(connection)
        body = self.turn_body()
        begin = repository.begin(
            session_id=self.session_id,
            client_turn_id=body["client_turn_id"],
            kind="submit",
            request_hash="b" * 64,
            mori_messages=(),
            regenerate_from_message_id=None,
            expected_message_version=None,
            now_ms=10,
        )
        repository.fail(begin.snapshot.turn.id, 1, "PROVIDER_UNAVAILABLE", now_ms=11)
        retry = repository.retry(self.session_id, body["client_turn_id"], 1, now_ms=12)
        late = repository.complete(
            begin.snapshot.turn.id,
            1,
            (ProviderMessage(type="text", content="old", metadata={}),),
            now_ms=13,
        )
        current = repository.complete(
            begin.snapshot.turn.id,
            retry.snapshot.turn.attempt_no,
            (ProviderMessage(type="text", content="new", metadata={}),),
            now_ms=14,
        )
        self.assertFalse(late.applied)
        self.assertTrue(current.applied)
        self.assertEqual([item.content for item in current.snapshot.silas_messages], ["new"])

    async def test_concurrent_retry_requests_start_only_one_new_attempt(self) -> None:
        self.app.state.turn_provider = RecordingProvider(error=RuntimeError("down"))
        body = self.turn_body()
        _, failed = await self.post_turn(body)
        self.assertEqual(failed["data"]["turn"]["attempt_no"], 1)

        provider_entered = threading.Event()
        provider_release = threading.Event()

        def hold_provider() -> None:
            provider_entered.set()
            self.assertTrue(provider_release.wait(timeout=5))

        retry_provider = RecordingProvider(callback=hold_provider)
        self.app.state.turn_provider = retry_provider
        target = f"/api/sessions/{self.session_id}/turns/{body['client_turn_id']}/retry"
        first_task = asyncio.create_task(
            request(self.app, "POST", target, {"expected_attempt_no": 1})
        )
        self.assertTrue(await asyncio.to_thread(provider_entered.wait, 5))
        second_status, second = await request(
            self.app,
            "POST",
            target,
            {"expected_attempt_no": 1},
        )
        provider_release.set()
        first_status, first = await first_task

        self.assertEqual(first_status, 200)
        self.assertEqual(second_status, 202)
        self.assertEqual(first["data"]["turn"]["attempt_no"], 2)
        self.assertEqual(second["data"]["turn"]["attempt_no"], 2)
        self.assertTrue(second["data"]["replayed"])
        self.assertEqual(len(retry_provider.calls), 1)

    async def test_concurrent_turns_produce_one_stable_timeline_order(self) -> None:
        bodies = [self.turn_body(content=f"m-{index}") for index in range(4)]
        results = await asyncio.gather(*(self.post_turn(body) for body in bodies))
        self.assertTrue(all(status == 201 for status, _ in results))
        status, listed = await request(
            self.app,
            "GET",
            f"/api/sessions/{self.session_id}/messages?limit=20",
        )
        self.assertEqual(status, 200)
        keys = [(item["created_at_ms"], item["id"]) for item in listed["data"]["items"]]
        self.assertEqual(keys, sorted(keys))
        self.assertEqual(len(keys), 8)
        self.assertEqual(len(set(keys)), 8)


if __name__ == "__main__":
    unittest.main()
