"""FINAL-R1: real Home acceptance, legal revision, same-page exact resolver."""
import asyncio
from dataclasses import replace
import json
import unittest

from app.whole_mind import recall
from app.whole_mind.recall_repository import RecallRepository
from app.whole_mind.budget_repository import BudgetRepository
from tests import test_recall_competition as fixture
from tests import test_memory_revision as revision
from tests.test_budget_dispatch import policy


class RecallFinalVersionTests(unittest.IsolatedAsyncioTestCase):
    setUp=fixture.RecallCompetitionTests.setUp
    app=fixture.RecallCompetitionTests.app
    body=fixture.RecallCompetitionTests.body
    send=fixture.RecallCompetitionTests.send
    recall_app=fixture.RecallCompetitionTests.recall_app
    evidence=fixture.RecallCompetitionTests.evidence
    withdraw=fixture.RecallCompetitionTests.withdraw
    seed_b=fixture.RecallCompetitionTests.seed_b

    async def test_same_memory_two_historical_versions_resolve_exactly(self):
        await revision.MemoryRevisionTests.test_invalid_a_revised_same_memory_with_b_history_kept(self)
        await asyncio.sleep(1.05)
        identity=self.c.execute('SELECT id FROM mind_memory_heads').fetchone()[0]
        observed=[]; expanded=[]; failures=[]; resolvers=[]
        # Explicit approved multi-candidate protocol witness, not the unchanged
        # 193-record/1000-byte baseline. Chain and shared pools stay unchanged.
        rules=replace(policy(),output_limit=4096)
        def consume(wire,resolve):
            observed.append(wire);resolvers.append(resolve)
            try:
                self.assertEqual([c['source'] for c in wire['candidates']],
                                 [['memory',identity,1],['memory',identity,2]])
                self.assertEqual(wire['ambiguity'],'unresolved')
                for index in (0,1):
                    part=resolve(dict(page=0,section='candidate',candidate=index,offset=0))
                    self.assertIsNone(part['next'],'Complete candidate must fit explicit 4096-byte witness')
                    expanded.append(json.loads(part['data']))
            except Exception as error:
                failures.append(repr(error))
        app=self.recall_app(recall.RecallQuery(exact=identity,purpose='historical_only'),
                            consumer=consume,rules=rules)
        async with app.router.lifespan_context(app):
            _,result=await self.send(app,self.body('精确历史版本，不等于重新采用旧事实'))
            print('FINAL_R1_REAL_HOME='+json.dumps(dict(
                output_limit=rules.output_limit,wire=observed,expanded=expanded,failures=failures),
                ensure_ascii=False),flush=True)
            self.assertEqual(failures,[])
            self.assertEqual(result['data']['turn']['status'],'completed',result)
            owner=RecallRepository(self.c)
            events=owner.events(observed[0]['ref'])
            page=next(e for e in events if e['stage']=='supplied' and e['kind']=='search')
            self.assertEqual(expanded,page['body']['qualified'])
            self.assertEqual([v['source']['version'] for v in expanded],[1,2])
            self.assertNotEqual(expanded[0]['content_digest'],expanded[1]['content_digest'])
            self.assertEqual(owner.audit_recovery_state(),(1,6))
            BudgetRepository(self.c).audit_recovery_state()
            before=self.c.execute('SELECT COUNT(*) FROM mind_budget_events').fetchone()[0]
            with self.assertRaises(Exception):
                resolvers[0](dict(page=0,section='candidate',candidate=1,offset=0))
            self.assertEqual(self.c.execute('SELECT COUNT(*) FROM mind_budget_events').fetchone()[0],before)

    async def test_unsupplied_candidate_and_caller_version_cannot_repoint(self):
        await revision.MemoryRevisionTests.test_invalid_a_revised_same_memory_with_b_history_kept(self)
        await asyncio.sleep(1.05)
        identity=self.c.execute('SELECT id FROM mind_memory_heads').fetchone()[0]
        failures=[];denied=[];references=[]
        def consume(wire,resolve):
            references.append(wire['ref'])
            try:
                self.assertEqual(len(wire['candidates']),2)
                for selection in (
                    dict(page=0,section='candidate',candidate=2,offset=0),
                    dict(page=0,section='candidate',candidate=1,offset=0,version=99),
                ):
                    try:resolve(selection)
                    except ValueError as error:denied.append(str(error))
                    else:self.fail('Forged/unsupplied selection was accepted')
            except Exception as error:failures.append(repr(error))
        app=self.recall_app(recall.RecallQuery(exact=identity,purpose='historical_only'),
                            consumer=consume,rules=replace(policy(),output_limit=4096))
        async with app.router.lifespan_context(app):
            _,result=await self.send(app,self.body('不能自报版本取得历史'))
        self.assertEqual(failures,[])
        self.assertEqual(len(denied),2)
        self.assertIn('Candidate was not supplied',denied[0])
        self.assertEqual(result['data']['turn']['status'],'completed',result)
        events=RecallRepository(self.c).events(references[0])
        self.assertFalse(any(e['kind']=='resolve' and e['stage']=='supplied' for e in events))
        RecallRepository(self.c).audit_recovery_state()
        BudgetRepository(self.c).audit_recovery_state()
