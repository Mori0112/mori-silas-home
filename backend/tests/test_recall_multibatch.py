"""Early real-owner measurement; NOT the B2 installed Recall issuer witness."""
import asyncio
import json
import time
import unittest
import uuid

from app.db.connection import immediate_transaction
from app.whole_mind.budget import canonical, issued
from app.whole_mind.budget_dispatch import (BudgetComposition, BudgetExecution,
    ControlledFixedAdapter, FrozenRequest, UsageEvidence)
from app.whole_mind.budget_repository import BudgetRepository
from app.whole_mind.identity import CANONICAL_SILAS_SUBJECT_ID as SUBJECT
from app.whole_mind.memory_repository import MemoryRepository
from app.whole_mind.recall import RecallQuery, digest
from app.whole_mind.recall_sources import MemoryReadView
from app.whole_mind.recall_scan import SearchWork, SearchLimits, scan_memory, final_memory_candidates
from app.whole_mind.recall_handoff import make_handoff
from tests import test_memory_core as fixture
from tests.test_budget_dispatch import policy


class _MultiBatchProbe(ControlledFixedAdapter):
    """Local protocol fixture: real budget, owner lookup and bounded byte output.

    The issued context and accepted result are local test sink objects here;
    durable request/page/issuer and actual Scene entry remain B2 obligations.
    No precomputed pins catalogue, source IDs or timestamps enter phrase search.
    """
    def __init__(self, connection, query, limits=SearchLimits(), authorize=True):
        super().__init__()
        self.connection, self.query, self.limits = connection, query, limits
        self.authorized = authorize
        self.cursor = None
        self.pages = []
        self.context = dict(contract='recall-grant-probe-v1', subject=SUBJECT.to_database(),
            query=query.value(), configuration=policy().configuration, source='memory',
            scope='synthetic-subject-memory-only', purpose=query.purpose,
            scene='not-installed-probe', expires='probe-lifetime',
            resolver='not-installed-in-this-early-probe')
        self.reference = digest(self.context)

    def prepare(self, context, kind, configured):
        base = json.loads(super().prepare(context,kind,configured).wire)
        base.update(recall=self.context, cursor=self.cursor, page=len(self.pages))
        return FrozenRequest(canonical(base).encode())

    def dispatch(self, request):
        wire = json.loads(request.wire)
        if not self.authorized or digest(wire['recall']) != self.reference:
            raise ValueError('Probe scope not issued')
        self.calls += 1
        if wire['kind'] == 'recall_proposal_probe':
            encoded = canonical(dict(query=self.query.value(), protocol_only=True)).encode()
        else:
            if len(self.pages) >= 3:
                raise ValueError('Probe request attempt limit')
            started = time.perf_counter()
            work = SearchWork(self.connection,self.limits)
            view = MemoryReadView(self.connection,SUBJECT,
                lambda pin,purpose: self.authorized and pin.subject==SUBJECT and purpose==self.query.purpose,
                enabled=True,work=work)
            scan = scan_memory(view,self.query,work,authorize_scan=lambda q:self.authorized and q==self.query,
                               after=tuple(wire['cursor']) if wire['cursor'] else None)
            with immediate_transaction(self.connection):
                if not self.authorized:
                    raise ValueError('Revoked before final supply')
                candidates,denials,unchecked = final_memory_candidates(view,self.query,scan,self.reference,work)
                encoded = make_handoff(self.reference,len(self.pages),self.query,scan,candidates,
                    denials,unchecked,output_limit=wire['output_limit'])
            self.cursor = scan['cursor']
            self.pages.append(dict(scan=scan,wire=json.loads(encoded),work=work.value()))
            print('F2_3_MULTIBATCH='+canonical(dict(query=self.query.value(),
                work=work.value(),input_bytes=len(request.wire),output_bytes=len(encoded),
                calls=self.calls,wire=json.loads(encoded),
                milliseconds=round((time.perf_counter()-started)*1000,3))),flush=True)
        if len(encoded)>wire['output_limit']:
            raise ValueError('Probe output does not fit its declared bound')
        return UsageEvidence(request.fingerprint,encoded,(1,len(request.wire),len(encoded)),
                             'multibatch-probe:'+request.fingerprint)


class RecallMultiBatchTests(unittest.IsolatedAsyncioTestCase):
    setUp = fixture.MemoryCoreTests.setUp
    app = fixture.MemoryCoreTests.app
    body = fixture.MemoryCoreTests.body
    send = fixture.MemoryCoreTests.send

    async def seed(self, count):
        app = self.app()
        async with app.router.lifespan_context(app):
            for n in range(count):
                if n and n%8==0:
                    await asyncio.sleep(1.05)
                content = '门口的小雨很安静。' if n==0 else f'中性合成片段{n:03d}，书页与灯。'
                value = fixture.output()
                value['effects'][0].update(content=content,occurred_at_ms=1234 if n==0 else None)
                self.adapter.output=canonical(value).encode()
                _,result=await self.send(app,self.body(content))
                self.assertEqual(result['data']['turn']['status'],'completed',result)
        return [MemoryRepository.value(r) for r in self.c.execute('SELECT * FROM mind_memory_versions ORDER BY id')]

    async def run_query(self, query, *, limits=SearchLimits(), pages=1):
        await asyncio.sleep(1.05)
        probe=_MultiBatchProbe(self.c,query,limits)
        composition=BudgetComposition(policy(),probe,lambda path:True,enabled=True)
        composition.startup(self.c)
        dispatcher=composition.bind(self.c,execution_guard=lambda:True)
        namespace=uuid.uuid4()
        work='controlled-recall-multibatch-probe:'+str(namespace)
        def binding(attempt,kind):
            return BudgetExecution(namespace,SUBJECT,work,'controlled-scene-v1',attempt,kind,lambda:True)
        dispatcher.dispatch((),binding('proposal','recall_proposal_probe'))
        for n in range(pages):
            dispatcher.dispatch((),binding('page:'+str(n),'recall_page_probe'))
        self.assertEqual(probe.calls,1+pages)
        chain=issued('chain',[SUBJECT.to_database(),'controlled-scene-v1',work])
        for attempt in ['proposal']+['page:'+str(n) for n in range(pages)]:
            reservation=BudgetRepository(self.c).read(issued('reservation',[chain,attempt]))
            self.assertEqual(reservation['state'],'settled')
        BudgetRepository(self.c).audit_recovery_state()
        self.assertEqual(policy().chain_cap,(4,100000,10000))
        self.assertEqual(policy().output_limit,1000)
        return probe

    async def test_193_phrase_time_exact_and_position_controls_without_new_budget(self):
        records=await self.seed(193)
        target=next(r for r in records if r['occurred_at_ms']==1234)
        queries=[(RecallQuery(phrase='门口的小雨'),target),
            (RecallQuery(start=1234,end=1234,time_field='occurred_at_ms'),target),
            (RecallQuery(exact=target['id'],exact_version=1),target)]
        queries += [(RecallQuery(phrase=records[n]['content']),records[n]) for n in (0,96,192)]
        for query,expected in queries:
            with self.subTest(query=query):
                probe=await self.run_query(query)
                wire=probe.pages[-1]['wire']
                self.assertEqual([c['source'][1] for c in wire['candidates']],[expected['id']])
                self.assertFalse(wire['partial'])
                self.assertEqual(wire['omitted'],[0,0,0])
                self.assertEqual(probe.pages[0]['work']['rows'],1 if query.exact or query.start else 193)
                self.assertEqual(probe.calls,2)

        # The same real corpus exceeds a smaller declared engineering bound.
        # Empty pages make progress; no unbounded scan, free retry or false absence.
        probe=await self.run_query(RecallQuery(phrase='不存在的原句'),limits=SearchLimits(rows=128),pages=2)
        first,last=probe.pages
        self.assertTrue(first['wire']['partial'])
        self.assertEqual(first['work']['rows'],128)
        self.assertTrue(last['wire']['partial'])  # Different read snapshots, not a global completeness claim.
        self.assertEqual(last['wire']['scan'][3],'live-range-continuation')
        self.assertTrue(last['scan']['exhausted'])
        self.assertEqual(last['work']['rows'],65)
        self.assertNotEqual(first['scan']['cursor'],last['scan']['cursor'])
        self.assertFalse(last['wire']['candidates'])

    async def test_no_enumeration_grant_and_cumulative_sql_interruption(self):
        # Eight real rows cross SQLite's 100-instruction callback granularity;
        # two rows did not. The original fixture failure remains in first.log.
        await self.seed(8)
        work=SearchWork(self.c)
        view=MemoryReadView(self.c,SUBJECT,lambda p,u:True,enabled=True,work=work)
        with self.assertRaisesRegex(ValueError,'range not issued'):
            scan_memory(view,RecallQuery(phrase='小雨'),work,authorize_scan=lambda q:False)
        self.assertEqual(work.value(),dict(rows=0,bytes=0,vm=0,gates=0))
        work=SearchWork(self.c,SearchLimits(vm=1))
        view=MemoryReadView(self.c,SUBJECT,lambda p,u:True,enabled=True,work=work)
        result=scan_memory(view,RecallQuery(phrase='小雨'),work,authorize_scan=lambda q:True)
        self.assertEqual(result['reason'],'sql_interrupted')
        self.assertIsNone(result['cursor'])
        self.assertFalse(result['exhausted'])

    async def test_maximum_owner_record_matching_slice_ambiguity_and_escaping(self):
        # Reuse the existing Memory engineering-maximum creation fixture only
        # to construct a legal 64 KiB source. ALL retrieval calls below use the
        # unchanged ordinary policy(), not this source-creation configuration.
        rules=policy(output_limit=65536,request_limit=100000,
                     chain_cap=(4,100000,300000),home_cap=(8,1000000,1000000))
        value=fixture.output(); value['effects'][0]['content']='x'
        app=self.app(value,rules=rules)
        tick=[1000]; self.budget.clock=lambda:tick[0]
        async with app.router.lifespan_context(app):
            _,first=await self.send(app,self.body())
            self.assertEqual(first['data']['turn']['status'],'completed',first)
            initial=self.c.execute('SELECT data_json FROM mind_memory_versions').fetchone()[0]
            marker='雨"\\门口'
            allowance=65536-max(len(initial.encode()),len(canonical(value).encode()))
            # Put the hit near the end, not in a conveniently short prefix.
            suffix='\"\\'*12+marker
            suffix_cost=len(canonical(suffix).encode())-2
            value['effects'][0]['content']='x'*(1+allowance-suffix_cost)+suffix
            self.adapter.output=canonical(value).encode(); tick[0]+=1001
            _,large=await self.send(app,self.body('large-source'))
            self.assertEqual(large['data']['turn']['status'],'completed',large)
            maximum=self.c.execute('SELECT MAX(length(CAST(data_json AS BLOB))) FROM mind_memory_versions').fetchone()[0]
            self.assertEqual(maximum,65536)
            tick[0]+=1001
            value['effects'][0]['content']='第二条同名表达 '+marker
            self.adapter.output=canonical(value).encode()
            _,second=await self.send(app,self.body('another-source'))
            self.assertEqual(second['data']['turn']['status'],'completed',second)
        probe=await self.run_query(RecallQuery(phrase=marker))
        wire=probe.pages[0]['wire']
        self.assertEqual(len(wire['candidates']),1)
        self.assertEqual(wire['ambiguity'],'unresolved')
        self.assertEqual(wire['omitted'],[1,0,0])
        self.assertTrue(wire['partial'])
        self.assertEqual(probe.calls,2)
        self.assertLessEqual(len(canonical(wire).encode()),1000)
        # Exact query forces the maximum record, independent of random ID order.
        row=self.c.execute('SELECT * FROM mind_memory_versions ORDER BY length(data_json) DESC LIMIT 1').fetchone()
        record=MemoryRepository.value(row)
        probe=await self.run_query(RecallQuery(phrase=marker,exact=record['id'],exact_version=1))
        item=probe.pages[0]['wire']['candidates'][0]
        bounds,text,sha,_=item['body']
        import hashlib
        self.assertIn(marker,text)
        self.assertGreater(bounds[0],60000)
        self.assertEqual(record['content'].encode()[bounds[0]:bounds[1]],text.encode())
        self.assertEqual(hashlib.sha256(text.encode()).hexdigest(),sha)
