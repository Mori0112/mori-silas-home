"""Explicit pinned-old-format restore before current readback, no default fill."""
import json
import os
from pathlib import Path
import subprocess
import sys
import unittest
from contextlib import closing

from app.db.connection import connect_existing_database
from app.db.migrator import initialize_database
from app.recovery.audit import audit_database
from app.whole_mind.budget_restore import read_restore_boundary
from app.whole_mind.recent_audit import RecentAudit
from tests.recovery_test_support import create_clean_test_checkout
from tests import test_recent_disclosure as recent_fixture

PINNED='b6806b9053f949ee4a9efd2c07f75863960128cf'
PINNED_V11='676665600934ac2119db036c808d5a51ae338dfc'


class ContextOldRestoreTests(unittest.IsolatedAsyncioTestCase):
    setUp=recent_fixture.RecentDisclosureTests.setUp
    app=recent_fixture.RecentDisclosureTests.app
    body=recent_fixture.RecentDisclosureTests.body
    send=recent_fixture.RecentDisclosureTests.send

    def restore_pinned(self,revision,version):
        root=Path(self.tmp.name);source=Path(__file__).resolve().parents[2];old=root/'old-runtime'
        # Disposable recovery fixture only. No existing branch/worktree changed.
        subprocess.run(['git','clone','--shared','--no-checkout',str(source),str(old)],check=True,capture_output=True,timeout=60)
        subprocess.run(['git','-C',str(old),'checkout','--detach',revision],check=True,capture_output=True,timeout=60)
        env=dict(os.environ);env['PYTHONPATH']=os.pathsep.join([str(old/'backend'),str(old/'backend'/'tests')]+
            [p for p in env.get('PYTHONPATH','').split(os.pathsep) if p and not Path(p).resolve().is_relative_to(source)])
        result=subprocess.run([sys.executable,'-B',str(Path(__file__).with_name('context_old_restore_support.py')),
                               str(root),revision,str(version)],cwd=old,env=env,capture_output=True,text=True,encoding='utf-8',timeout=120)
        print('PINNED_CONTEXT_V'+str(version)+'='+result.stdout+result.stderr,flush=True)
        self.assertEqual(result.returncode,0,result.stderr)
        self.assertNotIn('Traceback',result.stderr)
        evidence=json.loads(result.stdout);self.assertEqual(evidence['revision'],revision)
        self.assertEqual(evidence['format_version'],str(version))
        self.path=root/'old-restored.sqlite3'
        return evidence

    async def test_pinned_v12_real_age_then_explicit_current_readback_quarantine(self):
        evidence=self.restore_pinned(PINNED,12)
        self.assertEqual(evidence['counts']['whole_mind_context_uses'],1)
        with closing(connect_existing_database(self.path)) as c:
            tables=('mind_context_calls','mind_context_uses','mind_recent_owner_coverage','mind_recent_edges')
            before={t:[tuple(r) for r in c.execute('SELECT * FROM '+t+' ORDER BY 1')] for t in tables}
        # All SQL was already at 0028. The explicit format upgrade is current
        # strict inventory/owner readback, not rewriting an installed checksum.
        initialize_database(self.path)
        self.assertIsNotNone(read_restore_boundary(self.path))
        _,current=create_clean_test_checkout(Path(self.tmp.name))
        audited=audit_database(self.path,repository_revision=current)
        self.assertEqual(audited.counts['whole_mind_recent_owner_coverage'],1)
        with closing(connect_existing_database(self.path)) as c:
            self.assertEqual({t:[tuple(r) for r in c.execute('SELECT * FROM '+t+' ORDER BY 1')] for t in tables},before)
            self.assertEqual(RecentAudit(c).audit_recovery_state()['whole_mind_recent_edges'],1)
        app=self.app()
        async with app.router.lifespan_context(app):_,denied=await self.send(app,self.body('读回不能授予新支出'))
        self.assertNotEqual(denied['data']['turn']['status'],'completed',denied)
        self.assertEqual((self.adapter.calls,self.provider.calls),(0,0))

    async def test_pinned_main_v11_age_then_nonempty_forward_upgrade_quarantine(self):
        evidence=self.restore_pinned(PINNED_V11,11)
        self.assertEqual(evidence['controlled'],1)
        with closing(connect_existing_database(self.path)) as c:
            self.assertEqual(c.execute('SELECT MAX(version) FROM schema_migrations').fetchone()[0],18)
            tables=('messages','turns','mind_scene_events','mind_budget_events','mind_raw_evidence')
            before={t:[tuple(r) for r in c.execute('SELECT * FROM '+t+' ORDER BY 1')] for t in tables}
        upgrade=initialize_database(self.path)
        self.assertEqual(upgrade.applied_versions,tuple(range(19,29)))
        self.assertIsNotNone(read_restore_boundary(self.path))
        _,current=create_clean_test_checkout(Path(self.tmp.name))
        audited=audit_database(self.path,repository_revision=current)
        self.assertEqual(audited.counts['whole_mind_context_uses'],0)
        with closing(connect_existing_database(self.path)) as c:
            self.assertEqual({t:[tuple(r) for r in c.execute('SELECT * FROM '+t+' ORDER BY 1')] for t in tables},before)
            counts=RecentAudit(c).audit_recovery_state()
            self.assertEqual(counts['whole_mind_recent_pending_coverage'],1)
            self.assertEqual(counts['whole_mind_recent_owner_coverage'],0)
            self.assertEqual(list(c.execute('PRAGMA foreign_key_check')),[])
        self.assertEqual(initialize_database(self.path).applied_versions,())
        app=self.app()
        async with app.router.lifespan_context(app):_,denied=await self.send(app,self.body('旧账读回不是新派发许可'))
        self.assertNotEqual(denied['data']['turn']['status'],'completed',denied)
        self.assertEqual((self.adapter.calls,self.provider.calls),(0,0))
