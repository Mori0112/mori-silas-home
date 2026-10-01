"""Real Home -> Scene/query issuer -> Budget -> owner -> typed handoff."""
import asyncio
import time
import json
import unittest
import uuid
from contextlib import closing

from app.whole_mind import recall
from app.whole_mind.recall_runtime import RecallAdapter, RecallComposition
from app.whole_mind.recall_repository import RecallRepository
from app.whole_mind.scene_runtime import SceneComposition
from app.whole_mind.budget_repository import BudgetRepository
from app.whole_mind.scene import SceneId
from app.whole_mind.identity import CANONICAL_SILAS_SUBJECT_ID as SUBJECT
from app.whole_mind.raw_evidence_repository import RawEvidenceRepository
from app.whole_mind.raw_evidence import RawEvidenceId
from app.whole_mind.source_lineage import EvidenceVersionPin
from app.whole_mind.recall_ingress import RecallInvocation
from app.db.repositories import MessageRepository, DEFAULT_SESSION_ID
from app.db.connection import connect_existing_database
from tests.asgi import request as http_request
from tests import test_memory_core as fixture
from tests import test_scene_dispatch as scene_fixture


def proposal(query):
    return dict(contract=recall.OUTPUT,reply=[dict(role='silas',type='text',content='受控独立回复。',metadata={})],
                query=query.value() if query else None,reply_basis='independent',speech='ordinary')


class RecallRuntimeTests(unittest.IsolatedAsyncioTestCase):
    setUp=fixture.MemoryCoreTests.setUp
    app=fixture.MemoryCoreTests.app
    body=fixture.MemoryCoreTests.body
    send=fixture.MemoryCoreTests.send

    async def seed(self):
        app=self.app()
        async with app.router.lifespan_context(app):
            _,result=await self.send(app,self.body())
            self.assertEqual(result['data']['turn']['status'],'completed',result)
        await asyncio.sleep(1.05)

    def recall_app(self,query,*,consumer=None,authorize=None,hook=None,sources=('memory',),**kwargs):
        self.adapter=RecallAdapter(proposal(query))
        self.recall=RecallComposition(authorize or (lambda c,s,scene,op,q:True),enabled=True,handoff=consumer,sources=sources)
        self.scene=SceneComposition(enabled=True,recall=self.recall,phase_hook=hook)
        return scene_fixture.SceneDispatchTests.app(self,adapter=self.adapter,scene=self.scene,**kwargs)

    async def test_real_query_search_and_metered_context_reference_fit_original_chain(self):
        await self.seed()
        received=[]; parts=[]; errors=[]
        def consume(wire,resolve):
            received.append(wire)
            try:
                offset=0
                for _ in range(2):
                    part=resolve(dict(page=0,section='context',candidate=None,offset=offset))
                    parts.append(part)
                    offset=part['next']
                    if offset is None: break
            except Exception as error:
                errors.append(repr(error))
                raise
        app=self.recall_app(recall.RecallQuery(phrase='看了一小会儿雨'),consumer=consume)
        async with app.router.lifespan_context(app):
            _,result=await self.send(app,self.body('请找原来的雨。'))
        self.assertEqual(errors,[])
        self.assertEqual(result['data']['turn']['status'],'completed',result)
        self.assertEqual(len(received),1)
        self.assertEqual(len(received[0]['candidates']),1)
        self.assertEqual(self.adapter.calls,1)  # search never calls the responder again
        self.assertEqual(self.provider.calls,0)
        self.assertIsNone(parts[-1]['next'],'Shared metadata is still unusable within original chain')
        context=json.loads(''.join(p['data'] for p in parts))
        self.assertEqual(context['query']['phrase'],'看了一小会儿雨')
        self.assertEqual(context['scope']['source'],'memory')
        self.assertIn('accepted_silas_reply',context['not_searched'])
        saved=RecallRepository(self.c).read(received[0]['ref'])
        events=RecallRepository(self.c).events(saved['id'])
        self.assertEqual(len([v for v in events if v['stage']=='started']),1+len(parts))
        for event in events:
            self.assertNotIn('今天一起看了一小会儿雨。',json.dumps(event,ensure_ascii=False))
        chain=BudgetRepository(self.c).read(saved['chain'])
        print('F2_3_REAL_RECALL_HANDOFF='+json.dumps(dict(reference=saved['id'],context_bytes=parts[-1]['total'],
            resolver_calls=len(parts),wire_bytes=len(recall.canonical(received[0]).encode()),chain=chain),ensure_ascii=False),flush=True)
        self.assertEqual(self.c.execute('SELECT COUNT(*) FROM mind_memory_versions').fetchone()[0],1)
        self.assertEqual(self.c.execute('SELECT COUNT(*) FROM mind_subjective_commits').fetchone()[0],1)
        BudgetRepository(self.c).audit_recovery_state()
        self.assertEqual(RecallRepository(self.c).audit_recovery_state(),(1,len(events)))

    async def test_zero_proposal_and_rejected_issuer_do_not_read_or_supply(self):
        received=[]
        app=self.recall_app(None,consumer=lambda *v:received.append(v))
        async with app.router.lifespan_context(app):
            _,result=await self.send(app,self.body())
        self.assertEqual(result['data']['turn']['status'],'completed',result)
        self.assertEqual(received,[])
        self.assertEqual(self.c.execute('SELECT COUNT(*) FROM mind_recall_events').fetchone()[0],0)
        await asyncio.sleep(1.05)
        app=self.recall_app(recall.RecallQuery(phrase='雨'),authorize=lambda c,s,scene,op,q:op!='issue')
        async with app.router.lifespan_context(app):
            _,result=await self.send(app,self.body())
        self.assertEqual(result['data']['turn']['status'],'failed',result)
        self.assertEqual(self.c.execute('SELECT COUNT(*) FROM mind_recall_requests').fetchone()[0],1)
        self.assertEqual(self.c.execute('SELECT COUNT(*) FROM mind_recall_events').fetchone()[0],0)

    async def test_real_two_sides_use_existing_authorities_not_new_roots(self):
        await self.seed()
        counts=lambda:tuple(self.c.execute('SELECT COUNT(*) FROM '+table).fetchone()[0] for table in
            ('mind_memory_versions','mind_subjective_commits','mind_reply_bindings','mind_cause_receipts'))
        before=counts()
        for source,phrase in (('mori_evidence','input'),('accepted_silas_reply','受控接受结果')):
            received=[]
            app=self.recall_app(recall.RecallQuery(phrase=phrase,source=source,reason='original_words'),
                                sources=(source,),consumer=lambda wire,resolve:received.append(wire))
            async with app.router.lifespan_context(app):
                _,result=await self.send(app,self.body('请找原话，不把自己的复述当新原因'))
            self.assertEqual(result['data']['turn']['status'],'completed',result)
            self.assertEqual(len(received),1)
            self.assertEqual(len(received[0]['candidates']),1,received)
            item=received[0]['candidates'][0]
            self.assertEqual(item['source'][0],source)
            self.assertIn(phrase,item['body'][1])
            self.assertEqual(item['lineage'][0], 'expression-occurrence-only' if source=='accepted_silas_reply' else 'existing-evidence-root')
            self.assertEqual(counts(),before)
            RecallRepository(self.c).audit_recovery_state()
            await asyncio.sleep(1.05)

    async def test_named_nonchat_issuer_no_fake_turn_and_replay_no_new_calls(self):
        await self.seed()
        evidence=RawEvidenceRepository(self.c).get_by_id(RawEvidenceId.from_database(
            self.c.execute('SELECT id FROM mind_raw_evidence').fetchone()[0]))
        invocation=RecallInvocation(uuid.uuid4(),SUBJECT,(EvidenceVersionPin.of(evidence),))
        received=[]
        app=self.recall_app(recall.RecallQuery(phrase='雨'),consumer=lambda w,r:received.append(w))
        output=proposal(recall.RecallQuery(phrase='雨')); output['reply']=[]
        self.adapter.output=recall.canonical(output).encode()
        self.recall.entry_authority=lambda c,r:r==invocation
        # Keep the same-window refusal deterministic even on a slow host.
        # Only the trusted test Budget clock advances; limits and ledger do not.
        tick=[time.time_ns()//1000000]
        self.budget.clock=lambda:tick[0]
        async with app.router.lifespan_context(app):
            forged=RecallInvocation(uuid.uuid4(),SUBJECT,invocation.sources)
            before=self.c.execute('SELECT COUNT(*) FROM mind_scene_events').fetchone()[0]
            with self.assertRaisesRegex(ValueError,'not issued'):
                await asyncio.to_thread(app.state.whole_mind_recall_ingress.run,forged)
            self.assertEqual(self.c.execute('SELECT COUNT(*) FROM mind_scene_events').fetchone()[0],before)
            result=await asyncio.to_thread(app.state.whole_mind_recall_ingress.run,invocation)
            # The existing background pool is 2 calls / 1000 output bytes.
            # Query output + reserving the full 1000-byte search ceiling cannot
            # both fit that same window. Keep this denial, then test NORMAL real
            # trusted clock rotation and the SAME accepted Scene/root (no cap changes).
            self.assertEqual(result['phase'],'budget_exhausted')
            self.assertEqual(received,[])
            old_request=RecallRepository(self.c).read(result['request'])
            before_retry=BudgetRepository(self.c).read(old_request['chain'])
            print('F2_3_NONCHAT_SAME_WINDOW_DENIAL='+json.dumps(dict(request=result['request'],chain=before_retry,
                proposal=BudgetRepository(self.c).read(old_request['reservation'])),ensure_ascii=False),flush=True)
            await asyncio.sleep(1.05)
            tick[0]+=1001
            result=await asyncio.to_thread(app.state.whole_mind_recall_ingress.run,invocation)
            self.assertEqual(result['phase'],'accepted')
            self.assertEqual(RecallRepository(self.c).read(result['request'])['chain'],old_request['chain'])
            again=await asyncio.to_thread(app.state.whole_mind_recall_ingress.run,invocation)
        self.assertEqual(result['request'],again['request'])
        self.assertTrue(again['replayed'])
        self.assertEqual(len(received),1)
        self.assertEqual(len(received[0]['candidates']),1)
        self.assertEqual(self.adapter.calls,1)
        self.assertEqual(self.c.execute('SELECT COUNT(*) FROM turns').fetchone()[0],1)
        self.assertEqual(self.c.execute('SELECT COUNT(*) FROM mind_subjective_commits').fetchone()[0],1)
        RecallRepository(self.c).audit_recovery_state()

    async def test_real_second_connection_source_change_commits_restriction_not_stale_candidate(self):
        await self.seed()
        evidence=RawEvidenceRepository(self.c).get_by_id(RawEvidenceId.from_database(
            self.c.execute('SELECT id FROM mind_raw_evidence').fetchone()[0]))
        changed=[]; received=[]
        def hook(phase):
            if phase=='recall_scanned':
                with closing(connect_existing_database(self.path)) as other:
                    owner=MessageRepository(other); message=owner.get(evidence.source_ref.to_database())
                    owner.recall_for_session(message.session_id,message.id,expected_version=message.version)
                    changed.append(message.id)
        app=self.recall_app(recall.RecallQuery(phrase='雨'),hook=hook,consumer=lambda w,r:received.append(w))
        async with app.router.lifespan_context(app):
            _,result=await self.send(app,self.body('合法新提问'))
        self.assertEqual(result['data']['turn']['status'],'completed',result)
        self.assertEqual(len(changed),1)
        self.assertEqual(received[0]['candidates'],[])
        self.assertEqual(received[0]['failures'],['owner_denied'])
        self.assertGreater(RawEvidenceRepository(self.c).get_by_id(evidence.id).current_head_version,evidence.current_head_version)
        self.assertGreater(self.c.execute('SELECT COUNT(*) FROM mind_dependency_obligations').fetchone()[0],0)
        RecallRepository(self.c).audit_recovery_state()

    async def test_accepted_query_restart_reissues_exact_expired_scope_not_chain(self):
        await self.seed()
        def stop(phase):
            if phase=='recall_accepted': raise RuntimeError('after accepted request before local dispatch')
        app=self.recall_app(recall.RecallQuery(phrase='雨'),hook=stop)
        body=self.body('找雨')
        async with app.router.lifespan_context(app):
            _,result=await self.send(app,body)
        self.assertEqual(result['data']['turn']['status'],'failed',result)
        original=RecallRepository(self.c).read(self.c.execute('SELECT id FROM mind_recall_requests').fetchone()[0])
        received=[]
        app=self.recall_app(recall.RecallQuery(phrase='changed ignored on resume'),consumer=lambda w,r:received.append(w))
        self.scene.clock=lambda:original['scope']['expires']+1
        async with app.router.lifespan_context(app):
            _,result=await http_request(app,'POST',f"/api/sessions/{DEFAULT_SESSION_ID}/turns/{body['client_turn_id']}/retry",{'expected_attempt_no':1})
        self.assertEqual(result['data']['turn']['status'],'completed',result)
        self.assertEqual(self.adapter.calls,0)
        saved=RecallRepository(self.c).read(original['id'])
        self.assertEqual(saved,original)
        self.assertEqual(len(received[0]['candidates']),1)
        events=RecallRepository(self.c).events(original['id'])
        self.assertGreater(events[0]['body']['input']['scope']['issued'],original['scope']['expires'])
        self.assertEqual(BudgetRepository(self.c).read(original['chain'])['initial_cap'],[4,100000,10000])
        RecallRepository(self.c).audit_recovery_state()
