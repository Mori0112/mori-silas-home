"""Finite real G0/S0/G1 capacity, ambiguity, refusal and zero fallback."""
import asyncio
import json
import unittest
from app.whole_mind.context_runtime import ContextAdapter
from app.whole_mind.recall import RecallQuery
from app.whole_mind.scene import canonical
from app.whole_mind.recall_repository import RecallRepository
from tests import test_context_search as search_fixture
from tests import test_memory_core as memory
from tests import test_scene_dispatch as fixture


class ContextSearchMatrixTests(unittest.IsolatedAsyncioTestCase):
    setUp=search_fixture.ContextSearchTests.setUp
    body=search_fixture.ContextSearchTests.body
    send=search_fixture.ContextSearchTests.send
    seed=search_fixture.ContextSearchTests.seed
    app=search_fixture.ContextSearchTests.app
    execute=search_fixture.ContextSearchTests.execute

    def flexible(self,query):
        self.app(query=query)
        class Flexible(search_fixture.TwoPhaseAdapter):
            def dispatch(self,request):return ContextAdapter.dispatch(self,request)
        self.adapter=Flexible(query)
        return fixture.SceneDispatchTests.app(self,adapter=self.adapter,scene=self.scene)

    async def test_ambiguity_partial_reaches_final_generator_without_second_ranking(self):
        for n in range(3):
            app=memory.MemoryCoreTests.app(self)
            async with app.router.lifespan_context(app):
                _,value=await self.send(app,self.body('独立雨的来源'+str(n)))
            self.assertEqual(value['data']['turn']['status'],'completed',value)
        await asyncio.sleep(1.05)
        _,result=await self.execute(self.app(),'有多条雨材料')
        self.assertEqual(result['data']['turn']['status'],'completed',result)
        final=self.adapter.received[-1];wire=final['recall']
        self.assertEqual(wire['ambiguity'],'unresolved')
        self.assertTrue(wire['partial']);self.assertGreater(wire['omitted'][0],0)
        self.assertEqual(len(wire['candidates'])+wire['omitted'][0],3)
        self.assertLessEqual(len(canonical(wire).encode()),1000)
        self.assertLessEqual(len(canonical(final).encode())+1000,10000)
        self.assertEqual((self.adapter.calls,self.provider.calls),(2,0))
        print('G1_AMBIGUOUS='+json.dumps(dict(bytes=len(canonical(final).encode()),omitted=wire['omitted'],
                                            ambiguity=wire['ambiguity'],partial=wire['partial'])),flush=True)

    async def test_empty_search_is_explicit_not_a_fabricated_memory(self):
        await self.seed()
        app=self.flexible(RecallQuery(phrase='没有存在的匹配词'))
        _,result=await self.execute(app,'这一次确实没有合格命中')
        self.assertEqual(result['data']['turn']['status'],'completed',result)
        wire=self.adapter.received[-1]['recall']
        self.assertEqual(wire['candidates'],[])
        self.assertEqual(wire['source'],'memory')
        self.assertEqual(self.c.execute('SELECT count(*) FROM mind_memory_versions').fetchone()[0],1)
        self.assertEqual((self.adapter.calls,self.provider.calls),(2,0))

    async def test_post_supply_scope_revocation_keeps_paid_search_no_g1(self):
        await self.seed()
        def hook(phase):
            if phase=='recall_supplied':self.recall.authorize=lambda *a:False
        _,result=await self.execute(self.app(hook=hook),'不能沿用先前许可')
        self.assertEqual(result['data']['turn']['status'],'failed',result)
        self.assertEqual((self.adapter.calls,self.provider.calls),(1,0))
        self.assertFalse(result['data']['silas_messages'])
        row=self.c.execute("SELECT data_json FROM mind_recall_events WHERE stage='supplied'").fetchone()
        self.assertIsNotNone(row)
        from app.whole_mind.budget_repository import BudgetRepository
        self.assertEqual(BudgetRepository(self.c).read(json.loads(row[0])['body']['reservation'])['state'],'settled')

    async def test_changed_final_g1_payload_rejected_before_dispatch(self):
        await self.seed()
        self.app()
        from app.whole_mind.budget_dispatch import FrozenRequest
        class Changed(search_fixture.TwoPhaseAdapter):
            def validate(self,request,policy):
                value=json.loads(request.wire)
                if value['kind']=='g1':
                    value['recall']['use']='changed-use'
                    object.__setattr__(request,'wire',canonical(value).encode())
                return super().validate(request,policy)
        self.adapter=Changed(RecallQuery(phrase='雨'))
        app=fixture.SceneDispatchTests.app(self,adapter=self.adapter,scene=self.scene)
        _,result=await self.execute(app,'不得换绑最终材料')
        self.assertEqual(result['data']['turn']['status'],'failed',result)
        self.assertEqual((self.adapter.calls,self.provider.calls),(1,0))
        self.assertFalse(result['data']['silas_messages'])
