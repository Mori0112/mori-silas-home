"""G3 first: real old owner histories, never synthetic success rows.

A candidate failure is an authorization stop point, not a green negative test.
The rollback assertions retain evidence that no old history was damaged.
"""
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from app.db import migrator
from app.whole_mind.action_repository import ActionRepository
from app.whole_mind.memory_repository import MemoryRepository
from app.whole_mind.subjective_commit import DecisionRepository
from tests import test_action_runtime as action
from tests import test_memory_core as memory
from tests import test_subjective_commit as subjective


class FormationMigrationTests(unittest.IsolatedAsyncioTestCase):
    body = action.ActionRuntimeTests.body
    send = action.ActionRuntimeTests.send
    action_id = action.ActionRuntimeTests.action_id
    provider_counts = action.ActionRuntimeTests.provider_counts

    def setUp(self):
        self.old = tempfile.TemporaryDirectory()
        self.addCleanup(self.old.cleanup)
        for source in migrator.MIGRATIONS_DIR.glob('*.sql'):
            if int(source.name[:4]) <= 16:
                shutil.copy2(source, Path(self.old.name) / source.name)
        original = migrator.load_migrations
        self.pinned = patch.object(migrator, 'load_migrations',
            side_effect=lambda directory=migrator.MIGRATIONS_DIR:
                original(self.old.name if directory == migrator.MIGRATIONS_DIR else directory))
        self.pinned.start()
        self.addCleanup(self.pinned.stop)
        action.ActionRuntimeTests.setUp(self)

    def history(self):
        tables = [r[0] for r in self.c.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name")]
        return {t: [tuple(r) for r in self.c.execute('SELECT * FROM "' + t + '" ORDER BY 1,2')]
                for t in tables}

    def schema(self):
        return [tuple(r) for r in self.c.execute(
            'SELECT type,name,tbl_name,sql FROM sqlite_master ORDER BY name')]

    async def test_nonempty_0016_owner_history_forward_compatibility(self):
        self.assertEqual(self.c.execute('PRAGMA foreign_keys').fetchone()[0], 1)
        self.assertEqual(self.c.execute('SELECT MAX(version) FROM schema_migrations').fetchone()[0], 16)
        cases = (
            ('action', lambda: action.ActionRuntimeTests.app(self)),
            ('decision', lambda: subjective.SubjectiveCommitTests.app(self)),
            ('memory', lambda: memory.MemoryCoreTests.app(self)),
            ('candidate', lambda: memory.MemoryCoreTests.app(self, memory.output('defer', 'operation'))),
        )
        for name, make in cases:
            app = make()
            async with app.router.lifespan_context(app):
                _, result = await self.send(app, self.body('synthetic migration history: ' + name))
            self.assertEqual(result['data']['turn']['status'], 'completed', result)
        self.assertEqual(DecisionRepository(self.c).audit_recovery_state(), (4, 2, 2))
        self.assertEqual(MemoryRepository(self.c).audit_recovery_state(), (1, 1, 1, 1, 1, 2))
        self.assertEqual(ActionRepository(self.c).state(self.action_id())['delivery'], 'delivered')
        self.assertEqual(self.provider_counts(), (1, 1, 1, 1))
        before, schema = self.history(), self.schema()
        counts = {t: len(before[t]) for t in ('mind_subjective_commits', 'mind_decisions',
            'mind_actions', 'mind_memory_versions', 'mind_memory_candidates', 'mind_memory_uses',
            'turns', 'messages')}
        print('G3_REAL_0016_OWNER_HISTORY=' + repr(counts), flush=True)
        self.pinned.stop()
        try:
            result = migrator.upgrade_database(self.path)
        except Exception:
            self.assertEqual(self.history(), before)
            self.assertEqual(self.schema(), schema)
            self.assertEqual(list(self.c.execute('PRAGMA foreign_key_check')), [])
            self.assertEqual(MemoryRepository(self.c).audit_recovery_state(), (1, 1, 1, 1, 1, 2))
            self.assertEqual(DecisionRepository(self.c).audit_recovery_state(), (4, 2, 2))
            self.assertEqual(ActionRepository(self.c).state(self.action_id())['delivery'], 'delivered')
            print('G3_FAILURE_FULL_ROLLBACK_CONFIRMED: all old rows/schema/registration and owner readback retained', flush=True)
            raise
        self.assertEqual(result.applied_versions, (17,))
        for name, rows in before.items():
            if name != 'schema_migrations':
                self.assertEqual(self.history()[name], rows, name)
        self.assertEqual(list(self.c.execute('PRAGMA foreign_key_check')), [])
        self.assertEqual(MemoryRepository(self.c).audit_recovery_state(), (1, 1, 1, 1, 1, 2))
        self.assertEqual(DecisionRepository(self.c).audit_recovery_state(), (4, 2, 2))
        self.assertEqual(migrator.upgrade_database(self.path).applied_versions, ())
