"""CR-R1: real /turns -> A2 -> A1 histories, never synthetic lineage rows.

Build once per class through the existing controlled authorities; clone the
temporary canonical Home for each test. No production data, guard removal,
source mock, reduced recovery ceiling, or noncanonical durable fixture tables.
"""
from dataclasses import replace
from pathlib import Path
import sqlite3
import tempfile
import unittest
import uuid

from app.db.connection import backup_database, connect_database
from app.db.repositories import DEFAULT_SESSION_ID, MessageRepository
from app.whole_mind.cause_admission import CauseAdmission, CauseReceiptGate
from app.whole_mind.cause_receipt import CauseRequest, CauseRevocation, CauseUseRequirement, RevocationKind
from app.whole_mind.cause_repository import CauseRepository
from app.whole_mind.dependency import DependencyError, DependencyInput, GateLimits
from app.whole_mind.dependency_gate import DependencyGate, _Traversal
from app.whole_mind.raw_evidence_repository import RawEvidenceRepository
from app.whole_mind.source_lineage import EvidenceUsePurpose as Purpose, SourceChangeScope
from tests.cause_test_support import CauseOwner, ControlledCauseAuthority
from tests.dependency_test_support import OWNER, edge, manifest_for
from tests.source_lineage_test_support import create_pair, change_for, approval, ControlledSourceChangeAuthority


SUPPORTED_MAX = GateLimits(nodes=128, edges=512, depth=32, work=8192)
LINEAGES = 640


class CauseRecoveryBudgetTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.fixture = tempfile.TemporaryDirectory(prefix="cr-r1-fixture-")
        cls.addClassCleanup(cls.fixture.cleanup)
        cls.seed = Path(cls.fixture.name) / "home.sqlite3"
        a, b = create_pair(cls.seed)
        c = connect_database(cls.seed)
        try:
            owner = CauseOwner(c, temporary=True)
            cls.manifest = owner.approve(manifest_for(edge(a)))
            assert DependencyGate(c, owners={OWNER: owner}).capture_and_commit(OWNER, cls.manifest.operation).allowed
            request = CauseRequest(uuid.uuid4(), cls.manifest.target, cls.manifest.digest,
                Purpose.DECISION_REASON, uuid.uuid4(), "controlled-active")
            issued = CauseAdmission(c, owners={OWNER: owner}, authority=ControlledCauseAuthority(request)).admit(request.operation)
            assert issued.admitted, issued
            cls.receipt = issued.receipt
            raw = RawEvidenceRepository(c)
            for _ in range(LINEAGES):
                change = change_for(raw.get_by_id(a.id), b,
                    scope=SourceChangeScope(Purpose.SEMANTIC_CONTENT, 2**61))
                RawEvidenceRepository(c, source_change_authority=ControlledSourceChangeAuthority(approval(change))).record_source_change(change)
            messages = MessageRepository(c)
            for record in (a, b):
                message_id = record.source_ref.to_database()
                message = messages.get(message_id)
                messages.recall_for_session(DEFAULT_SESSION_ID, message_id, expected_version=message.version)
                raw.check_current_use(record.id)
                messages.soft_delete_for_session(DEFAULT_SESSION_ID, message_id)
                raw.check_current_use(record.id)
                assert len(raw.validity_events(record.id)) == 3
            assert len(raw.source_lineage_history(a.id)) == LINEAGES
            gate = DependencyGate(c, limits=SUPPORTED_MAX)
            walk = _Traversal(gate, a.subject_id, 0)
            walk.begin_phase(synchronize=False)
            with gate._budget(walk):
                walk.walk(DependencyInput(cls.receipt.roots[0], Purpose.CAUSAL_HISTORY), 1)
            # Fail visibly if another supported SQLite changes the fixture cost;
            # never skip or silently lower a production budget to manufacture red.
            assert 4096 < walk.work < 8192, walk.work
            print(f"CR-R1 real Home: {LINEAGES} lineage rows; 3+3 validity events; work={walk.work}; SQLite={sqlite3.sqlite_version}", flush=True)
        finally:
            c.close()

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="cr-r1-case-")
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.path = self.root / "home.sqlite3"
        backup_database(self.seed, self.path)
        self.c = connect_database(self.path)
        self.addCleanup(lambda: self.c.close())

    def request(self, kind):
        return CauseRevocation(uuid.uuid4(), self.receipt.request.target.subject, kind,
            uuid.uuid4(), "controlled-active", "cr-r1-review", 0,
            root=self.receipt.roots[0],
            scope=self.receipt.request.scope if kind is RevocationKind.ROOT_SCOPE else None)

    def accept(self, kind):
        r = self.request(kind)
        result = CauseAdmission(self.c, limits=SUPPORTED_MAX, authority=ControlledCauseAuthority(r)).revoke(r.operation)
        self.assertTrue(result.admitted, result)
        self.assertEqual(CauseRepository(self.c).read_revocation(r.operation), r)
        return r

    def assert_restricted(self, c, r):
        repo = CauseRepository(c)
        self.assertEqual(repo.read_revocation(r.operation), r)
        self.assertTrue(repo.revoked(self.receipt.request, self.receipt.roots, self.receipt.id))
        other = replace(self.receipt.request, purpose=Purpose.CAUSAL_HISTORY)
        self.assertEqual(bool(repo.revoked(other, self.receipt.roots)), r.kind is RevocationKind.ROOT)
        owner = CauseOwner(c, temporary=True)
        c.execute("INSERT INTO fixture_owner VALUES (?,?,?)",
            (str(self.manifest.target.identity), self.manifest.target.version, self.manifest.digest))
        op = uuid.uuid4()
        owner.uses.add((op, self.manifest.target))
        owner.requirements[op, self.manifest.target] = CauseUseRequirement(self.receipt.id, 1, self.receipt.request.purpose)
        denied = DependencyGate(c, owners={OWNER: owner}, limits=SUPPORTED_MAX,
            cause_gate=CauseReceiptGate()).use(op, self.manifest.target)
        self.assertFalse(denied.allowed)
        self.assertEqual(c.execute("SELECT count(*) FROM fixture_uses").fetchone()[0], 0)

    def check_audit_restart(self, kind):
        r = self.accept(kind)
        before = tuple(self.c.iterdump())
        changes = self.c.total_changes
        self.assertEqual(CauseRepository(self.c).audit_recovery_state(), (1, 1))
        self.assertEqual(self.c.total_changes, changes)
        self.assertEqual(tuple(self.c.iterdump()), before)
        self.c.close()
        self.c = connect_database(self.path)
        self.assertEqual(CauseRepository(self.c).audit_recovery_state(), (1, 1))
        self.assertEqual(CauseRepository(self.c).get(self.receipt.id), self.receipt)
        self.assert_restricted(self.c, r)

    def test_root_acceptance_audit_and_reopen_same_supported_profile(self):
        self.check_audit_restart(RevocationKind.ROOT)

    def test_root_scope_acceptance_audit_and_reopen_same_supported_profile(self):
        self.check_audit_restart(RevocationKind.ROOT_SCOPE)

    def test_insufficient_budget_does_not_mutate_or_poison_recovery(self):
        for kind in (RevocationKind.ROOT, RevocationKind.ROOT_SCOPE):
            for limits in (GateLimits(), GateLimits(work=1)):
                r = self.request(kind)
                before = tuple(self.c.iterdump())
                result = CauseAdmission(self.c, limits=limits, authority=ControlledCauseAuthority(r)).revoke(r.operation)
                self.assertFalse(result.admitted)
                self.assertEqual(tuple(self.c.iterdump()), before)
                self.assertFalse(self.c.in_transaction)
                self.assertEqual(CauseRepository(self.c).audit_recovery_state(), (1, 0))
        self.assertEqual(DependencyGate(self.c).limits, GateLimits())
        with self.assertRaises(DependencyError):
            GateLimits(work=8193)

    def test_historical_audit_grants_no_default_or_disabled_authority(self):
        for mode in (None, "off", "shadow", "blocked"):
            r = self.request(RevocationKind.ROOT)
            authority = None if mode is None else ControlledCauseAuthority(r, mode=mode)
            trace = []
            self.c.set_trace_callback(trace.append)
            try:
                self.assertFalse(CauseAdmission(self.c, limits=SUPPORTED_MAX, authority=authority).revoke(r.operation).admitted)
            finally:
                self.c.set_trace_callback(None)
            self.assertEqual(trace, [])
        self.assertEqual(CauseRepository(self.c).audit_recovery_state(), (1, 0))

    def test_real_encrypted_restore_preserves_both_root_restrictions(self):
        from tests.recovery_test_support import configured_age_tools, create_clean_test_checkout, generate_pq_identity
        from app.recovery.service import create_encrypted_backup, restore_encrypted_backup
        tools = configured_age_tools()
        if tools is None:
            self.skipTest("Pinned age tool required for encrypted restore")
        _, revision = create_clean_test_checkout(self.root)
        root = self.accept(RevocationKind.ROOT)
        scoped = self.accept(RevocationKind.ROOT_SCOPE)
        self.c.close()
        identity = self.root / "identity.txt"
        recipient = generate_pq_identity(tools.keygen, identity)
        artifact = self.root / "backup.age"
        receipt = self.root / "backup.receipt.json"
        saved = create_encrypted_backup(source_database_path=self.path,
            encrypted_artifact_path=artifact, receipt_path=receipt,
            repository_revision=revision, age_tool=tools.verified, recipients=(recipient,), created_at_ms=1000)
        target = self.root / "restored.sqlite3"
        restored = restore_encrypted_backup(encrypted_artifact_path=artifact, receipt_path=receipt,
            identity_path=identity, target_database_path=target, repository_revision=revision, age_tool=tools.verified)
        self.assertEqual(saved.audit, restored.audit)
        self.assertEqual(restored.audit.counts["whole_mind_source_lineage"], LINEAGES)
        self.assertEqual(restored.audit.counts["whole_mind_cause_receipts"], 1)
        self.assertEqual(restored.audit.counts["whole_mind_cause_revocations"], 2)
        self.c = connect_database(target)
        self.assertEqual(CauseRepository(self.c).audit_recovery_state(), (1, 2))
        self.assertEqual(CauseRepository(self.c).read_revocation(scoped.operation), scoped)
        self.assert_restricted(self.c, root)
