"""Exact per-call profile, distinct from historical acceptance and live flags."""
import json
import sqlite3
import unittest

from app.whole_mind.context_repository import ContextRepository, PROFILE_POLICY
from tests import test_recent_disclosure as fixture


class ContextProfileTests(unittest.IsolatedAsyncioTestCase):
    setUp=fixture.RecentDisclosureTests.setUp
    app=fixture.RecentDisclosureTests.app
    body=fixture.RecentDisclosureTests.body
    send=fixture.RecentDisclosureTests.send

    async def test_actual_wire_and_immutable_call_profile_agree(self):
        app=self.app()
        async with app.router.lifespan_context(app):
            _,result=await self.send(app,self.body('本轮用途必须明确'))
        self.assertEqual(result['data']['turn']['status'],'completed',result)
        row=self.c.execute('SELECT * FROM mind_context_calls').fetchone()
        profile=ContextRepository(self.c).profile(row['scene_id'],row['phase'],row['attempt'])
        self.assertEqual(profile,self.adapter.received[0]['scene']['profile'])
        self.assertEqual(json.loads(row['data_json'])['policy'],PROFILE_POLICY)
        self.context.recent_disclosure=False
        self.assertEqual(ContextRepository(self.c).profile(row['scene_id'],'g0'),profile)
        with self.assertRaises(sqlite3.IntegrityError):
            self.c.execute('UPDATE mind_context_calls SET profile_json=NULL')

    async def test_profile_loss_after_dispatch_refuses_reply_not_accounting(self):
        app=self.app()
        def hook(phase):
            if phase=='context_before_reply': self.context.recent_disclosure=False
        self.scene.phase_hook=hook
        async with app.router.lifespan_context(app):
            _,result=await self.send(app,self.body('不沿用变化后的读取用途'))
        self.assertEqual(result['data']['turn']['status'],'failed',result)
        self.assertEqual((self.adapter.calls,self.provider.calls),(1,0))
        self.assertFalse(result['data']['silas_messages'])
        self.assertEqual(self.c.execute("SELECT count(*) FROM mind_budget_heads WHERE json_extract(data_json,'$.state')='settled'").fetchone()[0],1)

    async def test_profile_gain_after_claim_refuses_unbound_disclosure(self):
        app=self.app()
        def hook(phase):
            if phase=='claimed': self.context.recent_disclosure=True
        self.scene.phase_hook=hook
        async with app.router.lifespan_context(app):
            self.context.recent_disclosure=False
            _,result=await self.send(app,self.body('执行创建后不得换读取协议'))
        print('PROFILE_REVERSE='+json.dumps(dict(status=result['data']['turn']['status'],
              controlled=self.adapter.calls,calls=self.c.execute('SELECT count(*) FROM mind_context_calls').fetchone()[0])),flush=True)
        self.assertEqual(result['data']['turn']['status'],'failed',result)
        self.assertEqual((self.adapter.calls,self.provider.calls),(0,0))
        self.assertEqual(self.c.execute('SELECT count(*) FROM mind_context_calls').fetchone()[0],0)
