import asyncio
import json
import unittest
import uuid

from app.whole_mind import memory
from app.whole_mind.memory_input import MemoryContinuation
from app.whole_mind.memory_repository import MemoryRepository
from app.whole_mind.identity import CANONICAL_SILAS_SUBJECT_ID as SUBJECT
from app.whole_mind.raw_evidence import RawEvidenceId
from app.whole_mind.raw_evidence_repository import RawEvidenceRepository
from app.whole_mind.source_lineage import EvidenceVersionPin, SourceChangeKind
from app.whole_mind.dependency_repository import DependencyRepository
from app.whole_mind.budget import canonical as wire_canonical
from app.whole_mind.scene_repository import SceneRepository
from tests import test_memory_core as fixture
from tests.source_lineage_test_support import change_for, approval, ControlledSourceChangeAuthority


class MemoryRevisionTests(unittest.IsolatedAsyncioTestCase):
    setUp = fixture.MemoryCoreTests.setUp
    app = fixture.MemoryCoreTests.app
    body = fixture.MemoryCoreTests.body
    send = fixture.MemoryCoreTests.send

    def evidence(self, content):
        row = self.c.execute('SELECT e.id FROM mind_raw_evidence e JOIN messages m ON m.id=e.source_message_id WHERE m.content=?',
                             (content,)).fetchone()
        return RawEvidenceRepository(self.c).get_by_id(RawEvidenceId.from_database(row[0]))

    def withdraw(self, record):
        change = change_for(record,kind=SourceChangeKind.WITHDRAWAL)
        RawEvidenceRepository(self.c,source_change_authority=ControlledSourceChangeAuthority(approval(change))).record_source_change(change)
        self.assertEqual(RawEvidenceRepository(self.c).get_by_id(record.id).source_lineage_version,record.source_lineage_version+1)

    async def seed_b(self, app):
        value = fixture.output(basis='independent'); value['effects'] = []
        self.adapter.output = wire_canonical(value).encode()
        _, result = await self.send(app,self.body('B'))
        self.assertEqual(result['data']['turn']['status'],'completed',result)
        return self.evidence('B')

    async def test_invalid_a_revised_same_memory_with_b_history_kept(self):
        app = self.app()
        async with app.router.lifespan_context(app):
            _, initial = await self.send(app,self.body('A'))
            self.assertEqual(initial['data']['turn']['status'],'completed',initial)
            repo = MemoryRepository(self.c)
            mid = memory.MemoryId(uuid.UUID(self.c.execute('SELECT id FROM mind_memory_heads').fetchone()[0]))
            old = repo.head(mid)
            a = self.evidence('A')
            b = await self.seed_b(app)
            self.withdraw(a)
            old_pin = repo.pin(old)
            self.assertTrue(DependencyRepository(self.c).restrictions(old_pin))
            proposal = MemoryContinuation(SUBJECT,old_pin,'revise',(EvidenceVersionPin.of(b),))
            self.memory.continuation_authority = lambda c,r:r==proposal
            value = fixture.output('revise')
            value['effects'][0].update(target=mid.encode(),expected=1,content='依据 B 的新解释。',excluded=[0])
            self.adapter.output = wire_canonical(value).encode()
            result = await asyncio.to_thread(app.state.whole_mind_memory_ingress.run,proposal)
            self.assertEqual(result['phase'],'accepted')
        new = repo.head(mid)
        self.assertEqual((new['id'],new['version'],new['previous']),(old['id'],2,1))
        self.assertEqual(repo.record(old_pin),old)
        manifest = DependencyRepository(self.c).get(repo.pin(new))
        self.assertEqual(manifest.previous,old_pin)
        self.assertEqual(manifest.inputs[0].pin,EvidenceVersionPin.of(b))
        self.assertEqual(manifest.excluded[0].pin,EvidenceVersionPin.of(a))
        self.assertEqual(repo.audit_recovery_state(),(2,1,0,0,0,2))
        SceneRepository(self.c).audit_recovery_state()

    async def test_invalid_candidate_cannot_be_adopted_but_can_be_retired(self):
        app = self.app(fixture.output('defer','operation'))
        async with app.router.lifespan_context(app):
            _, initial = await self.send(app,self.body('A'))
            self.assertEqual(initial['data']['turn']['status'],'completed',initial)
            repo = MemoryRepository(self.c)
            cid = memory.CandidateId(uuid.UUID(self.c.execute('SELECT id FROM mind_memory_candidates').fetchone()[0]))
            candidate = repo.candidate(cid,SUBJECT)
            b = await self.seed_b(app)
            self.withdraw(self.evidence('A'))
            pin = repo.pin(candidate)
            proposed = MemoryContinuation(SUBJECT,pin,'adopt',(pin,))
            self.memory.continuation_authority = lambda c,r:r==proposed
            value = fixture.output('adopt'); value['effects'][0].update(target=cid.encode(),expected=1)
            self.adapter.output = wire_canonical(value).encode()
            calls = self.adapter.calls
            with self.assertRaises(ValueError):
                await asyncio.to_thread(app.state.whole_mind_memory_ingress.run,proposed)
            self.assertEqual(self.adapter.calls,calls)
            self.assertEqual(repo.lifecycle(cid,SUBJECT)['status'],'pending')
            proposed = MemoryContinuation(SUBJECT,pin,'retire-deferred',(EvidenceVersionPin.of(b),))
            value = fixture.output('retire-deferred','operation')
            value['effects'][0].update(target=cid.encode(),expected=1,content=None)
            self.adapter.output = wire_canonical(value).encode()
            result = await asyncio.to_thread(app.state.whole_mind_memory_ingress.run,proposed)
            self.assertEqual(result['phase'],'accepted')
        self.assertEqual(repo.lifecycle(cid,SUBJECT)['status'],'retired')
        self.assertEqual(repo.candidate(cid,SUBJECT),candidate)
        self.assertEqual(repo.audit_recovery_state(),(0,0,1,2,1,2))
        self.assertEqual(self.c.execute('SELECT COUNT(*) FROM mind_memory_versions').fetchone()[0],0)
        self.assertEqual(self.c.execute("SELECT COUNT(*) FROM mind_memory_candidate_heads WHERE status='pending'").fetchone()[0],0)
        SceneRepository(self.c).audit_recovery_state()
