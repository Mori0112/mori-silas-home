"""Default-interval mechanism witnesses; not a reproduction of prior round 46."""
from dataclasses import replace
import json
import os
import subprocess
import sys
from threading import Event
import time
import unittest
import uuid
from unittest.mock import patch

from app.db.connection import connect_existing_database
from app.db.message_authority import TurnRepository, MoriMessageInput
from app.db.repositories import DEFAULT_SESSION_ID
from app.whole_mind import scene_runtime as runtime
from tests import test_scene_runtime as fixture


class HeartbeatDiagnosticTests(unittest.TestCase):
    setUp = fixture.SceneRuntimeTests.setUp

    def execution(self):
        now = time.time_ns() // 1000000
        home = TurnRepository(self.c).begin(session_id=DEFAULT_SESSION_ID,
            client_turn_id=str(uuid.uuid4()), kind='submit', request_hash='b'*64,
            mori_messages=(MoriMessageInput(str(uuid.uuid4()),'text','synthetic',None,None,{}),),
            regenerate_from_message_id=None, expected_message_version=None,
            now_ms=now, execution_protocol='scene-v1').snapshot.turn
        composition = runtime.SceneComposition(enabled=True)
        composition.path, composition.budget = self.path, self.budget
        access = replace(self.access, entry='chat', key=home.id, work='home-turn:'+home.id,
                         home_turn=home.id, home_attempt=home.attempt_no)
        e = runtime.SceneExecution(self.c, composition, None, access, home=home)
        e.claim()
        self.assertEqual((composition.lease_ms,composition.heartbeat_ms),(60000,5000))
        return e

    def failed(self, e):
        self.assertTrue(e.pulse.lost.wait(9),'Default heartbeat did not reject')
        e.pulse.thread.join(2)
        self.assertFalse(e.pulse.thread.is_alive())
        self.assertFalse(e.authority())
        self.assertEqual(self.c.execute("SELECT count(*) FROM messages WHERE role='silas'").fetchone()[0],0)
        report = e.pulse.first_failure
        self.assertIsNotNone(report)
        self.assertEqual((report['scene'],report['attempt'],report['fence']),
                         (e.permit.scene.encode(),e.permit.attempt.encode(),e.permit.fence))
        self.assertEqual(set(report), {'contract','stage','exception_type','reason','sqlite_errorcode',
            'sqlite_errorname','scene','attempt','fence','monotonic_ns'})
        print('HEARTBEAT_MECHANISM='+json.dumps(dict(pid=os.getpid(),first=report,
            lost=e.pulse.lost.is_set(),home_pending=e.pending(self.c),
            scene_status=e.repo.read(e.permit.scene)['status'])),flush=True)
        return report

    def test_synchronized_real_sqlite_lock_failure(self):
        e=self.execution();connected=Event();proceed=Event()
        original=runtime.connect_existing_database
        def synchronized(*a,**kw):
            self.assertEqual(kw['timeout_seconds'],0.25)
            c=original(*a,**kw);connected.set()
            if not proceed.wait(3):
                c.close();raise AssertionError('mechanism barrier timed out')
            return c
        with patch.object(runtime,'connect_existing_database',synchronized), e.pulse:
            try:
                self.assertTrue(connected.wait(8))
                self.c.execute('BEGIN IMMEDIATE')
                proceed.set()
                report=self.failed(e)
                self.assertEqual(report['stage'],'begin_immediate')
                self.assertEqual((report['exception_type'],report['sqlite_errorcode'],report['sqlite_errorname']),
                                 ('OperationalError',5,'SQLITE_BUSY'))
            finally:
                proceed.set()
                if self.c.in_transaction:self.c.rollback()

    def test_pending_cancel_before_renew(self):
        e=self.execution()
        self.assertTrue(TurnRepository(self.c).fail(e.home.id,e.home.attempt_no,'MECHANISM_CANCEL',
            _scene_guard=lambda c,r,o: e.authority()).applied)
        with e.pulse:
            report=self.failed(e)
        self.assertEqual((report['stage'],report['reason']),('pending','home_not_pending'))

    def test_fence_mismatch_and_suspended_scene(self):
        for mode in ('fence','suspended'):
            with self.subTest(mode=mode):
                e=self.execution()
                if mode=='fence':e.permit=replace(e.permit,fence=e.permit.fence+1)
                else:e.repo.advance(e.access,e.permit,'suspend',dict(reason='mechanism_stop'))
                with e.pulse:report=self.failed(e)
                self.assertEqual((report['stage'],report['reason']),('renew','stale_scene_author'))
                if mode=='fence':
                    original=replace(e.permit,fence=e.permit.fence-1)
                    e.repo.advance(e.access,original,'suspend',dict(reason='mechanism_cleanup'))

    def test_observer_failure_does_not_restore_authority(self):
        e=self.execution()
        TurnRepository(self.c).fail(e.home.id,e.home.attempt_no,'MECHANISM_CANCEL',_scene_guard=lambda c,r,o:True)
        with patch.object(e.pulse,'_record_failure',side_effect=RuntimeError('synthetic observer unavailable')), e.pulse:
            self.assertTrue(e.pulse.lost.wait(9))
            e.pulse.thread.join(2)
            self.assertFalse(e.authority())
            self.assertIsNone(e.pulse.first_failure)
        self.assertEqual(self.c.execute("SELECT count(*) FROM messages WHERE role='silas'").fetchone()[0],0)

    def test_safe_first_only_even_if_logger_fails(self):
        e=self.execution()
        with patch('app.whole_mind.scene_runtime.logging.Logger.warning',side_effect=RuntimeError('observer')):
            with self.assertRaises(RuntimeError):
                e.pulse._record_failure('connect_configure',ValueError('SECRET_BODY_MUST_NOT_APPEAR'))
        saved=dict(e.pulse.first_failure)
        e.pulse._record_failure('commit',ValueError('replacement'))
        self.assertEqual(e.pulse.first_failure,saved)
        self.assertNotIn('SECRET_BODY',json.dumps(saved))
        self.assertEqual(saved['reason'],'exception')

    def test_real_child_installs_runtime_observation(self):
        child=subprocess.run([sys.executable,'-B','-m','tests.test_scene_heartbeat_diagnostics','--child'],
            capture_output=True,text=True,encoding='utf-8',env=dict(os.environ),timeout=30)
        print(child.stdout,flush=True);print(child.stderr,flush=True)
        self.assertEqual(child.returncode,0)
        values=[json.loads(x.partition('=')[2]) for x in child.stdout.splitlines()
                if x.startswith('HEARTBEAT_MECHANISM=')]
        self.assertEqual(len(values),1)
        self.assertNotEqual(values[0]['pid'],os.getpid())
        self.assertEqual(values[0]['first']['stage'],'begin_immediate')
        self.assertIn('SCENE_HEARTBEAT_FIRST=',child.stderr)

    def test_actual_recent_worker_first_failure_before_original_assertion(self):
        child=subprocess.run([sys.executable,'-B','-m','tests.recent_v3_worker',str(self.path),
            '0','1','short','heartbeat-mechanism'],capture_output=True,text=True,encoding='utf-8',
            env=dict(os.environ),timeout=30)
        print(child.stdout,flush=True);print(child.stderr,flush=True)
        self.assertEqual(child.returncode,1,'Original completion assertion must reject this mechanism')
        rows=[json.loads(x.partition('=')[2]) for x in child.stdout.splitlines() if x.startswith('V3_ROUND=')]
        self.assertEqual(len(rows),1)
        row=rows[0]
        self.assertNotEqual(row['pid'],os.getpid())
        self.assertEqual(row['status'],'failed')
        self.assertEqual((row['controlled'],row['settled'],row['home_silas'],row['failed_turn_silas']),(1,1,0,0))
        self.assertEqual(row['heartbeat_first']['sqlite_errorname'],'SQLITE_BUSY')
        self.assertIn(row['heartbeat_first']['stage'],('connect_configure','begin_immediate'))
        self.assertIn('SCENE_HEARTBEAT_FIRST=',child.stderr)


if __name__=='__main__':
    if sys.argv[1:]==['--child']:
        suite=unittest.defaultTestLoader.loadTestsFromName(
            'test_synchronized_real_sqlite_lock_failure',HeartbeatDiagnosticTests)
        sys.exit(0 if unittest.TextTestRunner(verbosity=2).run(suite).wasSuccessful() else 1)
    unittest.main()
