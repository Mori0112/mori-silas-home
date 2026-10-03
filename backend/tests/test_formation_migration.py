"""G3 first: real old owner histories, never synthetic success rows.

A candidate failure is an authorization stop point, not a green negative test.
The rollback assertions retain evidence that no old history was damaged.
"""
import asyncio
from contextlib import closing
import hashlib
import shutil
import sqlite3
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import uuid

from app.db import migrator
from app.whole_mind.action_repository import ActionRepository
from app.whole_mind.memory_repository import MemoryRepository
from app.whole_mind.subjective_commit import DecisionRepository
from app.whole_mind.identity import CANONICAL_SILAS_SUBJECT_ID as SUBJECT
from app.whole_mind.memory_input import MemoryContinuation
from app.whole_mind.budget import canonical as wire_canonical
from app.whole_mind import memory as protocol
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
        orders = {t: ','.join(str(i + 1) for i, _ in enumerate(
            self.c.execute('PRAGMA table_info("' + t + '")'))) for t in tables}
        return {t: [tuple(r) for r in self.c.execute('SELECT * FROM "' + t + '" ORDER BY ' + orders[t])]
                for t in tables}

    def schema(self):
        return [tuple(r) for r in self.c.execute(
            'SELECT type,name,tbl_name,sql FROM sqlite_master ORDER BY name')]

    async def seed_history(self, nonchat=False):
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
                if name == 'candidate' and nonchat:
                    repo = MemoryRepository(self.c)
                    cid = protocol.CandidateId(uuid.UUID(self.c.execute('SELECT id FROM mind_memory_candidates').fetchone()[0]))
                    pin = repo.pin(repo.candidate(cid, SUBJECT))
                    proposal = MemoryContinuation(SUBJECT, pin, 'adopt', (pin,))
                    self.memory.continuation_authority = lambda c, r: r == proposal
                    value = memory.output('adopt')
                    value['effects'][0].update(target=cid.encode(), expected=1)
                    self.adapter.output = wire_canonical(value).encode()
                    accepted = await asyncio.to_thread(app.state.whole_mind_memory_ingress.run, proposal)
                    self.assertEqual(accepted['phase'], 'accepted')
            self.assertEqual(result['data']['turn']['status'], 'completed', result)
        self.decision_counts = (5 if nonchat else 4, 2, 2)
        self.memory_counts = (2, 2, 1, 2, 1, 3) if nonchat else (1, 1, 1, 1, 1, 2)
        self.audit()
        self.assertEqual(self.provider_counts(), (1, 1, 1, 1))
        if nonchat:
            self.assertEqual(self.c.execute('SELECT COUNT(*) FROM mind_memory_uses WHERE turn_id IS NULL').fetchone()[0], 1)

    def audit(self):
        self.assertEqual(DecisionRepository(self.c).audit_recovery_state(), self.decision_counts)
        self.assertEqual(MemoryRepository(self.c).audit_recovery_state(), self.memory_counts)
        self.assertEqual(ActionRepository(self.c).state(self.action_id())['delivery'], 'delivered')

    def closure(self):
        tables = [r[0] for r in self.c.execute("SELECT name FROM sqlite_master WHERE type='table'")]
        incoming = [(t, tuple(r)) for t in tables for r in self.c.execute('PRAGMA foreign_key_list("' + t + '")')
                    if r['table'] == 'mind_memory_uses']
        self.assertEqual(incoming, [])
        related = [tuple(r) for r in self.c.execute(
            "SELECT type,name,tbl_name,sql FROM sqlite_master WHERE tbl_name='mind_memory_uses' ORDER BY name")]
        self.assertEqual(sum(r[0] == 'trigger' for r in related), 3)
        views = [tuple(r) for r in self.c.execute("SELECT name,sql FROM sqlite_master WHERE type='view'")
                 if 'mind_memory_uses' in r['sql'].lower()]
        self.assertEqual(views, [])
        print('G3_CLOSURE: no incoming FK/view; child table, automatic UNIQUE indexes and 3 immutable triggers', flush=True)
        return related

    async def test_nonempty_0016_owner_history_forward_compatibility(self):
        await self.seed_history()
        related = self.closure()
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
            self.audit()
            print('G3_FAILURE_FULL_ROLLBACK_CONFIRMED: all old rows/schema/registration and owner readback retained', flush=True)
            raise
        self.assertEqual(result.applied_versions, tuple(range(17, 29)))
        for name, rows in before.items():
            if name != 'schema_migrations':
                self.assertEqual(self.history()[name], rows, name)
        self.assertEqual(list(self.c.execute('PRAGMA foreign_key_check')), [])
        self.audit()
        self.assertEqual(self.closure(), related)
        self.assertEqual(migrator.upgrade_database(self.path).applied_versions, ())

    async def test_nonchat_use_and_all_original_child_constraints(self):
        await self.seed_history(nonchat=True)
        related, before = self.closure(), self.history()
        fk = [tuple(r) for r in self.c.execute('PRAGMA foreign_key_list(mind_memory_uses)')]
        indexes = [tuple(r) for r in self.c.execute('PRAGMA index_list(mind_memory_uses)')]
        self.pinned.stop()
        migrator.upgrade_database(self.path)
        self.assertEqual(self.closure(), related)
        self.assertEqual([tuple(r) for r in self.c.execute('PRAGMA foreign_key_list(mind_memory_uses)')], fk)
        self.assertEqual([tuple(r) for r in self.c.execute('PRAGMA index_list(mind_memory_uses)')], indexes)
        rows = before['mind_memory_uses']
        self.assertEqual(self.history()['mind_memory_uses'], rows)
        for sql in ('UPDATE mind_memory_uses SET digest=digest', 'DELETE FROM mind_memory_uses',
                    'INSERT OR REPLACE INTO mind_memory_uses SELECT * FROM mind_memory_uses'):
            with self.assertRaises(sqlite3.IntegrityError):
                self.c.execute(sql)
        row = next(r for r in rows if r[2] is not None)
        # Conflict on each unique key separately, even with recursive triggers off.
        for index in (0, 1, 2):
            values = [str(uuid.uuid4()), str(uuid.uuid4()), str(uuid.uuid4()), '{}', '0' * 64]
            values[index] = row[index]
            with self.assertRaisesRegex(sqlite3.IntegrityError, 'cannot be replaced'):
                self.c.execute('INSERT OR REPLACE INTO mind_memory_uses VALUES(?,?,?,?,?)', values)
        with self.assertRaises(sqlite3.OperationalError):
            self.c.execute('SELECT rowid FROM mind_memory_uses')
        self.assertEqual(self.c.execute('PRAGMA foreign_keys').fetchone()[0], 1)
        self.assertEqual(self.c.execute('PRAGMA defer_foreign_keys').fetchone()[0], 0)
        self.c.execute('BEGIN IMMEDIATE')
        try:
            with self.assertRaisesRegex(sqlite3.IntegrityError, 'FOREIGN KEY'):
                self.c.execute('INSERT INTO mind_memory_uses VALUES(?,?,NULL,?,?)',
                               (str(uuid.uuid4()), str(uuid.uuid4()), '{}', '0' * 64))
            self.assertTrue(self.c.in_transaction)  # Failed at statement, before COMMIT.
        finally:
            self.c.rollback()
        for data, checksum in (('not-json', '0' * 64), ('{}', 'short'), ('"' + 'x' * 16384 + '"', '0' * 64)):
            with self.assertRaisesRegex(sqlite3.IntegrityError, 'CHECK'):
                self.c.execute('INSERT INTO mind_memory_uses VALUES(?,?,NULL,?,?)',
                               (str(uuid.uuid4()), str(uuid.uuid4()), data, checksum))
        self.assertEqual(self.history()['mind_memory_uses'], rows)
        self.audit()

    async def test_three_migration_failures_restore_all_history_and_schema(self):
        await self.seed_history(nonchat=True)
        before, schema = self.history(), self.schema()
        self.pinned.stop()
        original_connect = migrator.connect_database
        for label, anchor in (
            ('child_removed', 'DROP TABLE mind_memory_uses;'),
            ('parent_rebuilt', 'DROP TABLE f2_2_commit_copy;'),
            ('late_after_complete_rebuild', None),
        ):
            with self.subTest(phase=label):
                folder = Path(self.tmp.name) / label
                shutil.copytree(migrator.MIGRATIONS_DIR, folder)
                candidate = folder / '0017_memory_formation.sql'
                raw = candidate.read_text(encoding='utf-8')
                failure = '\nINSERT INTO missing_g3_fault_target VALUES(1);\n'
                raw = raw + failure if anchor is None else raw.replace(anchor, anchor + failure, 1)
                candidate.write_bytes(raw.encode('utf-8'))
                observed = []
                class ConnectionWitness:
                    def __init__(self, c): self.c = c
                    def __getattr__(self, name): return getattr(self.c, name)
                    def close(self):
                        observed.append(list(self.c.execute("SELECT name FROM sqlite_temp_master WHERE name LIKE 'f2_2_%'")))
                        self.c.close()
                with patch.object(migrator, 'connect_database', side_effect=lambda *a, **k: ConnectionWitness(original_connect(*a, **k))):
                    with self.assertRaises(migrator.MigrationError):
                        migrator.upgrade_database(self.path, migrations_dir=folder)
                self.assertEqual(observed, [[]])
                self.assertEqual(self.history(), before)
                self.assertEqual(self.schema(), schema)
                self.assertEqual(list(self.c.execute('PRAGMA foreign_key_check')), [])
                self.audit()
                print('G3_INJECTED_FAILURE_FULL_ROLLBACK=' + label, flush=True)

    def test_fresh_repeat_checksum_and_checkout_lf(self):
        self.pinned.stop()
        target = Path(self.tmp.name) / 'fresh.sqlite3'
        self.assertEqual(migrator.initialize_database(target).current_version, 28)
        self.assertEqual(migrator.upgrade_database(target).applied_versions, ())
        source = migrator.MIGRATIONS_DIR / '0017_memory_formation.sql'
        raw = source.read_bytes()
        self.assertNotIn(b'\r', raw)
        checksum = hashlib.sha256(raw).hexdigest()
        with closing(sqlite3.connect(target)) as c:
            self.assertEqual(c.execute('SELECT checksum FROM schema_migrations WHERE version=17').fetchone()[0], checksum)
        checkout = Path(self.tmp.name) / 'checkout'
        checkout.mkdir()
        subprocess.run(['git', '-C', str(Path(__file__).resolve().parents[2]), '-c', 'core.autocrlf=true',
                        'checkout-index', '--prefix=' + checkout.as_posix() + '/', '--',
                        'backend/app/db/migrations/0017_memory_formation.sql'], check=True, capture_output=True)
        self.assertEqual((checkout / 'backend/app/db/migrations/0017_memory_formation.sql').read_bytes(), raw)
        folder = Path(self.tmp.name) / 'checksum-negative'
        shutil.copytree(migrator.MIGRATIONS_DIR, folder)
        (folder / source.name).write_bytes(raw + b'\n-- deliberate checksum negative\n')
        with self.assertRaisesRegex(migrator.MigrationError, 'Checksum mismatch'):
            migrator.upgrade_database(target, migrations_dir=folder)
        print('G3_0017_SHA256=' + checksum, flush=True)
