import dataclasses
import multiprocessing
import os
from pathlib import Path
import sqlite3
import tempfile
import threading
import unittest
import uuid

from app.db.connection import backup_database, connect_database
from app.whole_mind.dependency import (DependencyError, DependencyInput, GateLimits,
    InputManifest, OwnerPin, ROLE_IMPACT, canonical, pin_value)
from app.whole_mind.dependency_gate import DependencyGate
from app.whole_mind.dependency_repository import DependencyRepository
from app.whole_mind.raw_evidence_repository import RawEvidenceRepository
from app.whole_mind.source_lineage import EvidenceUsePurpose, SourceChangeKind
from tests.dependency_test_support import ControlledOwner, OWNER, edge, manifest_for
from tests.source_lineage_test_support import (ControlledSourceChangeAuthority, approval,
                                               change_for, create_pair)


def crash_commit(path, encoded, committed):
    c = connect_database(path)
    owner = ControlledOwner(c)
    m = InputManifest.decode(encoded)
    owner.approve(m)
    if not committed:
        owner.before_commit = lambda: os._exit(71)
    DependencyGate(c, owners={OWNER: owner}).capture_and_commit(OWNER, m.operation)
    os._exit(72)


class DependencyIntegrityTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / "home.sqlite3"
        self.a, self.b = create_pair(self.path)
        self.c = connect_database(self.path)
        self.addCleanup(self.c.close)
        self.owner = ControlledOwner(self.c)
        self.gate = DependencyGate(self.c, owners={OWNER: self.owner})
        self.repo = self.gate.repository

    def commit(self, m):
        self.owner.approve(m)
        d = self.gate.capture_and_commit(OWNER, m.operation)
        self.assertTrue(d.allowed, d)
        return m

    def check(self, m, *, accept=False, gate=None):
        op = uuid.uuid4()
        self.owner.uses.add((op, m.target))
        return (gate or self.gate).use(op, m.target) if accept else (gate or self.gate).check(op, m.target)

    def invalidate(self, c=None):
        change = change_for(self.a, self.b)
        return RawEvidenceRepository(c or self.c,
            source_change_authority=ControlledSourceChangeAuthority(approval(change))).record_source_change(change)

    def drop_guard(self, table, action):
        self.c.execute(f"DROP TRIGGER mind_dependency_{table}_no_{action}")

    def test_exact_version_pins_and_capture_authority(self):
        m = manifest_for(edge(self.a))
        self.assertFalse(self.gate.capture_and_commit(OWNER, m.operation).allowed)
        self.commit(m)
        self.assertEqual(self.repo.get(m.target), m)
        self.assertTrue(self.check(m, accept=True).allowed)
        self.assertEqual(self.c.execute("SELECT count(*) FROM fixture_uses").fetchone()[0], 1)
        self.assertTrue(self.gate.capture_and_commit(OWNER, m.operation).allowed)
        self.assertEqual(self.repo.audit_recovery_state(), (1, 1, 0, 0))

    def test_invalidation_is_immediate_durable_and_never_repoints(self):
        m = self.commit(manifest_for(edge(self.a)))
        self.invalidate()
        self.assertEqual(self.repo.get(m.target), m)
        restrictions = self.repo.restrictions(m.target)
        self.assertEqual(len(restrictions), 1)
        self.assertEqual(restrictions[0]["impact"], "support_review")
        self.assertFalse(self.check(m).allowed)
        c = connect_database(self.path)
        try:
            self.assertEqual(DependencyRepository(c).restrictions(m.target), restrictions)
        finally:
            c.close()

    def test_five_roles_keep_distinct_obligations_and_historical_occurrences(self):
        versions = [self.commit(manifest_for(edge(self.a, role))) for role in EvidenceUsePurpose]
        self.invalidate()
        self.assertEqual(len(set(ROLE_IMPACT.values())), 5)
        for m in versions:
            r = self.repo.restrictions(m.target)[0]
            self.assertEqual(r["impact"], ROLE_IMPACT[m.inputs[0].role].value)
            self.assertEqual(r["historical_existence"], "retained")
            self.assertFalse(self.check(m).allowed)
        self.assertEqual(self.c.execute("SELECT count(*) FROM mind_raw_evidence").fetchone()[0], 2)
        self.assertEqual(self.c.execute("SELECT count(*) FROM fixture_owner").fetchone()[0], 5)

    def test_stale_descendant_blocked_without_recursive_propagation(self):
        first = self.commit(manifest_for(edge(self.a)))
        second = self.commit(manifest_for(edge(first.target)))
        third = self.commit(manifest_for(edge(second.target)))
        self.assertTrue(self.check(third).allowed)
        self.invalidate()
        self.assertTrue(self.repo.is_restricted(first))
        self.assertFalse(self.repo.is_restricted(second))
        self.assertFalse(self.repo.is_restricted(third))
        self.assertFalse(self.check(third, accept=True).allowed)
        self.assertTrue(self.repo.is_restricted(third))
        self.assertEqual(self.c.execute("SELECT count(*) FROM fixture_uses").fetchone()[0], 0)

    def test_revalidation_with_b_restores_new_version_not_old_history(self):
        old = self.commit(manifest_for(edge(self.a)))
        self.invalidate()
        new = self.commit(manifest_for(edge(self.b), previous=old, excluded=old.inputs))
        self.assertTrue(self.check(new, accept=True).allowed)
        self.assertFalse(self.check(old).allowed)
        self.assertEqual(self.repo.get(old.target).inputs, old.inputs)
        history = self.repo.restrictions(old.target)[0]
        self.assertEqual(history["interval_disposition"], "superseded_not_restored")
        self.assertLessEqual(history["opened_at_ms"], history["superseded_at_ms"])
        self.assertEqual(self.repo.audit_recovery_state(), (2, 2, 1, 1))

    def test_revalidation_cannot_silently_drop_old_premise(self):
        old = self.commit(manifest_for(edge(self.a)))
        self.invalidate()
        new = manifest_for(edge(self.b), previous=old)
        self.owner.approve(new)
        self.assertFalse(self.gate.capture_and_commit(OWNER, new.operation).allowed)
        self.assertIsNone(self.owner.read(self.c, new.target))

    def test_replacement_does_not_poison_unrelated_dependent(self):
        old = self.commit(manifest_for(edge(self.a)))
        other = self.commit(manifest_for(edge(self.b)))
        self.invalidate()
        self.assertFalse(self.check(old).allowed)
        self.assertTrue(self.check(other).allowed)
        self.assertEqual(self.repo.restrictions(other.target), ())

    def test_cached_allowed_cannot_cross_final_transaction(self):
        m = self.commit(manifest_for(edge(self.a)))
        op = uuid.uuid4()
        self.owner.uses.add((op, m.target))
        self.assertTrue(self.gate.check(op, m.target).allowed)
        self.invalidate()
        self.assertFalse(self.gate.use(op, m.target).allowed)
        self.assertEqual(self.c.execute("SELECT count(*) FROM fixture_uses").fetchone()[0], 0)

    def test_missing_manifest_fails_closed(self):
        m = manifest_for(edge(self.a))
        self.assertFalse(self.check(m).allowed)

    def test_deleted_edge_does_not_confer_independence(self):
        m = self.commit(manifest_for(edge(self.a)))
        self.drop_guard("edges", "delete")
        self.c.execute("DELETE FROM mind_dependency_edges")
        self.assertFalse(self.check(m).allowed)
        with self.assertRaises(DependencyError):
            self.repo.audit_recovery_state()

    def test_forged_empty_manifest_rejected(self):
        with self.assertRaises(DependencyError):
            manifest_for()
        m = self.commit(manifest_for(edge(self.a)))
        self.drop_guard("manifests", "update")
        self.c.execute("UPDATE mind_dependency_manifests SET manifest_json=replace(manifest_json,?,?)",
            ('"inputs":[' + canonical({"pin": pin_value(m.inputs[0].pin), "role": m.inputs[0].role.value}) + ']',
             '"inputs":[]'))
        self.assertFalse(self.check(m).allowed)

    def test_corrupt_edge_and_unknown_owner_contract(self):
        m = self.commit(manifest_for(edge(self.a)))
        self.drop_guard("edges", "update")
        self.c.execute("UPDATE mind_dependency_edges SET source_version=source_version+1")
        self.assertFalse(self.check(m).allowed)
        for pin in (dataclasses.replace(m.target, owner="unknown"),
                    dataclasses.replace(m.target, contract="future-v2"),
                    dataclasses.replace(m.target, version=77)):
            self.owner.uses.add((m.operation, pin))
            self.assertFalse(self.gate.use(m.operation, pin).allowed)

    def test_owner_digest_binding_detects_forged_complete_manifest(self):
        m = self.commit(manifest_for(edge(self.a)))
        forged = dataclasses.replace(m, inputs=(edge(self.b),))
        self.drop_guard("manifests", "update")
        self.drop_guard("edges", "update")
        self.c.execute("UPDATE mind_dependency_manifests SET manifest_json=?,manifest_sha256=?",
                       (forged.encode(), forged.digest))
        pin = forged.inputs[0].pin
        self.c.execute("UPDATE mind_dependency_edges SET source_id=?,pin_json=?",
                       (pin.evidence_id.to_database(), canonical(pin_value(pin))))
        self.assertEqual(self.repo.get(m.target), forged)
        self.assertFalse(self.check(m).allowed)

    def test_cycle_detection_with_consistent_but_corrupted_owner_binding(self):
        m = self.commit(manifest_for(edge(self.a)))
        forged = dataclasses.replace(m, inputs=(edge(m.target),))
        self.drop_guard("manifests", "update")
        self.drop_guard("edges", "update")
        self.c.execute("UPDATE mind_dependency_manifests SET manifest_json=?,manifest_sha256=?",
                       (forged.encode(), forged.digest))
        self.c.execute("UPDATE fixture_owner SET digest=?", (forged.digest,))
        self.c.execute("""UPDATE mind_dependency_edges SET source_owner=?,source_id=?,source_version=1,
            source_lineage=0,pin_json=?""", (OWNER, str(m.target.identity), canonical(pin_value(m.target))))
        d = self.check(m)
        self.assertFalse(d.allowed)
        self.assertEqual(d.reason, "cycle")

    def test_diamond_dedup_and_explicit_traversal_limits(self):
        a = self.commit(manifest_for(edge(self.a)))
        b = self.commit(manifest_for(edge(a.target)))
        c = self.commit(manifest_for(edge(a.target)))
        d = self.commit(manifest_for(edge(b.target), edge(c.target)))
        self.assertTrue(self.check(d).allowed)
        for limits in (GateLimits(nodes=1), GateLimits(edges=1), GateLimits(depth=1), GateLimits(work=1)):
            with self.subTest(limits=limits):
                # Each failure records a durable root obligation; use a fresh root
                # so subsequent subtests actually exercise their own limit.
                root = self.commit(manifest_for(edge(b.target), edge(c.target)))
                gate = DependencyGate(self.c, owners={OWNER: self.owner}, limits=limits)
                self.assertFalse(self.check(root, gate=gate).allowed)

    def test_disabled_modes_and_default_composition_never_touch_mind(self):
        m = self.commit(manifest_for(edge(self.a)))
        for mode in ("off", "shadow", "blocked"):
            owner = ControlledOwner(self.c, mode=mode)
            owner.approve(manifest_for(edge(self.b)))
            gate = DependencyGate(self.c, owners={OWNER: owner})
            traces = []
            self.c.set_trace_callback(traces.append)
            try:
                self.assertFalse(gate.capture_and_commit(OWNER, m.operation).allowed)
                self.assertFalse(gate.use(uuid.uuid4(), m.target).allowed)
            finally:
                self.c.set_trace_callback(None)
            self.assertEqual(traces, [])
        self.assertFalse(DependencyGate(self.c).use(uuid.uuid4(), m.target).allowed)

    def test_owner_failure_rolls_back_partial_acceptance(self):
        m = manifest_for(edge(self.a))
        self.owner.approve(m)
        def fail():
            raise DependencyError("controlled failure")
        self.owner.before_commit = fail
        self.assertFalse(self.gate.capture_and_commit(OWNER, m.operation).allowed)
        self.assertEqual(self.repo.audit_recovery_state(), (0, 0, 0, 0))
        self.assertEqual(self.c.execute("SELECT count(*) FROM fixture_owner").fetchone()[0], 0)

    def test_outer_transaction_rejected(self):
        m = manifest_for(edge(self.a))
        self.c.execute("BEGIN IMMEDIATE")
        try:
            with self.assertRaises(DependencyError):
                self.gate.capture_and_commit(OWNER, m.operation)
        finally:
            self.c.rollback()

    def test_a1_head_trigger_failure_never_commits_an_orphan_validity_event(self):
        targets = [self.commit(manifest_for(edge(self.a))) for _ in range(3)]
        candidate = manifest_for(edge(self.a))
        self.owner.approve(candidate)
        self.c.execute("UPDATE messages SET content='controlled mismatch' WHERE id=?",
                       (self.a.source_ref.to_database(),))
        self.c.execute("""CREATE TRIGGER fixture_fail_direct_obligation
            BEFORE INSERT ON mind_dependency_obligations WHEN NEW.cause LIKE 'evidence:%'
            BEGIN SELECT RAISE(ABORT, 'controlled direct obligation failure'); END""")
        operations = (lambda: self.check(targets[0]),
                      lambda: self.check(targets[1], accept=True),
                      lambda: self.gate.capture_and_commit(OWNER, candidate.operation))
        for operation in operations:
            self.assertFalse(operation().allowed)
            raw = RawEvidenceRepository(self.c)
            self.assertEqual(raw.get_by_id(self.a.id).current_head_version, 1)
            self.assertEqual(len(raw.validity_events(self.a.id)), 1)
            self.assertEqual(self.c.execute("SELECT count(*) FROM fixture_uses").fetchone()[0], 0)
        self.c.execute("DROP TRIGGER fixture_fail_direct_obligation")
        # The ordinary quarantine denial now persists the COMPLETE atomic unit.
        self.assertFalse(self.check(targets[2], accept=True).allowed)
        raw = RawEvidenceRepository(self.c)
        self.assertEqual(raw.get_by_id(self.a.id).current_head_version, 2)
        self.assertEqual(len(raw.validity_events(self.a.id)), 2)
        for m in targets:
            self.assertTrue(self.repo.is_restricted(m))

    def test_shared_subtree_depth_limit_is_independent_of_input_order(self):
        a = self.commit(manifest_for(edge(self.a)))
        b = self.commit(manifest_for(edge(a.target)))
        limited = DependencyGate(self.c, owners={OWNER: self.owner}, limits=GateLimits(depth=2))
        for refs in ((a.target, b.target), (b.target, a.target)):
            m = self.commit(manifest_for(*(edge(pin) for pin in refs)))
            d = self.check(m, gate=limited, accept=True)
            self.assertFalse(d.allowed)
            self.assertEqual(d.reason, "depth_limit")
        gate = DependencyGate(self.c, owners={OWNER: self.owner}, limits=GateLimits(depth=3))
        for refs in ((a.target, b.target), (b.target, a.target)):
            enough = self.commit(manifest_for(*(edge(pin) for pin in refs)))
            self.assertTrue(self.check(enough, gate=gate, accept=True).allowed)

    def test_owner_use_exhaustion_rolls_back_its_partial_write(self):
        m = self.commit(manifest_for(edge(self.a)))
        normal_use = self.owner.use
        entered = []
        def excessive_use(connection, operation, pin):
            normal_use(connection, operation, pin)
            entered.append(True)
            connection.execute("""WITH RECURSIVE work(n) AS (
                SELECT 1 UNION ALL SELECT n+1 FROM work WHERE n<1000000)
                SELECT sum(n) FROM work""").fetchone()
        self.owner.use = excessive_use
        limited = DependencyGate(self.c, owners={OWNER: self.owner}, limits=GateLimits(work=100))
        self.assertFalse(self.check(m, gate=limited, accept=True).allowed)
        self.assertEqual(entered, [True])
        self.assertFalse(self.c.in_transaction)
        self.assertEqual(self.c.execute("SELECT count(*) FROM fixture_uses").fetchone()[0], 0)
        self.assertEqual(self.repo.get(m.target), m)
        self.owner.use = normal_use
        self.assertTrue(self.check(m, accept=True).allowed)

    def test_high_fanout_acceptance_trigger_obeys_same_work_budget_atomically(self):
        old = self.commit(manifest_for(edge(self.a)))
        # Real file SQLite and real gate acceptance; no mock trigger or hand-built edges.
        dependents = [self.commit(manifest_for(edge(old.target))) for _ in range(1500)]
        new = manifest_for(edge(self.b), previous=old, excluded=old.inputs)
        self.owner.approve(new)
        limited = DependencyGate(self.c, owners={OWNER: self.owner}, limits=GateLimits(work=100))
        entered_acceptance = []
        self.c.set_trace_callback(lambda sql: entered_acceptance.append(True)
            if sql.startswith("INSERT INTO mind_dependency_manifests") else None)
        try:
            result = limited.capture_and_commit(OWNER, new.operation)
        finally:
            self.c.set_trace_callback(None)
        self.assertTrue(entered_acceptance, "Failure must actually reach the accepting trigger")
        self.assertFalse(result.allowed)
        self.assertFalse(self.c.in_transaction)
        self.assertIsNone(self.owner.read(self.c, new.target))
        self.assertEqual(self.c.execute("SELECT count(*) FROM mind_dependency_revalidations").fetchone()[0], 0)
        self.assertEqual(self.c.execute("SELECT count(*) FROM mind_dependency_obligations").fetchone()[0], 0)
        self.assertTrue(self.check(old).allowed)
        # A budget large enough commits the new version and ALL direct restrictions together.
        large = DependencyGate(self.c, owners={OWNER: self.owner}, limits=GateLimits(work=8192))
        self.assertTrue(large.capture_and_commit(OWNER, new.operation).allowed)
        self.assertEqual(self.c.execute("SELECT count(*) FROM mind_dependency_obligations").fetchone()[0], 1500)
        self.assertFalse(self.check(dependents[-1]).allowed)

    def test_home_recall_and_quarantine_denial_commit_a1_and_obligations(self):
        from app.db.repositories import DEFAULT_SESSION_ID, MessageRepository
        first = self.commit(manifest_for(edge(self.a)))
        second = self.commit(manifest_for(edge(self.b)))
        MessageRepository(self.c).recall_for_session(DEFAULT_SESSION_ID,
            self.a.source_ref.to_database(), expected_version=1)
        self.assertFalse(self.check(first, accept=True).allowed)
        self.c.execute("UPDATE messages SET content='controlled corruption' WHERE id=?",
                       (self.b.source_ref.to_database(),))
        rejected = manifest_for(edge(self.b))
        self.owner.approve(rejected)
        self.assertFalse(self.gate.capture_and_commit(OWNER, rejected.operation).allowed)
        self.assertFalse(self.check(second).allowed)
        c = connect_database(self.path)
        try:
            raw = RawEvidenceRepository(c)
            self.assertEqual(raw.get_by_id(self.a.id).current_head_version, 2)
            self.assertEqual(raw.get_by_id(self.b.id).current_use_eligibility.value, "quarantined")
            self.assertTrue(DependencyRepository(c).is_restricted(first))
            self.assertTrue(DependencyRepository(c).is_restricted(second))
            self.assertEqual(c.execute("SELECT count(*) FROM fixture_uses").fetchone()[0], 0)
        finally:
            c.close()

    def test_lost_revalidation_result_is_not_permission(self):
        old = self.commit(manifest_for(edge(self.a)))
        self.invalidate()
        new = self.commit(manifest_for(edge(self.b), previous=old, excluded=old.inputs))
        self.drop_guard("revalidations", "delete")
        self.c.execute("DELETE FROM mind_dependency_revalidations")
        self.assertFalse(self.check(new).allowed)
        with self.assertRaises(DependencyError):
            self.repo.audit_recovery_state()

    def test_advanced_owner_pin_restricts_only_direct_consumers(self):
        old = self.commit(manifest_for(edge(self.a)))
        direct = self.commit(manifest_for(edge(old.target)))
        descendant = self.commit(manifest_for(edge(direct.target)))
        new = self.commit(manifest_for(edge(self.b), previous=old, excluded=old.inputs))
        self.assertTrue(self.repo.is_restricted(direct))
        self.assertFalse(self.repo.is_restricted(descendant))
        self.assertFalse(self.check(descendant).allowed)
        self.assertTrue(self.check(new).allowed)

    def test_migration_from_nine_preserves_lineage_and_default_denial(self):
        import shutil
        from app.db.migrator import MIGRATIONS_DIR, initialize_database, upgrade_database
        directory = Path(self.tmp.name) / "old-migrations"
        directory.mkdir()
        for migration in sorted(MIGRATIONS_DIR.glob("*.sql"))[:9]:
            shutil.copyfile(migration, directory / migration.name)
        path = Path(self.tmp.name) / "old.sqlite3"
        self.assertEqual(initialize_database(path, migrations_dir=directory).current_version, 9)
        self.assertEqual(upgrade_database(path).applied_versions, (10, 11, 12, 13, 14, 15, 16, 17, 18))
        self.assertEqual(upgrade_database(path).applied_versions, ())
        c = connect_database(path)
        try:
            self.assertEqual(DependencyRepository(c).audit_recovery_state(), (0, 0, 0, 0))
            self.assertEqual(c.execute("PRAGMA integrity_check").fetchone()[0], "ok")
        finally:
            c.close()

    def test_replace_rowid_update_delete_protections(self):
        old = self.commit(manifest_for(edge(self.a)))
        self.invalidate()
        self.commit(manifest_for(edge(self.b), previous=old, excluded=old.inputs))
        for name in ("manifests", "edges", "obligations", "revalidations"):
            table = "mind_dependency_" + name
            before = list(self.c.execute("SELECT * FROM " + table))
            self.c.execute("PRAGMA recursive_triggers=OFF")
            for statement in (f"INSERT OR REPLACE INTO {table} SELECT * FROM {table}",
                              f"DELETE FROM {table}",
                              f"UPDATE {table} SET {before[0].keys()[0]}={before[0].keys()[0]}"):
                with self.assertRaises(sqlite3.IntegrityError):
                    self.c.execute(statement)
            with self.assertRaises(sqlite3.OperationalError):
                self.c.execute("SELECT rowid FROM " + table)
            self.assertEqual(list(self.c.execute("SELECT * FROM " + table)), before)

    def test_process_crash_before_and_after_atomic_commit(self):
        for committed in (False, True):
            m = manifest_for(edge(self.b))
            process = multiprocessing.get_context("spawn").Process(
                target=crash_commit, args=(str(self.path), m.encode(), committed))
            process.start()
            process.join(30)
            self.assertFalse(process.is_alive())
            self.assertEqual(process.exitcode, 72 if committed else 71)
            row = self.owner.read(self.c, m.target)
            self.assertEqual(row is not None, committed)
            if committed:
                self.assertEqual(self.repo.get(m.target), m)
            else:
                with self.assertRaises(DependencyError):
                    self.repo.get(m.target)

    def test_real_sqlite_backup_restore_preserves_obligation_and_new_version(self):
        old = self.commit(manifest_for(edge(self.a)))
        self.invalidate()
        new = self.commit(manifest_for(edge(self.b), previous=old, excluded=old.inputs))
        restored = Path(self.tmp.name) / "restored.sqlite3"
        backup_database(self.path, restored)
        c = connect_database(restored)
        try:
            owner = ControlledOwner(c)
            gate = DependencyGate(c, owners={OWNER: owner})
            for m, expected in ((old, False), (new, True)):
                op = uuid.uuid4()
                owner.uses.add((op, m.target))
                self.assertEqual(gate.use(op, m.target).allowed, expected)
            self.assertEqual(gate.repository.audit_recovery_state(), (2, 2, 1, 1))
        finally:
            c.close()

    def test_process_crash_revalidation_preserves_old_restriction_and_atomic_result(self):
        old = self.commit(manifest_for(edge(self.a)))
        self.invalidate()
        for committed in (False, True):
            new = manifest_for(edge(self.b), previous=old, excluded=old.inputs)
            process = multiprocessing.get_context("spawn").Process(
                target=crash_commit, args=(str(self.path), new.encode(), committed))
            process.start()
            process.join(30)
            self.assertFalse(process.is_alive())
            self.assertEqual(process.exitcode, 72 if committed else 71)
            self.assertEqual(self.repo.get(old.target), old)
            self.assertTrue(self.repo.is_restricted(old))
            self.assertEqual(self.repo.audit_recovery_state(), (2, 2, 1, 1) if committed else (1, 1, 1, 0))
            if committed:
                self.assertTrue(self.check(new).allowed)
            else:
                self.assertIsNone(self.owner.read(self.c, new.target))

    def test_revalidation_racing_new_premise_invalidation_cannot_escape(self):
        old = self.commit(manifest_for(edge(self.a)))
        self.invalidate()
        new = manifest_for(edge(self.b), previous=old, excluded=old.inputs)
        entered, release, invalidating = threading.Event(), threading.Event(), threading.Event()
        results, errors = [], []
        def rebuild():
            c = connect_database(self.path)
            try:
                owner = ControlledOwner(c)
                owner.approve(new)
                owner.before_commit = lambda: (entered.set(), release.wait(10))
                results.append(DependencyGate(c, owners={OWNER: owner}).capture_and_commit(OWNER, new.operation))
            except Exception as error:
                errors.append(error)
            finally:
                c.close()
        def invalidate_b():
            c = connect_database(self.path)
            try:
                change = change_for(self.b, kind=SourceChangeKind.WITHDRAWAL)
                invalidating.set()
                RawEvidenceRepository(c, source_change_authority=ControlledSourceChangeAuthority(
                    approval(change))).record_source_change(change)
            except Exception as error:
                errors.append(error)
            finally:
                c.close()
        first = threading.Thread(target=rebuild)
        second = threading.Thread(target=invalidate_b)
        first.start()
        self.assertTrue(entered.wait(10))
        second.start()
        self.assertTrue(invalidating.wait(10))
        release.set()
        first.join(15)
        second.join(15)
        self.assertFalse(first.is_alive() or second.is_alive())
        self.assertEqual(errors, [])
        self.assertTrue(results[0].allowed)
        self.assertFalse(self.check(new, accept=True).allowed)
        self.assertTrue(self.repo.is_restricted(new))

    def test_concurrent_invalidation_and_dependent_commit_serializes(self):
        m = manifest_for(edge(self.a))
        entered, release = threading.Event(), threading.Event()
        result, errors = [], []
        def writer():
            c = connect_database(self.path)
            try:
                owner = ControlledOwner(c)
                owner.approve(m)
                owner.before_commit = lambda: (entered.set(), release.wait(10))
                result.append(DependencyGate(c, owners={OWNER: owner}).capture_and_commit(OWNER, m.operation))
            except Exception as e:
                errors.append(e)
            finally:
                c.close()
        t = threading.Thread(target=writer)
        t.start()
        self.assertTrue(entered.wait(10))
        invalidating = threading.Event()
        def invalidator():
            c = connect_database(self.path)
            try:
                invalidating.set()
                self.invalidate(c)
            except Exception as e:
                errors.append(e)
            finally:
                c.close()
        other = threading.Thread(target=invalidator)
        other.start()
        self.assertTrue(invalidating.wait(10))
        release.set()
        t.join(15)
        other.join(15)
        self.assertFalse(t.is_alive() or other.is_alive())
        self.assertEqual(errors, [])
        self.assertTrue(result[0].allowed)
        self.assertFalse(self.check(m).allowed)
        stale = manifest_for(edge(self.a))
        self.owner.approve(stale)
        self.assertFalse(self.gate.capture_and_commit(OWNER, stale.operation).allowed)

    def test_concurrent_revalidation_compare_and_commit_has_one_winner(self):
        old = self.commit(manifest_for(edge(self.a)))
        self.invalidate()
        candidates = [manifest_for(edge(self.b), previous=old, excluded=old.inputs) for _ in range(2)]
        barrier = threading.Barrier(2)
        results, errors = [], []
        def worker(m):
            c = connect_database(self.path)
            try:
                owner = ControlledOwner(c)
                owner.approve(m)
                barrier.wait(10)
                results.append(DependencyGate(c, owners={OWNER: owner}).capture_and_commit(OWNER, m.operation).allowed)
            except Exception as error:
                errors.append(error)
            finally:
                c.close()
        threads = [threading.Thread(target=worker, args=(m,)) for m in candidates]
        for t in threads:
            t.start()
        for t in threads:
            t.join(15)
        self.assertFalse(any(t.is_alive() for t in threads))
        self.assertEqual(errors, [])
        self.assertEqual(sorted(results), [False, True])
        self.assertEqual(self.repo.audit_recovery_state(), (2, 2, 1, 1))
