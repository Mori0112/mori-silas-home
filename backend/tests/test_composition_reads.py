import json
from dataclasses import replace
import unittest
from unittest.mock import patch

from app.whole_mind.budget import canonical
from app.whole_mind.budget_dispatch import ControlledFixedAdapter, FrozenRequest
from app.whole_mind.read_boundary import AcceptedSourceReader, ContextSlot, SlotRoles
from app.whole_mind.scene import SceneError
from app.whole_mind.subjective_runtime import ControlledSubjectiveAdapter
from tests import test_scene_dispatch as fixture
from tests import test_action_runtime as action_fixture


class CompositionReadTests(unittest.IsolatedAsyncioTestCase):
    setUp = fixture.SceneDispatchTests.setUp
    app = fixture.SceneDispatchTests.app
    body = fixture.SceneDispatchTests.body
    send = fixture.SceneDispatchTests.send

    async def capture(self, adapter=None, *, app=None):
        readers = []
        original = AcceptedSourceReader.read

        def observe(reader, permission, slots, **kw):
            readers.append(reader)
            return original(reader, permission, slots, **kw)

        app = app or self.app(adapter=adapter)
        with patch.object(AcceptedSourceReader, "read", observe):
            async with app.router.lifespan_context(app):
                _, response = await self.send(app, self.body())
        self.assertEqual(response["data"]["turn"]["status"], "completed", response)
        self.assertGreaterEqual(len(readers), 3)  # assembly, reserve, final handoff
        return readers[0]

    async def test_real_provider_consumes_issued_batch_not_recall(self):
        reader = await self.capture()
        self.assertEqual(reader.permission.purpose, "controlled-source-read")
        self.assertEqual(reader.slots[-1].omission, "not_installed")
        self.assertIsNone(reader.slots[-1].owner)
        self.assertEqual(len(reader.permission.sources), 1)
        self.assertEqual(self.adapter.calls, 1)
        with self.assertRaisesRegex(SceneError, "unsupported"):
            reader.read(reader.permission, reader.slots, operation="memory_search")

    async def test_subjective_and_action_use_same_read_seam(self):
        adapter = ControlledSubjectiveAdapter()
        reader = await self.capture(adapter)
        self.assertEqual(reader.permission.capability, adapter.capability)
        app = action_fixture.ActionRuntimeTests.app(self)
        reader = await self.capture(app=app)
        self.assertEqual(reader.permission.capability, "controlled-action-v1")
        self.assertEqual(self.external.calls, 1)

    async def test_forged_scope_and_slots_rejected_before_owner_read(self):
        reader = await self.capture()
        changes = dict(subject="foreign", scene="foreign", request="foreign", fence=999, epoch=999,
            snapshot="forged", configuration="forged", capability="forged", chain="forged", sources=(),
            source_classes=("private",), visibility="all", purpose="write", max_bytes=9999999, expires_at=9999999999999,
            issued_at=0, contract="future-v99", validity_minimum="ignore-validity")
        with patch.object(reader.execution.repo, "snapshot", side_effect=AssertionError("foreign request read owner")):
            for key, value in changes.items():
                with self.subTest(key=key), self.assertRaisesRegex(SceneError, "scope"):
                    reader.read(replace(reader.permission, **{key: value}), reader.slots)
            for changed in (reader.slots[1:], (replace(reader.slots[0], material=None, omission="caller"),),
                            (replace(reader.slots[0], roles=SlotRoles(optional=True)),)):
                with self.assertRaisesRegex(SceneError, "slots"):
                    reader.read(reader.permission, changed)

    async def test_expired_scope_cannot_recover_permission(self):
        reader = await self.capture()
        with patch.object(reader.execution.composition, "clock", return_value=reader.permission.expires_at):
            with self.assertRaisesRegex(SceneError, "expired"):
                reader.read(reader.permission, reader.slots)

    async def changed_material(self, *, extra):
        class Changed(ControlledFixedAdapter):
            def prepare(inner, context, kind, policy):
                request = super().prepare(context, kind, policy)
                body = json.loads(request.wire)
                if extra:
                    body["unscoped_context"] = "unadmitted private text"
                else:
                    body["messages"][0]["content"] = "unadmitted private text"
                return FrozenRequest(canonical(body).encode())

        adapter = Changed()
        app = self.app(adapter=adapter)
        async with app.router.lifespan_context(app):
            _, result = await self.send(app, self.body())
        self.assertNotEqual(result["data"]["turn"]["status"], "completed")
        self.assertEqual((adapter.calls, self.provider.calls), (0, 0))
        self.assertEqual(self.c.execute("SELECT COUNT(*) FROM mind_budget_heads WHERE json_extract(data_json,'$.kind')='reservation'").fetchone()[0], 0)

    async def test_adapter_cannot_replace_accepted_material(self):
        await self.changed_material(extra=False)

    async def test_adapter_cannot_add_an_unscoped_material_field(self):
        await self.changed_material(extra=True)

    def test_roles_overlap_and_missing_critical_is_operation_specific(self):
        slot = ContextSlot("scope", SlotRoles(optional=True, authority_critical=True),
                           None, None, None, None, None, "not_installed", 100)
        self.assertFalse(slot.require_available(privileged=False))
        with self.assertRaises(SceneError):
            slot.require_available(privileged=True)
        both = replace(slot, roles=SlotRoles(required=True, optional=True, authority_critical=True))
        with self.assertRaises(SceneError):
            both.require_available(privileged=False)
        self.assertTrue(replace(both, material="actual read view", omission=None).require_available(privileged=True))
