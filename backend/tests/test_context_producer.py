"""Context accepted replies keep actual input ancestry in installed consumers."""
import asyncio
import uuid
import unittest
from dataclasses import replace

from app.whole_mind.context_runtime import ContextAdapter
from app.whole_mind.identity import CANONICAL_SILAS_SUBJECT_ID as SUBJECT
from app.whole_mind.dependency import ReplyExpressionPin,DependencyInput
from app.whole_mind.source_lineage import EvidenceUsePurpose as Purpose
from app.whole_mind.reply_source import ReplySourceRepository
from app.db.repositories import MessageRepository
from tests import test_context_search as search_fixture
from tests import test_reply_source as reply_fixture
from tests import test_formation_lineage as lineage_fixture
from tests import test_scene_dispatch as fixture


class ContextProducerTests(unittest.IsolatedAsyncioTestCase):
    setUp=search_fixture.ContextSearchTests.setUp
    body=search_fixture.ContextSearchTests.body
    send=search_fixture.ContextSearchTests.send
    seed=search_fixture.ContextSearchTests.seed
    app=search_fixture.ContextSearchTests.app
    execute=search_fixture.ContextSearchTests.execute
    reader=reply_fixture.ReplySourceTests.reader
    material=lineage_fixture.FormationLineageTests.material
    cause=lineage_fixture.FormationLineageTests.cause

    async def test_expression_memory_in_g1_remains_historical_not_a_fact(self):
        from app.whole_mind.context_runtime import direct_reply
        from app.whole_mind.formation_ingress import FormationIngress
        from tests import test_formation_runtime as formation_fixture
        self.app();self.adapter=ContextAdapter(direct_reply('雨的一次表达。'))
        app=fixture.SceneDispatchTests.app(self,adapter=self.adapter,scene=self.scene)
        _,first=await self.execute(app,'当时下雨的话题')
        self.assertEqual(first['data']['turn']['status'],'completed',first)
        formation_app=formation_fixture.FormationRuntimeTests.app(self,formation_fixture.PacketResponder('no_proposal'))
        self.formation.work_authority=lambda c,w:True
        self.formation.review_authority=lambda c,o:True
        async with formation_app.router.lifespan_context(formation_app):
            ingress=FormationIngress(formation_app)
            page=ingress.process_page(formation_fixture.FormationRuntimeTests.work(self))
            self.responder.choice='create';self.responder.select=1;self.responder.interpretation='expression-only'
            result=ingress.run(page['opportunity'])
            self.assertEqual(result['phase'],'accepted',result)
        import json
        from app.whole_mind.recall import RecallQuery
        saved=json.loads(self.c.execute('SELECT data_json FROM mind_memory_versions').fetchone()[0])
        await asyncio.sleep(1.05)
        _,g1=await self.execute(self.app(query=RecallQuery(exact=saved['id'])),'找回这次表达再回答')
        self.assertEqual(g1['data']['turn']['status'],'completed',g1)
        identity=g1['data']['silas_messages'][0]['id']
        reader,pin=self.capture(identity)
        owner,result=self.material(reader,(DependencyInput(pin,Purpose.CAUSAL_HISTORY),),'expression-only')
        self.assertTrue(result.allowed,result)
        receipt,_,_=self.cause(owner,reader)
        self.assertTrue(receipt.admitted,receipt)
        self.assertEqual(receipt.receipt.roots,())
        semantic,newpin=self.capture(identity,True)
        denied,result=self.material(semantic,(DependencyInput(newpin,Purpose.SEMANTIC_CONTENT),))
        self.assertFalse(result.allowed,result)
        self.assertIsNone(denied.repository.read(denied.pin))

    def capture(self,identity,semantic=False):
        row=self.c.execute('SELECT * FROM messages WHERE id=?',(identity,)).fetchone()
        reader=self.reader(row,'semantic-reuse' if semantic else 'historical-expression')
        binding,=reader.capture(reader.scope)
        pin=ReplyExpressionPin(uuid.UUID(binding),SUBJECT,'semantic-reuse' if semantic else 'expression-occurrence')
        return reader,pin

    async def test_g0_previous_input_not_only_trigger_and_current_gate(self):
        self.app();self.adapter=ContextAdapter()
        app=fixture.SceneDispatchTests.app(self,adapter=self.adapter,scene=self.scene)
        async with app.router.lifespan_context(app):
            _,first=await self.send(app,self.body('早一轮实际影响'))
            self.assertEqual(first['data']['turn']['status'],'completed',first)
            await asyncio.sleep(1.05)
            _,second=await self.send(app,self.body('当前触发'))
        self.assertEqual(second['data']['turn']['status'],'completed',second)
        reader,pin=self.capture(second['data']['silas_messages'][0]['id'],True)
        value,_=ReplySourceRepository(self.c).read(str(pin.identity),SUBJECT)
        self.assertIsNone(value['producer']['manifest'])
        self.assertEqual(value['producer']['context']['contract'],'context-producer-v1')
        owner,result=self.material(reader,(DependencyInput(pin,Purpose.SEMANTIC_CONTENT),))
        self.assertTrue(result.allowed,result)
        receipt,_,_=self.cause(owner,reader)
        self.assertTrue(receipt.admitted,receipt)
        expected={first['data']['mori_messages'][0]['id'],second['data']['mori_messages'][0]['id']}
        self.assertEqual({p.source_ref.to_database() for p in receipt.receipt.roots},expected)
        MessageRepository(self.c).soft_delete(first['data']['mori_messages'][0]['id'])
        self.assertFalse(owner.gate.check(owner.operation,owner.pin).allowed)
        historical,oldpin=self.capture(second['data']['silas_messages'][0]['id'])
        occurrence,result=self.material(historical,(DependencyInput(oldpin,Purpose.CAUSAL_HISTORY),),'expression-only')
        self.assertTrue(result.allowed,result)
        history,_,_=self.cause(occurrence,historical)
        self.assertTrue(history.admitted,history)
        self.assertEqual(history.receipt.roots,())
        self.assertEqual(len(history.receipt.anchors[0]['known_roots']),2)

    async def test_g1_expression_reads_both_phases_and_recall_input(self):
        await self.seed()
        _,result=await self.execute(self.app(),'查雨并答复')
        self.assertEqual(result['data']['turn']['status'],'completed',result)
        reader,pin=self.capture(result['data']['silas_messages'][0]['id'])
        producer=ReplySourceRepository(self.c).read(str(pin.identity),SUBJECT)[0]['producer']
        self.assertEqual([p[0] for p in producer['context']['calls']],['g0','g1'])
        owner,decision=self.material(reader,(DependencyInput(pin,Purpose.CAUSAL_HISTORY),),'expression-only')
        self.assertTrue(decision.allowed,decision)
        receipt,_,_=self.cause(owner,reader)
        self.assertTrue(receipt.admitted,receipt)
        self.assertEqual(receipt.receipt.roots,())
        roots=receipt.receipt.anchors[0]['known_roots']
        self.assertEqual(len(roots),2) # seed in both G0 and Recall remains one cause
        ReplySourceRepository(self.c).audit_recovery_state()

    async def test_installed_chat_recall_reads_context_reply_not_raw_output(self):
        self.app();self.adapter=ContextAdapter()
        app=fixture.SceneDispatchTests.app(self,adapter=self.adapter,scene=self.scene)
        _,result=await self.execute(app,'来源接线')
        self.assertEqual(result['data']['turn']['status'],'completed',result)
        identity=result['data']['silas_messages'][0]['id']
        from app.whole_mind.recall import RecallQuery
        from app.whole_mind.recall_chat_sources import ChatReadView
        from app.whole_mind.recall_scan import SearchWork
        from app.db.repositories import DEFAULT_SESSION_ID
        from app.db.connection import immediate_transaction
        query=RecallQuery(source='accepted_silas_reply',reason='original_words',exact=identity)
        with immediate_transaction(self.c):
            view=ChatReadView(self.c,SUBJECT,DEFAULT_SESSION_ID,query,lambda:True,SearchWork(self.c))
            value,reason=view.read(identity,current=True)
        self.assertEqual(value['support']['kind'],'expression-occurrence-only')
        self.assertEqual(value['support']['producer'],'complete')
        self.assertEqual(self.provider.calls,0)
