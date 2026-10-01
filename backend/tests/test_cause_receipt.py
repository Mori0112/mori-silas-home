import multiprocessing
import sqlite3
import tempfile
import threading
import unittest
import uuid
from dataclasses import replace
from pathlib import Path

from app.db.connection import backup_database, connect_database
from app.whole_mind.cause_admission import CauseAdmission, CauseReceiptGate
from app.whole_mind.cause_receipt import (CauseError, CauseRequest, CauseRevocation,
    CauseUseRequirement, RevocationKind, CauseReceiptId, digest)
from app.whole_mind.cause_repository import CauseRepository, roots_json
from app.whole_mind.dependency import DependencyError, DependencyInput, GateLimits, canonical
from app.whole_mind.dependency_gate import DependencyGate
from app.whole_mind.raw_evidence_repository import RawEvidenceRepository
from app.whole_mind.source_lineage import EvidenceUsePurpose as Purpose, EvidenceVersionPin
from tests.cause_test_support import ControlledCauseAuthority, CauseOwner, crash_cause
from tests.dependency_test_support import ControlledOwner, OWNER, edge, manifest_for
from tests.source_lineage_test_support import (create_pair, change_for, approval, ControlledSourceChangeAuthority)


class CauseReceiptTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / "home.sqlite3"
        self.a, self.b = create_pair(self.path)
        self.c = connect_database(self.path)
        self.addCleanup(self.c.close)
        self.owner = CauseOwner(self.c)
        self.authority = ControlledCauseAuthority()
        self.service = CauseAdmission(self.c, owners={OWNER: self.owner}, authority=self.authority)
        self.gate = DependencyGate(self.c, owners={OWNER: self.owner}, cause_gate=CauseReceiptGate())
        self.repo = CauseRepository(self.c)

    def commit(self, m):
        self.owner.approve(m)
        self.assertTrue(self.gate.capture_and_commit(OWNER, m.operation).allowed)
        return m

    def request(self, m, *, previous=None, purpose=Purpose.DECISION_REASON):
        r = CauseRequest(uuid.uuid4(), m.target, m.digest, purpose, uuid.uuid4(), "controlled-active", previous)
        self.authority.requests[r.operation] = r
        return r

    def issue(self, m, **kw):
        r = self.request(m, **kw)
        result = self.service.admit(r.operation)
        self.assertTrue(result.admitted, result)
        return result.receipt

    def use(self, m, receipt, *, gate=None, accept=True, requirement=None):
        op = uuid.uuid4()
        self.owner.uses.add((op, m.target))
        self.owner.requirements[op, m.target] = requirement or CauseUseRequirement(receipt.id, 1, receipt.request.purpose)
        return (gate or self.gate).use(op, m.target) if accept else (gate or self.gate).check(op, m.target)

    def revoke(self, receipt, kind=RevocationKind.RECEIPT, *, root=None, scope=None, revision=0):
        r = CauseRevocation(uuid.uuid4(), receipt.request.target.subject, kind, uuid.uuid4(),
            "controlled-active", "explicit-review", revision,
            receipt.id if kind is RevocationKind.RECEIPT else None, root, scope)
        self.authority.requests[r.operation] = r
        self.assertTrue(self.service.revoke(r.operation).admitted)
        return r

    def invalidate(self):
        r = change_for(self.a, self.b)
        RawEvidenceRepository(self.c, source_change_authority=ControlledSourceChangeAuthority(approval(r))).record_source_change(r)

    def test_actual_pinned_manifest_stable_root_and_no_uuid_independence(self):
        first = self.commit(manifest_for(edge(self.a)))
        child = self.commit(manifest_for(edge(first.target), edge(self.a, Purpose.CAUSAL_HISTORY)))
        receipt = self.issue(child)
        self.assertEqual(receipt.roots, (EvidenceVersionPin.of(self.a),))
        self.assertEqual(self.repo.get(receipt.id), receipt)
        self.assertTrue(self.use(child, receipt).allowed)
        again = self.issue(child, previous=receipt.id)
        self.assertNotEqual(again.id, receipt.id)
        self.assertEqual(again.roots, receipt.roots)
        self.assertEqual(again.sequence, 2)
        self.assertEqual(self.repo.audit_recovery_state(), (2, 0))

    def test_partial_root_projection_and_forged_hash_are_not_independence(self):
        m = self.commit(manifest_for(edge(self.a), edge(self.b)))
        receipt = self.issue(m)
        self.c.execute("DROP TRIGGER mind_cause_receipts_no_update")
        for roots in ((), (EvidenceVersionPin.of(self.a),)):
            raw = roots_json(roots)
            self.c.execute("UPDATE mind_cause_receipts SET roots_json=?,payload_sha256=?",
                           (raw, digest(receipt.request.encode() + raw)))
            self.assertFalse(self.use(m, receipt).allowed)
            with self.assertRaises(DependencyError):
                self.repo.get(receipt.id)

    def test_request_authority_default_disabled_and_unknown_no_sql(self):
        m = self.commit(manifest_for(edge(self.a)))
        r = self.request(m)
        for mode in ("off", "shadow", "blocked"):
            service = CauseAdmission(self.c, owners={OWNER: self.owner}, authority=ControlledCauseAuthority(r, mode=mode))
            trace = []
            self.c.set_trace_callback(trace.append)
            self.assertFalse(service.admit(r.operation).admitted)
            self.assertFalse(service.revoke(r.operation).admitted)
            self.c.set_trace_callback(None)
            self.assertEqual(trace, [])
        self.assertFalse(CauseAdmission(self.c).admit(r.operation).admitted)
        self.assertFalse(self.service.admit(uuid.uuid4()).admitted)
        with self.assertRaises(TypeError):
            self.service.admit(r)
        self.assertEqual(self.repo.audit_recovery_state(), (0, 0))

    def test_exact_replay_conflict_and_authorization_event_not_reusable(self):
        m = self.commit(manifest_for(edge(self.a)))
        receipt = self.issue(m)
        result = self.service.admit(receipt.request.operation)
        self.assertEqual(result.receipt, receipt)
        self.assertIn("not_use_authority", result.reason)
        conflict = replace(receipt.request, purpose=Purpose.SEMANTIC_CONTENT)
        self.authority.requests[conflict.operation] = conflict
        self.assertFalse(self.service.admit(conflict.operation).admitted)
        duplicate = replace(receipt.request, operation=uuid.uuid4(), previous=receipt.id)
        self.authority.requests[duplicate.operation] = duplicate
        self.assertFalse(self.service.admit(duplicate.operation).admitted)
        self.assertEqual(self.repo.audit_recovery_state(), (1, 0))

    def test_receipt_only_revoke_reissue_requires_new_approval_prior_and_preserves_history(self):
        m = self.commit(manifest_for(edge(self.a)))
        old = self.issue(m)
        revoke = self.revoke(old)
        self.assertFalse(self.use(m, old).allowed)
        self.assertTrue(self.service.revoke(revoke.operation).admitted)
        self.assertTrue(self.service.admit(old.request.operation).admitted)
        self.assertFalse(self.use(m, old).allowed)
        self.assertFalse(self.service.admit(self.request(m).operation).admitted)
        new = self.issue(m, previous=old.id)
        self.assertTrue(self.use(m, new).allowed)
        self.assertEqual(self.repo.get(old.id), old)
        self.assertEqual(self.repo.audit_recovery_state(), (2, 1))

    def test_root_scope_restriction_cannot_be_laundered_but_other_scope_works(self):
        m = self.commit(manifest_for(edge(self.a)))
        old = self.issue(m)
        self.revoke(old, RevocationKind.ROOT_SCOPE, root=old.roots[0], scope=old.request.scope)
        self.assertFalse(self.use(m, old).allowed)
        self.assertFalse(self.service.admit(self.request(m, previous=old.id).operation).admitted)
        other = self.issue(m, purpose=Purpose.SEMANTIC_CONTENT)
        self.assertTrue(self.use(m, other).allowed)
        self.assertEqual(self.repo.get(old.id), old)

    def test_global_root_revocation_blocks_other_scope_and_uuid_not_new_cause(self):
        m = self.commit(manifest_for(edge(self.a)))
        old = self.issue(m)
        self.revoke(old, RevocationKind.ROOT, root=old.roots[0])
        other = self.commit(manifest_for(edge(self.a)))
        self.assertFalse(self.service.admit(self.request(other, purpose=Purpose.CAUSAL_HISTORY).operation).admitted)
        self.assertFalse(self.use(m, old).allowed)

    def test_rebuilt_b_excludes_a_new_version_usable_old_history_retained(self):
        old = self.commit(manifest_for(edge(self.a)))
        receipt = self.issue(old)
        self.revoke(receipt, RevocationKind.ROOT, root=receipt.roots[0])
        self.invalidate()
        new = self.commit(manifest_for(edge(self.b), previous=old, excluded=old.inputs))
        rebuilt = self.issue(new, previous=receipt.id)
        self.assertTrue(self.use(new, rebuilt).allowed)
        self.assertFalse(self.use(old, receipt).allowed)
        self.assertFalse(self.use(new, receipt).allowed)
        self.assertEqual(self.repo.get(receipt.id), receipt)
        self.assertEqual(rebuilt.roots, (EvidenceVersionPin.of(self.b),))
        self.assertEqual(self.repo.audit_recovery_state(), (2, 1))

    def test_receipt_wrong_owner_purpose_version_and_missing_hook_fail_closed(self):
        m = self.commit(manifest_for(edge(self.a)))
        receipt = self.issue(m)
        other = self.commit(manifest_for(edge(self.a)))
        self.assertFalse(self.use(other, receipt).allowed)
        for requirement in (CauseUseRequirement(receipt.id, 2, receipt.request.purpose),
                            CauseUseRequirement(receipt.id, 1, Purpose.SEMANTIC_CONTENT), "caller-says-allowed"):
            self.assertFalse(self.use(m, receipt, requirement=requirement).allowed)
        no_hook = DependencyGate(self.c, owners={OWNER: self.owner})
        self.assertFalse(self.use(m, receipt, gate=no_hook).allowed)
        op = uuid.uuid4()
        self.owner.uses.add((op, m.target))
        self.assertFalse(self.gate.use(op, m.target).allowed)

    def test_ordinary_dependency_operation_still_needs_no_receipt(self):
        m = self.commit(manifest_for(edge(self.a)))
        owner = ControlledOwner(self.c)
        op = uuid.uuid4()
        owner.uses.add((op, m.target))
        self.assertTrue(DependencyGate(self.c, owners={OWNER: owner}).use(op, m.target).allowed)
        self.assertEqual(self.repo.audit_recovery_state(), (0, 0))

    def test_cached_allowed_cannot_survive_source_change_or_revocation(self):
        m = self.commit(manifest_for(edge(self.a)))
        receipt = self.issue(m)
        self.assertTrue(self.use(m, receipt, accept=False).allowed)
        self.invalidate()
        self.assertFalse(self.use(m, receipt).allowed)
        other = self.commit(manifest_for(edge(self.b)))
        second = self.issue(other)
        self.assertTrue(self.use(other, second, accept=False).allowed)
        self.revoke(second)
        self.assertFalse(self.use(other, second).allowed)
        self.assertEqual(self.c.execute("SELECT count(*) FROM fixture_uses").fetchone()[0], 0)

    def test_missing_edge_unknown_owner_and_unsupported_contract_deny(self):
        leaf = self.commit(manifest_for(edge(self.a)))
        m = self.commit(manifest_for(edge(leaf.target)))
        receipt = self.issue(m)
        unknown = DependencyGate(self.c, cause_gate=CauseReceiptGate())
        self.assertFalse(self.use(m, receipt, gate=unknown).allowed)
        self.owner.contract = "unsupported-v99"
        self.assertFalse(self.use(m, receipt).allowed)
        self.owner.contract = m.target.contract
        self.c.execute("DROP TRIGGER mind_dependency_edges_no_delete")
        self.c.execute("DELETE FROM mind_dependency_edges WHERE manifest_id=?", (str(leaf.operation),))
        self.assertFalse(self.use(m, receipt).allowed)
        self.assertFalse(self.service.admit(self.request(m, previous=receipt.id).operation).admitted)

    def test_multilevel_descendant_and_resource_limits_fail_without_false_restriction(self):
        leaf = self.commit(manifest_for(edge(self.a)))
        m = self.commit(manifest_for(edge(leaf.target)))
        receipt = self.issue(m)
        for limits in (GateLimits(nodes=1), GateLimits(edges=1), GateLimits(depth=1), GateLimits(work=1)):
            gate = DependencyGate(self.c, owners={OWNER: self.owner}, limits=limits, cause_gate=CauseReceiptGate())
            self.assertFalse(self.use(m, receipt, gate=gate).allowed)
            self.assertFalse(self.gate.repository.is_restricted(m))
        self.invalidate()
        self.assertFalse(self.gate.repository.is_restricted(m))
        self.assertFalse(self.use(m, receipt).allowed)

    def test_owner_partial_write_rolls_back_and_quarantine_denial_persists(self):
        m = self.commit(manifest_for(edge(self.a)))
        receipt = self.issue(m)
        normal = self.owner.use
        def fail(c, op, pin):
            normal(c, op, pin)
            raise DependencyError("controlled failure after domain write")
        self.owner.use = fail
        self.assertFalse(self.use(m, receipt).allowed)
        self.assertEqual(self.c.execute("SELECT count(*) FROM fixture_uses").fetchone()[0], 0)
        self.c.execute("UPDATE messages SET content='fixture mismatch' WHERE id=?", (self.a.source_ref.to_database(),))
        self.assertFalse(self.use(m, receipt).allowed)
        self.assertEqual(RawEvidenceRepository(self.c).get_by_id(self.a.id).current_use_eligibility.value, "quarantined")
        self.assertEqual(self.repo.get(receipt.id), receipt)

    def test_sqlite_restore_retains_receipt_revocation_and_default_deny(self):
        m = self.commit(manifest_for(edge(self.a)))
        receipt = self.issue(m)
        self.revoke(receipt)
        path = Path(self.tmp.name) / "restored.sqlite3"
        backup_database(self.path, path)
        c = connect_database(path)
        try:
            self.assertEqual(CauseRepository(c).get(receipt.id), receipt)
            self.assertEqual(CauseRepository(c).audit_recovery_state(), (1, 1))
            self.assertFalse(CauseAdmission(c).admit(receipt.request.operation).admitted)
        finally:
            c.close()

    def test_process_crash_issue_and_revocation_are_atomic(self):
        m = self.commit(manifest_for(edge(self.a)))
        r = self.request(m)
        for committed in (False, True):
            p = multiprocessing.get_context("spawn").Process(target=crash_cause,
                args=(str(self.path), r.encode(), False, committed))
            p.start(); p.join(30)
            self.assertFalse(p.is_alive())
            self.assertEqual(p.exitcode, 82 if committed else 81)
            self.assertEqual(self.repo.audit_recovery_state(), (int(committed), 0))
        receipt = self.service.admit(r.operation).receipt
        rev = CauseRevocation(uuid.uuid4(), m.target.subject, RevocationKind.RECEIPT, uuid.uuid4(),
            "controlled-active", "crash-review", 0, receipt.id)
        for committed in (False, True):
            p = multiprocessing.get_context("spawn").Process(target=crash_cause,
                args=(str(self.path), rev.encode(), True, committed))
            p.start(); p.join(30)
            self.assertFalse(p.is_alive())
            self.assertEqual(p.exitcode, 82 if committed else 81)
            self.assertEqual(self.use(m, receipt).allowed, not committed)
            self.assertEqual(self.repo.audit_recovery_state(), (1, int(committed)))

    def test_all_unique_replace_paths_and_hidden_rowids_are_blocked(self):
        m = self.commit(manifest_for(edge(self.a)))
        receipt = self.issue(m)
        self.revoke(receipt)
        self.c.execute("PRAGMA recursive_triggers=OFF")
        for table, unique in (
            ("mind_cause_receipts", (("id",), ("operation_id",), ("authorization_event",), ("scope_key", "sequence"))),
            ("mind_cause_revocations", (("operation_id",), ("authorization_event",), ("subject_id", "target_key", "revision")))):
            before = self.c.execute("SELECT * FROM " + table).fetchall()
            original = dict(before[0])
            for conflict in unique:
                fresh = dict(original)
                for col in ("id", "operation_id", "authorization_event", "scope_key", "target_key"):
                    if col in fresh and col not in conflict:
                        fresh[col] = str(uuid.uuid4())
                for col in ("sequence", "revision"):
                    if col in fresh and col not in conflict:
                        fresh[col] += 1
                with self.subTest(table=table, conflict=conflict), self.assertRaises(sqlite3.IntegrityError):
                    self.c.execute("INSERT OR REPLACE INTO " + table + " VALUES (" + ",".join("?" for _ in fresh) + ")", tuple(fresh.values()))
            for alias in ("rowid", "_rowid_", "oid"):
                with self.assertRaises(sqlite3.OperationalError):
                    self.c.execute("UPDATE " + table + " SET " + alias + "=99")
            with self.assertRaises(sqlite3.IntegrityError):
                self.c.execute("DELETE FROM " + table)
            with self.assertRaises(sqlite3.IntegrityError):
                self.c.execute("UPDATE " + table + " SET payload_sha256=payload_sha256")
            self.assertEqual(self.c.execute("SELECT * FROM " + table).fetchall(), before)
        self.assertEqual(self.repo.audit_recovery_state(), (1, 1))

    def test_five_input_roles_preserved_and_purpose_is_additional_not_substitution(self):
        m = self.commit(manifest_for(*(edge(self.a, role) for role in Purpose)))
        receipt = self.issue(m)
        self.assertEqual({i.role for i in self.gate.repository.get(m.target).inputs}, set(Purpose))
        self.assertEqual(receipt.roots, (EvidenceVersionPin.of(self.a),))
        self.assertTrue(self.use(m, receipt).allowed)
        self.invalidate()
        self.assertFalse(self.use(m, receipt).allowed)
        self.assertEqual(len(self.gate.repository.restricted_impacts(m)), 5)

    def test_budget_is_shared_between_preflight_current_and_final_use(self):
        m = self.commit(manifest_for(edge(self.a)))
        receipt = self.issue(m)
        # Each single-phase one-root traversal fits 1 node; the composed
        # operation must not refill its node allowance for the second phase.
        gate = DependencyGate(self.c, owners={OWNER: self.owner}, limits=GateLimits(nodes=1), cause_gate=CauseReceiptGate())
        self.assertFalse(self.use(m, receipt, gate=gate).allowed)
        self.assertFalse(self.gate.repository.is_restricted(m))
        self.assertTrue(self.use(m, receipt).allowed)

    def test_concurrent_reissuance_and_revocation_compare_and_commit(self):
        m = self.commit(manifest_for(edge(self.a)))
        first = self.issue(m)
        for revoke in (False, True):
            requests = [CauseRevocation(uuid.uuid4(), m.target.subject, RevocationKind.RECEIPT,
                uuid.uuid4(), "controlled-active", "race", 0, first.id) if revoke
                else self.request(m, previous=first.id) for _ in range(2)]
            barrier = threading.Barrier(2)
            results, errors = [], []
            def worker(r):
                c = connect_database(self.path)
                try:
                    service = CauseAdmission(c, owners={OWNER: CauseOwner(c)}, authority=ControlledCauseAuthority(r))
                    barrier.wait(10)
                    results.append((service.revoke if revoke else service.admit)(r.operation).admitted)
                except Exception as error:
                    errors.append(error)
                finally:
                    c.close()
            threads = [threading.Thread(target=worker, args=(r,)) for r in requests]
            for t in threads: t.start()
            for t in threads: t.join(15)
            self.assertFalse(any(t.is_alive() for t in threads))
            self.assertEqual(errors, [])
            self.assertEqual(sorted(results), [False, True])
        self.assertFalse(self.use(m, first).allowed)
        self.assertEqual(self.repo.audit_recovery_state(), (2, 1))

    def test_revocation_and_final_use_serialize_in_same_transaction(self):
        m = self.commit(manifest_for(edge(self.a)))
        receipt = self.issue(m)
        entered, release, revoking = threading.Event(), threading.Event(), threading.Event()
        results, errors = [], []
        rev = CauseRevocation(uuid.uuid4(), m.target.subject, RevocationKind.RECEIPT, uuid.uuid4(),
            "controlled-active", "race", 0, receipt.id)
        def use():
            c = connect_database(self.path)
            try:
                owner = CauseOwner(c)
                op = uuid.uuid4()
                owner.uses.add((op, m.target))
                owner.requirements[op, m.target] = CauseUseRequirement(receipt.id, 1, receipt.request.purpose)
                owner.before_use = lambda: (entered.set(), release.wait(10))
                results.append(DependencyGate(c, owners={OWNER: owner}, cause_gate=CauseReceiptGate()).use(op, m.target).allowed)
            except Exception as error: errors.append(error)
            finally: c.close()
        def revoke():
            c = connect_database(self.path)
            try:
                revoking.set()
                results.append(CauseAdmission(c, authority=ControlledCauseAuthority(rev)).revoke(rev.operation).admitted)
            except Exception as error: errors.append(error)
            finally: c.close()
        first, second = threading.Thread(target=use), threading.Thread(target=revoke)
        first.start()
        self.assertTrue(entered.wait(10))
        second.start()
        self.assertTrue(revoking.wait(10))
        release.set()
        first.join(15); second.join(15)
        self.assertFalse(first.is_alive() or second.is_alive())
        self.assertEqual(errors, [])
        self.assertEqual(results, [True, True])
        self.assertFalse(self.use(m, receipt).allowed)
        self.assertEqual(self.c.execute("SELECT count(*) FROM fixture_uses").fetchone()[0], 1)

    def test_source_invalidation_racing_admission_never_makes_stale_receipt_usable(self):
        m = self.commit(manifest_for(edge(self.a)))
        r = self.request(m)
        entered, release, invalidating = threading.Event(), threading.Event(), threading.Event()
        results, errors = [], []
        def issue():
            c = connect_database(self.path)
            try:
                c.set_trace_callback(lambda sql: (entered.set(), release.wait(10))
                    if sql.startswith("INSERT INTO mind_cause_receipts") else None)
                results.append(CauseAdmission(c, owners={OWNER: CauseOwner(c)}, authority=ControlledCauseAuthority(r)).admit(r.operation))
            except Exception as error: errors.append(error)
            finally: c.close()
        def invalidate():
            c = connect_database(self.path)
            try:
                change = change_for(self.a, self.b)
                invalidating.set()
                RawEvidenceRepository(c, source_change_authority=ControlledSourceChangeAuthority(approval(change))).record_source_change(change)
            except Exception as error: errors.append(error)
            finally: c.close()
        first, second = threading.Thread(target=issue), threading.Thread(target=invalidate)
        first.start(); self.assertTrue(entered.wait(10))
        second.start(); self.assertTrue(invalidating.wait(10)); release.set()
        first.join(15); second.join(15)
        self.assertFalse(first.is_alive() or second.is_alive())
        self.assertEqual(errors, [])
        self.assertTrue(results[0].admitted)
        self.assertFalse(self.use(m, results[0].receipt).allowed)
        self.assertEqual(self.repo.get(results[0].receipt.id), results[0].receipt)

    def test_wrong_subject_request_rejected_before_any_source_sync(self):
        from app.whole_mind.identity import SubjectId
        m = self.commit(manifest_for(edge(self.a), edge(self.b)))
        other = SubjectId(uuid.uuid4())
        self.c.execute("INSERT INTO mind_subjects VALUES (?,?,?)", (other.to_database(), "foreign-fixture", 1))
        # Adversarial storage fixture: owner header and manifest agree on a
        # forged Subject, while its actual roots belong to canonical Silas.
        foreign = replace(m, target=replace(m.target, subject=other))
        self.c.execute("DROP TRIGGER mind_dependency_manifests_no_update")
        self.c.execute("UPDATE mind_dependency_manifests SET subject_id=?,manifest_json=?,manifest_sha256=?",
            (other.to_database(), foreign.encode(), foreign.digest))
        self.c.execute("UPDATE fixture_owner SET digest=?", (foreign.digest,))
        self.c.execute("UPDATE messages SET content='controlled mismatch' WHERE id=?", (self.a.source_ref.to_database(),))
        before = tuple(self.c.execute("SELECT * FROM mind_raw_evidence_validity_events"))
        self.assertFalse(self.service.admit(self.request(foreign).operation).admitted)
        self.assertEqual(tuple(self.c.execute("SELECT * FROM mind_raw_evidence_validity_events")), before)
        self.assertEqual(self.c.execute("SELECT count(*) FROM mind_cause_receipts").fetchone()[0], 0)

    def test_cycle_detected_even_when_manifest_hashes_and_edges_agree(self):
        from app.whole_mind.dependency import pin_value
        m = self.commit(manifest_for(edge(self.a)))
        cycle = replace(m, inputs=(DependencyInput(m.target, Purpose.DECISION_REASON),))
        self.c.execute("DROP TRIGGER mind_dependency_manifests_no_update")
        self.c.execute("DROP TRIGGER mind_dependency_edges_no_update")
        self.c.execute("UPDATE mind_dependency_manifests SET manifest_json=?,manifest_sha256=?", (cycle.encode(), cycle.digest))
        self.c.execute("UPDATE fixture_owner SET digest=?", (cycle.digest,))
        self.c.execute("UPDATE mind_dependency_edges SET source_owner=?,source_id=?,source_version=?,source_lineage=0,role=?,pin_json=?",
            (m.target.owner, str(m.target.identity), m.target.version, Purpose.DECISION_REASON.value, canonical(pin_value(m.target))))
        self.assertFalse(self.service.admit(self.request(cycle).operation).admitted)
        self.assertEqual(self.c.execute("SELECT count(*) FROM mind_cause_receipts").fetchone()[0], 0)

    def test_forward_migration_from_ten_does_not_rewrite_old_sql(self):
        import shutil
        from app.db.migrator import MIGRATIONS_DIR, initialize_database, upgrade_database
        old_dir = Path(self.tmp.name) / "old-migrations"
        old_dir.mkdir()
        old_sql = sorted(MIGRATIONS_DIR.glob("*.sql"))[:10]
        for p in old_sql: shutil.copyfile(p, old_dir / p.name)
        path = Path(self.tmp.name) / "old.sqlite3"
        self.assertEqual(initialize_database(path, migrations_dir=old_dir).current_version, 10)
        self.assertEqual(upgrade_database(path).applied_versions, (11, 12, 13, 14, 15, 16, 17, 18))
        self.assertEqual(upgrade_database(path).applied_versions, ())
        self.assertNotIn(b"\r", (MIGRATIONS_DIR / "0011_cause_receipt.sql").read_bytes())
        for p in old_sql: self.assertEqual(p.read_bytes(), (old_dir / p.name).read_bytes())
        c = connect_database(path)
        try:
            self.assertEqual(CauseRepository(c).audit_recovery_state(), (0, 0))
            self.assertFalse(CauseAdmission(c).admit(uuid.uuid4()).admitted)
        finally: c.close()

    def test_shared_diamond_roots_deduplicate_without_merging_distinct_occurrences(self):
        left = self.commit(manifest_for(edge(self.a)))
        right = self.commit(manifest_for(edge(self.a)))
        merged = self.commit(manifest_for(edge(left.target), edge(right.target), edge(self.b)))
        receipt = self.issue(merged)
        self.assertEqual({p.evidence_id for p in receipt.roots}, {self.a.id, self.b.id})
        self.assertEqual(len(receipt.roots), 2)
        self.assertTrue(self.use(merged, receipt).allowed)
        self.assertEqual(self.repo.get(receipt.id), receipt)

    def test_identical_text_occurrences_remain_distinct_roots(self):
        path = Path(self.tmp.name) / "same-text.sqlite3"
        a, b = create_pair(path, same_content=True)
        c = connect_database(path)
        try:
            owner = CauseOwner(c)
            m = owner.approve(manifest_for(edge(a), edge(b)))
            self.assertTrue(DependencyGate(c, owners={OWNER: owner}).capture_and_commit(OWNER, m.operation).allowed)
            r = CauseRequest(uuid.uuid4(), m.target, m.digest, Purpose.DECISION_REASON, uuid.uuid4(), "controlled-active")
            result = CauseAdmission(c, owners={OWNER: owner}, authority=ControlledCauseAuthority(r)).admit(r.operation)
            self.assertTrue(result.admitted)
            self.assertNotEqual(a.id, b.id)
            self.assertEqual({p.evidence_id for p in result.receipt.roots}, {a.id, b.id})
        finally: c.close()

    def test_readback_rejects_corrupt_receipt_contract_and_revocation_binding(self):
        import json
        m = self.commit(manifest_for(edge(self.a)))
        receipt = self.issue(m)
        rev = self.revoke(receipt)
        self.c.execute("DROP TRIGGER mind_cause_revocations_no_update")
        self.c.execute("UPDATE mind_cause_revocations SET target_key='forged-root'")
        with self.assertRaises(DependencyError): self.repo.audit_recovery_state()
        self.c.execute("UPDATE mind_cause_revocations SET target_key=?", (rev.key,))
        self.c.execute("DROP TRIGGER mind_cause_receipts_no_update")
        raw_roots = roots_json(receipt.roots)
        for key, value in (("contract", "unsupported-v9"), ("manifest_digest", "0" * 64), ("independent", True)):
            payload = json.loads(receipt.request.encode())
            payload[key] = value
            raw = canonical(payload)
            self.c.execute("UPDATE mind_cause_receipts SET request_json=?,payload_sha256=?", (raw, digest(raw + raw_roots)))
            with self.assertRaises(DependencyError): self.repo.get(receipt.id)
            self.assertFalse(self.use(m, receipt).allowed)

    def test_supported_high_depth_admission_and_use_remain_recoverable(self):
        limits = GateLimits(nodes=128, edges=512, depth=32, work=8192)
        self.gate = DependencyGate(self.c, owners={OWNER: self.owner}, limits=limits, cause_gate=CauseReceiptGate())
        self.service = CauseAdmission(self.c, owners={OWNER: self.owner}, authority=self.authority, limits=limits)
        m = self.commit(manifest_for(edge(self.a)))
        for depth in range(2, 33):
            m = self.commit(manifest_for(edge(m.target)))
            if depth in (17, 32):
                receipt = self.issue(m)
                self.assertTrue(self.use(m, receipt).allowed)
                self.assertEqual(self.repo.get(receipt.id), receipt)
        self.assertEqual(self.repo.audit_recovery_state(), (2, 0))
