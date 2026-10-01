"""Actual Home mode/exit/fence witnesses and unchanged-budget 193-row entry."""
import asyncio
from contextlib import closing
import json
import subprocess
import sys
from threading import Event
import unittest
import uuid

from app.db.connection import connect_existing_database
from app.db.migrator import initialize_database
from app.db.repositories import DEFAULT_SESSION_ID
from app.whole_mind import recall
from app.whole_mind.recall_repository import RecallRepository
from app.whole_mind.budget_repository import BudgetRepository
from app.whole_mind.scene import SceneId
from app.whole_mind.scene_recovery import inspect_effects
from tests import test_recall_runtime as fixture
from tests import test_recall_multibatch as quality
from tests.asgi import request


class RecallBoundaryTests(unittest.IsolatedAsyncioTestCase):
    setUp=fixture.RecallRuntimeTests.setUp
    app=fixture.RecallRuntimeTests.app
    body=fixture.RecallRuntimeTests.body
    send=fixture.RecallRuntimeTests.send
    recall_app=fixture.RecallRuntimeTests.recall_app

    async def test_193_actual_home_query_owner_handoff_without_catalogue_or_higher_budget(self):
        rows=await quality.RecallMultiBatchTests.seed(self,193)
        target=next(r for r in rows if r['occurred_at_ms']==1234)
        queries=[(recall.RecallQuery(phrase='门口的小雨'),target),
            (recall.RecallQuery(time_field='occurred_at_ms',start=1234,end=1234),target),
            (recall.RecallQuery(exact=target['id'],exact_version=1),target)]
        queries += [(recall.RecallQuery(phrase=rows[n]['content']),rows[n]) for n in (0,96,192)]
        for query,expected in queries:
            await asyncio.sleep(1.05)
            received=[]
            app=self.recall_app(query,consumer=lambda w,r:received.append(w))
            async with app.router.lifespan_context(app):
                _,result=await self.send(app,self.body('实际 Recall 提案入口；不传资料目录'))
            self.assertEqual(result['data']['turn']['status'],'completed',result)
            wire=received[0]
            self.assertEqual([c['source'][1] for c in wire['candidates']],[expected['id']])
            self.assertFalse(wire['partial'])
            events=RecallRepository(self.c).events(wire['ref'])
            self.assertEqual(len(events),2)
            saved=RecallRepository(self.c).read(wire['ref'])
            self.assertEqual(BudgetRepository(self.c).read(saved['chain'])['initial_cap'],[4,100000,10000])
            print('RECALL_193_REAL_HOME='+json.dumps(dict(query=query.value(),work=events[-1]['body']['work'],
                wire_bytes=len(recall.canonical(wire).encode()),dispatches=2,found=wire['candidates'][0]['source']),ensure_ascii=False),flush=True)
        self.assertEqual(self.c.execute('SELECT COUNT(*) FROM mind_memory_versions').fetchone()[0],193)
        RecallRepository(self.c).audit_recovery_state()

    async def test_real_process_r0_r1_r2_exit_same_request_unknown_not_refunded(self):
        original=self.path
        for phase in ('recall_accepted','recall_handed_off','recall_supplied'):
            with self.subTest(phase=phase):
                self.path=original.parent/(phase+'.sqlite3'); initialize_database(self.path)
                body=self.body('真实退出的合成输入')
                result=await asyncio.to_thread(subprocess.run,[sys.executable,'-B','-m','tests.recall_process_support',
                    str(self.path),phase,json.dumps(body)],capture_output=True,timeout=45)
                self.assertEqual(result.returncode,23,result.stderr.decode(errors='replace'))
                with closing(connect_existing_database(self.path)) as c:
                    owner=RecallRepository(c); identity=c.execute('SELECT id FROM mind_recall_requests').fetchone()[0]
                    before=owner.read(identity); old_events=owner.events(identity)
                    held=BudgetRepository(c).read(old_events[0]['body']['reservation']) if old_events else None
                    app=self.recall_app(recall.RecallQuery(phrase='new proposal must not replace accepted query'))
                    async with app.router.lifespan_context(app):
                        status,reply=await request(app,'POST',f"/api/sessions/{DEFAULT_SESSION_ID}/turns/{body['client_turn_id']}/retry",{'expected_attempt_no':1})
                    self.assertEqual(status,200,reply)
                    self.assertEqual(reply['data']['turn']['status'],'completed',reply)
                    self.assertEqual(self.adapter.calls,0)
                    self.assertEqual(owner.read(identity),before)
                    self.assertEqual(c.execute('SELECT COUNT(*) FROM mind_scenes').fetchone()[0],1)
                    self.assertEqual(c.execute("SELECT COUNT(*) FROM mind_budget_heads WHERE json_extract(data_json,'$.kind')='chain'").fetchone()[0],1)
                    if phase=='recall_handed_off':
                        self.assertEqual(BudgetRepository(c).read(held['id']),held)
                        self.assertEqual(len([e for e in owner.events(identity) if e['stage']=='started']),2)
                    elif phase=='recall_supplied':
                        self.assertEqual(owner.events(identity),old_events)
                    owner.audit_recovery_state()
                    self.assertEqual(inspect_effects(c,SceneId(uuid.UUID(before['scene']))).stage,'completed')
        self.path=original

    async def test_off_shadow_blocked_after_local_handoff_preserve_hold_no_supply_or_late_writes(self):
        for mode,admitted in (('off',True),('shadow',True),('active',False)):
            await asyncio.sleep(1.05)
            entered,release=Event(),Event(); failures=[]; received=[]
            def hook(phase):
                if phase=='recall_handed_off':
                    entered.set()
                    if not release.wait(15):
                        failures.append('barrier timeout'); raise AssertionError('barrier timeout')
            old=self.recall_app(recall.RecallQuery(phrase='不存在'),hook=hook,consumer=lambda w,r:received.append(w))
            async with old.router.lifespan_context(old):
                task=asyncio.create_task(self.send(old,self.body('模式竞争')))
                try:
                    self.assertTrue(await asyncio.to_thread(entered.wait,10))
                    row=self.c.execute(
                        'SELECT request_id,data_json FROM mind_recall_events ORDER BY json_extract(data_json,\'$.body.at\') DESC LIMIT 1').fetchone()
                    started=json.loads(row['data_json']); reservation=BudgetRepository(self.c).read(started['body']['reservation'])
                    new=self.recall_app(None,mode=mode,accepted=admitted)
                    async with new.router.lifespan_context(new):
                        count=self.c.execute('SELECT COUNT(*) FROM mind_budget_events').fetchone()[0]
                        release.set(); _,reply=await asyncio.wait_for(task,15)
                        self.assertEqual(failures,[])
                        self.assertNotEqual(reply['data']['turn']['status'],'completed')
                        self.assertEqual(self.c.execute('SELECT COUNT(*) FROM mind_budget_events').fetchone()[0],count)
                        self.assertEqual(BudgetRepository(self.c).read(reservation['id']),reservation)
                        self.assertEqual(received,[])
                        self.assertEqual(len(RecallRepository(self.c).events(started['request'])),1)
                finally:
                    release.set(); await asyncio.wait_for(task,15)
