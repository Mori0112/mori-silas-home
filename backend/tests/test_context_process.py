"""Actual process exits with independent Home/Scene/Budget/readback evidence."""
import json
import sqlite3
import subprocess
import sys
import unittest
import uuid
from contextlib import closing

from app.db.connection import connect_existing_database
from app.db.repositories import DEFAULT_SESSION_ID
from app.whole_mind.scene import scene_id
from app.whole_mind.identity import CANONICAL_SILAS_SUBJECT_ID as SUBJECT
from app.whole_mind.scene_repository import SceneRepository
from app.whole_mind.scene_recovery import inspect_effects
from app.whole_mind.budget_repository import BudgetRepository
from app.whole_mind.context_check_audit import ContextCheckAudit
from app.whole_mind.recent_audit import RecentAudit
from tests import test_context_search as search_fixture
from tests.asgi import request


class ContextProcessTests(unittest.IsolatedAsyncioTestCase):
    setUp=search_fixture.ContextSearchTests.setUp
    body=search_fixture.ContextSearchTests.body
    send=search_fixture.ContextSearchTests.send
    seed=search_fixture.ContextSearchTests.seed
    app=search_fixture.ContextSearchTests.app

    async def test_real_exits_same_query_scene_chain_and_no_unknown_replay(self):
        await self.seed()
        seed_path=self.path
        phases={'context_query_accepted':'committed','recall_handed_off':'unknown',
                'recall_supplied':'committed','g1_handoff':'unknown','g1_returned':'unknown',
                'context_before_reply':'result_missing','reply_uncommitted':'result_missing','completed':'completed'}
        for phase,stage in phases.items():
            with self.subTest(phase=phase):
                self.path=seed_path.parent/(phase+'.sqlite3')
                with closing(sqlite3.connect(self.path)) as target:self.c.backup(target)
                body=self.body('进程边界的雨')
                result=subprocess.run([sys.executable,'-B','-m','tests.context_process_support',str(self.path),phase,
                                       json.dumps(body)],capture_output=True,timeout=60)
                self.assertEqual(result.returncode,23,result.stderr.decode(errors='replace'))
                with closing(connect_existing_database(self.path)) as c:
                    turn=c.execute('SELECT id FROM turns WHERE client_turn_id=?',(body['client_turn_id'],)).fetchone()[0]
                    identity=scene_id(SUBJECT,'chat',turn)
                    report=inspect_effects(c,identity);self.assertEqual(report.stage,stage,report)
                    saved=SceneRepository(c).snapshot(identity)
                    query=c.execute('SELECT data_json FROM mind_recall_requests WHERE scene_id=?',(identity.encode(),)).fetchone()[0]
                    if phase=='reply_uncommitted':
                        self.assertEqual(c.execute('SELECT count(*) FROM home_reply_acceptances WHERE turn_id=?',(turn,)).fetchone()[0],0)
                        self.assertEqual(c.execute('SELECT count(*) FROM mind_context_uses WHERE scene_id=?',(identity.encode(),)).fetchone()[0],0)
                    app=self.app()
                    async with app.router.lifespan_context(app):
                        if stage=='completed': _,reply=await self.send(app,body)
                        else: _,reply=await request(app,'POST',f'/api/sessions/{DEFAULT_SESSION_ID}/turns/{body["client_turn_id"]}/retry',
                                                  {'expected_attempt_no':1})
                    if stage in ('committed','completed'):
                        self.assertEqual(reply['data']['turn']['status'],'completed',reply)
                        self.assertEqual(self.adapter.calls,0 if stage=='completed' else 1)
                    else:
                        self.assertEqual(self.adapter.calls,0)
                        self.assertEqual(c.execute("SELECT count(*) FROM messages WHERE turn_id=? AND role='silas'",(turn,)).fetchone()[0],0)
                    self.assertEqual(self.provider.calls,0)
                    self.assertEqual(SceneRepository(c).snapshot(identity),saved)
                    self.assertEqual(c.execute('SELECT data_json FROM mind_recall_requests WHERE scene_id=?',(identity.encode(),)).fetchone()[0],query)
                    chain=BudgetRepository(c).read(saved['chain'])
                    self.assertEqual(chain['initial_cap'],[4,100000,10000])
                    if stage=='unknown':
                        pools=[BudgetRepository(c).read(p) for p in chain['pools']]
                        self.assertTrue(all(p['held'][0]>=1 for p in pools))
                    BudgetRepository(c).audit_recovery_state()
                    ContextCheckAudit(c).audit_recovery_state()
                    RecentAudit(c).audit_recovery_state()
                    print('CONTEXT_PROCESS='+json.dumps(dict(phase=phase,stage=stage,new_generations=self.adapter.calls,
                        chain=saved['chain'],scene=identity.encode(),reply_count=c.execute(
                        "SELECT count(*) FROM messages WHERE turn_id=? AND role='silas'",(turn,)).fetchone()[0])),flush=True)
