"""Focused final-review regressions for the existing F1-4 dependency worktree.

Based on the supplied final-review regressions, extended for DI-R1 / DI-R2.
Run with the worktree's existing supported interpreter and PYTHONPATH. All
records are disposable test data. Never point these tests at a private database.
"""
from dataclasses import replace
from pathlib import Path
import sqlite3
import tempfile
import unittest
import uuid

from app.db.connection import connect_database
from app.whole_mind.dependency import GateLimits
from app.whole_mind.dependency_gate import DependencyGate
from app.whole_mind.identity import SubjectId
from app.whole_mind.raw_evidence_repository import RawEvidenceRepository
from tests.dependency_test_support import ControlledOwner, OWNER, edge, manifest_for
from tests.source_lineage_test_support import create_pair


class DependencyFinalReviewTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / 'dependency-final-review.sqlite3'
        self.a, self.b = create_pair(self.path)
        self.connection = connect_database(self.path)
        self.addCleanup(self.connection.close)
        self.owner = ControlledOwner(self.connection)
        self.gate = DependencyGate(self.connection, owners={OWNER: self.owner})
        self.raw = RawEvidenceRepository(self.connection)

    def commit(self, manifest):
        self.owner.approve(manifest)
        result = self.gate.capture_and_commit(OWNER, manifest.operation)
        self.assertTrue(result.allowed, result)
        return manifest

    def use(self, manifest, gate=None, *, accept=True):
        operation = uuid.uuid4()
        self.owner.uses.add((operation, manifest.target))
        selected = gate or self.gate
        return (selected.use if accept else selected.check)(operation, manifest.target)

    def durable_snapshot(self):
        tables = ('mind_raw_evidence', 'mind_raw_evidence_validity_events',
                  'mind_evidence_source_lineage', 'mind_dependency_manifests',
                  'mind_dependency_edges', 'mind_dependency_obligations',
                  'mind_dependency_revalidations', 'fixture_owner', 'fixture_uses')
        return {table: tuple(tuple(row) for row in self.connection.execute(
            'SELECT * FROM ' + table + ' ORDER BY 1')) for table in tables}

    def test_resource_failure_does_not_permanently_poison_same_version(self):
        ancestor = self.commit(manifest_for(edge(self.a)))
        for dimension in ('depth', 'nodes', 'edges'):
            with self.subTest(dimension=dimension):
                root = self.commit(manifest_for(edge(ancestor.target)))
                self.assertTrue(self.use(root).allowed)
                before = self.raw.get_by_id(self.a.id)
                snapshot = self.durable_snapshot()
                limited = DependencyGate(
                    self.connection, owners={OWNER: self.owner},
                    limits=GateLimits(**{dimension: 1}),
                )
                refused = self.use(root, limited)
                self.assertFalse(refused.allowed)
                self.assertEqual(refused.revalidation, 'undetermined')
                self.assertEqual(refused.reason, {
                    'depth': 'depth_limit', 'nodes': 'node_limit',
                    'edges': 'edge_limit',
                }[dimension])
                self.assertEqual(self.raw.get_by_id(self.a.id), before)
                self.assertEqual(self.gate.repository.get(root.target), root)
                self.assertEqual(self.durable_snapshot(), snapshot)
                # Recheck the SAME canonical target/version. A new target would
                # hide the defect, as would manually deleting its obligation.
                retry = self.use(root)
                self.assertTrue(retry.allowed, retry)
                self.assertEqual(self.gate.repository.get(root.target), root)

    def test_python_work_limit_allows_same_version_retry_without_obligation(self):
        root = self.commit(manifest_for(edge(self.a)))
        limited = DependencyGate(self.connection, owners={OWNER: self.owner}, limits=GateLimits(work=1))
        for accept in (False, True):
            with self.subTest(accept=accept):
                self.assertTrue(self.use(root, accept=accept).allowed)
                before = self.durable_snapshot()
                refused = self.use(root, limited, accept=accept)
                self.assertFalse(refused.allowed)
                self.assertEqual(refused.reason, 'work_limit')
                self.assertEqual(self.durable_snapshot(), before)
                self.assertTrue(self.use(root, accept=accept).allowed)

    def test_real_sqlite_interrupt_in_traversal_does_not_restrict_ancestors(self):
        ancestor = self.commit(manifest_for(edge(self.a)))
        root = self.commit(manifest_for(edge(ancestor.target)))
        read = self.owner.read
        entered = []
        errors = []
        def costly_read(connection, pin):
            if pin == ancestor.target:
                entered.append(True)
                try:
                    connection.execute('''WITH RECURSIVE work(n) AS (
                        SELECT 1 UNION ALL SELECT n+1 FROM work WHERE n<1000000)
                        SELECT sum(n) FROM work''').fetchone()
                except sqlite3.DatabaseError as error:
                    errors.append(error.sqlite_errorcode)
                    raise
            return read(connection, pin)
        limited = DependencyGate(self.connection, owners={OWNER: self.owner}, limits=GateLimits(work=100))
        for accept in (False, True):
            with self.subTest(accept=accept):
                self.assertTrue(self.use(root, accept=accept).allowed)
                before = self.durable_snapshot()
                self.owner.read = costly_read
                try:
                    self.assertFalse(self.use(root, limited, accept=accept).allowed)
                finally:
                    self.owner.read = read
                self.assertFalse(self.connection.in_transaction)
                self.assertEqual(self.durable_snapshot(), before)
                self.assertTrue(self.use(root, accept=accept).allowed)
        self.assertEqual(entered, [True, True])
        self.assertEqual(errors, [sqlite3.SQLITE_INTERRUPT, sqlite3.SQLITE_INTERRUPT])

    def test_sqlite_execution_refusal_is_not_dependency_invalidity(self):
        root = self.commit(manifest_for(edge(self.a)))
        denied = []
        def authorizer(action, table, column, database, trigger):
            if action == sqlite3.SQLITE_READ and table == 'mind_raw_evidence_validity_events':
                denied.append(table)
                return sqlite3.SQLITE_DENY
            return sqlite3.SQLITE_OK
        for accept in (False, True):
            with self.subTest(accept=accept):
                self.assertTrue(self.use(root, accept=accept).allowed)
                before = self.durable_snapshot()
                self.connection.set_authorizer(authorizer)
                try:
                    self.assertFalse(self.use(root, accept=accept).allowed)
                finally:
                    self.connection.set_authorizer(None)
                self.assertEqual(self.durable_snapshot(), before)
                self.assertTrue(self.use(root, accept=accept).allowed)
        self.assertEqual(len(denied), 2)

    def test_foreign_subject_is_rejected_before_source_synchronization_writes(self):
        other = SubjectId(uuid.uuid4())
        # Test-only foreign Subject, using the same adversarial-fixture technique
        # already used by source-lineage tests. Not a production identity path.
        self.connection.execute(
            'INSERT INTO mind_subjects (id, subject_key, created_at_ms) VALUES (?, ?, ?)',
            (other.to_database(), 'final-review-foreign-subject', 1),
        )
        foreign = self.raw.admit_home_turn_message(
            subject_id=other, source_ref=self.a.source_ref,
        )
        foreign_manifest = manifest_for(edge(foreign))
        self.commit(replace(foreign_manifest, target=replace(foreign_manifest.target, subject=other)))
        before = self.raw.get_by_id(foreign.id)
        before_events = self.raw.validity_events(foreign.id)
        self.connection.execute(
            'UPDATE messages SET content=? WHERE id=?',
            ('controlled mismatch for foreign-scope probe', self.a.source_ref.to_database()),
        )
        snapshot = self.durable_snapshot()
        proposal = manifest_for(edge(foreign))
        self.assertNotEqual(proposal.target.subject, foreign.subject_id)
        self.owner.approve(proposal)
        result = self.gate.capture_and_commit(OWNER, proposal.operation)
        self.assertFalse(result.allowed)
        self.assertEqual(result.reason, 'subject_mismatch')
        self.assertIsNone(self.owner.read(self.connection, proposal.target))
        # No foreign A1 head/history change should be caused by a rejected
        # request made for a different Subject.
        self.assertEqual(self.raw.get_by_id(foreign.id), before)
        self.assertEqual(self.raw.validity_events(foreign.id), before_events)
        self.assertEqual(self.durable_snapshot(), snapshot)

    def test_forged_source_binding_is_rejected_before_same_subject_sync(self):
        self.commit(manifest_for(edge(self.a)))
        self.connection.execute('UPDATE messages SET content=? WHERE id=?',
                                ('controlled mismatch', self.a.source_ref.to_database()))
        actual = edge(self.a).pin
        for changes in ({'source_ref': self.b.source_ref}, {'fingerprint': '0' * 64},
                        {'validity_version': actual.validity_version + 1},
                        {'lineage_version': actual.lineage_version + 1}):
            with self.subTest(changes=changes):
                before = self.durable_snapshot()
                proposal = manifest_for(replace(edge(self.a), pin=replace(actual, **changes)))
                self.owner.approve(proposal)
                result = self.gate.capture_and_commit(OWNER, proposal.operation)
                self.assertFalse(result.allowed)
                self.assertEqual(result.reason, 'evidence_pin_unknown')
                self.assertEqual(self.durable_snapshot(), before)

    def test_legitimate_same_subject_denial_still_preserves_complete_quarantine(self):
        direct = self.commit(manifest_for(edge(self.a)))
        descendant = self.commit(manifest_for(edge(direct.target)))
        self.connection.execute(
            'UPDATE messages SET content=? WHERE id=?',
            ('controlled same-subject mismatch', self.a.source_ref.to_database()),
        )
        proposal = manifest_for(edge(self.a))
        self.owner.approve(proposal)
        result = self.gate.capture_and_commit(OWNER, proposal.operation)
        self.assertFalse(result.allowed)
        record = self.raw.get_by_id(self.a.id)
        self.assertEqual(record.current_head_version, 2)
        self.assertEqual(record.current_use_eligibility.value, 'quarantined')
        self.assertEqual(len(self.raw.validity_events(self.a.id)), 2)
        self.assertIsNone(self.owner.read(self.connection, proposal.target))
        self.assertTrue(self.gate.repository.is_restricted(direct))
        self.assertFalse(self.gate.repository.is_restricted(descendant))
        # Actual invalidity still restricts the stale descendant on demand.
        self.assertFalse(self.use(descendant).allowed)
        self.assertTrue(self.gate.repository.is_restricted(descendant))
        self.assertFalse(self.use(descendant).allowed)


if __name__ == '__main__':
    unittest.main(verbosity=2)
