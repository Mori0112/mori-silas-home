"""Early B1 measurements, NOT proof of the uninstalled F2-3 Scene entry.

Synthetic records are accepted by real Home/Memory/Commit/Dependency/Cause owners.
The Budget owner is exercised with the unchanged existing controlled policy.
No direct INSERT of domain records, increased quota, FTS or private data.
"""
import asyncio
import json
import time
import unittest
import uuid

from app.db.connection import immediate_transaction
from app.whole_mind.budget import BudgetCommand, BudgetOperationId, UNIT, canonical, issued
from app.whole_mind.budget_dispatch import _ExactAuthority, ControlledFixedAdapter
from app.whole_mind.budget_repository import BudgetRepository
from app.whole_mind.budget_runtime import BudgetRuntime
from app.whole_mind.identity import CANONICAL_SILAS_SUBJECT_ID as SUBJECT
from app.whole_mind.memory_repository import MemoryRepository
from app.whole_mind.recall import RecallQuery, RESULT, signals, rank
from app.whole_mind.recall_sources import MemoryReadView, memory_candidate
from tests import test_memory_core as fixture
from tests.test_budget_dispatch import policy


class RecallFeasibilityTests(unittest.IsolatedAsyncioTestCase):
    setUp = fixture.MemoryCoreTests.setUp
    app = fixture.MemoryCoreTests.app
    body = fixture.MemoryCoreTests.body
    send = fixture.MemoryCoreTests.send

    def charge(self, action, **args):
        command = BudgetCommand(BudgetOperationId(uuid.uuid4()), SUBJECT, action, canonical(args),
                                'controlled-recall-feasibility-v1')
        return BudgetRuntime(self.c, _ExactAuthority(command, lambda: True)).execute(command.operation).value

    async def test_real_owner_quality_and_unchanged_budget_measurement(self):
        # Creation is ordinary independent synthetic Home work. Eight calls per
        # existing one-second Home window; waiting is real window rotation, not
        # a new generation, forged clock or quota mutation.
        texts = ['门口的小雨很安静，蓝色雨伞靠在墙边。', '小林在公园谈到海边。', '小林在书店谈到海边。',
                 '原话包含百分号%_\\，不作通配符。']
        texts += [f'合成普通片段编号{n:03d}：今天读了一小段书。' for n in range(61)]
        app = self.app()
        pins = []
        async with app.router.lifespan_context(app):
            for n, content in enumerate(texts):
                if n and n % 8 == 0:
                    await asyncio.sleep(1.05)
                value = fixture.output()
                value['effects'][0].update(content=content, occurred_at_ms=10_000 + n if n % 2 else None)
                self.adapter.output = canonical(value).encode()
                _, result = await self.send(app, self.body(content))
                self.assertEqual(result['data']['turn']['status'], 'completed', (n, result))
                turn = result['data']['turn']['id']
                row = self.c.execute('SELECT m.data_json FROM mind_memory_versions m JOIN mind_scenes s '
                                     "ON json_extract(s.data_json,'$.id')=json_extract(m.data_json,'$.scene') "
                                     "WHERE json_extract(s.data_json,'$.home_turn')=?", (turn,)).fetchone()
                self.assertIsNotNone(row)
                pins.append(MemoryRepository.pin(json.loads(row[0])))
            self.assertEqual(MemoryRepository(self.c).audit_recovery_state()[0], 65)
            # Exact synthetic fixture read scope, not a caller's role string.
            view = MemoryReadView(self.c, SUBJECT,
                                  lambda pin, purpose: pin in pins and purpose in ('current_use', 'historical_only'),
                                  enabled=True)
            query_id = str(uuid.uuid4())
            queries = [RecallQuery(terms=('雨',)), RecallQuery(phrase='门口的小雨'),
                       RecallQuery(terms=('门口', '雨伞')), RecallQuery(terms=('小林',)),
                       RecallQuery(phrase='%_\\'), RecallQuery(terms=('降水',)),
                       RecallQuery(start=10001, end=10001, time_field='occurred_at_ms')]
            first_candidate = None
            for query in queries:
                start = time.perf_counter()
                candidates = []
                # Newest-to-oldest order is from actual accepted Home records,
                # not inferred from UUID ordering. The oldest target is page 2.
                checked = 0
                pages = 0
                refused = []
                for begin in range(0, len(pins), 64):
                    pages += 1
                    with immediate_transaction(self.c):
                        for pin in tuple(reversed(pins))[begin:begin + 64]:
                            checked += 1
                            record = view.repository.record(pin)
                            if signals(query, record['id'], record['content'], record[query.time_field]) is None:
                                continue
                            current, reason = view.read(pin, query.purpose)
                            if current is None:
                                refused.append(reason)
                                continue
                            candidate = memory_candidate(view, current, query, query_id)
                            if candidate is None:
                                refused.append('candidate-final-use-denied')
                            else:
                                candidates.append(candidate)
                # Never turn an ordinary refusal into rollback of owner facts.
                self.assertEqual(refused, [])
                result = rank(candidates)
                if query.terms == ('降水',):
                    self.assertEqual(result, [], 'No claim of semantic synonym recall')
                else:
                    self.assertTrue(result, query)
                if query.terms == ('小林',):
                    self.assertEqual(len(result), 2)
                    self.assertTrue(all(c['competing'] for c in result))
                if query.terms == ('雨',):
                    first_candidate = result[0]
                print('F2_3_QUALITY=' + canonical(dict(query=query.value(), scanned=checked, pages=pages,
                    supplied=len(result), milliseconds=round((time.perf_counter()-start)*1000, 3),
                    status='complete', semantic_quality_claim=False)), flush=True)

            # Measure an actual accepted source, retaining source/provenance,
            # full dependency/Cause references and raw relevance signals.
            p = policy()
            envelope = dict(contract=RESULT, request=query_id, candidates=[first_candidate],
                            omissions=[], cursor=None)
            encoded = canonical(envelope).encode('utf-8')
            candidate_bytes = len(canonical(first_candidate).encode('utf-8'))
            print('F2_3_OUTPUT_MEASUREMENT=' + canonical(dict(candidate_bytes=candidate_bytes,
                one_candidate_result_bytes=len(encoded), output_limit=p.output_limit,
                input_limit=p.request_limit, chain_cap=list(p.chain_cap), home_cap=list(p.home_cap))), flush=True)
            adapter = ControlledFixedAdapter(envelope)
            if len(encoded) > p.output_limit:
                with self.assertRaisesRegex(ValueError, 'output ceiling'):
                    adapter.prepare((), 'recall_page_feasibility', p)
                self.assertEqual(adapter.calls, 0)
                print('F2_3_EARLY_GATE=OUTPUT_SHAPE_EXCEEDS_EXISTING_POLICY; NO_DISPATCH; NOT_FULL_RECALL_ACCEPTANCE', flush=True)
            else:
                adapter.prepare((), 'recall_page_feasibility', p)

            # Independently prove page-count budget, not just 4-1 arithmetic.
            chain = self.charge('admit', epoch=self.budget.epoch, work='recall-feasibility:' + query_id,
                issuer='controlled-feasibility-v1', parent=None, background=False,
                capability='controlled-recall-feasibility-v1', cap=list(p.chain_cap))
            consumed = 0
            for n in range(5):
                args = dict(epoch=self.budget.epoch, chain=chain['id'], attempt=str(n), payload='a'*64,
                            input=100, output=1000, unit=UNIT, configuration=p.configuration,
                            now_ms=int(time.time()*1000), home_cap=list(p.home_cap),
                            background_cap=list(p.background_cap), request_limit=p.request_limit)
                if n == 4:
                    with self.assertRaises(ValueError):
                        self.charge('reserve', **args)
                    break
                # Do not mistake the corpus creation's shared quota for chain
                # capacity; a trusted real window is allowed to advance.
                await asyncio.sleep(1.05)
                args['now_ms'] = int(time.time()*1000)
                r = self.charge('reserve', **args)
                h = self.charge('handoff', reservation=r['id'], expected_version=r['version'],
                                epoch=self.budget.epoch, payload='a'*64)
                self.charge('settle', reservation=h['id'], expected_version=h['version'],
                            usage=[1,100,100], evidence='synthetic-meter:' + str(n), unit=UNIT)
                consumed += 1
            self.assertEqual(consumed, 4)
            BudgetRepository(self.c).audit_recovery_state()
            print('F2_3_CHAIN_MEASUREMENT=4 synthetic reservation/handoff/settlement sequences accepted; fifth denied; '
                  'one query plus at most 3 page calls under this policy; Budget owner probe only, '
                  'no new Scene/issuer/actual Recall dispatch installed', flush=True)
