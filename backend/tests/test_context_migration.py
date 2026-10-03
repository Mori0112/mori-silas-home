"""Actual nonempty Home/Memory/Recall history; no synthetic FK-free SQL rows."""
import hashlib
from contextlib import closing
from pathlib import Path
import shutil
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

from app.db import migrator
from app.whole_mind.recall import RecallQuery
from app.whole_mind.recall_repository import RecallRepository
from app.whole_mind.memory_repository import MemoryRepository
from tests import test_recall_runtime as fixture


class ContextMigrationTests(unittest.IsolatedAsyncioTestCase):
    app = fixture.RecallRuntimeTests.app
    body = fixture.RecallRuntimeTests.body
    send = fixture.RecallRuntimeTests.send
    seed = fixture.RecallRuntimeTests.seed
    recall_app = fixture.RecallRuntimeTests.recall_app

    def setUp(self):
        self.old = tempfile.TemporaryDirectory(); self.addCleanup(self.old.cleanup)
        for source in migrator.MIGRATIONS_DIR.glob('*.sql'):
            if int(source.name[:4]) <= 18:
                shutil.copy2(source, Path(self.old.name) / source.name)
        load = migrator.load_migrations
        self.pinned = patch.object(migrator, 'load_migrations', side_effect=lambda directory=migrator.MIGRATIONS_DIR:
            load(self.old.name if directory == migrator.MIGRATIONS_DIR else directory))
        self.pinned.start(); self.addCleanup(self.pinned.stop)
        fixture.RecallRuntimeTests.setUp(self)

    def history(self):
        return {r[0]: sorted((tuple(v) for v in self.c.execute('SELECT * FROM "'+r[0]+'"')),key=repr)
                for r in self.c.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")}

    async def test_nonempty_recall_pair_upgrade_rollback_and_constraints(self):
        await self.seed()
        app = self.recall_app(RecallQuery(phrase='雨'))
        async with app.router.lifespan_context(app):
            _, result = await self.send(app, self.body('查找旧的雨'))
        self.assertEqual(result['data']['turn']['status'], 'completed', result)
        self.assertEqual(RecallRepository(self.c).audit_recovery_state(), (1, 2))
        old = self.history()
        schema = [tuple(r) for r in self.c.execute('SELECT * FROM sqlite_master ORDER BY name')]
        self.pinned.stop()
        broken = Path(self.tmp.name) / 'broken'
        shutil.copytree(migrator.MIGRATIONS_DIR, broken)
        sql = broken / '0019_context.sql'
        sql.write_bytes(sql.read_bytes()+b'\nSELECT deliberate_context_migration_failure;\n')
        with self.assertRaises(migrator.MigrationError):
            migrator.upgrade_database(self.path, migrations_dir=broken)
        self.assertEqual(self.history(), old)
        self.assertEqual([tuple(r) for r in self.c.execute('SELECT * FROM sqlite_master ORDER BY name')], schema)
        self.assertEqual(migrator.upgrade_database(self.path).applied_versions,
                         tuple(m.version for m in migrator.load_migrations() if m.version>18))
        now = self.history()
        for table, rows in old.items():
            self.assertEqual([r for r in now[table] if r[0]<=18] if table == 'schema_migrations' else now[table], rows, table)
        self.assertEqual(list(self.c.execute('PRAGMA foreign_key_check')), [])
        self.assertEqual(MemoryRepository(self.c).audit_recovery_state(), (1,1,0,0,0,1))
        self.assertEqual(RecallRepository(self.c).audit_recovery_state(), (1,2))
        for table in ('mind_recall_requests', 'mind_recall_events'):
            before = [tuple(r) for r in self.c.execute('SELECT * FROM '+table)]
            for command in ('DELETE FROM '+table, 'UPDATE '+table+' SET digest=digest',
                            'INSERT OR REPLACE INTO '+table+' SELECT * FROM '+table):
                with self.assertRaises(sqlite3.IntegrityError):
                    self.c.execute(command)
                self.assertEqual([tuple(r) for r in self.c.execute('SELECT * FROM '+table)], before)
        self.assertEqual(migrator.upgrade_database(self.path).applied_versions, ())
        print('CONTEXT_MIGRATION: real 0018 Memory/Recall/Home retained; rollback/schema/FK/immutability verified', flush=True)

    def test_fresh_lf_repeat_checksum(self):
        self.pinned.stop()
        raw = (migrator.MIGRATIONS_DIR / '0019_context.sql').read_bytes()
        self.assertNotIn(b'\r', raw)
        path = Path(self.tmp.name) / 'fresh.sqlite3'
        self.assertEqual(migrator.initialize_database(path).current_version, migrator.load_migrations()[-1].version)
        with closing(sqlite3.connect(path)) as c:
            self.assertEqual(c.execute('SELECT checksum FROM schema_migrations WHERE version=19').fetchone()[0],
                             hashlib.sha256(raw).hexdigest())
        self.assertEqual(migrator.upgrade_database(path).applied_versions, ())
        changed = Path(self.tmp.name) / 'changed'; shutil.copytree(migrator.MIGRATIONS_DIR, changed)
        (changed / '0019_context.sql').write_bytes(raw+b'\n-- changed checksum\n')
        with self.assertRaises(migrator.MigrationError):
            migrator.upgrade_database(path, migrations_dir=changed)
