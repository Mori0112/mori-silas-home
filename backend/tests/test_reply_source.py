"""G1: actual Home acceptance and exact expression reads, not output fixtures."""
from contextlib import closing
from dataclasses import replace
import sqlite3
import subprocess
import sys
import unittest
from unittest.mock import patch
import uuid

from app.db import reply_acceptance
from app.db.connection import connect_existing_database
from app.db.message_authority import TurnRepository, ProviderMessage
from app.db.repositories import MessageRepository, DEFAULT_SESSION_ID
from app.whole_mind.identity import CANONICAL_SILAS_SUBJECT_ID as SUBJECT, SubjectId
from app.whole_mind.reply_source import ReplyReference, ReplyReadScope, ReplySourceReader, ReplySourceRepository
from tests import test_memory_core as memory
from tests import test_scene_dispatch as scene


class ReplySourceTests(unittest.IsolatedAsyncioTestCase):
    setUp = scene.SceneDispatchTests.setUp
    body = scene.SceneDispatchTests.body
    send = scene.SceneDispatchTests.send
    app = memory.MemoryCoreTests.app

    def latest(self):
        return self.c.execute("SELECT * FROM messages WHERE role='silas' ORDER BY created_at_ms DESC,id DESC LIMIT 1").fetchone()

    def reader(self, row, purpose='historical-expression', **changes):
        scope = ReplyReadScope(SUBJECT, 'formation-review:test', 'controlled-byte-config-v1', purpose,
                              (ReplyReference(row['turn_id'], row['id'], row['version']),), 1000, 2000)
        scope = replace(scope, **changes)
        return ReplySourceReader(self.c, scope, enabled=True, guard=lambda c,s: True, clock=lambda: 1001)

    async def accepted(self, **kwargs):
        app = self.app(**kwargs)
        async with app.router.lifespan_context(app):
            _, value = await self.send(app, self.body())
        self.assertEqual(value['data']['turn']['status'], 'completed', value)
        return self.latest()

    async def test_memory_commit_before_reply_is_not_accepted_expression(self):
        observed = []
        def fail(phase):
            if phase == 'before_reply':
                with closing(connect_existing_database(self.path)) as observer:
                    observed.append((observer.execute('SELECT COUNT(*) FROM mind_subjective_commits').fetchone()[0],
                                     observer.execute('SELECT COUNT(*) FROM home_reply_acceptances').fetchone()[0],
                                     observer.execute("SELECT COUNT(*) FROM messages WHERE role='silas'").fetchone()[0]))
                raise RuntimeError('G1 explicit failure after Memory acceptance, before Home reply')
        app = self.app(hook=fail)
        async with app.router.lifespan_context(app):
            _, value = await self.send(app, self.body())
        self.assertEqual(value['data']['turn']['status'], 'failed', value)
        self.assertEqual(observed, [(1,0,0)])
        self.assertEqual(self.c.execute('SELECT COUNT(*) FROM home_reply_acceptances').fetchone()[0], 0)
        print('G1_MEMORY_ACCEPTED_WITHOUT_HOME_REPLY_IS_NOT_A_SOURCE', flush=True)

    async def test_completion_witness_visible_only_after_outer_commit_and_replay(self):
        seen = []
        original = reply_acceptance.record_completion
        def observe(c, turn):
            original(c, turn)
            with closing(connect_existing_database(self.path)) as observer:
                with self.assertRaisesRegex(ValueError, 'Missing canonical'):
                    reply_acceptance.read_completion(observer, turn['id'])
                seen.append(observer.execute('SELECT COUNT(*) FROM home_reply_acceptances').fetchone()[0])
        with patch.object(reply_acceptance, 'record_completion', side_effect=observe):
            row = await self.accepted()
        self.assertEqual(seen, [0])
        acceptance, rows = reply_acceptance.read_completion(self.c, row['turn_id'])
        self.assertEqual([r['id'] for r in rows], [row['id']])
        reader = self.reader(row)
        identity, = reader.capture(reader.scope)
        self.assertEqual(reader.capture(reader.scope), (identity,))
        value = reader.read(reader.scope, identity)
        self.assertEqual(value['use'], 'expression-occurrence-only')
        self.assertEqual(value['producer_status'], 'complete')
        self.assertEqual(ReplySourceRepository(self.c).audit_recovery_state(), 1)
        # Actual Home replay neither issues a new message nor a new witness.
        result = TurnRepository(self.c).complete(row['turn_id'], acceptance['attempt'], [])
        self.assertFalse(result.applied)
        self.assertEqual(self.c.execute('SELECT COUNT(*) FROM home_reply_acceptances').fetchone()[0], 1)

    async def test_home_witness_failure_rolls_back_reply_but_not_earlier_memory(self):
        original = reply_acceptance.record_completion
        def fail(c, turn):
            original(c, turn)
            raise RuntimeError('G1 abort final Home transaction')
        app = self.app()
        with patch.object(reply_acceptance, 'record_completion', side_effect=fail):
            async with app.router.lifespan_context(app):
                _, result = await self.send(app, self.body())
        self.assertEqual(result['data']['turn']['status'], 'failed')
        self.assertEqual(self.c.execute("SELECT COUNT(*) FROM messages WHERE role='silas'").fetchone()[0], 0)
        self.assertEqual(self.c.execute('SELECT COUNT(*) FROM home_reply_acceptances').fetchone()[0], 0)
        self.assertEqual(self.c.execute('SELECT COUNT(*) FROM mind_subjective_commits').fetchone()[0], 1)

    async def test_no_effect_reply_does_not_manufacture_commit_and_legacy_is_unknown(self):
        value = memory.output()
        value.update(effects=[], reply_basis='independent')
        row = await self.accepted(value=value)
        self.assertEqual(self.c.execute('SELECT COUNT(*) FROM mind_subjective_commits').fetchone()[0], 0)
        reader = self.reader(row)
        identity, = reader.capture(reader.scope)
        self.assertEqual(reader.read(reader.scope, identity)['producer_status'], 'complete')
        app = scene.SceneDispatchTests.app(self, mode='off')
        async with app.router.lifespan_context(app):
            _, result = await self.send(app, self.body('ordinary Off reply'))
        self.assertEqual(result['data']['turn']['status'], 'completed')
        # The Home witness did not perform a Mind capture on the Off path.
        self.assertEqual(self.c.execute('SELECT COUNT(*) FROM mind_reply_bindings').fetchone()[0], 1)
        reader = self.reader(self.latest())
        identity, = reader.capture(reader.scope)  # New explicit controlled read, not Off authority.
        self.assertEqual(reader.read(reader.scope, identity)['producer_status'], 'unknown')

    async def test_forged_member_version_subject_or_expired_grant_has_zero_writes(self):
        row = await self.accepted()
        reader = self.reader(row)
        for changes in ({'references': (ReplyReference(row['turn_id'], row['id'], row['version']+1),)},
                        {'references': (ReplyReference(row['turn_id'], str(uuid.uuid4()), 1),)},
                        {'subject': SubjectId(uuid.uuid4())}):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                other = self.reader(row, **changes)
                other.capture(other.scope)
        reader.clock = lambda: 2000
        with self.assertRaises(ValueError): reader.capture(reader.scope)
        reader.clock = lambda: 999
        with self.assertRaises(ValueError): reader.capture(reader.scope)
        reader.clock = lambda: 1001
        reader.guard = lambda c,s: False
        with self.assertRaises(ValueError): reader.capture(reader.scope)
        self.assertEqual(self.c.execute('SELECT COUNT(*) FROM mind_reply_bindings').fetchone()[0], 0)
        # A role='silas' row attached to a completed turn is not in its accepted batch.
        MessageRepository(self.c).create(session_id=row['session_id'],role='silas',message_type='text',
            content='forged unaccepted row',status='sent',turn_id=row['turn_id'])
        with self.assertRaises(ValueError): self.reader(row).capture(self.reader(row).scope)
        self.assertEqual(self.c.execute('SELECT COUNT(*) FROM mind_reply_bindings').fetchone()[0], 0)

    async def test_favorite_same_occurrence_regenerate_history_not_current(self):
        row = await self.accepted()
        reader = self.reader(row)
        identity, = reader.capture(reader.scope)
        MessageRepository(self.c).set_favorite_for_session(row['session_id'], row['id'], is_favorite=True,
                                                         expected_version=row['version'])
        self.assertEqual(reader.read(reader.scope, identity)['source_binding'], identity)
        favorite = self.latest()
        repo = TurnRepository(self.c)
        next_turn = repo.begin(session_id=DEFAULT_SESSION_ID,client_turn_id=str(uuid.uuid4()),kind='regenerate',
            request_hash=reply_acceptance.digest('controlled-regeneration'),mori_messages=(),regenerate_from_message_id=row['id'],
            expected_message_version=favorite['version']).snapshot.turn
        result = repo.complete(next_turn.id,1,(ProviderMessage('text','new distinct acceptance',{}),))
        self.assertTrue(result.applied)
        self.assertNotEqual(self.latest()['id'], row['id'])
        self.assertEqual(reader.read(reader.scope, identity)['source_binding'], identity)
        old = self.c.execute('SELECT * FROM messages WHERE id=?',(row['id'],)).fetchone()
        current_reader = self.reader(old,'current-expression')
        with self.assertRaises(ValueError): current_reader.capture(current_reader.scope)
        self.assertEqual(ReplySourceRepository(self.c).audit_recovery_state(), 1)

    async def test_recall_user_delete_block_new_content_not_historical_audit(self):
        row = await self.accepted()
        reader = self.reader(row)
        identity, = reader.capture(reader.scope)
        MessageRepository(self.c).recall_for_session(row['session_id'],row['id'],expected_version=row['version'])
        with self.assertRaises(ValueError): reader.read(reader.scope,identity)
        self.assertEqual(ReplySourceRepository(self.c).audit_recovery_state(),1)
        MessageRepository(self.c).soft_delete(row['id'])
        with self.assertRaises(ValueError): reader.read(reader.scope,identity)
        self.assertEqual(ReplySourceRepository(self.c).audit_recovery_state(),1)

    def test_real_process_exit_before_and_after_home_acceptance_commit(self):
        worker = '''
import os, sys
from app.db.connection import connect_existing_database
from app.db.message_authority import TurnRepository, ProviderMessage
from app.db import reply_acceptance
c = connect_existing_database(sys.argv[1])
original = reply_acceptance.record_completion
if sys.argv[3] == 'before_commit':
    def stop(c, turn):
        original(c, turn)
        os._exit(71)
    reply_acceptance.record_completion = stop
TurnRepository(c).complete(sys.argv[2], 1, (ProviderMessage('text', 'actual child accepted reply', {}),))
os._exit(72)
'''
        for phase in ('before_commit','after_commit'):
            turn = TurnRepository(self.c).begin(session_id=DEFAULT_SESSION_ID,client_turn_id=str(uuid.uuid4()),
                kind='submit',request_hash=reply_acceptance.digest(phase),mori_messages=(),
                regenerate_from_message_id=None,expected_message_version=None).snapshot.turn
            child = subprocess.run([sys.executable,'-B','-c',worker,str(self.path),turn.id,phase],
                                   capture_output=True,timeout=30)
            self.assertEqual(child.returncode, 71 if phase=='before_commit' else 72,child.stderr.decode())
            with closing(connect_existing_database(self.path)) as restarted:
                if phase=='before_commit':
                    with self.assertRaises(ValueError): reply_acceptance.read_completion(restarted,turn.id)
                    self.assertEqual(restarted.execute("SELECT COUNT(*) FROM messages WHERE turn_id=? AND role='silas'",
                                                      (turn.id,)).fetchone()[0],0)
                    TurnRepository(restarted).fail(turn.id,1,'G1_PROCESS_EXIT')
                else:
                    accepted, rows = reply_acceptance.read_completion(restarted,turn.id)
                    self.assertEqual(len(rows),1)
                    self.assertEqual(accepted['attempt'],1)
                    self.assertFalse(TurnRepository(restarted).complete(turn.id,1,()).applied)
            print('G1_REAL_PROCESS_EXIT=' + phase,flush=True)

    async def test_source_binding_conflict_guards_and_scope_cannot_upgrade_to_fact(self):
        row = await self.accepted()
        reader = self.reader(row)
        identity, = reader.capture(reader.scope)
        with self.assertRaises(ValueError):
            reader.read(replace(reader.scope,purpose='semantic-reuse'),identity)
        semantic = self.reader(row,'semantic-reuse')
        with self.assertRaisesRegex(ValueError,'composed final gate'):
            semantic.read(semantic.scope,identity)
        for table in ('home_reply_acceptances','mind_reply_bindings'):
            for sql in (f'DELETE FROM {table}',f'UPDATE {table} SET digest=digest',
                        f'INSERT OR REPLACE INTO {table} SELECT * FROM {table}'):
                with self.assertRaises(sqlite3.IntegrityError): self.c.execute(sql)
            with self.assertRaises(sqlite3.OperationalError): self.c.execute(f'SELECT rowid FROM {table}')
        self.assertEqual(ReplySourceRepository(self.c).audit_recovery_state(),1)
