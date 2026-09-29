"""Independent pre-review findings: real owners, disposable Home only."""
import json
import asyncio
import uuid
import unittest

from app.whole_mind.memory_repository import MemoryRepository
from app.whole_mind.memory import CandidateId
from app.whole_mind.identity import CANONICAL_SILAS_SUBJECT_ID as SUBJECT
from app.whole_mind.scene import SceneId, SceneError, canonical, digest
from app.whole_mind.budget import canonical as wire_canonical
from app.whole_mind.memory_input import MemoryContinuation
from app.whole_mind.raw_evidence import RawEvidenceId
from app.whole_mind.raw_evidence_repository import RawEvidenceRepository
from app.whole_mind.source_lineage import EvidenceVersionPin
from tests import test_memory_core as fixture


class MemoryPreReviewTests(unittest.IsolatedAsyncioTestCase):
    setUp = fixture.MemoryCoreTests.setUp
    app = fixture.MemoryCoreTests.app
    body = fixture.MemoryCoreTests.body
    send = fixture.MemoryCoreTests.send

    async def test_closed_candidate_history_rejects_self_consistent_corruption(self):
        app = self.app(fixture.output('defer','operation'))
        async with app.router.lifespan_context(app):
            _, reply = await self.send(app,self.body())
            self.assertEqual(reply['data']['turn']['status'],'completed',reply)
        repo = MemoryRepository(self.c)
        original = json.loads(self.c.execute('SELECT data_json FROM mind_memory_candidate_events').fetchone()[0])
        changes = {'contract':'unknown-v99','version':99,'scene':str(uuid.uuid4()),
                   'accepted_at_ms':-1,'manifest':'f'*64,'memory':{},'extra':'unknown'}
        for field,replacement in changes.items():
            with self.subTest(field=field):
                self.c.execute('SAVEPOINT corrupt_case')
                try:
                    value = dict(original); value[field]=replacement
                    guard = self.c.execute("SELECT sql FROM sqlite_schema WHERE name='mind_memory_candidate_events_no_update'").fetchone()[0]
                    self.c.execute('DROP TRIGGER mind_memory_candidate_events_no_update')
                    self.c.execute('UPDATE mind_memory_candidate_events SET data_json=?,digest=?',(canonical(value),digest(value)))
                    self.c.execute(guard)
                    self.assertEqual(self.c.execute("SELECT sql FROM sqlite_schema WHERE name='mind_memory_candidate_events_no_update'").fetchone()[0],guard)
                    # Digest and schema remain coherent: this probes owner
                    # semantic readback, not a checksum-only corruption test.
                    with self.assertRaises((SceneError,KeyError,ValueError)):
                        repo.audit_recovery_state()
                finally:
                    self.c.execute('ROLLBACK TO corrupt_case'); self.c.execute('RELEASE corrupt_case')
        self.assertEqual(repo.audit_recovery_state(),(0,0,1,1,1,1))
        # An exact canonical orphan must still fail the indexed absence check.
        self.c.execute('SAVEPOINT orphan_case')
        try:
            self.c.execute('DROP TRIGGER mind_memory_uses_no_delete')
            self.c.execute('DELETE FROM mind_memory_uses')
            self.c.execute('DROP TRIGGER mind_subjective_commits_no_delete')
            self.c.execute('DELETE FROM mind_subjective_commits')
            with self.assertRaisesRegex(SceneError,'Orphan Memory operation'):
                repo.commit_for_scene(SceneId(uuid.UUID(original['scene'])))
        finally:
            self.c.execute('ROLLBACK TO orphan_case'); self.c.execute('RELEASE orphan_case')

    async def terminal_corruption(self,operation):
        app = self.app(fixture.output('defer','operation'))
        async with app.router.lifespan_context(app):
            _, reply = await self.send(app,self.body())
            self.assertEqual(reply['data']['turn']['status'],'completed',reply)
            repo = MemoryRepository(self.c)
            cid = CandidateId(uuid.UUID(self.c.execute('SELECT id FROM mind_memory_candidates').fetchone()[0]))
            pin = repo.pin(repo.candidate(cid,SUBJECT))
            sources = (pin,)
            if operation=='retire-deferred':
                source = RawEvidenceRepository(self.c).get_by_id(RawEvidenceId.from_database(
                    self.c.execute('SELECT id FROM mind_raw_evidence').fetchone()[0]))
                sources = (EvidenceVersionPin.of(source),)
            request = MemoryContinuation(SUBJECT,pin,operation,sources)
            self.memory.continuation_authority=lambda c,r:r==request
            value = fixture.output(operation,'operation')
            value['effects'][0].update(target=cid.encode(),expected=1)
            if operation=='retire-deferred': value['effects'][0]['content']=None
            self.adapter.output=wire_canonical(value).encode()
            result = await asyncio.to_thread(app.state.whole_mind_memory_ingress.run,request)
            self.assertEqual(result['phase'],'accepted')
        original = json.loads(self.c.execute('SELECT data_json FROM mind_memory_candidate_events WHERE sequence=2').fetchone()[0])
        expected = repo.audit_recovery_state()
        for field,replacement in {'contract':'unknown','version':True,'manifest':'f'*64,'memory':{},'scene':str(uuid.uuid4()),'accepted_at_ms':0}.items():
            with self.subTest(field=field):
                self.c.execute('SAVEPOINT corrupt_case')
                try:
                    value = dict(original); value[field]=replacement
                    guard = self.c.execute("SELECT sql FROM sqlite_schema WHERE name='mind_memory_candidate_events_no_update'").fetchone()[0]
                    self.c.execute('DROP TRIGGER mind_memory_candidate_events_no_update')
                    self.c.execute('UPDATE mind_memory_candidate_events SET data_json=?,digest=? WHERE sequence=2',(canonical(value),digest(value)))
                    self.c.execute(guard)
                    self.assertEqual(self.c.execute("SELECT sql FROM sqlite_schema WHERE name='mind_memory_candidate_events_no_update'").fetchone()[0],guard)
                    with self.assertRaises((SceneError,KeyError,ValueError)): repo.audit_recovery_state()
                finally:
                    self.c.execute('ROLLBACK TO corrupt_case'); self.c.execute('RELEASE corrupt_case')
        self.assertEqual(repo.audit_recovery_state(),expected)

    async def test_adopted_event_closed_binding(self):
        await self.terminal_corruption('adopt')

    async def test_retired_event_closed_binding(self):
        await self.terminal_corruption('retire-deferred')

    async def test_missing_commit_lookup_work_does_not_scale_with_other_history(self):
        repo = MemoryRepository(self.c)
        missing = SceneId(uuid.uuid4())
        def measured():
            work = [0]
            def step(): work[0]+=1; return 0
            self.c.set_progress_handler(step,1)
            try:
                for _ in range(10): self.assertIsNone(repo.commit_for_scene(missing))
            finally: self.c.set_progress_handler(None,0)
            return work[0]
        before = measured()
        app = self.app(fixture.output('defer','operation'))
        tick = [1000]; self.budget.clock=lambda:tick[0]
        async with app.router.lifespan_context(app):
            for n in range(64):
                tick[0]+=1001
                _, reply = await self.send(app,self.body(str(n)))
                self.assertEqual(reply['data']['turn']['status'],'completed',reply)
            after = measured()
            print(f'P2-2 missing-Commit VM steps: empty={before}, 64 unrelated candidates={after}',flush=True)
            # Ten indexed probes can gain only logarithmic B-tree navigation;
            # the old full JSON table scans exceed this by thousands of steps.
            self.assertLessEqual(after,before+500)
            value = fixture.output(); self.adapter.output=wire_canonical(value).encode()
            tick[0]+=1001
            _, reply = await self.send(app,self.body('new scene after unrelated history'))
            self.assertEqual(reply['data']['turn']['status'],'completed',reply)
        self.assertEqual(repo.audit_recovery_state(),(1,1,64,64,64,65))


if __name__=='__main__': unittest.main(verbosity=2)
