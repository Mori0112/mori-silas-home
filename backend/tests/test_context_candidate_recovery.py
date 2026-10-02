"""C1 nonempty forward migration, strict readback and real local age restore."""
import hashlib
import json
from contextlib import closing
from pathlib import Path
import shutil
import sqlite3
import tempfile
import unittest
import uuid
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
        await self.rounds(24)
        before=ContextCheckAudit(self.c).audit_recovery_state()
        self.assertGreater(before[3],64)
        root=Path(self.tmp.name); _,revision=create_clean_test_checkout(root)
        audited=audit_database(self.path,repository_revision=revision)
        self.assertEqual(audited.counts['whole_mind_context_checks'],23)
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
        self.old=tempfile.TemporaryDirectory();self.addCleanup(self.old.cleanup)
        for source in migrator.MIGRATIONS_DIR.glob('*.sql'):
            if int(source.name[:4])<=19:shutil.copy2(source,Path(self.old.name)/source.name)
        load=migrator.load_migrations
        self.pin=patch.object(migrator,'load_migrations',side_effect=lambda directory=migrator.MIGRATIONS_DIR:
            load(self.old.name if directory==migrator.MIGRATIONS_DIR else directory))
        self.pin.start(); self.addCleanup(self.pin.stop)
        fixture.ContextEarlyTests.setUp(self)

    async def test_nonempty_0019_rollback_upgrade_repeat_lf_and_checksum(self):
        app=self.app()
        # Only the migration preimage uses the unchanged c128 recursive reader.
        # No proof is fabricated to seed the old schema; Home/Context owners run.
        with patch.object(RecentReader,'prepare',lambda *args:None),patch.object(RecentReader,'validate',RecentReader.validate_recursive):
            async with app.router.lifespan_context(app):
                for _ in range(2):
                    _,result=await self.send(app,self.body('旧0019真实接受'))
                    self.assertEqual(result['data']['turn']['status'],'completed')
        tables=[r[0] for r in self.c.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")]
        before={t:[tuple(r) for r in self.c.execute('SELECT * FROM '+t+' ORDER BY 1,2')] for t in tables}
        schema=[tuple(r) for r in self.c.execute('SELECT * FROM sqlite_master ORDER BY name')]
        self.pin.stop()
        broken=Path(self.tmp.name)/'broken';shutil.copytree(migrator.MIGRATIONS_DIR,broken)
        sql=broken/'0020_context_checks.sql';raw=sql.read_bytes()
        self.assertNotIn(b'\r',raw)
        sql.write_bytes(raw+b'\nSELECT c1_deliberate_rollback;\n')
        with self.assertRaises(migrator.MigrationError):migrator.upgrade_database(self.path,migrations_dir=broken)
        self.assertEqual([tuple(r) for r in self.c.execute('SELECT * FROM sqlite_master ORDER BY name')],schema)
        for t,rows in before.items():self.assertEqual([tuple(r) for r in self.c.execute('SELECT * FROM '+t+' ORDER BY 1,2')],rows,t)
        self.assertEqual(migrator.upgrade_database(self.path).applied_versions,(20,))
        for t,rows in before.items():
            if t!='schema_migrations':self.assertEqual([tuple(r) for r in self.c.execute('SELECT * FROM '+t+' ORDER BY 1,2')],rows,t)
        self.assertEqual(ContextCheckAudit(self.c).audit_recovery_state(),(2,2,0,0,0))
        self.assertEqual(list(self.c.execute('PRAGMA foreign_key_check')),[])
        self.assertEqual(migrator.upgrade_database(self.path).applied_versions,())
        self.assertEqual(self.c.execute('SELECT checksum FROM schema_migrations WHERE version=20').fetchone()[0],hashlib.sha256(raw).hexdigest())
        sql.write_bytes(raw+b'\n-- different checksum\n')
        with self.assertRaises(migrator.MigrationError):migrator.upgrade_database(self.path,migrations_dir=broken)
        print('C1_0019_TO_0020: actual old accepted Context, full rollback, exact history, FK, repeat, LF, checksum',flush=True)
