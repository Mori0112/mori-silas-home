"""B1 gate: real legacy owner history, then the real forward migrator.

Only the migration directory is pinned while creating the old Home. There are
no fabricated owner rows, disabled foreign keys or removed history guards.
"""
from contextlib import closing
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch

from app.db import migrator
from app.db.connection import connect_existing_database
from app.whole_mind.action_repository import ActionRepository
from app.whole_mind.subjective_commit import DecisionRepository
from tests import test_action_runtime as legacy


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
        before = self.history()
        self.assertTrue(all(before.values()))
        before_schema = [tuple(r) for r in self.c.execute(
            "SELECT type,name,tbl_name,sql FROM sqlite_master ORDER BY name")]
        registered = [tuple(r) for r in self.c.execute('SELECT * FROM schema_migrations ORDER BY version')]
        self.pinned.stop()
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
        self.assertEqual(upgraded.applied_versions, (16,))
        self.assertEqual(self.history(), before)
        self.assertEqual(list(self.c.execute('PRAGMA foreign_key_check')), [])
        self.assertEqual(DecisionRepository(self.c).audit_recovery_state(), (1, 1, 1))
        self.assertEqual(ActionRepository(self.c).state(self.action_id())['delivery'], 'delivered')
        self.assertEqual(migrator.upgrade_database(self.path).applied_versions, ())
        with closing(connect_existing_database(self.path)) as c:
            self.assertEqual(c.execute('PRAGMA foreign_keys').fetchone()[0], 1)
