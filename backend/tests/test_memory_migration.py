"""B1 gate: real legacy owner history, then the real forward migrator.

Only the migration directory is pinned while creating the old Home. There are
no fabricated owner rows, disabled foreign keys or removed history guards.
"""
from contextlib import closing
from pathlib import Path
import hashlib
import json
import shutil
import sqlite3
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from app.db import migrator
from app.db.connection import connect_existing_database
from app.whole_mind.action_repository import ActionRepository
from app.whole_mind.subjective_commit import DecisionRepository
from tests import test_action_runtime as legacy
from tests import test_subjective_commit as subjective


class MemoryMigrationTests(unittest.IsolatedAsyncioTestCase):
    app = legacy.ActionRuntimeTests.app
    body = legacy.ActionRuntimeTests.body
    send = legacy.ActionRuntimeTests.send
    action_id = legacy.ActionRuntimeTests.action_id
    provider_counts = legacy.ActionRuntimeTests.provider_counts

    def setUp(self):
        self.old = tempfile.TemporaryDirectory()
        self.addCleanup(self.old.cleanup)
        for source in migrator.MIGRATIONS_DIR.glob('*.sql'):
            if int(source.name[:4]) <= 15:
                shutil.copy2(source, Path(self.old.name) / source.name)
        self.actual_load = migrator.load_migrations
        self.pinned = patch.object(migrator, 'load_migrations',
            side_effect=lambda directory=migrator.MIGRATIONS_DIR:
                self.actual_load(self.old.name if directory == migrator.MIGRATIONS_DIR else directory))
        self.pinned.start()
        self.addCleanup(self.pinned.stop)
        legacy.ActionRuntimeTests.setUp(self)

    def history(self):
        return {name: [tuple(row) for row in self.c.execute('SELECT * FROM ' + name + ' ORDER BY 1')]
                for name in ('mind_subjective_commits', 'mind_decisions', 'mind_decision_uses',
                             'mind_intents', 'mind_actions', 'mind_outbox_events')}

    async def test_nonempty_0015_real_owner_history_forward_compatibility(self):
        self.assertEqual(self.c.execute('PRAGMA foreign_keys').fetchone()[0], 1)
        self.assertEqual(self.c.execute('SELECT MAX(version) FROM schema_migrations').fetchone()[0], 15)
        app = self.app()
        async with app.router.lifespan_context(app):
            _, result = await self.send(app, self.body())
        self.assertEqual(result['data']['turn']['status'], 'completed', result)
        self.assertEqual(self.provider_counts(), (1, 1, 1, 1))
        self.assertEqual(DecisionRepository(self.c).audit_recovery_state(), (1, 1, 1))
        self.assertEqual(ActionRepository(self.c).state(self.action_id())['delivery'], 'delivered')
        # Also retain the earlier Decision-only contract, not just Action v1.
        app = subjective.SubjectiveCommitTests.app(self)
        async with app.router.lifespan_context(app):
            _, result = await self.send(app, self.body('another independent work'))
        self.assertEqual(result['data']['turn']['status'], 'completed', result)
        self.assertEqual(DecisionRepository(self.c).audit_recovery_state(), (2, 2, 2))
        before = self.history()
        self.assertTrue(all(before.values()))
        before_schema = [tuple(r) for r in self.c.execute(
            "SELECT type,name,tbl_name,sql FROM sqlite_master ORDER BY name")]
        registered = [tuple(r) for r in self.c.execute('SELECT * FROM schema_migrations ORDER BY version')]
        self.pinned.stop()
        # Fail after the complete schema replacement, not merely before it.
        # The real migrator must roll back DDL, old history and registration.
        bad = Path(self.tmp.name) / 'failing-migrations'
        shutil.copytree(migrator.MIGRATIONS_DIR, bad)
        candidate = bad / '0016_memory_core.sql'
        candidate.write_bytes(candidate.read_bytes() + b'\nINSERT INTO no_such_owner VALUES(1);\n')
        with self.assertRaises(migrator.MigrationError):
            migrator.upgrade_database(self.path, migrations_dir=bad)
        self.assertEqual(self.history(), before)
        self.assertEqual([tuple(r) for r in self.c.execute(
            'SELECT type,name,tbl_name,sql FROM sqlite_master ORDER BY name')], before_schema)
        self.assertEqual([tuple(r) for r in self.c.execute(
            'SELECT * FROM schema_migrations ORDER BY version')], registered)
        try:
            upgraded = migrator.upgrade_database(self.path)
        except Exception:
            # A failing migration must preserve the complete old database and
            # version registry; retain the original exception in the test log.
            self.assertEqual(self.history(), before)
            self.assertEqual([tuple(r) for r in self.c.execute(
                'SELECT * FROM schema_migrations ORDER BY version')], registered)
            self.assertEqual([tuple(r) for r in self.c.execute(
                'SELECT type,name,tbl_name,sql FROM sqlite_master ORDER BY name')], before_schema)
            print('FAILED MIGRATION: old history, schema and registration fully rolled back', flush=True)
            raise
        self.assertEqual(upgraded.applied_versions, tuple(range(16, 29)))
        self.assertEqual(self.history(), before)
        self.assertEqual(list(self.c.execute('PRAGMA foreign_key_check')), [])
        self.assertEqual(DecisionRepository(self.c).audit_recovery_state(), (2, 2, 2))
        self.assertEqual(ActionRepository(self.c).state(self.action_id())['delivery'], 'delivered')
        self.assertEqual(migrator.upgrade_database(self.path).applied_versions, ())
        after_schema = {r[1]: tuple(r) for r in self.c.execute(
            'SELECT type,name,tbl_name,sql FROM sqlite_master ORDER BY name')}
        for entry in before_schema:
            if entry[1] != 'mind_subjective_commits':
                self.assertEqual(after_schema[entry[1]], entry, entry[1])
        for table in ('mind_subjective_commits', 'mind_decisions'):
            for statement in (f'DELETE FROM {table}', f'UPDATE {table} SET digest=digest',
                              f'INSERT OR REPLACE INTO {table} SELECT * FROM {table}'):
                with self.assertRaises(sqlite3.IntegrityError):
                    self.c.execute(statement)
        self.assertEqual(self.history(), before)
        with closing(connect_existing_database(self.path)) as c:
            self.assertEqual(c.execute('PRAGMA foreign_keys').fetchone()[0], 1)

    def test_fresh_repeat_checksum_lf_and_unknown_contract_rejection(self):
        self.pinned.stop()
        root = Path(self.tmp.name)
        target = root / 'fresh.sqlite3'
        self.assertEqual(migrator.initialize_database(target).current_version, 28)
        self.assertEqual(migrator.upgrade_database(target).applied_versions, ())
        source = migrator.MIGRATIONS_DIR / '0016_memory_core.sql'
        raw = source.read_bytes()
        self.assertNotIn(b'\r', raw)
        repo = Path(__file__).resolve().parents[2]
        checkout = root / 'checkout'
        checkout.mkdir()
        subprocess.run(['git', '-C', str(repo), '-c', 'core.autocrlf=true', 'checkout-index',
            '--prefix=' + checkout.as_posix() + '/', '--',
            'backend/app/db/migrations/0016_memory_core.sql'], check=True, capture_output=True)
        self.assertEqual((checkout / 'backend/app/db/migrations/0016_memory_core.sql').read_bytes(), raw)
        changed = root / 'changed'
        shutil.copytree(migrator.MIGRATIONS_DIR, changed)
        (changed / source.name).write_bytes(raw + b'\n-- checksum negative\n')
        with self.assertRaises(migrator.MigrationError):
            migrator.upgrade_database(target, migrations_dir=changed)
        with closing(connect_existing_database(target)) as c:
            self.assertEqual(c.execute('SELECT checksum FROM schema_migrations WHERE version=16').fetchone()[0],
                             hashlib.sha256(raw).hexdigest())
            # CHECK refusal must precede any possible FK acceptance. This is a
            # negative DDL probe, not a fabricated successful owner record.
            for value in ({}, {'contract': 'unknown'}, {'contract': 'subjective-commit-v1'},
                          {'contract': 'memory-commit-v1', 'decision': None,
                           'output': {'contract': 'controlled-memory-output-v1',
                                      'effects': [{'type': 'decision-v1', 'operation': 'create'}]}}):
                with self.assertRaisesRegex(sqlite3.IntegrityError, 'CHECK constraint failed'):
                    c.execute('INSERT INTO mind_subjective_commits VALUES(?,?,?,NULL,?,?)',
                              ('negative', 'negative', 'negative', json.dumps(value), '0' * 64))
