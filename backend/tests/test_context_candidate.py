"""C1 candidate: actual Home hot/cold paths, independent owner/sink witnesses."""
import asyncio
import json
import time
import unittest
from unittest.mock import patch

from app.db.connection import immediate_transaction
from app.db.repositories import MessageRepository, DEFAULT_SESSION_ID
from app.whole_mind import context_runtime
from app.whole_mind.context_checks import CheckRuntime, ProofReader, PROFILE
from app.whole_mind.context_input import model_message
from app.whole_mind.context_repository import ContextRepository
from app.whole_mind.identity import CANONICAL_SILAS_SUBJECT_ID as SUBJECT
from tests import test_context_early as fixture


class ContextCandidateTests(unittest.IsolatedAsyncioTestCase):
    setUp=fixture.ContextEarlyTests.setUp
    body=fixture.ContextEarlyTests.body
    send=fixture.ContextEarlyTests.send
    app=fixture.ContextEarlyTests.app
    rounds=fixture.ContextEarlyTests.rounds

    async def test_96_hot_then_restart_and_unrelated_history_recheck(self):
        measurements=[]
        original=context_runtime.run_context
        def observe(*args):
            try: return original(*args)
            finally:
                e=args[0]
                measurements.append(dict(stats=e.read_stats,steps=e.reader.check_service.metrics if e.reader else []))
        with patch.object(context_runtime,'run_context',side_effect=observe):
            hot=await self.rounds(96)
        self.assertEqual(hot[-1]['stats']['graph_depth'],96)
        self.assertTrue(all(m['stats']['edges']==31 for m in hot[16:]))
        self.assertTrue(all(m['stats']['proof_reads']==15 for m in hot[16:]))
        old_runtime=self.context.checks.incarnation
        self.assertEqual(self.c.execute('SELECT COUNT(*) FROM mind_context_checks').fetchone()[0],95)
        self.assertEqual(self.c.execute('SELECT COUNT(DISTINCT scope) FROM mind_context_checks').fetchone()[0],1)
        app=self.app()
        self.assertNotEqual(old_runtime,self.context.checks.incarnation)
        async with app.router.lifespan_context(app):
            for kind in ('restart','history-change'):
                if kind=='history-change':
                    # Genuine Home-only unrelated historical message, earlier
                    # than the retained suffix, never adopted as Mind input.
                    repo=MessageRepository(self.c)
                    record=repo.create(session_id=DEFAULT_SESSION_ID,role='system',message_type='text',
                        content='synthetic unrelated old Home record',created_at_ms=1)
                    repo.soft_delete(record.id)
                before=self.c.execute('SELECT COUNT(*) FROM mind_context_checks').fetchone()[0]
                started=time.perf_counter()
                with patch.object(context_runtime,'run_context',side_effect=observe):
                    _,result=await self.send(app,self.body('冷重验后仍接着说'))
                self.assertEqual(result['data']['turn']['status'],'completed',result)
                received=self.adapter.received[-1]['messages']
                turn=result['data']['turn']['id']
                rows=[model_message(r) for r in self.c.execute(
                    'SELECT * FROM messages WHERE session_id=? AND created_at_ms>1 ORDER BY created_at_ms,id',
                    (DEFAULT_SESSION_ID,)) if not(r['turn_id']==turn and r['role']=='silas')]
                self.assertEqual(received,rows[-len(received):])
                count=self.c.execute('SELECT COUNT(*) FROM mind_context_checks').fetchone()[0]
                self.assertGreaterEqual(count-before,96)
                print('C1_COLD='+json.dumps(dict(kind=kind,seconds=time.perf_counter()-started,
                    new_checks=count-before,measurement=measurements[-1]),ensure_ascii=False),flush=True)
        self.assertEqual(self.provider.calls,0)
        self.assertEqual(self.adapter.calls,2)
        self.assertEqual(self.c.execute('SELECT COUNT(*) FROM mind_context_uses').fetchone()[0],98)
        print('C1_HOT_PREPARATION='+json.dumps(measurements[:96],ensure_ascii=False),flush=True)

    async def test_home_mutation_precedes_evidence_sync_and_refuses_far_ancestor(self):
        await self.rounds(24)
        first=self.c.execute("SELECT id FROM messages WHERE role='mori' ORDER BY created_at_ms,id LIMIT 1").fetchone()[0]
        version=self.c.execute('SELECT current_head_version FROM mind_raw_evidence WHERE source_message_id=?',(first,)).fetchone()[0]
        MessageRepository(self.c).soft_delete(first)
        self.assertEqual(self.c.execute('SELECT current_head_version FROM mind_raw_evidence WHERE source_message_id=?',(first,)).fetchone()[0],version)
        app=self.app()
        async with app.router.lifespan_context(app):
            _,result=await self.send(app,self.body('不准缓存漏过远祖撤销'))
        self.assertNotEqual(result['data']['turn']['status'],'completed')
        self.assertEqual(self.adapter.calls,0)
        self.assertEqual(self.c.execute('SELECT COUNT(*) FROM mind_context_uses').fetchone()[0],24)
        self.assertEqual(self.c.execute("SELECT COUNT(*) FROM messages WHERE turn_id=? AND role='silas'",
                         (result['data']['turn']['id'],)).fetchone()[0],0)
