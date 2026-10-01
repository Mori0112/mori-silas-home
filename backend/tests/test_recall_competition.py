"""Two actual SQLite connections race the same accepted Home Recall page."""
import asyncio
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from threading import Barrier
import unittest
import uuid
from unittest.mock import patch

from app.db.connection import connect_existing_database, immediate_transaction
from app.whole_mind import recall
from app.whole_mind.budget_dispatch import MeteredDispatcher
from app.whole_mind.budget_repository import BudgetRepository
from app.whole_mind.recall_runtime import RecallDispatcher, RecallExecution
from app.whole_mind.recall_repository import RecallRepository
from app.whole_mind.scene_repository import SceneRepository
from app.whole_mind.scene import SceneId
from app.whole_mind.identity import SubjectId
from tests import test_recall_runtime as fixture
from tests import test_memory_revision as revision


class RecallCompetitionTests(unittest.IsolatedAsyncioTestCase):
    setUp=fixture.RecallRuntimeTests.setUp
    app=fixture.RecallRuntimeTests.app
    body=fixture.RecallRuntimeTests.body
    send=fixture.RecallRuntimeTests.send
    seed=fixture.RecallRuntimeTests.seed
    recall_app=fixture.RecallRuntimeTests.recall_app
    evidence=revision.MemoryRevisionTests.evidence
    withdraw=revision.MemoryRevisionTests.withdraw
    seed_b=revision.MemoryRevisionTests.seed_b

    async def test_same_page_two_connections_only_one_handoff_and_supply(self):
        await self.seed(); barrier=Barrier(2); outcomes=[]
        def hook(phase):
            if phase=='recall_before_handoff':barrier.wait(timeout=10)
        def competing(e,request):
            def worker():
                with closing(connect_existing_database(self.path)) as c:
                    dispatcher=MeteredDispatcher(c,e.dispatcher.composition,lambda:e.access.guard(c))
                    other=RecallExecution(c,e.composition,dispatcher,e.access,home=e.home)
                    other.permit=e.permit; other.subjective_pins=e.subjective_pins
                    try:return ('supplied',RecallDispatcher(other).run(request,expected_attempt=0))
                    except Exception as error:return ('denied',str(error))
            with ThreadPoolExecutor(max_workers=2) as pool:
                first,second=pool.submit(worker),pool.submit(worker)
                outcomes.extend((first.result(timeout=20),second.result(timeout=20)))
        app=self.recall_app(recall.RecallQuery(phrase='雨'),hook=hook)
        with patch('app.whole_mind.recall_runtime.deliver',side_effect=competing):
            async with app.router.lifespan_context(app):
                _,result=await self.send(app,self.body())
        self.assertEqual(result['data']['turn']['status'],'completed',result)
        self.assertEqual(sorted(o[0] for o in outcomes),['denied','supplied'],outcomes)
        self.assertIn('Competing Recall page accepted',next(o[1] for o in outcomes if o[0]=='denied'))
        self.assertEqual(RecallRepository(self.c).audit_recovery_state(),(1,2))
        started=self.c.execute("SELECT data_json FROM mind_recall_events WHERE stage='started'").fetchall()
        self.assertEqual(len(started),1)
        BudgetRepository(self.c).audit_recovery_state()

    async def test_final_scene_fence_loss_blocks_supply_but_settles_known_work(self):
        await self.seed(); received=[]; changed=[]
        def hook(phase):
            if phase=='recall_scanned':
                with closing(connect_existing_database(self.path)) as c,immediate_transaction(c):
                    row=c.execute("SELECT r.scene_id FROM mind_recall_requests r JOIN mind_scenes s ON s.id=r.scene_id").fetchone()
                    scene=SceneId(uuid.UUID(row[0])); repo=SceneRepository(c)
                    state=repo.read(scene)
                    # Trusted recovery boundary revokes the old claim; the
                    # original worker must re-read it in the final transaction.
                    repo._append(state,scene,SubjectId.from_database(state['subject']),
                        'expire',dict(epoch=state['epoch']+1))
                    changed.append(scene)
        app=self.recall_app(recall.RecallQuery(phrase='雨'),hook=hook,consumer=lambda w,r:received.append(w))
        async with app.router.lifespan_context(app):
            _,result=await self.send(app,self.body())
        self.assertEqual(len(changed),1)
        self.assertNotEqual(result['data']['turn']['status'],'completed',result)
        self.assertEqual(received,[])
        owner=RecallRepository(self.c)
        identity=self.c.execute('SELECT id FROM mind_recall_requests').fetchone()[0]
        events=owner.events(identity);self.assertEqual(len(events),1)
        charge=BudgetRepository(self.c).read(events[0]['body']['reservation'])
        self.assertEqual(charge['state'],'settled')
        self.assertEqual(charge['usage'][0],1);self.assertEqual(charge['usage'][2],0)
        owner.audit_recovery_state()

    async def test_old_memory_historical_only_and_legal_new_version_not_poisoned(self):
        await revision.MemoryRevisionTests.test_invalid_a_revised_same_memory_with_b_history_kept(self)
        row=self.c.execute('SELECT id FROM mind_memory_heads').fetchone()
        counts=tuple(self.c.execute('SELECT COUNT(*) FROM '+t).fetchone()[0] for t in
            ('mind_memory_versions','mind_subjective_commits','mind_cause_receipts'))
        for version,purpose,found in ((1,'historical_only',1),(1,'current_use',0),(2,'current_use',1)):
            await asyncio.sleep(1.05); received=[]
            query=recall.RecallQuery(exact=row[0],exact_version=version,purpose=purpose)
            app=self.recall_app(query,consumer=lambda w,r:received.append(w))
            async with app.router.lifespan_context(app):
                _,result=await self.send(app,self.body('当前独立输入'))
            self.assertEqual(result['data']['turn']['status'],'completed',result)
            self.assertEqual(len(received[0]['candidates']),found,received)
        self.assertEqual(counts,tuple(self.c.execute('SELECT COUNT(*) FROM '+t).fetchone()[0] for t in
            ('mind_memory_versions','mind_subjective_commits','mind_cause_receipts')))
        RecallRepository(self.c).audit_recovery_state()
