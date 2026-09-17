from __future__ import annotations

import json
import tempfile
import unittest
import uuid
from pathlib import Path

from app.recovery.age_tool import load_tool_lock
from app.recovery.contracts import (
    PrivateRecoveryManifest,
    RecoveryContractError,
    RecoveryReceipt,
)
from app.recovery.audit import audit_database
from recovery_test_support import (
    REPOSITORY_REVISION,
    create_authoritative_recovery_database,
    create_clean_test_checkout,
)


class RecoveryContractTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.database = self.root / "home.sqlite3"
        create_authoritative_recovery_database(self.database)
        _, self.revision_evidence = create_clean_test_checkout(self.root)
        self.audit = audit_database(
            self.database, repository_revision=self.revision_evidence
        )

    def manifest(self) -> PrivateRecoveryManifest:
        return PrivateRecoveryManifest.create(
            backup_id=str(uuid.uuid4()),
            created_at_ms=123,
            repository_revision=REPOSITORY_REVISION,
            database_size_bytes=self.database.stat().st_size,
            database_sha256="a" * 64,
            migrations=self.audit.migrations,
            recovery_counts=self.audit.counts,
        )

    def test_private_manifest_and_sanitized_receipt_round_trip(self) -> None:
        manifest = self.manifest()
        self.assertEqual(PrivateRecoveryManifest.parse(manifest.to_bytes()), manifest)
        receipt = RecoveryReceipt.create(
            backup_id=manifest.backup_id,
            created_at_ms=manifest.created_at_ms,
            repository_revision=manifest.repository_revision,
            encrypted_size_bytes=10,
            encrypted_sha256="b" * 64,
            age_tool_evidence={
                "artifact_name": "age-v1.3.2-windows-amd64.zip",
                "artifact_sha256": "c" * 64,
                "contract_version": "mori-silas-home-age-tool-verification-v1",
                "executable_sha256": "d" * 64,
                "platform": "windows-amd64",
                "proof_sha256": "e" * 64,
                "tool": "age",
                "version": "1.3.2",
            },
        )
        self.assertEqual(RecoveryReceipt.parse(receipt.to_bytes()), receipt)
        receipt_text = receipt.to_bytes().decode("utf-8")
        self.assertNotIn("subject", receipt_text)
        self.assertNotIn("message", receipt_text)
        self.assertNotIn("database_sha256", receipt_text)

    def test_manifest_rejects_unknown_fields_noncanonical_json_and_oversize(self) -> None:
        value = self.manifest().as_value()
        value["unexpected"] = True
        with self.assertRaises(RecoveryContractError):
            PrivateRecoveryManifest.parse(
                json.dumps(value, ensure_ascii=False).encode("utf-8")
            )
        with self.assertRaises(RecoveryContractError):
            PrivateRecoveryManifest.parse(b"{" + b" " * 70_000 + b"}")

    def test_pinned_tool_lock_is_canonical_and_contains_verification_evidence(self) -> None:
        lock_path = Path(__file__).resolve().parents[1] / "recovery-tools.lock.json"
        lock = load_tool_lock(lock_path)
        self.assertEqual(lock.version, "1.3.2")
        self.assertEqual(len(lock.artifacts), 4)
        self.assertEqual(
            {artifact.platform for artifact in lock.artifacts},
            {"linux-amd64", "linux-arm64", "windows-amd64", "windows-arm64"},
        )
        for artifact in lock.artifacts:
            self.assertEqual(len(artifact.sha256), 64)
            self.assertEqual(len(artifact.proof_sha256), 64)
            self.assertNotEqual(artifact.sha256, artifact.proof_sha256)


if __name__ == "__main__":
    unittest.main()
