"""Real API/owners with a bounded protocol responder, not model quality evidence."""
import json
import unittest

from app.whole_mind.formation_runtime import FormationAdapter, FormationComposition
from app.whole_mind.scene_runtime import SceneComposition
from app.whole_mind.formation_repository import FormationRepository
from app.whole_mind.memory_repository import MemoryRepository
from app.whole_mind.scene import SceneId
from app.whole_mind.budget import canonical
from app.whole_mind import formation
from tests import test_scene_dispatch as fixture
from app.whole_mind.scene_repository import SceneRepository
from app.whole_mind.formation_ingress import FormationIngress
from app.whole_mind.formation_work import FormationWork, FormationWorkRepository
from app.whole_mind.identity import SubjectIdentityRepository
from app.whole_mind.source_lineage import EvidenceVersionPin
from app.whole_mind.raw_evidence_repository import RawEvidenceRepository
from app.whole_mind.raw_evidence import RawEvidenceId
from app.whole_mind.reply_source import ReplyReference


class PacketResponder:
    """Deliberately controlled policy: transforms the actual request in this test.

    Its finite choices prove transport/authority/selection, not autonomous
    psychological recognition or a real model's ability to choose good memories.
    """
    max_output_bytes=900

    def __init__(self,choice='create',select=0,interpretation='semantic-content'):
        self.choice,self.select,self.interpretation=choice,select,interpretation
        self.requests=[]

    def respond(self,wire,limit):
        body=json.loads(wire)
        self.requests.append(body)
        if body['kind']=='memory_continuation':
            from app.whole_mind import formation_continuation
            request=body['memory_input'];target=request['review'];operation=request['operation']
            value=dict(contract=formation_continuation.OUTPUT,interpretation=self.interpretation,
                reply=[dict(role='silas',type='text',content='受控精确操作结果。',metadata={})],speech='ordinary',
                reply_basis='operation' if operation=='retire-deferred' else 'memory',
                effects=[dict(type='memory-operation-v1',operation=operation,target=target['identity'],expected=target['version'],
                    content=None if operation=='retire-deferred' else (request['owner_inputs'][0]['record']['content']
                        if request['owner_inputs'] else request['messages'][0]['content']),
                    occurred_at_ms=None,premises=[dict(index=0,role='causal_history' if self.interpretation=='expression-only' else 'semantic_content')],
                    excluded=[0] if operation=='revise' else [])])
            raw=canonical(value).encode()
            if len(raw)>min(limit,self.max_output_bytes): raise ValueError('Controlled output too large')
            return raw
        inputs=body['formation_input']['sources']
        reply=[] if body['kind']=='formation_review' else [dict(role='silas',type='text',content='收到这次材料。',metadata={})]
        value=dict(contract=formation.OUTPUT,reply=reply,effects=[],reply_basis='independent',speech='ordinary',
                   recognition=dict(choice=self.choice,interpretation=self.interpretation))
        if self.choice in ('create','defer'):
            source=inputs[self.select]
            # Exact adopted text, not an evergreen prefilled test candidate.
            value['effects']=[dict(type='formation-memory-operation-v1',operation=self.choice,target=None,expected=None,
                content=source['slice']['content'],occurred_at_ms=None,premises=[dict(index=self.select,role=source['role'])],
                excluded=[n for n in range(len(inputs)) if n!=self.select])]
            value['reply_basis']='memory' if self.choice=='create' else 'operation'
        raw=canonical(value).encode()
        if len(raw)>min(limit,self.max_output_bytes):
            raise ValueError('Controlled responder refuses unsupported output shape without clipping')
        return raw


class FormationRuntimeTests(unittest.IsolatedAsyncioTestCase):
    setUp=fixture.SceneDispatchTests.setUp
    body=fixture.SceneDispatchTests.body
    send=fixture.SceneDispatchTests.send

    def app(self,responder=None,**kwargs):
        self.responder=responder or PacketResponder()
        self.adapter=FormationAdapter(self.responder)
        self.formation=FormationComposition(lambda c,s,op,target:True,lambda c,g:True,enabled=True)
        self.scene=SceneComposition(enabled=True,formation=self.formation)
        return fixture.SceneDispatchTests.app(self,adapter=self.adapter,scene=self.scene,**kwargs)

    async def test_actual_same_call_packet_selection_and_memory_commit(self):
        app=self.app()
        async with app.router.lifespan_context(app):
            _,result=await self.send(app,self.body('无情绪、无评分的普通雨声。'))
        self.assertEqual(result['data']['turn']['status'],'completed',result)
        self.assertEqual((self.adapter.calls,self.provider.calls),(1,0))
        self.assertEqual(self.responder.requests[0]['formation_input']['sources'][0]['slice']['content'],'无情绪、无评分的普通雨声。')
        self.assertEqual(MemoryRepository(self.c).audit_recovery_state(),(1,1,0,0,0,1))
        self.assertEqual(FormationRepository(self.c).audit_recovery_state(),(1,1))
        self.assertEqual(self.c.execute('SELECT COUNT(*) FROM mind_decisions').fetchone()[0],0)
        SceneRepository(self.c).audit_recovery_state()

    async def test_no_proposal_is_durable_without_fake_memory_or_commit(self):
        app=self.app(PacketResponder('no_proposal'))
        async with app.router.lifespan_context(app):
            body=self.body('主体本轮没有提议。')
            _,result=await self.send(app,body)
            _,replay=await self.send(app,body)
        self.assertEqual(result['data']['turn']['status'],'completed',result)
        self.assertEqual(replay['data']['turn']['status'],'completed',replay)
        self.assertEqual(self.adapter.calls,1)
        self.assertEqual(FormationRepository(self.c).audit_recovery_state(),(1,1))
        for table in ('mind_memory_versions','mind_memory_candidates','mind_subjective_commits','mind_decisions'):
            self.assertEqual(self.c.execute(f'SELECT COUNT(*) FROM {table}').fetchone()[0],0,table)
        SceneRepository(self.c).audit_recovery_state()

    def work(self,include_reply=True):
        subject=SubjectIdentityRepository(self.c).resolve_silas().id
        evidence=self.c.execute('SELECT id FROM mind_raw_evidence ORDER BY id').fetchall()
        sources=[EvidenceVersionPin.of(RawEvidenceRepository(self.c).get_by_id(RawEvidenceId.from_database(r[0]))) for r in evidence]
        if include_reply:
            row=self.c.execute("SELECT turn_id,id,version FROM messages WHERE role='silas' ORDER BY created_at_ms LIMIT 1").fetchone()
            sources.append(ReplyReference(*row))
        return FormationWork(subject,tuple(sources))

    async def test_both_sides_neutral_work_silent_partial_recognition_and_replay(self):
        app=self.app(PacketResponder('no_proposal'))
        self.formation.work_authority=lambda c,w:True
        self.formation.review_authority=lambda c,o:True
        async with app.router.lifespan_context(app):
            _,home=await self.send(app,self.body('门口下着小雨。'))
            self.assertEqual(home['data']['turn']['status'],'completed',home)
            ingress=FormationIngress(app)
            calls=self.adapter.calls
            material=ingress.process_page(self.work())
            again=ingress.process_page(self.work())
            self.assertEqual(material,again)
            self.assertEqual(self.adapter.calls,calls)
            self.responder.choice='create';self.responder.select=1;self.responder.interpretation='expression-only'
            result=ingress.run(material['opportunity'])
            replay=ingress.run(material['opportunity'])
            self.assertEqual(result['phase'],'accepted')
            self.assertTrue(replay['replayed'])
            self.assertEqual(self.adapter.calls,calls+1)
        packet=self.responder.requests[-1]['formation_input']
        self.assertEqual([s['slice']['role'] for s in packet['sources']],['mori','silas'])
        self.assertEqual(result['result']['output']['effects'][0]['excluded'],[0])
        self.assertEqual(self.c.execute("SELECT COUNT(*) FROM turns").fetchone()[0],1)
        self.assertEqual(self.c.execute("SELECT COUNT(*) FROM messages WHERE role='silas'").fetchone()[0],1)
        self.assertEqual(FormationWorkRepository(self.c).audit_recovery_state(),(1,1,1))
        SceneRepository(self.c).audit_recovery_state()

    async def test_decline_stays_processing_not_candidate_or_hidden_commit(self):
        app=self.app(PacketResponder('no_proposal'))
        self.formation.work_authority=lambda c,w:True
        self.formation.review_authority=lambda c,o:True
        async with app.router.lifespan_context(app):
            await self.send(app,self.body('普通材料'))
            ingress=FormationIngress(app)
            page=ingress.process_page(self.work())
            self.responder.choice='decline'
            result=ingress.run(page['opportunity'])
            again=ingress.process_page(self.work())
            self.assertEqual(page['opportunity'],again['opportunity'])
            self.assertTrue(ingress.run(again['opportunity'])['replayed'])
        self.assertEqual(result['result']['operation_status'],'not_proposed')
        self.assertEqual(self.c.execute('SELECT COUNT(*) FROM mind_subjective_commits').fetchone()[0],0)
        self.assertEqual(self.c.execute('SELECT COUNT(*) FROM mind_memory_candidates').fetchone()[0],0)
        SceneRepository(self.c).audit_recovery_state()

    async def test_optional_rejected_memory_keeps_independent_reply_without_false_confirmation(self):
        class Independent(PacketResponder):
            def respond(inner,wire,limit):
                value=json.loads(super().respond(wire,limit));value['reply_basis']='independent'
                return canonical(value).encode()
        app=self.app(Independent())
        self.formation.memory.authorize=lambda c,s,op,t:op!='create'
        async with app.router.lifespan_context(app):
            _,result=await self.send(app,self.body())
        self.assertEqual(result['data']['turn']['status'],'completed',result)
        row=self.c.execute('SELECT data_json FROM mind_formation_results').fetchone()
        receipt=json.loads(row[0])
        self.assertEqual(receipt['operation_status'],'rejected')
        self.assertEqual(receipt['output']['recognition']['choice'],'create')
        self.assertEqual(self.c.execute('SELECT COUNT(*) FROM mind_subjective_commits').fetchone()[0],0)
        SceneRepository(self.c).audit_recovery_state()

    async def test_scope_denied_neutral_work_has_zero_material_effect(self):
        app=self.app(PacketResponder('no_proposal'))
        async with app.router.lifespan_context(app):
            await self.send(app,self.body())
            before=self.c.execute('SELECT COUNT(*) FROM mind_formation_materials').fetchone()[0]
            with self.assertRaises(Exception): FormationIngress(app).process_page(self.work())
        self.assertEqual(self.c.execute('SELECT COUNT(*) FROM mind_formation_work').fetchone()[0],0)
        self.assertEqual(self.c.execute('SELECT COUNT(*) FROM mind_formation_materials').fetchone()[0],before)

    async def test_deferred_candidate_exact_adoption_preserves_original_budget_root(self):
        app=self.app(PacketResponder('defer'))
        self.formation.memory.continuation_authority=lambda c,r:True
        async with app.router.lifespan_context(app):
            _,reply=await self.send(app,self.body('普通经历允许直接延后。'))
            self.assertEqual(reply['data']['turn']['status'],'completed',reply)
            row=self.c.execute('SELECT data_json FROM mind_memory_candidates').fetchone()
            candidate=json.loads(row[0]);pin=MemoryRepository.pin(candidate)
            from app.whole_mind.memory_input import MemoryContinuation
            request=MemoryContinuation(pin.subject,pin,'adopt',(pin,))
            result=FormationIngress(app).continue_target(request)
            replay=FormationIngress(app).continue_target(request)
            self.assertEqual(result['phase'],'accepted')
            self.assertTrue(replay['replayed'])
        self.assertEqual(self.adapter.calls,2)
        chains=[json.loads(r[0]) for r in self.c.execute("SELECT data_json FROM mind_budget_heads WHERE json_extract(data_json,'$.kind')='chain'")]
        self.assertEqual(len(chains),2)
        self.assertEqual({v['root'] for v in chains},{candidate['origin_chain']})
        self.assertEqual(MemoryRepository(self.c).audit_recovery_state(),(1,1,1,2,1,2))
        SceneRepository(self.c).audit_recovery_state()
