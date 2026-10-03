"""Real pinned v23 Context history through each new short migration."""
from contextlib import closing
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import unittest
import zipfile

from app.db import migrator
from app.db.connection import connect_existing_database
from app.whole_mind.context_repository import ContextRepository
from tests import test_recent_disclosure as fixture

PINNED='29582f88701d1cfa1f02a0d1017e5557264e0590'


class ContextForwardCompatibilityTests(unittest.IsolatedAsyncioTestCase):
    setUp=fixture.RecentDisclosureTests.setUp
    app=fixture.RecentDisclosureTests.app
    body=fixture.RecentDisclosureTests.body
    send=fixture.RecentDisclosureTests.send

    async def test_real_v23_history_forward_rollback_checksums_and_new_use(self):
        root=Path(__file__).resolve().parents[2]
        temporary=Path(self.tmp.name)
        archive=temporary/'pinned.zip'
        subprocess.run(['git','archive','--format=zip','--output='+str(archive),PINNED,'backend'],
                       cwd=root,check=True,capture_output=True)
        pinned=temporary/'pinned'
        with zipfile.ZipFile(archive) as z:
            self.assertTrue(all(n.startswith('backend/') and '..' not in Path(n).parts for n in z.namelist()))
            z.extractall(pinned)
        old_path=temporary/'old.sqlite3'
        paths=[str(pinned/'backend'),str(pinned/'backend'/'tests')]
        # Keep only non-repository support paths (the fixed i2 runner shim).
        paths += [p for p in os.environ.get('PYTHONPATH','').split(os.pathsep)
                  if p and not str(Path(p).resolve()).startswith(str(root))]
        child=subprocess.run([sys.executable,'-B',str(Path(__file__).with_name('context_compat_worker.py')),str(old_path)],
            cwd=pinned/'backend',env={**os.environ,'PYTHONPATH':os.pathsep.join(paths),'PYTHONIOENCODING':'utf-8'},
            capture_output=True,text=True,encoding='utf-8',timeout=60)
        print('PINNED_RUNTIME='+PINNED+'\n'+child.stdout+child.stderr,flush=True)
        self.assertEqual(child.returncode,0)
        self.assertNotIn('Traceback',child.stderr,'Do not hide child cleanup/runtime failures')
        self.c.close()
        self.path=old_path
        self.c=connect_existing_database(old_path);self.addCleanup(self.c.close)
        def snapshot():
            return {r[0]:[tuple(v) for v in self.c.execute('SELECT * FROM "'+r[0]+'" ORDER BY 1')]
                    for r in self.c.execute("SELECT name FROM sqlite_schema WHERE type='table' AND name NOT LIKE 'sqlite_%'")}
        original=snapshot()
        self.assertEqual(len(original['mind_context_calls']),1)
        for version in range(24,29):
            directory=temporary/('migration-'+str(version));directory.mkdir()
            for source in migrator.MIGRATIONS_DIR.glob('*.sql'):
                if int(source.name[:4])<=version:shutil.copy2(source,directory/source.name)
            sql=next(directory.glob(f'{version:04d}_*.sql'))
            raw=sql.read_bytes();self.assertNotIn(b'\r',raw)
            before=snapshot()
            schema=[tuple(r) for r in self.c.execute('SELECT * FROM sqlite_schema ORDER BY name')]
            sql.write_bytes(raw+b'\nSELECT deliberate_forward_failure;\n')
            with self.assertRaises(migrator.MigrationError):
                migrator.upgrade_database(old_path,migrations_dir=directory)
            self.assertEqual(snapshot(),before)
            self.assertEqual([tuple(r) for r in self.c.execute('SELECT * FROM sqlite_schema ORDER BY name')],schema)
            sql.write_bytes(raw)
            self.assertEqual(migrator.upgrade_database(old_path,migrations_dir=directory).applied_versions,(version,))
            self.assertEqual(self.c.execute('SELECT checksum FROM schema_migrations WHERE version=?',(version,)).fetchone()[0],
                             hashlib.sha256(raw).hexdigest())
            self.assertEqual(migrator.upgrade_database(old_path,migrations_dir=directory).applied_versions,())
            sql.write_bytes(raw+b'\n-- changed registered checksum\n')
            with self.assertRaises(migrator.MigrationError):
                migrator.upgrade_database(old_path,migrations_dir=directory)
            print('FORWARD_MIGRATION='+str(version)+' nonempty rollback/schema/checksum/replay=passed',flush=True)
        after=snapshot()
        for table,rows in original.items():
            actual=after[table]
            if table=='schema_migrations':actual=[r for r in actual if r[0]<=23]
            if table=='mind_context_calls':
                self.assertTrue(all(r[-1] is None for r in actual))
                actual=[r[:-1] for r in actual]
            self.assertEqual(actual,rows,table)
        row=self.c.execute('SELECT * FROM mind_context_calls').fetchone()
        self.assertIsNone(ContextRepository(self.c).profile(row['scene_id'],'g0'))
        self.assertEqual(ContextRepository(self.c).call(row['scene_id'],'g0'),json.loads(row['data_json']))
        self.assertEqual(list(self.c.execute('PRAGMA foreign_key_check')),[])
        app=self.app()
        async with app.router.lifespan_context(app):
            _,result=await self.send(app,self.body('显式升级后继续，不重签旧调用'))
        self.assertEqual(result['data']['turn']['status'],'completed',result)
        self.assertEqual((self.adapter.calls,self.provider.calls),(1,0))
        self.assertEqual(self.c.execute('SELECT count(*) FROM mind_context_calls WHERE profile_json IS NULL').fetchone()[0],1)
        self.assertEqual(self.c.execute('SELECT count(*) FROM mind_context_calls WHERE profile_json IS NOT NULL').fetchone()[0],1)
