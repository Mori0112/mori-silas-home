from contextlib import closing
import json
import asyncio
import uuid
import subprocess
import sys
import unittest

from app.db.connection import connect_existing_database
from app.db.migrator import initialize_database
from app.db.repositories import DEFAULT_SESSION_ID
from app.whole_mind.memory_repository import MemoryRepository
from app.whole_mind.scene_repository import SceneRepository
from app.whole_mind.budget_repository import BudgetRepository
from app.whole_mind.memory_input import MemoryContinuation
from app.whole_mind.memory import CandidateId
from app.whole_mind.identity import CANONICAL_SILAS_SUBJECT_ID as SUBJECT
from app.whole_mind.scene import SceneError
from tests import test_memory_core as fixture
from tests.asgi import request


class MemoryProcessTests(unittest.IsolatedAsyncioTestCase):
    setUp = fixture.MemoryCoreTests.setUp
    app = fixture.MemoryCoreTests.app
    body = fixture.MemoryCoreTests.body
    send = fixture.MemoryCoreTests.send

    async def test_continuation_real_exit_same_child_and_atomic_candidate_adoption(self):
        original = self.path
        for phase in ('claimed','sealed','handed_off','returned','memory_owner_group','subjective_committed'):
            with self.subTest(phase=phase):
                self.path = original.parent/('continuation-'+phase+'.sqlite3')
                initialize_database(self.path)
                app = self.app(fixture.output('defer','operation'))
                async with app.router.lifespan_context(app):
                    _, seeded = await self.send(app,self.body())
                    self.assertEqual(seeded['data']['turn']['status'],'completed',seeded)
                result = subprocess.run([sys.executable,'-B','-m','tests.memory_process_support',str(self.path),'continuation',phase],
                                        capture_output=True,timeout=40)
                self.assertEqual(result.returncode,23,result.stderr.decode(errors='replace'))
                with closing(connect_existing_database(self.path)) as c:
                    repo = MemoryRepository(c)
                    cid = CandidateId(uuid.UUID(c.execute('SELECT id FROM mind_memory_candidates').fetchone()[0]))
                    candidate = repo.candidate(cid,SUBJECT)
                    pin = repo.pin(candidate)
                    proposal = MemoryContinuation(SUBJECT,pin,'adopt',(pin,))
                    accepted = phase=='subjective_committed'
                    self.assertEqual(repo.lifecycle(cid,SUBJECT)['status'],'adopted' if accepted else 'pending')
                    old_scene = c.execute("SELECT id FROM mind_scenes WHERE json_extract(data_json,'$.entry')='controlled_nonchat'").fetchone()[0]
                    value = fixture.output('adopt'); value['effects'][0].update(target=cid.encode(),expected=1)
                    app = self.app(value)
                    self.memory.continuation_authority = lambda conn,r:r==proposal
                    async with app.router.lifespan_context(app):
                        if accepted or phase in ('claimed','sealed'):
                            reply = await asyncio.to_thread(app.state.whole_mind_memory_ingress.run,proposal)
                            self.assertEqual(reply['scene'],old_scene)
                            self.assertEqual(reply['phase'],'accepted')
                            self.assertEqual(repo.lifecycle(cid,SUBJECT)['status'],'adopted')
                        else:
                            with self.assertRaises(SceneError):
                                await asyncio.to_thread(app.state.whole_mind_memory_ingress.run,proposal)
                    self.assertEqual(self.adapter.calls,int(phase in ('claimed','sealed')))
                    self.assertEqual(c.execute('SELECT COUNT(*) FROM turns').fetchone()[0],1)
                    chains = [json.loads(r[0]) for r in c.execute("SELECT data_json FROM mind_budget_heads WHERE json_extract(data_json,'$.kind')='chain'")]
                    self.assertEqual(len(chains),2)
                    child = next(v for v in chains if v['parent'])
                    self.assertEqual(child['root'],candidate['origin_chain'])
                    self.assertEqual(child['parent'],candidate['origin_chain'])
                    repo.audit_recovery_state()
                    SceneRepository(c).audit_recovery_state()
                    BudgetRepository(c).audit_recovery_state()

    async def test_real_exit_owner_atomicity_same_scene_unknown_and_reply_continuation(self):
        original = self.path
        for phase in ('claimed','sealed','handed_off','returned','accepting_before_write','memory_owner_group',
                      'accepting_after_write','subjective_committed','before_reply','completed'):
            with self.subTest(phase=phase):
                self.path = original.parent/(phase+'.sqlite3')
                initialize_database(self.path)
                body = self.body()
                result = subprocess.run([sys.executable,'-B','-m','tests.memory_process_support',str(self.path),phase,json.dumps(body)],
                                        capture_output=True,timeout=40)
                self.assertEqual(result.returncode,23,result.stderr.decode(errors='replace'))
                accepted = phase in ('subjective_committed','before_reply','completed')
                before_dispatch = phase in ('claimed','sealed')
                with closing(connect_existing_database(self.path)) as c:
                    self.assertEqual(c.execute('SELECT COUNT(*) FROM mind_memory_versions').fetchone()[0],int(accepted))
                    self.assertEqual(c.execute('SELECT COUNT(*) FROM mind_subjective_commits').fetchone()[0],int(accepted))
                    old_scene = c.execute('SELECT id FROM mind_scenes').fetchone()[0]
                    app = self.app()
                    async with app.router.lifespan_context(app):
                        if phase=='completed':
                            status, reply = await self.send(app,body)
                        else:
                            status, reply = await request(app,'POST',f"/api/sessions/{DEFAULT_SESSION_ID}/turns/{body['client_turn_id']}/retry",
                                                         {'expected_attempt_no':1})
                    if accepted or before_dispatch:
                        self.assertEqual(reply['data']['turn']['status'],'completed',reply)
                        self.assertEqual(MemoryRepository(c).audit_recovery_state(),(1,1,0,0,0,1))
                    else:
                        self.assertEqual(status,409,reply)
                        self.assertEqual(MemoryRepository(c).audit_recovery_state(),(0,0,0,0,0,0))
                    self.assertEqual(self.adapter.calls,int(before_dispatch))
                    self.assertEqual(c.execute('SELECT id FROM mind_scenes').fetchone()[0],old_scene)
                    if phase in ('handed_off','returned'):
                        states = [json.loads(r[0]) for r in c.execute("SELECT data_json FROM mind_budget_heads WHERE json_extract(data_json,'$.kind')='reservation'")]
                        self.assertEqual(len(states),1)
                        self.assertIn(states[0]['state'],('handed_off','unknown'))
                    SceneRepository(c).audit_recovery_state()
                    BudgetRepository(c).audit_recovery_state()
