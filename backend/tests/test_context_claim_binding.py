"""Real pre-dispatch failures must not be mistaken for an unbound old engine."""
import json
import unittest
from unittest.mock import patch

from app.db.repositories import DEFAULT_SESSION_ID
from app.whole_mind.scene_repository import SceneRepository
from app.whole_mind.budget_repository import BudgetRepository
from tests.asgi import request
from tests import test_recent_disclosure as fixture


class ContextClaimBindingTests(unittest.IsolatedAsyncioTestCase):
    setUp=fixture.RecentDisclosureTests.setUp
    app=fixture.RecentDisclosureTests.app
    body=fixture.RecentDisclosureTests.body
    send=fixture.RecentDisclosureTests.send

    async def retry_preparation(self, phase):
        app=self.app();body=self.body('精确原触发：派发前失败后继续')
        def fail(where):
            if where==phase:raise RuntimeError('arranged preparation failure')
        self.scene.phase_hook=fail
        with patch('app.whole_mind.context_checks.CheckRuntime',side_effect=AssertionError('C1 constructed')) as engine, \
             patch('app.whole_mind.context_checks.CheckService',side_effect=AssertionError('C1 executed')) as service:
            async with app.router.lifespan_context(app):
                _,first=await self.send(app,body)
                self.assertEqual(first['data']['turn']['status'],'failed',first)
                old=json.loads(self.c.execute('SELECT data_json FROM mind_scenes').fetchone()[0])
                inputs=[tuple(r) for r in self.c.execute('SELECT * FROM mind_scene_inputs')]
                chains=[r[0] for r in self.c.execute("SELECT id FROM mind_budget_heads WHERE json_extract(data_json,'$.kind')='chain'")]
                self.assertEqual(self.c.execute('SELECT count(*) FROM mind_context_calls').fetchone()[0],0)
                self.assertEqual((self.adapter.calls,self.provider.calls),(0,0))
                self.assertEqual(self.c.execute("SELECT count(*) FROM mind_budget_heads WHERE json_extract(data_json,'$.kind')='reservation'").fetchone()[0],0)
                self.scene.phase_hook=lambda p:None
                code,second=await request(app,'POST',f"/api/sessions/{DEFAULT_SESSION_ID}/turns/{body['client_turn_id']}/retry",{'expected_attempt_no':1})
                print('PRE_DISPATCH_RETRY='+json.dumps(dict(phase=phase,http=code,result=second,old_scene=old,chains=chains),ensure_ascii=False),flush=True)
                self.assertEqual(code,200,second)
                self.assertEqual(second['data']['turn']['status'],'completed',second)
            self.assertEqual((engine.call_count,service.call_count),(0,0))
        current=json.loads(self.c.execute('SELECT data_json FROM mind_scenes').fetchone()[0])
        self.assertEqual((current['id'],current['work'],current['home_turn']),(old['id'],old['work'],old['home_turn']))
        self.assertEqual((current['fence'],current['home_attempt']),(2,2))
        if inputs:self.assertEqual([tuple(r) for r in self.c.execute('SELECT * FROM mind_scene_inputs')],inputs)
        new_chains=[r[0] for r in self.c.execute("SELECT id FROM mind_budget_heads WHERE json_extract(data_json,'$.kind')='chain'")]
        self.assertEqual(new_chains,chains or new_chains);self.assertEqual(len(new_chains),1)
        self.assertEqual((self.adapter.calls,self.provider.calls),(1,0))
        self.assertEqual([m['id'] for m in self.adapter.received[0]['messages']],[m['id'] for m in first['data']['mori_messages']])
        self.assertEqual(self.c.execute("SELECT count(*) FROM messages WHERE role='silas'").fetchone()[0],1)
        self.assertEqual(self.c.execute("SELECT count(*) FROM mind_budget_heads WHERE json_extract(data_json,'$.state')='settled'").fetchone()[0],1)
        SceneRepository(self.c).audit_recovery_state()
        BudgetRepository(self.c).audit_recovery_state()

    async def test_claimed_before_seal_can_retry(self):
        await self.retry_preparation('claimed')

    async def test_sealed_before_bind_can_retry(self):
        await self.retry_preparation('sealed')
