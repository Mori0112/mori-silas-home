"""Bounded reproductions of the two independent F1-9 pre-review findings."""
import json
from dataclasses import replace
import unittest
from unittest.mock import patch

from app.whole_mind.budget import canonical
from app.whole_mind.budget_dispatch import ControlledFixedAdapter, FrozenRequest
from app.whole_mind.scene import SceneError
from tests import test_composition_reads as read_fixture
from tests.test_budget_dispatch import policy


class CompositionReviewTests(unittest.IsolatedAsyncioTestCase):
    setUp = read_fixture.CompositionReadTests.setUp
    app = read_fixture.CompositionReadTests.app
    body = read_fixture.CompositionReadTests.body
    send = read_fixture.CompositionReadTests.send
    capture = read_fixture.CompositionReadTests.capture

    def assert_no_dispatch_or_reservation(self, adapter):
        self.assertEqual((adapter.calls, self.provider.calls), (0, 0))
        self.assertEqual(self.c.execute("SELECT COUNT(*) FROM mind_budget_heads WHERE json_extract(data_json,'$.kind')='reservation'").fetchone()[0], 0)

    async def test_multibyte_supported_message_reaches_real_dispatch(self):
        app = self.app(rules=policy(request_limit=100000))
        async with app.router.lifespan_context(app):
            _, result = await self.send(app, self.body("界" * 22000))
        self.assertEqual(result["data"]["turn"]["status"], "completed", result)
        self.assertEqual((self.adapter.calls, self.provider.calls), (1, 0))

    async def test_multibyte_read_still_obeys_controlled_byte_scope(self):
        app = self.app(rules=policy(request_limit=60000))
        async with app.router.lifespan_context(app):
            _, result = await self.send(app, self.body("界" * 22000))
        self.assertNotEqual(result["data"]["turn"]["status"], "completed", result)
        self.assert_no_dispatch_or_reservation(self.adapter)

    async def changed_type(self, *, metadata):
        class Changed(ControlledFixedAdapter):
            def prepare(inner, context, kind, policy):
                request = super().prepare(context, kind, policy)
                body = json.loads(request.wire)
                if metadata:
                    body["messages"][0]["metadata"]["count"] = True
                else:
                    body["messages"][0]["version"] = True
                return FrozenRequest(canonical(body).encode())

        adapter = Changed()
        app = self.app(adapter=adapter)
        body = self.body()
        body["mori_messages"][0]["metadata"] = {"count": 1}
        async with app.router.lifespan_context(app):
            _, result = await self.send(app, body)
        self.assertNotEqual(result["data"]["turn"]["status"], "completed", result)
        self.assert_no_dispatch_or_reservation(adapter)

    async def test_adapter_boolean_cannot_alias_snapshot_version(self):
        await self.changed_type(metadata=False)

    async def test_adapter_boolean_cannot_alias_metadata_number(self):
        await self.changed_type(metadata=True)

    async def test_grant_boolean_alias_rejected_before_owner_access(self):
        reader = await self.capture()
        self.assertEqual(reader.permission.fence, 1)
        with patch.object(reader.execution, "authority", side_effect=AssertionError("changed grant reached owner")):
            with self.assertRaisesRegex(SceneError, "scope"):
                reader.read(replace(reader.permission, fence=True), reader.slots)

    async def test_slot_boolean_alias_rejected_before_owner_access(self):
        reader = await self.capture()
        self.assertEqual(reader.slots[0].version, 1)
        slots = (replace(reader.slots[0], version=True),) + reader.slots[1:]
        with patch.object(reader.execution, "authority", side_effect=AssertionError("changed slot reached owner")):
            with self.assertRaisesRegex(SceneError, "slots"):
                reader.read(reader.permission, slots)
