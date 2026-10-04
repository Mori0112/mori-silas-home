"""C1 rejection/temporal/SQL witnesses; synthetic data and real Home owners."""
import json
from tests.context_test_scope import supported


def load_tests(loader, tests, pattern):
    return supported(tests)
import sqlite3
import unittest
from contextlib import closing
from unittest.mock import patch

from app.db.connection import immediate_transaction, connect_existing_database
from app.whole_mind.context_checks import ProofReader, ComposedSourceCheck
from app.whole_mind.context_check_audit import ContextCheckAudit
from app.whole_mind.context_input import RecentReader
from app.whole_mind.context_repository import ContextRepository
from app.whole_mind.identity import CANONICAL_SILAS_SUBJECT_ID as SUBJECT
from app.whole_mind.source_lineage import SourceChangeScope, EvidenceUsePurpose
from tests import test_context_review as old
from tests import test_context_early as early


class ContextCandidateBoundaryTests(unittest.IsolatedAsyncioTestCase):
    setUp=old.ContextReviewTests.setUp
    body=old.ContextReviewTests.body
    send=old.ContextReviewTests.send
    accepted=old.ContextReviewTests.accepted
    app=early.ContextEarlyTests.app

    async def test_future_boundary_invalidates_proof_without_new_pin_then_ends(self):
        original=old.change_for
        def change(*args,**kw):
            scope=kw['scope']
            kw['scope']=SourceChangeScope(scope.purpose,scope.from_ms,scope.from_ms+5000)
            return original(*args,**kw)
        with patch.object(old,'change_for',side_effect=change):
            await self.accepted(future=True)
        app=self.app()
        def hook(phase):
            if phase=='context_before_reply': self.scene.clock=lambda:self.after
        self.scene.phase_hook=hook
        async with app.router.lifespan_context(app):
            _,result=await self.send(app,self.body('已经计量但不得以过期材料完成回复'))
        self.assertEqual(result['data']['turn']['status'],'failed')
        self.assertEqual(self.adapter.calls,1)  # before the future restriction
        self.assertEqual(self.c.execute('SELECT COUNT(*) FROM mind_context_uses').fetchone()[0],1)
        proofs=[json.loads(r[0]) for r in self.c.execute('SELECT data_json FROM mind_context_checks')]
        self.assertTrue(proofs)
        self.assertTrue(all(p['until']==self.after for p in proofs))
        with immediate_transaction(self.c):
            p=proofs[0]
            reader=ProofReader(self.c,SUBJECT,p['barrier'],self.after)
            self.assertIsNone(reader.get(p['producer']))
        self.assertEqual(self.c.execute('SELECT COUNT(*) FROM mind_evidence_source_lineage').fetchone()[0],1)
        # A newly authorized Scene after the interval ends can rebuild; nothing
        # silently updates the old pin or clears an owner's semantic obligation.
        app=self.app(); self.scene.clock=lambda:self.after+5000
        async with app.router.lifespan_context(app):
            _,done=await self.send(app,self.body('现在限定时段已结束'))
        self.assertEqual(done['data']['turn']['status'],'completed',done)
        self.assertEqual(self.adapter.calls,1)
        ContextCheckAudit(self.c).audit_recovery_state()

    async def test_clock_rollback_and_schema_change_never_reuse(self):
        await self.accepted()
        app=self.app()
        async with app.router.lifespan_context(app):
            await self.send(app,self.body('形成一个可验证子记录'))
        runtime=self.context.checks
        old_incarnation=runtime.incarnation
        with immediate_transaction(self.c), self.assertRaisesRegex(ValueError,'clock discontinuity'):
            runtime.scope(self.c,SUBJECT,'controlled-byte-config-v1',runtime.last_time-1)
        self.assertNotEqual(old_incarnation,runtime.incarnation)
        self.c.execute('BEGIN')
        try:
            self.c.execute('DROP TRIGGER mind_context_checks_no_update')
            with self.assertRaisesRegex(ValueError,'schema changed'):
                runtime.scope(self.c,SUBJECT,'controlled-byte-config-v1',runtime.last_time+1)
        finally: self.c.rollback()

    async def test_immutable_keys_missing_child_and_mixed_scope_audit(self):
        await self.accepted()
        app=self.app()
        async with app.router.lifespan_context(app):
            await self.send(app,self.body('第二轮'))
            await self.send(app,self.body('第三轮'))
        audit=ContextCheckAudit(self.c); before=audit.audit_recovery_state()
        for table in ('mind_context_checks','mind_context_check_edges','mind_context_rechecks'):
            for command in ('DELETE FROM '+table,'INSERT OR REPLACE INTO '+table+' SELECT * FROM '+table):
                with self.assertRaises(sqlite3.IntegrityError): self.c.execute(command)
            with self.assertRaises(sqlite3.OperationalError): self.c.execute('SELECT rowid FROM '+table)
        for table in ('mind_context_checks','mind_context_rechecks'):
            with self.assertRaises(sqlite3.IntegrityError): self.c.execute('UPDATE '+table+' SET digest=digest')
        with self.assertRaises(sqlite3.IntegrityError):
            self.c.execute('UPDATE mind_context_check_edges SET ordinal=ordinal')
        self.c.execute('BEGIN')
        try:
            self.c.execute('DROP TRIGGER mind_context_check_edges_no_delete')
            self.c.execute('DELETE FROM mind_context_check_edges WHERE check_id=(SELECT id FROM mind_context_checks LIMIT 1)')
            with self.assertRaisesRegex(ValueError,'direct edges'): audit.audit_recovery_state()
        finally: self.c.rollback()
        self.assertEqual(audit.audit_recovery_state(),before)

    async def test_current_authorization_lost_after_preparation_no_dispatch(self):
        await self.accepted()
        app=self.app(); allowed=[True]
        self.context.authorize=lambda *args:allowed[0]
        def hook(phase):
            if phase=='context_recheck_step': allowed[0]=False
        self.scene.phase_hook=hook
        async with app.router.lifespan_context(app):
            _,result=await self.send(app,self.body('撤销当前请求读权'))
        self.assertNotEqual(result['data']['turn']['status'],'completed')
        self.assertEqual(self.adapter.calls,0)
        self.assertEqual(self.c.execute('SELECT COUNT(*) FROM mind_context_uses').fetchone()[0],1)

    async def test_legacy_profile_and_home_replace_barrier(self):
        await self.accepted(context=False,multi=True)
        app=self.app()
        async with app.router.lifespan_context(app):
            _,result=await self.send(app,self.body('保留旧provider的确切输入'))
        self.assertEqual(result['data']['turn']['status'],'completed',result)
        values=[json.loads(r[0]) for r in self.c.execute('SELECT data_json FROM mind_context_checks')]
        self.assertEqual(values[0]['producer']['kind'],'provider')
        self.assertEqual(len(values[0]['inputs']),2)
        self.assertTrue(all(v['source']['role']=='semantic_content' for v in values[0]['inputs']))
        ContextCheckAudit(self.c).audit_recovery_state()
        before=self.c.execute('SELECT revision FROM home_history_revision').fetchone()[0]
        row=self.c.execute("SELECT * FROM messages WHERE turn_id=? AND role='silas' LIMIT 1",(self.turn,)).fetchone()
        # Exact outer REPLACE is still a mutation; unchanged text is no bypass.
        self.c.execute('INSERT OR REPLACE INTO messages VALUES('+','.join('?' for _ in row)+')',tuple(row))
        self.assertGreater(self.c.execute('SELECT revision FROM home_history_revision').fetchone()[0],before)
