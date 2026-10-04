"""Actual G1 external return versus current mode and Scene authorship."""
import asyncio
import json
from threading import Event
import unittest

from app.whole_mind.context_runtime import ContextComposition
from app.whole_mind.scene_runtime import SceneComposition
from app.whole_mind.recall_runtime import RecallComposition
from app.whole_mind.recall import RecallQuery
from app.whole_mind.budget_repository import BudgetRepository
from tests import test_context_search as search_fixture
from tests import test_scene_dispatch as fixture


class ContextModeTests(unittest.IsolatedAsyncioTestCase):
    setUp=search_fixture.ContextSearchTests.setUp
    body=search_fixture.ContextSearchTests.body
    send=search_fixture.ContextSearchTests.send
    seed=search_fixture.ContextSearchTests.seed

    async def late(self,mode,accepted,*,scene_only=False):
        await self.seed();entered,release=Event(),Event()
        class Paused(search_fixture.TwoPhaseAdapter):
            failure=None
            def dispatch(adapter,request):
                receipt=super().dispatch(request)
                if json.loads(request.wire)['kind']=='g1':
                    entered.set()
                    if not release.wait(15):
                        adapter.failure='G1 barrier timeout'
                        raise AssertionError(adapter.failure)
                return receipt
        adapter=Paused(RecallQuery(phrase='雨'))
        context=ContextComposition(lambda *a:True,enabled=True);context.recent_disclosure=True
        scene=SceneComposition(enabled=True,context=context,recall=RecallComposition(lambda *a:True,enabled=True))
        app=fixture.SceneDispatchTests.app(self,adapter=adapter,scene=scene)
        body=self.body('搜索后返回前的实际边界')
        def g1():
            rows=self.c.execute("SELECT data_json FROM mind_budget_heads WHERE json_extract(data_json,'$.kind')='reservation' "
                "AND json_extract(data_json,'$.binding.attempt')='context:g1:1'").fetchall()
            self.assertEqual(len(rows),1);return json.loads(rows[0][0])
        async with app.router.lifespan_context(app):
            task=asyncio.create_task(self.send(app,body))
            try:
                self.assertTrue(await asyncio.to_thread(entered.wait,10))
                pending=g1();self.assertEqual(pending['state'],'handed_off')
                if scene_only:
                    # Current budget accounting remains valid; only new Context
                    # authorship is revoked. No old reply privilege is retained.
                    context.authorize=lambda *a:False
                    release.set();_,result=await asyncio.wait_for(task,15)
                    self.assertEqual(g1()['state'],'settled')
                    self.assertEqual(g1()['usage'][0],1)
                else:
                    stopped=fixture.SceneDispatchTests.app(self,mode=mode,accepted=accepted)
                    async with stopped.router.lifespan_context(stopped):
                        count=self.c.execute('SELECT count(*) FROM mind_budget_events').fetchone()[0]
                        pools={p:BudgetRepository(self.c).read(p) for p in pending['pools']}
                        release.set();_,result=await asyncio.wait_for(task,15)
                        self.assertEqual(self.c.execute('SELECT count(*) FROM mind_budget_events').fetchone()[0],count)
                        self.assertEqual(g1(),pending)
                        self.assertEqual({p:BudgetRepository(self.c).read(p) for p in pending['pools']},pools)
                self.assertIsNone(adapter.failure)
                self.assertEqual(adapter.calls,2)
                # Disabled worker may not advance the Scene/Home delegated
                # failure state either; preserved pending is recovery-required.
                self.assertEqual(result['data']['turn']['status'],'failed' if scene_only else 'pending',result)
                self.assertEqual(result['data']['recovery_required'],not scene_only)
                self.assertFalse(result['data']['silas_messages'])
                self.assertEqual(self.c.execute('SELECT count(*) FROM mind_context_uses').fetchone()[0],0)
                self.assertEqual(self.provider.calls,0)
            finally:
                release.set();await asyncio.wait_for(task,15)
        BudgetRepository(self.c).audit_recovery_state()

    async def test_off_after_g1_handoff_retains_hold_no_late_write(self):await self.late('off',True)
    async def test_shadow_after_g1_handoff_retains_hold_no_late_write(self):await self.late('shadow',True)
    async def test_blocked_after_g1_handoff_retains_hold_no_late_write(self):await self.late('active',False)
    async def test_lost_authorship_does_not_discard_current_authorized_usage(self):
        await self.late('active',True,scene_only=True)
