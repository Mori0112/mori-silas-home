"""Real Home -> G0/query -> same-chain search -> G1 -> accepted reply."""
import asyncio
import json
import unittest
from unittest.mock import patch

from app.whole_mind.context_runtime import ContextAdapter, ContextComposition, direct_reply, OUTPUT
from app.whole_mind.recall_runtime import RecallComposition
from app.whole_mind.recall import RecallQuery
from app.whole_mind.scene_runtime import SceneComposition
from app.whole_mind.scene import canonical
from app.whole_mind.budget_dispatch import ControlledFixedAdapter
from app.whole_mind.recall_repository import RecallRepository
from app.whole_mind.context_repository import ContextRepository
from app.whole_mind.budget_repository import BudgetRepository
from tests import test_memory_core as memory_fixture
from tests import test_scene_dispatch as fixture


class TwoPhaseAdapter(ContextAdapter):
    def __init__(self,query):
        super().__init__(dict(contract=OUTPUT,branch='recall_proposal',query=query.value()))
        self.proposal=self.output
        self.answer=canonical(direct_reply('根据这次真正收到的片段作受控回答。')).encode()

    def prepare(self,context,kind,policy):
        self.output=self.proposal if kind=='g0' else self.answer
        return super().prepare(context,kind,policy)

    def dispatch(self,request):
        body=json.loads(request.wire)
        if body['kind']=='g1':
            assert body['recall']['candidates'], 'G1 never saw supplied content'
            assert '雨' in body['recall']['candidates'][0]['body'][1]
        return super().dispatch(request)


class ContextSearchTests(unittest.IsolatedAsyncioTestCase):
    setUp=fixture.SceneDispatchTests.setUp
    body=fixture.SceneDispatchTests.body
    send=fixture.SceneDispatchTests.send

    async def seed(self):
        app=memory_fixture.MemoryCoreTests.app(self)
        async with app.router.lifespan_context(app):
            _,result=await self.send(app,self.body('那次雨的实际来源。'))
        self.assertEqual(result['data']['turn']['status'],'completed',result)
        self.seed_result=result['data']
        await asyncio.sleep(1.05)

    def app(self,*,query=None,hook=None):
        self.adapter=TwoPhaseAdapter(query or RecallQuery(phrase='雨'))
        self.context=ContextComposition(lambda *args:True,enabled=True)
        self.context.recent_disclosure=True
        self.recall=RecallComposition(lambda *args:True,enabled=True)
        self.scene=SceneComposition(enabled=True,context=self.context,recall=self.recall,phase_hook=hook)
        return fixture.SceneDispatchTests.app(self,adapter=self.adapter,scene=self.scene)

    async def execute(self,app,text):
        # Keep original exceptions visible; Home deliberately converts them to
        # recovery-required, which must not hide the first-path diagnosis.
        from app.whole_mind.context_runtime import run_context
        def observed(*args):
            try: return run_context(*args)
            except Exception as error:
                import traceback
                traceback.print_exc()
                raise
        with patch('app.whole_mind.context_runtime.run_context',side_effect=observed):
            async with app.router.lifespan_context(app):
                return await self.send(app,self.body(text))

    async def test_search_result_reaches_real_g1_and_same_home_acceptance(self):
        await self.seed()
        app=self.app()
        _,result=await self.execute(app,'请查雨，再根据结果回答。')
        self.assertEqual(result['data']['turn']['status'],'completed',result)
        self.assertEqual((self.adapter.calls,self.provider.calls),(2,0))
        self.assertEqual([w['kind'] for w in self.adapter.received],['g0','g1'])
        request=RecallRepository(self.c).read(self.c.execute('SELECT id FROM mind_recall_requests').fetchone()[0])
        self.assertEqual(request['contract'],'context-recall-acceptance-v1')
        self.assertNotIn('reply',request['output'])
        events=RecallRepository(self.c).events(request['id'])
        self.assertEqual([v['stage'] for v in events],['started','supplied'])
        calls=[ContextRepository(self.c).call(request['scene'],p) for p in ('g0','g1')]
        self.assertEqual(calls[0]['refs'],calls[1]['refs'])
        self.assertEqual(calls[1]['recall']['event'],events[1]['id'])
        reservations=[BudgetRepository(self.c).read(v['reservation']) for v in calls]
        reservations.append(BudgetRepository(self.c).read(events[1]['body']['reservation']))
        self.assertEqual({r['binding']['chain'] for r in reservations},{request['chain']})
        self.assertTrue(all(r['state']=='settled' for r in reservations))
        self.assertEqual(BudgetRepository(self.c).read(request['chain'])['initial_cap'],[4,100000,10000])
        self.assertEqual(self.c.execute('SELECT count(*) FROM mind_memory_versions').fetchone()[0],1)
        self.assertEqual(self.c.execute('SELECT count(*) FROM mind_subjective_commits').fetchone()[0],1)
        RecallRepository(self.c).audit_recovery_state()
        print('G0_S0_G1='+json.dumps(dict(phases=[w['kind'] for w in self.adapter.received],
            bytes=[len(canonical(w).encode()) for w in self.adapter.received],
            actual_calls=len(reservations),cap=[4,100000,10000],home=result['data']['turn']['status'])),flush=True)

    async def test_recall_source_withdrawal_after_supply_blocks_g1_keeps_consumption(self):
        await self.seed()
        from app.db.connection import connect_existing_database
        from app.db.repositories import MessageRepository
        from contextlib import closing
        root=self.seed_result['mori_messages'][0]['id']
        def hook(phase):
            if phase=='context_before_g1':
                with closing(connect_existing_database(self.path)) as other:
                    MessageRepository(other).soft_delete(root)
        app=self.app(hook=hook)
        _,result=await self.execute(app,'请找旧雨')
        self.assertEqual(result['data']['turn']['status'],'failed')
        self.assertEqual((self.adapter.calls,self.provider.calls),(1,0))
        self.assertFalse(result['data']['silas_messages'])
        request=RecallRepository(self.c).read(self.c.execute('SELECT id FROM mind_recall_requests').fetchone()[0])
        events=RecallRepository(self.c).events(request['id'])
        self.assertEqual(len(events),2)
        self.assertEqual(BudgetRepository(self.c).read(events[-1]['body']['reservation'])['state'],'settled')
        self.assertEqual(self.c.execute("SELECT count(*) FROM mind_context_calls WHERE phase='g1'").fetchone()[0],0)

    async def test_indirect_recall_influence_blocks_later_expression_not_clean_input(self):
        await self.seed()
        app=self.app()
        _,first=await self.execute(app,'这次搜索')
        self.assertEqual(first['data']['turn']['status'],'completed',first)
        reply=first['data']['silas_messages'][0]['id']
        root=self.seed_result['mori_messages'][0]['id']
        from app.whole_mind.recent_disclosure import DisclosureRepository,DisclosureChange
        from app.whole_mind.identity import CANONICAL_SILAS_SUBJECT_ID
        import uuid
        change=DisclosureChange(str(uuid.uuid4()),CANONICAL_SILAS_SUBJECT_ID.to_database(),root,0)
        DisclosureRepository(self.c,lambda c,r:r==change).restrict(change)
        await asyncio.sleep(1.05)
        app=self.app();self.adapter=ContextAdapter()
        app=fixture.SceneDispatchTests.app(self,adapter=self.adapter,scene=self.scene)
        _,later=await self.execute(app,'新的干净输入')
        self.assertEqual(later['data']['turn']['status'],'completed',later)
        actual=[m['id'] for m in self.adapter.received[0]['messages']]
        self.assertNotIn(root,actual);self.assertNotIn(reply,actual)
        self.assertEqual(actual,[later['data']['mori_messages'][0]['id']])
        self.assertEqual((self.adapter.calls,self.provider.calls),(1,0))

    async def test_preexisting_disclosure_restriction_does_not_supply_search_body(self):
        await self.seed()
        from app.whole_mind.recent_disclosure import DisclosureRepository,DisclosureChange
        from app.whole_mind.identity import CANONICAL_SILAS_SUBJECT_ID
        import uuid
        root=self.seed_result['mori_messages'][0]['id']
        change=DisclosureChange(str(uuid.uuid4()),CANONICAL_SILAS_SUBJECT_ID.to_database(),root,0)
        DisclosureRepository(self.c,lambda c,r:r==change).restrict(change)
        _,result=await self.execute(self.app(),'搜索已不可披露的雨')
        self.assertEqual(result['data']['turn']['status'],'failed')
        self.assertEqual((self.adapter.calls,self.provider.calls),(1,0))
        self.assertEqual(self.c.execute("SELECT count(*) FROM mind_recall_events WHERE stage='supplied'").fetchone()[0],0)
        self.assertFalse(result['data']['silas_messages'])

    async def test_completed_g1_has_independent_scene_readback(self):
        await self.seed()
        _,result=await self.execute(self.app(),'读取完整搜索回答的独立落点')
        self.assertEqual(result['data']['turn']['status'],'completed',result)
        from app.whole_mind.scene_recovery import inspect_effects
        from app.whole_mind.scene import SceneId
        import uuid
        request=RecallRepository(self.c).read(self.c.execute('SELECT id FROM mind_recall_requests').fetchone()[0])
        report=inspect_effects(self.c,SceneId(uuid.UUID(request['scene'])))
        self.assertEqual(report.stage,'completed')
        observations={o.owner:o for o in report.observations}
        self.assertEqual(len(observations['context_calls'].references),2)
        self.assertEqual(len(observations['recall_pages'].references),2)
        self.assertEqual(len(observations['budget'].references),4) # original chain plus G0/S0/G1

    async def test_accepted_query_before_search_resumes_without_second_g0(self):
        await self.seed()
        def hook(phase):
            if phase=='context_query_accepted': raise RuntimeError('deterministic post-acceptance exit boundary')
        app=self.app(hook=hook);body=self.body('只继续已经接受的查询')
        from tests.asgi import request as http
        from app.db.repositories import DEFAULT_SESSION_ID
        async with app.router.lifespan_context(app):
            _,first=await self.send(app,body)
            self.assertEqual(first['data']['turn']['status'],'failed')
            self.assertEqual(self.adapter.calls,1)
            accepted=RecallRepository(self.c).read(self.c.execute('SELECT id FROM mind_recall_requests').fetchone()[0])
            self.scene.phase_hook=lambda p:None
            _,second=await http(app,'POST',f"/api/sessions/{DEFAULT_SESSION_ID}/turns/{body['client_turn_id']}/retry",
                                {'expected_attempt_no':1})
        self.assertIsNotNone(second['data'],second)
        self.assertEqual(second['data']['turn']['status'],'completed',second)
        self.assertEqual([w['kind'] for w in self.adapter.received],['g0','g1'])
        self.assertEqual(RecallRepository(self.c).read(accepted['id']),accepted)
        self.assertEqual(self.provider.calls,0)

    async def test_search_handoff_unknown_does_not_authorize_blind_retry(self):
        await self.seed()
        def hook(phase):
            if phase=='recall_handed_off': raise RuntimeError('deterministic unknown local consumption')
        app=self.app(hook=hook);body=self.body('未核实的搜索交接')
        from app.whole_mind.scene_recovery import inspect_effects
        from app.whole_mind.scene import SceneId
        import uuid
        async with app.router.lifespan_context(app):
            _,first=await self.send(app,body)
        self.assertEqual(first['data']['turn']['status'],'failed')
        accepted=RecallRepository(self.c).read(self.c.execute('SELECT id FROM mind_recall_requests').fetchone()[0])
        report=inspect_effects(self.c,SceneId(uuid.UUID(accepted['scene'])))
        self.assertEqual(report.stage,'unknown')
        self.assertEqual(self.adapter.calls,1)
