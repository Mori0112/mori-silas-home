"""C1 nonempty forward migration, strict readback and real local age restore."""
import hashlib
import json
import os
from contextlib import closing
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import unittest
import uuid
import zipfile
from unittest.mock import patch

from app.db import migrator
from app.db.connection import connect_existing_database
from app.whole_mind.context_input import RecentReader
from app.whole_mind.context_check_audit import ContextCheckAudit
from app.whole_mind.budget_repository import BudgetRepository
from app.recovery.audit import audit_database
from app.recovery.contracts import PrivateRecoveryManifest, RecoveryContractError, canonical_json_bytes
from app.recovery.service import create_encrypted_backup, restore_encrypted_backup
from tests import test_context_early as fixture
from tests.recovery_test_support import configured_age_tools,create_clean_test_checkout,generate_pq_identity


class ContextCandidateRecoveryTests(unittest.IsolatedAsyncioTestCase):
    setUp=fixture.ContextEarlyTests.setUp
    app=fixture.ContextEarlyTests.app
    body=fixture.ContextEarlyTests.body
    send=fixture.ContextEarlyTests.send
    rounds=fixture.ContextEarlyTests.rounds

    async def test_strict_inventory_real_encrypted_restore_and_quarantine(self):
        from tests.context_pinned_c1_support import install_history
        historical=install_history(self)
        before=ContextCheckAudit(self.c).audit_recovery_state()
        self.assertGreater(before[3],64)
        root=Path(self.tmp.name); _,revision=create_clean_test_checkout(root)
        audited=audit_database(self.path,repository_revision=revision)
        self.assertEqual(audited.counts['whole_mind_context_checks'],len(historical['mind_context_checks']))
        tools=configured_age_tools(); self.assertIsNotNone(tools)
        key=root/'fixture-key'; recipient=generate_pq_identity(tools.keygen,key)
        artifact=root/'context.age'; receipt=root/'receipt.json'
        backup=create_encrypted_backup(source_database_path=self.path,encrypted_artifact_path=artifact,
            receipt_path=receipt,repository_revision=revision,age_tool=tools.verified,recipients=(recipient,),created_at_ms=1000)
        target=root/'restored.sqlite3'
        restored=restore_encrypted_backup(encrypted_artifact_path=artifact,receipt_path=receipt,identity_path=key,
            target_database_path=target,repository_revision=revision,age_tool=tools.verified)
        self.assertEqual(backup.audit,restored.audit)
        with closing(connect_existing_database(target)) as c:
            self.assertEqual(ContextCheckAudit(c).audit_recovery_state(),before)
        manifest=PrivateRecoveryManifest.create(backup_id=str(uuid.uuid4()),created_at_ms=1000,
            repository_revision=revision.revision,database_size_bytes=self.path.stat().st_size,database_sha256='a'*64,
            migrations=audited.migrations,recovery_counts=audited.counts)
        for change in ('old-v11','missing-reader'):
            value=manifest.as_value()
            if change=='old-v11':value['contract_version']='mori-silas-home-private-recovery-manifest-v11'
            else:del value['recovery_set']['counts']['whole_mind_context_checks']
            with self.assertRaises(RecoveryContractError):PrivateRecoveryManifest.parse(canonical_json_bytes(value))
        self.path=target; app=self.app()
        async with app.router.lifespan_context(app):
            _,result=await self.send(app,self.body('旧备份不得复活派发'))
        self.assertNotEqual(result['data']['turn']['status'],'completed',result)
        self.assertEqual(self.adapter.calls,0)
        with closing(connect_existing_database(target)) as c:
            self.assertTrue(BudgetRepository(c).read('control')['quarantined'])
        print('C1_V12_REAL_AGE='+json.dumps(dict(counts=audited.counts,restored=before)),flush=True)


class ContextCandidateMigrationTests(unittest.IsolatedAsyncioTestCase):
    app=fixture.ContextEarlyTests.app
    body=fixture.ContextEarlyTests.body
    send=fixture.ContextEarlyTests.send

    def setUp(self):
        fixture.ContextEarlyTests.setUp(self)

    async def test_nonempty_0019_rollback_upgrade_repeat_lf_and_checksum(self):
        pinned='c128f232e76a24e456fe6643245aff3a76df9673'
        root=Path(__file__).resolve().parents[2];temporary=Path(self.tmp.name)
        archive=temporary/'pinned-0019.zip'
        subprocess.run(['git','archive','--format=zip','--output='+str(archive),pinned,'backend'],
                       cwd=root,check=True,capture_output=True)
        old=temporary/'pinned-0019'
        with zipfile.ZipFile(archive) as z:
            self.assertTrue(all(n.startswith('backend/') and '..' not in Path(n).parts for n in z.namelist()))
            z.extractall(old)
        self.c.close();self.path=temporary/'old-0019.sqlite3'
        paths=[str(old/'backend'),str(old/'backend'/'tests')]
        paths += [p for p in os.environ.get('PYTHONPATH','').split(os.pathsep)
                  if p and not str(Path(p).resolve()).startswith(str(root))]
        child=subprocess.run([sys.executable,'-B',str(Path(__file__).with_name('context_0019_worker.py')),str(self.path)],
            cwd=old/'backend',env={**os.environ,'PYTHONPATH':os.pathsep.join(paths),'PYTHONIOENCODING':'utf-8'},
            capture_output=True,text=True,encoding='utf-8',timeout=45)
        print('PINNED_0019_RUNTIME='+pinned+'\n'+child.stdout+child.stderr,flush=True)
        self.assertEqual(child.returncode,0)
        self.assertNotIn('Traceback',child.stderr)
        self.c=connect_existing_database(self.path);self.addCleanup(self.c.close)
        self.assertEqual(self.c.execute('SELECT MAX(version) FROM schema_migrations').fetchone()[0],19)
        self.assertEqual(self.c.execute('SELECT count(*) FROM mind_context_calls').fetchone()[0],2)
        tables=[r[0] for r in self.c.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")]
        before={t:[tuple(r) for r in self.c.execute('SELECT * FROM '+t+' ORDER BY 1,2')] for t in tables}
        schema=[tuple(r) for r in self.c.execute('SELECT * FROM sqlite_master ORDER BY name')]
        broken=Path(self.tmp.name)/'broken';shutil.copytree(migrator.MIGRATIONS_DIR,broken)
        sql=broken/'0020_context_checks.sql';raw=sql.read_bytes()
        self.assertNotIn(b'\r',raw)
        sql.write_bytes(raw+b'\nSELECT c1_deliberate_rollback;\n')
        with self.assertRaises(migrator.MigrationError):migrator.upgrade_database(self.path,migrations_dir=broken)
        self.assertEqual([tuple(r) for r in self.c.execute('SELECT * FROM sqlite_master ORDER BY name')],schema)
        for t,rows in before.items():self.assertEqual([tuple(r) for r in self.c.execute('SELECT * FROM '+t+' ORDER BY 1,2')],rows,t)
        self.assertEqual(migrator.upgrade_database(self.path).applied_versions,tuple(range(20,29)))
        for t,rows in before.items():
            if t=='schema_migrations':continue
            current=[tuple(r) for r in self.c.execute('SELECT * FROM '+t+' ORDER BY 1,2')]
            if t=='mind_context_calls':
                # 0027 appends a nullable legacy profile; every old byte survives.
                self.assertTrue(all(row[-1] is None for row in current))
                current=[row[:-1] for row in current]
            self.assertEqual(current,rows,t)
        self.assertEqual(ContextCheckAudit(self.c).audit_recovery_state(),(2,2,0,0,0))
        self.assertEqual(list(self.c.execute('PRAGMA foreign_key_check')),[])
        for table in ('mind_context_calls','mind_context_uses'):
            for statement in ('UPDATE '+table+' SET data_json=data_json', 'DELETE FROM '+table,
                        'INSERT OR REPLACE INTO '+table+' SELECT * FROM '+table):
                with self.assertRaises(sqlite3.IntegrityError):self.c.execute(statement)
        self.assertEqual(migrator.upgrade_database(self.path).applied_versions,())
        self.assertEqual(self.c.execute('SELECT checksum FROM schema_migrations WHERE version=20').fetchone()[0],hashlib.sha256(raw).hexdigest())
        sql.write_bytes(raw+b'\n-- different checksum\n')
        with self.assertRaises(migrator.MigrationError):migrator.upgrade_database(self.path,migrations_dir=broken)
        print('C1_0019_TO_0020: actual old accepted Context, full rollback, exact history, FK, repeat, LF, checksum',flush=True)
