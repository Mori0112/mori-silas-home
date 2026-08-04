from __future__ import annotations

import tempfile
import unittest
import uuid
from pathlib import Path

from app.db.connection import connect_database
from app.db.migrator import initialize_database
from app.db.repositories import DEFAULT_SESSION_ID, MessageRepository
from app.main import create_app
from tests.asgi import request
from tests.test_turn_api import RecordingProvider, error_code


class MessageActionApiTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        self.temporary_directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary_directory.cleanup)
        self.database_path = Path(self.temporary_directory.name) / "home.sqlite3"
        initialize_database(self.database_path)
        self.provider = RecordingProvider()
        self.app = create_app(self.database_path, turn_provider=self.provider)
        self.session_id = DEFAULT_SESSION_ID

    async def create_message(self, client_id: str, content: str, **extra):
        body = {
            "client_id": client_id,
            "type": "text",
            "content": content,
            "metadata": {},
            **extra,
        }
        return await request(
            self.app,
            "POST",
            f"/api/sessions/{self.session_id}/messages",
            body,
        )

    async def create_turn(self, *, content="Mori", client_turn_id=None):
        body = {
            "client_turn_id": client_turn_id or str(uuid.uuid4()),
            "kind": "submit",
            "mori_messages": [
                {
                    "client_id": str(uuid.uuid4()),
                    "type": "text",
                    "content": content,
                    "metadata": {},
                }
            ],
            "regenerate_from_message_id": None,
            "expected_message_version": None,
        }
        status, response = await request(
            self.app,
            "POST",
            f"/api/sessions/{self.session_id}/turns",
            body,
        )
        return body, status, response

    async def regenerate(self, target, *, client_turn_id=None):
        body = {
            "client_turn_id": client_turn_id or str(uuid.uuid4()),
            "kind": "regenerate",
            "mori_messages": [],
            "regenerate_from_message_id": target["id"],
            "expected_message_version": target["version"],
        }
        status, response = await request(
            self.app,
            "POST",
            f"/api/sessions/{self.session_id}/turns",
            body,
        )
        return body, status, response

    async def test_favorite_is_versioned_and_same_value_is_safe_replay(self) -> None:
        _, created = await self.create_message("favorite-1", "收藏")
        message = created["data"]["message"]
        target = f"/api/sessions/{self.session_id}/messages/{message['id']}/favorite"
        status, changed = await request(
            self.app, "PATCH", target, {"is_favorite": True, "expected_version": 1}
        )
        replay_status, replay = await request(
            self.app, "PATCH", target, {"is_favorite": True, "expected_version": 1}
        )
        conflict_status, conflict = await request(
            self.app, "PATCH", target, {"is_favorite": False, "expected_version": 1}
        )

        self.assertEqual(status, 200)
        self.assertTrue(changed["data"]["changed"])
        self.assertEqual(changed["data"]["message"]["version"], 2)
        self.assertEqual(replay_status, 200)
        self.assertFalse(replay["data"]["changed"])
        self.assertEqual(replay["data"]["message"]["version"], 2)
        self.assertEqual(conflict_status, 409)
        self.assertEqual(error_code(conflict), "MESSAGE_VERSION_CONFLICT")

    async def test_recall_is_idempotent_and_hides_original_from_list_and_search(self) -> None:
        private = "private 只能留在数据库的撤回原文"
        _, created = await self.create_message("recall-1", private)
        message = created["data"]["message"]
        target = f"/api/sessions/{self.session_id}/messages/{message['id']}/recall"
        status, recalled = await request(
            self.app, "POST", target, {"expected_version": 1}
        )
        replay_status, replay = await request(
            self.app, "POST", target, {"expected_version": 1}
        )
        list_status, listed = await request(
            self.app, "GET", f"/api/sessions/{self.session_id}/messages"
        )
        search_status, searched = await request(
            self.app,
            "GET",
            f"/api/sessions/{self.session_id}/messages/search?query=private",
        )

        self.assertEqual(status, 200)
        self.assertTrue(recalled["data"]["changed"])
        self.assertEqual(recalled["data"]["message"]["version"], 2)
        self.assertEqual(recalled["data"]["message"]["content"], "消息已撤回")
        self.assertIsNone(recalled["data"]["message"]["original_content"])
        self.assertEqual(replay_status, 200)
        self.assertFalse(replay["data"]["changed"])
        self.assertEqual(replay["data"]["message"]["version"], 2)
        self.assertEqual(list_status, 200)
        self.assertNotIn(private, str(listed))
        self.assertEqual(search_status, 200)
        self.assertEqual(searched["data"]["items"], [])
        connection = connect_database(self.database_path)
        self.addCleanup(connection.close)
        stored = connection.execute(
            "SELECT content, original_content FROM messages WHERE id = ?", (message["id"],)
        ).fetchone()
        self.assertEqual(stored["content"], "消息已撤回")
        self.assertEqual(stored["original_content"], private)

    async def test_recalled_link_hides_content_and_metadata_from_every_public_resource(self) -> None:
        private_url = "https://private.example/secret-marker"
        private_metadata = {
            "title": "private title marker",
            "preview": "private preview marker",
            "url": "https://metadata.private/secret-marker",
            "body": "private metadata body marker",
        }
        body = {
            "client_turn_id": str(uuid.uuid4()),
            "kind": "submit",
            "mori_messages": [
                {
                    "client_id": "private-link-in-turn",
                    "type": "link",
                    "content": private_url,
                    "metadata": private_metadata,
                }
            ],
            "regenerate_from_message_id": None,
            "expected_message_version": None,
        }
        turn_status, created_turn = await request(
            self.app,
            "POST",
            f"/api/sessions/{self.session_id}/turns",
            body,
        )
        self.assertEqual(turn_status, 201)
        target = created_turn["data"]["mori_messages"][0]
        _, reply_response = await self.create_message(
            "reply-to-private-link",
            "普通回复",
            reply_to_id=target["id"],
        )

        recall_status, recalled = await request(
            self.app,
            "POST",
            f"/api/sessions/{self.session_id}/messages/{target['id']}/recall",
            {"expected_version": target["version"]},
        )
        list_status, listed = await request(
            self.app,
            "GET",
            f"/api/sessions/{self.session_id}/messages",
        )
        search_status, searched = await request(
            self.app,
            "GET",
            f"/api/sessions/{self.session_id}/messages/search?query=secret-marker",
        )
        get_status, fetched_turn = await request(
            self.app,
            "GET",
            f"/api/sessions/{self.session_id}/turns/{body['client_turn_id']}",
        )
        replay_status, replayed_turn = await request(
            self.app,
            "POST",
            f"/api/sessions/{self.session_id}/turns",
            body,
        )

        self.assertEqual(recall_status, 200)
        self.assertEqual(list_status, 200)
        self.assertEqual(search_status, 200)
        self.assertEqual(get_status, 200)
        self.assertEqual(replay_status, 200)
        self.assertEqual(searched["data"]["items"], [])

        listed_target = next(
            item for item in listed["data"]["items"] if item["id"] == target["id"]
        )
        listed_reply = next(
            item
            for item in listed["data"]["items"]
            if item["id"] == reply_response["data"]["message"]["id"]
        )
        self.assertFalse(listed_reply["reply_preview"]["available"])
        self.assertEqual(listed_reply["reply_preview"]["content"], "原消息已不可用")

        public_messages = (
            recalled["data"]["message"],
            listed_target,
            fetched_turn["data"]["mori_messages"][0],
            replayed_turn["data"]["mori_messages"][0],
        )
        for message in public_messages:
            self.assertEqual(message["content"], "消息已撤回")
            self.assertIsNone(message["original_content"])
            self.assertEqual(message["metadata"], {})

        private_values = (private_url, *private_metadata.values())
        for response in (recalled, listed, searched, fetched_turn, replayed_turn):
            serialized = str(response)
            for private_value in private_values:
                self.assertNotIn(private_value, serialized)

        connection = connect_database(self.database_path)
        self.addCleanup(connection.close)
        stored = connection.execute(
            "SELECT original_content, metadata_json FROM messages WHERE id = ?",
            (target["id"],),
        ).fetchone()
        self.assertEqual(stored["original_content"], private_url)
        for private_value in private_metadata.values():
            self.assertIn(private_value, stored["metadata_json"])

    async def test_delete_is_idempotent_and_reference_becomes_private_placeholder(self) -> None:
        _, target_response = await self.create_message("target-1", "引用目标私密正文")
        target = target_response["data"]["message"]
        _, reply_response = await self.create_message(
            "reply-1", "回复", reply_to_id=target["id"]
        )
        delete_path = f"/api/sessions/{self.session_id}/messages/{target['id']}"
        first_status, first = await request(self.app, "DELETE", delete_path)
        replay_status, replay = await request(self.app, "DELETE", delete_path)
        _, listed = await request(
            self.app, "GET", f"/api/sessions/{self.session_id}/messages"
        )

        self.assertEqual(first_status, 200)
        self.assertEqual(replay_status, 200)
        self.assertEqual(first["data"]["version"], replay["data"]["version"])
        reply = next(item for item in listed["data"]["items"] if item["id"] == reply_response["data"]["message"]["id"])
        self.assertFalse(reply["reply_preview"]["available"])
        self.assertEqual(reply["reply_preview"]["content"], "原消息已不可用")
        self.assertNotIn("引用目标私密正文", str(listed))

    async def test_search_is_scoped_stable_and_rejects_private_invalid_inputs(self) -> None:
        await self.create_message("s-1", "needle first")
        await self.create_message("s-2", "needle second")
        await self.create_message("s-3", "other")
        status, first = await request(
            self.app,
            "GET",
            f"/api/sessions/{self.session_id}/messages/search?query=needle&limit=1",
        )
        self.assertEqual(status, 200)
        self.assertEqual(len(first["data"]["items"]), 1)
        self.assertTrue(first["data"]["has_more"])
        cursor = first["data"]["next_cursor"]
        status, second = await request(
            self.app,
            "GET",
            f"/api/sessions/{self.session_id}/messages/search?query=needle&limit=1&cursor={cursor}",
        )
        self.assertEqual(status, 200)
        ids = {first["data"]["items"][0]["id"], second["data"]["items"][0]["id"]}
        self.assertEqual(len(ids), 2)

        for target in (
            f"/api/sessions/{self.session_id}/messages/search?query=%20%20",
            f"/api/sessions/{self.session_id}/messages/search?query=private&extra=secret",
            f"/api/sessions/{self.session_id}/messages/search?query=private&cursor=bad",
        ):
            invalid_status, invalid = await request(self.app, "GET", target)
            self.assertIn(invalid_status, {400, 422})
            self.assertNotIn("private", str(invalid))
            self.assertNotIn("secret", str(invalid))

    async def test_regeneration_replaces_only_complete_latest_reply_batch(self) -> None:
        self.provider.output = (
            {"role": "silas", "type": "text", "content": "旧回复一", "metadata": {}},
            {"role": "silas", "type": "text", "content": "旧回复二", "metadata": {}},
        )
        initial_body, _, initial = await self.create_turn()
        old_turn = initial["data"]["turn"]
        old_batch = initial["data"]["silas_messages"]
        self.provider.output = (
            {"role": "silas", "type": "text", "content": "新回复", "metadata": {}},
        )
        body, status, regenerated = await self.regenerate(old_batch[-1])
        replay_status, replay = await request(
            self.app,
            "POST",
            f"/api/sessions/{self.session_id}/turns",
            body,
        )

        self.assertEqual(status, 201)
        self.assertEqual(regenerated["data"]["turn"]["status"], "completed")
        self.assertEqual(regenerated["data"]["turn"]["replaces_turn_id"], old_turn["id"])
        self.assertEqual([item["content"] for item in regenerated["data"]["silas_messages"]], ["新回复"])
        self.assertEqual(replay_status, 200)
        self.assertTrue(replay["data"]["replayed"])
        connection = connect_database(self.database_path)
        self.addCleanup(connection.close)
        rows = connection.execute(
            "SELECT id, deleted_at_ms, delete_reason, version FROM messages WHERE turn_id = ? AND role = 'silas' ORDER BY created_at_ms",
            (old_turn["id"],),
        ).fetchall()
        self.assertEqual([row["id"] for row in rows], [item["id"] for item in old_batch])
        self.assertTrue(all(row["deleted_at_ms"] is not None for row in rows))
        self.assertTrue(all(row["delete_reason"] == "regenerated" for row in rows))
        self.assertTrue(all(row["version"] == 2 for row in rows))
        replay_status, source_replay = await request(
            self.app,
            "POST",
            f"/api/sessions/{self.session_id}/turns",
            initial_body,
        )
        self.assertEqual(replay_status, 200)
        self.assertTrue(source_replay["data"]["replayed"])
        self.assertEqual(
            [item["content"] for item in source_replay["data"]["silas_messages"]],
            ["消息已删除", "消息已删除"],
        )
        self.assertNotIn("旧回复一", str(source_replay))
        self.assertNotIn("旧回复二", str(source_replay))

    async def test_regeneration_provider_failure_preserves_old_batch(self) -> None:
        _, _, initial = await self.create_turn()
        old = initial["data"]["silas_messages"][-1]
        self.app.state.turn_provider = RecordingProvider(error=RuntimeError("down"))
        _, status, failed = await self.regenerate(old)
        self.assertEqual(status, 201)
        self.assertEqual(failed["data"]["turn"]["status"], "failed")
        _, listed = await request(
            self.app, "GET", f"/api/sessions/{self.session_id}/messages"
        )
        self.assertIn(old["id"], [item["id"] for item in listed["data"]["items"]])

    async def test_regeneration_creation_conflict_returns_409_without_turn(self) -> None:
        _, _, initial = await self.create_turn()
        target = initial["data"]["silas_messages"][-1]
        await request(
            self.app,
            "POST",
            f"/api/sessions/{self.session_id}/messages",
            {"client_id": "later-nudge", "type": "nudge", "content": "later", "metadata": {}},
        )
        connection = connect_database(self.database_path)
        try:
            before = connection.execute("SELECT COUNT(*) FROM turns").fetchone()[0]
        finally:
            connection.close()
        _, status, response = await self.regenerate(target)
        self.assertEqual(status, 409)
        self.assertEqual(error_code(response), "REGENERATION_TARGET_NOT_LATEST")
        connection = connect_database(self.database_path)
        self.addCleanup(connection.close)
        after = connection.execute("SELECT COUNT(*) FROM turns").fetchone()[0]
        self.assertEqual(after, before)

    async def test_regeneration_rejects_a_partially_recalled_reply_batch(self) -> None:
        self.provider.output = (
            {"role": "silas", "type": "text", "content": "第一段", "metadata": {}},
            {"role": "silas", "type": "text", "content": "第二段", "metadata": {}},
        )
        _, _, initial = await self.create_turn()
        first, target = initial["data"]["silas_messages"]
        recall_status, _ = await request(
            self.app,
            "POST",
            f"/api/sessions/{self.session_id}/messages/{first['id']}/recall",
            {"expected_version": first["version"]},
        )
        _, status, response = await self.regenerate(target)

        self.assertEqual(recall_status, 200)
        self.assertEqual(status, 409)
        self.assertEqual(error_code(response), "REGENERATION_TARGET_NOT_LATEST")

    async def test_late_regeneration_conflict_returns_identified_failed_turn(self) -> None:
        _, _, initial = await self.create_turn()
        target = initial["data"]["silas_messages"][-1]

        def insert_later_message():
            connection = connect_database(self.database_path)
            try:
                MessageRepository(connection).create(
                    session_id=self.session_id,
                    client_id="late-nudge",
                    role="mori",
                    message_type="nudge",
                    content="late event",
                )
            finally:
                connection.close()

        late_provider = RecordingProvider(callback=insert_later_message)
        self.app.state.turn_provider = late_provider
        body, status, failed = await self.regenerate(target)
        self.assertEqual(status, 200)
        self.assertEqual(failed["data"]["turn"]["status"], "failed")
        self.assertEqual(failed["data"]["turn"]["error_code"], "REGENERATION_TARGET_NOT_LATEST")
        self.assertIn("id", failed["data"]["turn"])

        replay_status, replay = await request(
            self.app,
            "POST",
            f"/api/sessions/{self.session_id}/turns",
            body,
        )
        self.assertEqual(replay_status, 200)
        self.assertTrue(replay["data"]["replayed"])
        get_status, fetched = await request(
            self.app,
            "GET",
            f"/api/sessions/{self.session_id}/turns/{body['client_turn_id']}",
        )
        self.assertEqual(get_status, 200)
        self.assertEqual(fetched["data"]["turn"]["status"], "failed")

        retry_provider = RecordingProvider()
        self.app.state.turn_provider = retry_provider
        retry_status, retry = await request(
            self.app,
            "POST",
            f"/api/sessions/{self.session_id}/turns/{body['client_turn_id']}/retry",
            {"expected_attempt_no": 1},
        )
        self.assertEqual(retry_status, 200)
        self.assertEqual(retry["data"]["turn"]["status"], "failed")
        self.assertEqual(retry["data"]["turn"]["attempt_no"], 1)
        self.assertEqual(retry_provider.calls, [])
        _, listed = await request(
            self.app, "GET", f"/api/sessions/{self.session_id}/messages"
        )
        visible_ids = [item["id"] for item in listed["data"]["items"]]
        self.assertIn(target["id"], visible_ids)


if __name__ == "__main__":
    unittest.main()
