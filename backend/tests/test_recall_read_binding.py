import json
import unittest
import uuid

from app.db.connection import immediate_transaction
from app.db.repositories import MessageRepository
from app.whole_mind.budget import canonical
from app.whole_mind.identity import CANONICAL_SILAS_SUBJECT_ID as SUBJECT
from app.whole_mind.memory_repository import MemoryRepository
from app.whole_mind.raw_evidence import RawEvidenceId
from app.whole_mind.raw_evidence_repository import RawEvidenceRepository
from app.whole_mind.dependency_repository import DependencyRepository
from app.whole_mind.recall import RecallQuery
from app.whole_mind.recall_sources import MemoryReadView, memory_candidate
from tests import test_memory_core as fixture
from tests.test_recall_budget_boundary import _MeasuredPageProbe
from tests.test_budget_dispatch import policy


class RecallReadBindingTests(unittest.IsolatedAsyncioTestCase):
    setUp = fixture.MemoryCoreTests.setUp
    app = fixture.MemoryCoreTests.app
    body = fixture.MemoryCoreTests.body
    send = fixture.MemoryCoreTests.send

    async def seed(self, count):
        app = self.app()
        async with app.router.lifespan_context(app):
            for n in range(count):
                value = fixture.output()
                value['effects'][0]['content'] = '雨与独立片段' + str(n)
                self.adapter.output = canonical(value).encode()
                _, result = await self.send(app,self.body('独立原始来源' + str(n)))
                self.assertEqual(result['data']['turn']['status'],'completed',result)
        return [MemoryRepository.pin(json.loads(r[0])) for r in
                self.c.execute('SELECT data_json FROM mind_memory_versions ORDER BY id')]

    async def test_body_commit_cause_and_purpose_are_same_read_not_mutable_last_record(self):
        pins = await self.seed(2)
        view = MemoryReadView(self.c,SUBJECT,lambda p,u:p in pins,enabled=True)
        query = RecallQuery(terms=('雨',))
        with immediate_transaction(self.c):
            first,_ = view.read(pins[0],'current_use')
            view.read(pins[1],'current_use')
            with self.assertRaises(ValueError):
                memory_candidate(view,first,query,str(uuid.uuid4()))
            fresh,_ = view.read(pins[0],'current_use')
            with self.assertRaises(ValueError):
                memory_candidate(view,fresh,RecallQuery(terms=('雨',),purpose='historical_only'),str(uuid.uuid4()))
            candidate = memory_candidate(view,fresh,query,str(uuid.uuid4()))
            record = MemoryRepository(self.c).record(pins[0])
            self.assertEqual(candidate['provenance']['commit'],record['commit'])
            self.assertEqual(candidate['content'],record['content'])

    async def test_probe_commits_normal_source_denial_without_supplying_candidate(self):
        pins = await self.seed(1)
        evidence = RawEvidenceRepository(self.c)
        identity = RawEvidenceId.from_database(self.c.execute('SELECT id FROM mind_raw_evidence').fetchone()[0])
        before = evidence.get_by_id(identity)
        message = MessageRepository(self.c).get(before.source_ref.to_database())
        MessageRepository(self.c).recall_for_session(message.session_id,message.id,expected_version=message.version)
        self.assertEqual(evidence.get_by_id(identity).current_head_version,before.current_head_version)
        probe = _MeasuredPageProbe(self.c,tuple(pins),RecallQuery(terms=('雨',)))
        # Independent negative control reproduces the old exception pattern.
        # Home recall advances A1 validity, NOT the explicit source-lineage
        # axis. The earlier fixture's lineage-version assertion was wrong.
        with self.assertRaisesRegex(RuntimeError,'legacy probe rollback'):
            with immediate_transaction(self.c):
                denied,_ = probe.view.read(pins[0],'current_use')
                self.assertIsNone(denied)
                raise RuntimeError('legacy probe rollback')
        self.assertEqual(evidence.get_by_id(identity).current_head_version,before.current_head_version)
        self.assertFalse(DependencyRepository(self.c).restrictions(pins[0]))
        # Exercise only the diagnostic's accepting transaction; this test is not
        # an extra, uncharged invocation in an installed Recall capability.
        request = probe.prepare((),'recall_page_probe',policy())
        try:
            result = probe.dispatch(request)
        except ValueError:
            result = None
        after = evidence.get_by_id(identity)
        self.assertGreater(after.current_head_version,before.current_head_version)
        self.assertEqual(after.current_use_eligibility.value,'ineligible')
        self.assertTrue(DependencyRepository(self.c).restrictions(pins[0]))
        self.assertIsNotNone(result)
        value = json.loads(result.output)
        self.assertEqual(value['matched'],[])
        self.assertEqual(len(value['denials']),1)

    async def test_candidate_rechecks_source_after_initial_read_and_commits_denial(self):
        pins = await self.seed(1)
        view = MemoryReadView(self.c,SUBJECT,lambda p,u:p in pins,enabled=True)
        evidence = RawEvidenceRepository(self.c)
        identity = RawEvidenceId.from_database(self.c.execute('SELECT id FROM mind_raw_evidence').fetchone()[0])
        before = evidence.get_by_id(identity)
        message = MessageRepository(self.c).get(before.source_ref.to_database())
        with immediate_transaction(self.c):
            first,_ = view.read(pins[0],'current_use')
            MessageRepository(self.c).recall_for_session(message.session_id,message.id,expected_version=message.version)
            candidate = memory_candidate(view,first,RecallQuery(terms=('雨',)),str(uuid.uuid4()))
        self.assertIsNone(candidate)
        self.assertGreater(evidence.get_by_id(identity).current_head_version,before.current_head_version)
        self.assertTrue(DependencyRepository(self.c).restrictions(pins[0]))
