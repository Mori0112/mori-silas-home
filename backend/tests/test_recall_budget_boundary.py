"""B1 feasibility gate, not a replacement for the uninstalled Recall entry.

Actual Home accepts the synthetic corpus. The existing controlled dispatcher
charges one proposal and each executed search page on one unchanged BudgetChain.
This diagnostic uses a trusted test binding, NOT a production Scene/Recall grant.
"""
import asyncio
import json
import time
import unittest
import uuid

from app.db.connection import immediate_transaction
from app.whole_mind.budget import canonical, issued
from app.whole_mind.budget_dispatch import (BudgetComposition, BudgetExecution,
    ControlledFixedAdapter, UsageEvidence)
from app.whole_mind.budget_repository import BudgetRepository
from app.whole_mind.identity import CANONICAL_SILAS_SUBJECT_ID as SUBJECT
from app.whole_mind.memory_repository import MemoryRepository
from app.whole_mind.recall import RecallQuery, signals
from app.whole_mind.recall_sources import MemoryReadView
from tests import test_memory_core as fixture
from tests.test_budget_dispatch import policy


class _MeasuredPageProbe(ControlledFixedAdapter):
    """Deliberately retains the old fixture capability, not a new Recall grant.

    The maximum response is one exact source pin plus scan/status metadata.
    It does not claim to be the complete RecallCandidateEnvelope. No text or
    lineage is erased from an actual handoff, because no handoff exists here.
    """
    def __init__(self, connection, pins, query):
        super().__init__()
        self.connection, self.pins, self.query = connection, pins, query
        self.view = MemoryReadView(connection, SUBJECT,
            lambda pin, purpose: pin in pins and purpose == 'current_use', enabled=True)
        self.offset = 0
        self.visited = []
        self.matches = []

    def dispatch(self, request):
        wire = json.loads(request.wire)
        self.calls += 1
        if wire['kind'] == 'recall_proposal_probe':
            result = dict(proposal=self.query.value(), protocol_only=True)
        else:
            found = []
            denials = []
            started = time.perf_counter()
            with immediate_transaction(self.connection):
                for pin in self.pins[self.offset:self.offset+64]:
                    self.visited.append(pin)
                    record = self.view.repository.record(pin)
                    if signals(self.query, record['id'], record['content'], record[self.query.time_field]) is None:
                        continue
                    current, reason = self.view.read(pin, 'current_use')
                    if current is None:
                        denials.append(dict(id=record['id'],reason=reason))
                        continue
                    found.append(dict(id=record['id'], version=record['version']))
            self.offset = min(len(self.pins), self.offset+64)
            self.matches.extend(found)
            result = dict(checked=len(self.visited), matched=found[:1], omitted_matches=max(0,len(found)-1),
                          denials=denials[:1], omitted_denials=max(0,len(denials)-1),
                          cursor=self.offset if self.offset < len(self.pins) else None, protocol_only=True)
            print('F2_3_PAID_PAGE=' + canonical(dict(query=self.query.value(), **result,
                  milliseconds=round((time.perf_counter()-started)*1000,3))), flush=True)
        encoded = canonical(result).encode('utf-8')
        # Fixed, inspected fixture output, not a general post-hoc clipper.
        if len(encoded) > wire['output_limit']:
            raise ValueError('Diagnostic output exceeded predeclared bound')
        return UsageEvidence(request.fingerprint, encoded, (1,len(request.wire),len(encoded)),
                             'recall-boundary-probe:' + request.fingerprint)


class RecallBudgetBoundaryTests(unittest.IsolatedAsyncioTestCase):
    setUp = fixture.MemoryCoreTests.setUp
    app = fixture.MemoryCoreTests.app
    body = fixture.MemoryCoreTests.body
    send = fixture.MemoryCoreTests.send

    async def test_supported_old_phrase_and_time_with_original_chain_budget(self):
        app = self.app()
        pins = []
        async with app.router.lifespan_context(app):
            for n in range(193):
                if n and n % 8 == 0:
                    await asyncio.sleep(1.05)  # real original shared-pool window, not a reset
                content = '门口的小雨很安静。' if n == 0 else f'中性合成片段{n:03d}，书页与灯。'
                value = fixture.output()
                value['effects'][0].update(content=content, occurred_at_ms=1234 if n == 0 else None)
                self.adapter.output = canonical(value).encode()
                _, completed = await self.send(app, self.body(content))
                self.assertEqual(completed['data']['turn']['status'], 'completed', (n, completed))
                row = self.c.execute('SELECT m.data_json FROM mind_memory_versions m JOIN mind_scenes s '
                    "ON json_extract(s.data_json,'$.id')=json_extract(m.data_json,'$.scene') "
                    "WHERE json_extract(s.data_json,'$.home_turn')=?",
                    (completed['data']['turn']['id'],)).fetchone()
                self.assertIsNotNone(row)
                pins.append(MemoryRepository.pin(json.loads(row[0])))
        self.assertEqual(MemoryRepository(self.c).audit_recovery_state()[0],193)
        target = pins[0]
        queries = (RecallQuery(phrase='门口的小雨'),
                   RecallQuery(start=1234,end=1234,time_field='occurred_at_ms'))
        outcomes = []
        for query in queries:
            await asyncio.sleep(1.05)
            probe = _MeasuredPageProbe(self.c,tuple(reversed(pins)),query)
            composition = BudgetComposition(policy(),probe,lambda path: True,enabled=True)
            composition.startup(self.c)
            dispatcher = composition.bind(self.c,execution_guard=lambda: True)
            namespace = uuid.uuid4()
            work = 'controlled-recall-boundary-probe:' + str(namespace)
            def binding(attempt,kind):
                return BudgetExecution(namespace,SUBJECT,work,'controlled-scene-v1',attempt,kind,lambda: True)
            dispatcher.dispatch((),binding('proposal','recall_proposal_probe'))
            denied = None
            for page in range(4):
                try:
                    dispatcher.dispatch((),binding('page:'+str(page),'recall_page_probe'))
                except ValueError as error:
                    denied = str(error)
                    break
            chain_id = issued('chain',[SUBJECT.to_database(),'controlled-scene-v1',work])
            repository = BudgetRepository(self.c)
            reservations = [repository.read(issued('reservation',[chain_id,a]))
                            for a in ('proposal','page:0','page:1','page:2','page:3')]
            self.assertEqual(probe.calls,4)
            self.assertTrue(all(r is not None and r['state']=='settled' for r in reservations[:4]))
            self.assertIsNone(reservations[4])
            self.assertEqual(len(probe.visited),192)
            self.assertNotIn(target,probe.visited)
            self.assertIsNotNone(denied)
            repository.audit_recovery_state()
            outcome = dict(query=query.value(), corpus=193, scanned=len(probe.visited),
                found=len(probe.matches), known_target_version=target.version,
                known_target_scan_position=193, actual_dispatches=probe.calls,
                denied=denied, partial=True, untouched_budget=list(policy().chain_cap),
                limitation='real-owner corpus / real dispatcher budget; not installed Recall Scene entry')
            print('F2_3_EARLY_QUALITY_GATE=' + canonical(outcome),flush=True)
            outcomes.append(outcome)
        # Intentionally asserts the requested supported-query usability goal.
        # A red result is evidence to stop at approval section 4.1, not a quota
        # increase, a passing runtime test, or evidence of missing memories.
        self.assertEqual([o['found'] for o in outcomes],[1,1],
                         'Fixed 64-row pages cannot reach the supported old phrase/time target within the original chain')
