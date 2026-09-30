"""Strict recovery inventory and version compatibility; real owner readback."""
import hashlib
import json
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path

from app.db.connection import connect_database
from app.recovery.audit import audit_database, RecoveryAuditError
from app.recovery.contracts import (
    PrivateRecoveryManifest, RecoveryContractError, canonical_json_bytes,
)
from app.whole_mind.raw_evidence_repository import RawEvidenceRepository
from recovery_test_support import create_clean_test_checkout
from source_lineage_test_support import create_pair, change_for, approval, ControlledSourceChangeAuthority


class SourceLineageRecoveryTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.path = self.root / "source.sqlite3"
        self.old, self.new = create_pair(self.path)
        self.connection = connect_database(self.path)
        self.addCleanup(self.connection.close)
        self.change = change_for(self.old, self.new)
        self.repo = RawEvidenceRepository(self.connection,
            source_change_authority=ControlledSourceChangeAuthority(approval(self.change)))
        self.record = self.repo.record_source_change(self.change)
        _, self.revision = create_clean_test_checkout(self.root)

    def audit(self):
        return audit_database(self.path, repository_revision=self.revision)

    def test_inventory_and_owner_readback_include_lineage(self):
        summary = self.audit()
        self.assertEqual(summary.counts["whole_mind_source_lineage"], 1)
        self.assertEqual(summary.counts["whole_mind_raw_evidence"], 2)
        self.assertEqual(summary.counts["whole_mind_admission_obligations"], 1)
        self.assertEqual(self.repo.audit_source_lineage(), (self.record,))

    def test_v6_roundtrip_and_old_unknown_or_missing_inventory_fail_closed(self):
        summary = self.audit()
        manifest = PrivateRecoveryManifest.create(
            backup_id=str(self.change.operation_id), created_at_ms=1,
            repository_revision=self.revision.revision,
            database_size_bytes=self.path.stat().st_size, database_sha256="a" * 64,
            migrations=summary.migrations, recovery_counts=summary.counts,
        )
        self.assertEqual(PrivateRecoveryManifest.parse(manifest.to_bytes()), manifest)
        self.assertEqual(manifest.as_value()["contract_version"], "mori-silas-home-private-recovery-manifest-v10")
        self.assertEqual(manifest.as_value()["recovery_set"]["contract_version"], "mori-silas-home-authoritative-recovery-set-v10")
        for failure in ("v1", "v2", "v3", "v4", "v5", "future", "missing", "missing_dependency", "missing_cause", "missing_budget", "missing_scene", "unknown_class"):
            value = manifest.as_value()
            if failure == "v1":
                value["contract_version"] = "mori-silas-home-private-recovery-manifest-v1"
                value["recovery_set"]["contract_version"] = "mori-silas-home-authoritative-recovery-set-v1"
                value["recovery_set"]["classes"].remove("whole_mind_source_lineage")
                del value["recovery_set"]["counts"]["whole_mind_source_lineage"]
            elif failure == "v2":
                value["contract_version"] = "mori-silas-home-private-recovery-manifest-v2"
                value["recovery_set"]["contract_version"] = "mori-silas-home-authoritative-recovery-set-v2"
                for key in tuple(value["recovery_set"]["classes"]):
                    if key.startswith("whole_mind_dependency_"):
                        value["recovery_set"]["classes"].remove(key)
                        del value["recovery_set"]["counts"][key]
            elif failure == "v3":
                value["contract_version"] = "mori-silas-home-private-recovery-manifest-v3"
                value["recovery_set"]["contract_version"] = "mori-silas-home-authoritative-recovery-set-v3"
                for key in ("whole_mind_cause_receipts", "whole_mind_cause_revocations"):
                    value["recovery_set"]["classes"].remove(key)
                    del value["recovery_set"]["counts"][key]
            elif failure == "v4":
                value["contract_version"] = "mori-silas-home-private-recovery-manifest-v4"
                value["recovery_set"]["contract_version"] = "mori-silas-home-authoritative-recovery-set-v4"
            elif failure == "v5":
                value["contract_version"] = "mori-silas-home-private-recovery-manifest-v5"
                value["recovery_set"]["contract_version"] = "mori-silas-home-authoritative-recovery-set-v5"
            elif failure == "missing_scene":
                del value["recovery_set"]["counts"]["whole_mind_scene_events"]
            elif failure == "missing_budget":
                del value["recovery_set"]["counts"]["whole_mind_budget_events"]
            elif failure == "missing_cause":
                del value["recovery_set"]["counts"]["whole_mind_cause_revocations"]
            elif failure == "missing_dependency":
                del value["recovery_set"]["counts"]["whole_mind_dependency_obligations"]
            elif failure == "future":
                value["recovery_set"]["contract_version"] = "future-v99"
            elif failure == "missing":
                del value["recovery_set"]["counts"]["whole_mind_source_lineage"]
            else:
                value["recovery_set"]["classes"].append("unapproved_owner")
                value["recovery_set"]["counts"]["unapproved_owner"] = 0
            with self.subTest(failure=failure), self.assertRaises(RecoveryContractError):
                PrivateRecoveryManifest.parse(canonical_json_bytes(value))

    def test_recovery_rejects_lineage_head_corruption(self):
        self.connection.execute("UPDATE mind_raw_evidence SET source_lineage_version=0 WHERE id=?", (self.old.id.to_database(),))
        with self.assertRaises(RecoveryAuditError):
            self.audit()

    def test_semantic_readback_rejects_forged_pins_scope_origin_and_versions(self):
        # Drop only this disposable fixture's trigger to inject hostile storage.
        self.connection.execute("DROP TRIGGER mind_source_lineage_no_update")
        original = self.connection.execute("SELECT request_json FROM mind_evidence_source_lineage").fetchone()[0]
        for failure in ("scope", "version", "fingerprint", "subject", "pin_version", "bool", "extra"):
            value = json.loads(original)
            if failure == "scope":
                value["scope"]["until_ms"] = 0
            elif failure == "version":
                value["contract_version"] = "future"
            elif failure == "fingerprint":
                value["original"]["fingerprint"] = "f" * 64
            elif failure == "subject":
                value["subject_id"] = str(self.change.operation_id)
            elif failure == "pin_version":
                value["replacement"]["validity_version"] = 99
            elif failure == "bool":
                value["original"]["validity_version"] = True
            else:
                value["original"]["trusted"] = True
            raw = canonical_json_bytes(value).decode()
            self.connection.execute("UPDATE mind_evidence_source_lineage SET request_json=?, request_sha256=?",
                                    (raw, hashlib.sha256(raw.encode()).hexdigest()))
            with self.subTest(failure=failure), self.assertRaises(RuntimeError):
                self.repo.audit_source_lineage()
        self.connection.execute("UPDATE mind_evidence_source_lineage SET request_json=?, request_sha256=?",
                                (original, hashlib.sha256(original.encode()).hexdigest()))
        self.assertEqual(self.repo.audit_source_lineage(), (self.record,))
        self.connection.execute("PRAGMA ignore_check_constraints=ON")
        self.connection.execute("UPDATE mind_evidence_source_lineage SET origin='fake_owner'")
        with self.assertRaises(RuntimeError):
            self.repo.audit_source_lineage()
