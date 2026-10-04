"""Nonempty actual 0017 owners, real migrator rollback, fixed SQL bytes."""
from contextlib import closing
import hashlib
from pathlib import Path
import shutil
import sqlite3
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from app.db import migrator
from app.whole_mind.memory_repository import MemoryRepository
from app.whole_mind.formation_repository import FormationRepository
from tests import test_formation_runtime as fixture


class RecallMigrationTests(unittest.IsolatedAsyncioTestCase):
    body=fixture.FormationRuntimeTests.body
    send=fixture.FormationRuntimeTests.send
    app=fixture.FormationRuntimeTests.app

    def setUp(self):
        self.old=tempfile.TemporaryDirectory(); self.addCleanup(self.old.cleanup)
        for source in migrator.MIGRATIONS_DIR.glob('*.sql'):
            if int(source.name[:4])<=17: shutil.copy2(source,Path(self.old.name)/source.name)
        load=migrator.load_migrations
        self.pinned=patch.object(migrator,'load_migrations',side_effect=lambda directory=migrator.MIGRATIONS_DIR:
                                load(self.old.name if directory==migrator.MIGRATIONS_DIR else directory))
        self.pinned.start(); self.addCleanup(self.pinned.stop)
        fixture.FormationRuntimeTests.setUp(self)

    def history(self):
        tables=[r[0] for r in self.c.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")]
        orders={t:','.join(str(i+1) for i,_ in enumerate(
            self.c.execute('PRAGMA table_info("'+t+'")'))) for t in tables}
        return {t:[tuple(v) for v in self.c.execute('SELECT * FROM "'+t+'" ORDER BY '+orders[t])]
                for t in tables}

    async def test_nonempty_forward_failure_rollback_and_old_bytes(self):
        app=self.app()
        async with app.router.lifespan_context(app):
            _,result=await self.send(app,self.body('原 0017 双方形成历史，不能被新 Recall 改写。'))
        self.assertEqual(result['data']['turn']['status'],'completed',result)
        self.assertEqual(self.c.execute('SELECT MAX(version) FROM schema_migrations').fetchone()[0],17)
        old=self.history(); schema=[tuple(r) for r in self.c.execute('SELECT * FROM sqlite_master ORDER BY name')]
        self.pinned.stop()
        broken=Path(self.tmp.name)/'broken'; shutil.copytree(migrator.MIGRATIONS_DIR,broken)
        sql=broken/'0018_recall.sql'; sql.write_bytes(sql.read_bytes()+b'\nSELECT f2_3_deliberately_missing;\n')
        with self.assertRaises(migrator.MigrationError):
            migrator.upgrade_database(self.path,migrations_dir=broken)
        self.assertEqual(self.history(),old)
        self.assertEqual([tuple(r) for r in self.c.execute('SELECT * FROM sqlite_master ORDER BY name')],schema)
        self.assertEqual(migrator.upgrade_database(self.path).applied_versions,tuple(range(18, 29)))
        now=self.history()
        for table,rows in old.items():
            self.assertEqual(now[table][:len(rows)] if table=='schema_migrations' else now[table],rows,table)
        self.assertEqual(MemoryRepository(self.c).audit_recovery_state(),(1,1,0,0,0,1))
        self.assertEqual(FormationRepository(self.c).audit_recovery_state(),(1,1))
        self.assertEqual(list(self.c.execute('PRAGMA foreign_key_check')),[])
        self.assertEqual(migrator.upgrade_database(self.path).applied_versions,())
        root=Path(__file__).resolve().parents[2]
        for source in migrator.MIGRATIONS_DIR.glob('*.sql'):
            if int(source.name[:4])<=17:
                original=subprocess.run(['git','-C',str(root),'show',
                    'b9ffff6e6c89876972a83496ad53586b8168f788:backend/app/db/migrations/'+source.name],
                    check=True,capture_output=True).stdout
                current=subprocess.run(['git','-C',str(root),'show',
                    'HEAD:backend/app/db/migrations/'+source.name],check=True,capture_output=True).stdout
                checkout=subprocess.run(['git','-C',str(root),'cat-file','--filters',
                    'HEAD:backend/app/db/migrations/'+source.name],check=True,capture_output=True).stdout
                self.assertEqual(current,original,source.name)
                self.assertEqual(source.read_bytes(),checkout,source.name)
        print('RECALL_0017_NONEMPTY_FORWARD_ROLLBACK: old Memory/formation/reply/Commit history and 0001-0017 bytes unchanged',flush=True)

    def test_new_checkout_lf_registration_repeat_and_checksum_negative(self):
        self.pinned.stop(); root=Path(self.tmp.name); path=root/'fresh.sqlite3'
        self.assertEqual(migrator.initialize_database(path).current_version, 28)
        source=migrator.MIGRATIONS_DIR/'0018_recall.sql'; raw=source.read_bytes()
        self.assertNotIn(b'\r',raw)
        repo=Path(__file__).resolve().parents[2]; checkout=root/'checkout'; checkout.mkdir()
        subprocess.run(['git','-C',str(repo),'-c','core.autocrlf=true','checkout-index',
            '--prefix='+checkout.as_posix()+'/','--','backend/app/db/migrations/0018_recall.sql'],check=True,capture_output=True)
        self.assertEqual((checkout/'backend/app/db/migrations/0018_recall.sql').read_bytes(),raw)
        with closing(sqlite3.connect(path)) as c:
            self.assertEqual(c.execute('SELECT checksum FROM schema_migrations WHERE version=18').fetchone()[0],hashlib.sha256(raw).hexdigest())
        changed=root/'changed'; shutil.copytree(migrator.MIGRATIONS_DIR,changed)
        (changed/source.name).write_bytes(raw+b'\n-- deliberate changed checksum\n')
        with self.assertRaises(migrator.MigrationError): migrator.upgrade_database(path,migrations_dir=changed)
        self.assertEqual(migrator.upgrade_database(path).applied_versions,())
