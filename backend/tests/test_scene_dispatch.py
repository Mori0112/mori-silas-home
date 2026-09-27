import asyncio
from dataclasses import replace
import json
import time
import unittest

from app.main import create_app
from app.db.repositories import DEFAULT_SESSION_ID
from app.whole_mind.budget_dispatch import BudgetComposition, ControlledFixedAdapter
from app.whole_mind.budget_repository import BudgetRepository
from app.whole_mind.scene_repository import SceneRepository
from app.whole_mind.scene_runtime import SceneComposition
from app.whole_mind.runtime_gate import build_runtime_gate_snapshot,CHAT_INGRESS_MODE_ENV
from tests.asgi import request
from tests import test_budget_dispatch as budget_fixture
from tests.test_budget_dispatch import policy,ready


class SceneDispatchTests(unittest.IsolatedAsyncioTestCase):
    setUp = budget_fixture.BudgetDispatchTests.setUp
    body = budget_fixture.BudgetDispatchTests.body
    send = budget_fixture.BudgetDispatchTests.send

    def app(self, *, adapter=None, scene=None, mode="active", accepted=True, rules=None):
        self.budget=BudgetComposition(rules or policy(),adapter or self.adapter,lambda path:path==self.path,enabled=True)
        self.scene=scene or SceneComposition(enabled=True,lease_ms=1000,heartbeat_ms=30)
        return create_app(self.path,turn_provider=self.provider,
            whole_mind_runtime_gate=build_runtime_gate_snapshot({CHAT_INGRESS_MODE_ENV:mode}),
            whole_mind_durable_activation=ready() if accepted else None,
            whole_mind_budget=self.budget,whole_mind_scene=self.scene)

    def states(self):
        return [json.loads(r[0]) for r in self.c.execute("SELECT data_json FROM mind_scenes")]

    async def test_real_entry_seals_exact_batch_and_completes_owners_together(self):
        class Capture(ControlledFixedAdapter):
            def dispatch(inner,req):
                inner.request=json.loads(req.wire)
                return super().dispatch(req)
        adapter=Capture(); app=self.app(adapter=adapter); body=self.body()
        async with app.router.lifespan_context(app):
            status,result=await self.send(app,body)
            self.assertEqual(result["data"]["turn"]["status"],"completed",result)
            await self.send(app,body)
        self.assertEqual(adapter.calls,1)
        self.assertEqual(self.provider.calls,0)
        self.assertEqual(self.states()[0]["status"],"completed")
        self.assertEqual(adapter.request["messages"][0]["content"],"input")
        self.assertIn("scene",adapter.request)
        self.assertEqual(self.c.execute("SELECT COUNT(*) FROM mind_raw_evidence").fetchone()[0],1)
        self.assertEqual(SceneRepository(self.c).audit_recovery_state()[1:],(1,1,1))
        BudgetRepository(self.c).audit_recovery_state()

    async def test_s2_real_preparation_and_provider_heartbeat(self):
        class Slow(ControlledFixedAdapter):
            def prepare(inner,*args):
                time.sleep(0.25)
                return super().prepare(*args)
            def dispatch(inner,*args):
                time.sleep(0.25)
                return super().dispatch(*args)
        scene=SceneComposition(enabled=True,lease_ms=180,heartbeat_ms=20)
        app=self.app(adapter=Slow(),scene=scene)
        async with app.router.lifespan_context(app):
            _,result=await self.send(app,self.body())
        self.assertEqual(result["data"]["turn"]["status"],"completed",result)
        renews=self.c.execute("SELECT COUNT(*) FROM mind_scene_events WHERE json_extract(command_json,'$.action')='renew'").fetchone()[0]
        self.assertGreater(renews,5)
        SceneRepository(self.c).audit_recovery_state()

    async def test_prepare_failure_then_retry_keeps_scene_input_and_chain(self):
        class Once(ControlledFixedAdapter):
            failed=False
            def prepare(inner,*args):
                if not inner.failed:
                    inner.failed=True
                    raise RuntimeError("controlled prepare failure")
                return super().prepare(*args)
        app=self.app(adapter=Once()); body=self.body()
        async with app.router.lifespan_context(app):
            _,first=await self.send(app,body)
            self.assertEqual(first["data"]["turn"]["status"],"failed",first)
            saved=self.states()[0]
            _,second=await request(app,"POST",f"/api/sessions/{DEFAULT_SESSION_ID}/turns/{body['client_turn_id']}/retry",{"expected_attempt_no":1})
            self.assertEqual(second["data"]["turn"]["status"],"completed",second)
        current=self.states()[0]
        self.assertEqual(saved["id"],current["id"])
        self.assertEqual(saved["sealed"],current["sealed"])
        self.assertEqual(current["fence"],2)
        self.assertEqual(self.c.execute("SELECT COUNT(*) FROM mind_budget_heads WHERE json_extract(data_json,'$.kind')='chain'").fetchone()[0],1)
        SceneRepository(self.c).audit_recovery_state()

    async def test_s2_failure_before_seal_releases_for_other_work(self):
        def hook(phase):
            if phase=="claimed": raise RuntimeError("controlled preparation failure")
        scene=SceneComposition(enabled=True,phase_hook=hook)
        app=self.app(scene=scene)
        async with app.router.lifespan_context(app):
            _,first=await self.send(app,self.body())
            self.assertEqual(first["data"]["turn"]["status"],"failed")
            scene.phase_hook=lambda p:None
            _,second=await self.send(app,self.body("next"))
            self.assertEqual(second["data"]["turn"]["status"],"completed",second)
        self.assertEqual(len(self.states()),2)

    async def test_off_shadow_blocked_have_no_scene_records(self):
        for mode,accepted in (("off",True),("shadow",True),("active",False)):
            app=self.app(mode=mode,accepted=accepted)
            async with app.router.lifespan_context(app):
                await self.send(app,self.body())
        self.assertEqual(self.c.execute("SELECT COUNT(*) FROM mind_scene_events").fetchone()[0],0)
        self.assertEqual(self.provider.calls,2)
