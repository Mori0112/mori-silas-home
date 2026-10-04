"""Mandatory historical safety, separate from any C1 runtime promise."""
import unittest
import json
import sqlite3
from unittest.mock import patch

from app.whole_mind.context_check_audit import ContextCheckAudit
from tests.context_pinned_c1_support import install_history
from tests import test_recent_disclosure as fixture


class ContextPinnedHistoryTests(unittest.IsolatedAsyncioTestCase):
    setUp=fixture.RecentDisclosureTests.setUp
    app=fixture.RecentDisclosureTests.app
    body=fixture.RecentDisclosureTests.body
    send=fixture.RecentDisclosureTests.send

    def test_real_pinned_nonempty_history_upgrades_and_strictly_reads(self):
        before=install_history(self)
        counts=ContextCheckAudit(self.c).audit_recovery_state()
        self.assertEqual(counts,tuple(len(before[t]) for t in before))
        self.assertEqual(list(self.c.execute('PRAGMA foreign_key_check')),[])
        print('PINNED_C1_CURRENT_READBACK='+repr(counts),flush=True)

    def test_pinned_history_immutability_and_corruption_refusal(self):
        install_history(self)
        audit=ContextCheckAudit(self.c);before=audit.audit_recovery_state()
        for table in ('mind_context_checks','mind_context_check_edges','mind_context_rechecks'):
            for sql in ('DELETE FROM '+table,'INSERT OR REPLACE INTO '+table+' SELECT * FROM '+table):
                with self.assertRaises(sqlite3.IntegrityError):self.c.execute(sql)
            with self.assertRaises(sqlite3.OperationalError):self.c.execute('SELECT rowid FROM '+table)
            column='ordinal' if table.endswith('edges') else 'digest'
            with self.assertRaises(sqlite3.IntegrityError):self.c.execute('UPDATE '+table+' SET '+column+'='+column)
        for mutation in ('missing-edge','missing-child','missing-page','changed-job','wrong-digest'):
            self.c.execute('BEGIN')
            try:
                for row in self.c.execute("SELECT name FROM sqlite_schema WHERE type='trigger' AND tbl_name IN ('mind_context_checks','mind_context_check_edges','mind_context_rechecks')").fetchall():
                    self.c.execute('DROP TRIGGER "'+row[0]+'"')
                if mutation=='missing-edge':
                    changed=self.c.execute('DELETE FROM mind_context_check_edges WHERE check_id=(SELECT id FROM mind_context_checks LIMIT 1)').rowcount
                    self.assertGreater(changed,0)
                elif mutation=='missing-child':
                    # Even with immutability triggers removed on this rolled-
                    # back corrupt-store probe, the real FK blocks a dangling
                    # child. Do not disable it to pretend this was a reader case.
                    with self.assertRaises(sqlite3.IntegrityError):
                        self.c.execute('DELETE FROM mind_context_checks WHERE id=(SELECT child_id FROM mind_context_check_edges WHERE child_id IS NOT NULL LIMIT 1)')
                elif mutation=='missing-page':
                    changed=self.c.execute('DELETE FROM mind_context_rechecks WHERE sequence=1 AND id IN (SELECT id FROM mind_context_rechecks WHERE sequence=2)').rowcount
                    self.assertGreater(changed,0)
                elif mutation=='changed-job':
                    from app.whole_mind.scene import canonical,digest
                    row=self.c.execute('SELECT * FROM mind_context_rechecks WHERE sequence=2 LIMIT 1').fetchone()
                    value=json.loads(row['data_json']);value['barrier']['home']+=1
                    self.assertEqual(self.c.execute('UPDATE mind_context_rechecks SET data_json=?,digest=? WHERE id=? AND sequence=?',
                        (canonical(value),digest(value),row['id'],row['sequence'])).rowcount,1)
                else:self.assertGreater(self.c.execute("UPDATE mind_context_checks SET digest=?",('0'*64,)).rowcount,0)
                if mutation=='missing-child':self.assertEqual(audit.audit_recovery_state(),before)
                else:
                    with self.assertRaises(ValueError,msg=mutation):audit.audit_recovery_state()
            finally:self.c.rollback()
            self.assertEqual(audit.audit_recovery_state(),before)
            print('PINNED_CORRUPTION='+json.dumps(dict(case=mutation,result='FK_REFUSED' if mutation=='missing-child' else 'AUDIT_REFUSED',rollback_unchanged=True)),flush=True)

    async def test_old_null_profile_pending_cannot_resume_as_recent_or_c1(self):
        from tests.asgi import request
        from app.db.repositories import DEFAULT_SESSION_ID
        install_history(self,pending=True)
        before=ContextCheckAudit(self.c).audit_recovery_state()
        paid=self.c.execute("SELECT count(*) FROM mind_budget_heads WHERE json_extract(data_json,'$.state')='settled'").fetchone()[0]
        self.assertEqual(paid,11)
        with patch('app.whole_mind.context_checks.CheckRuntime',side_effect=AssertionError('C1 constructed')) as engine, \
             patch('app.whole_mind.context_checks.CheckService',side_effect=AssertionError('C1 selected')) as service:
            app=self.app()
            async with app.router.lifespan_context(app):
                code,result=await request(app,'POST',f"/api/sessions/{DEFAULT_SESSION_ID}/turns/{self.old_pending['client_turn_id']}/retry",{'expected_attempt_no':1})
                self.assertEqual(code,409,result)
                self.assertEqual(result['error']['code'],'WHOLE_MIND_SCENE_RECOVERY_REQUIRED',result)
            self.assertEqual((engine.call_count,service.call_count),(0,0))
        self.assertEqual((self.adapter.calls,self.provider.calls),(0,0))
        self.assertEqual(ContextCheckAudit(self.c).audit_recovery_state(),before)
        self.assertEqual(self.c.execute("SELECT count(*) FROM mind_budget_heads WHERE json_extract(data_json,'$.state')='settled'").fetchone()[0],paid)
        print('OLD_PENDING_REFUSED='+json.dumps(dict(http=code,result=result,paid=paid)),flush=True)

    async def test_old_unbound_sealed_reaches_protocol_isolation(self):
        from tests.asgi import request
        from app.db.repositories import DEFAULT_SESSION_ID
        from app.whole_mind.scene import SceneId
        from app.whole_mind.scene_recovery import inspect_effects
        from app.whole_mind.context_runtime import ContextExecution
        import uuid
        install_history(self,pending='sealed')
        old=json.loads(self.c.execute("SELECT data_json FROM mind_scenes WHERE json_extract(data_json,'$.status')='running'").fetchone()[0])
        self.assertNotIn('entry_protocol',old)
        self.assertEqual(self.c.execute('SELECT count(*) FROM mind_context_calls WHERE scene_id=?',(old['id'],)).fetchone()[0],0)
        report=inspect_effects(self.c,SceneId(uuid.UUID(old['id'])))
        self.assertEqual((report.stage,report.blockers),('sealed',()))
        before=ContextCheckAudit(self.c).audit_recovery_state()
        paid=self.c.execute("SELECT count(*) FROM mind_budget_heads WHERE json_extract(data_json,'$.state')='settled'").fetchone()[0]
        observed=[];original=ContextExecution.claim
        def watch(e,assessment=None):
            try:return original(e,assessment)
            except ValueError as error:
                observed.append((assessment,str(error)));raise
        with patch.object(ContextExecution,'claim',watch), \
             patch('app.whole_mind.context_checks.CheckRuntime',side_effect=AssertionError('C1 constructed')) as engine, \
             patch('app.whole_mind.context_checks.CheckService',side_effect=AssertionError('C1 executed')) as service:
            app=self.app()
            async with app.router.lifespan_context(app):
                code,result=await request(app,'POST',f"/api/sessions/{DEFAULT_SESSION_ID}/turns/{self.old_pending['client_turn_id']}/retry",{'expected_attempt_no':1})
            self.assertEqual(code,409,result)
            self.assertEqual(result['error']['code'],'WHOLE_MIND_SCENE_RECOVERY_REQUIRED')
            self.assertEqual(observed,[('sealed','Context unbound/legacy execution unsupported; history retained')])
            self.assertEqual((engine.call_count,service.call_count,self.adapter.calls,self.provider.calls),(0,0,0,0))
        self.assertEqual(ContextCheckAudit(self.c).audit_recovery_state(),before)
        self.assertEqual(self.c.execute("SELECT count(*) FROM mind_budget_heads WHERE json_extract(data_json,'$.state')='settled'").fetchone()[0],paid)
        print('OLD_UNBOUND_BOUNDARY='+json.dumps(dict(stage=report.stage,observed=observed,http=code,paid=paid)),flush=True)
