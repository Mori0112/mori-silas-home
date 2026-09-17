from __future__ import annotations

import subprocess
import tempfile
import threading
import unittest
import uuid
from pathlib import Path

from app.recovery.age_tool import load_tool_lock
from app.recovery.revision import (
    RevisionEvidenceError,
    VerifiedRepositoryRevision,
    require_verified_revision,
    verify_runtime_repository_checkout,
)
from recovery_test_support import REPOSITORY_REVISION, RUNTIME_REPOSITORY_ROOT


class RecoveryRevisionEvidenceTests(unittest.TestCase):
    _checkout_mutation_lock = threading.Lock()

    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)

    def test_verified_revision_binds_exact_executing_checkout(self) -> None:
        evidence = verify_runtime_repository_checkout(requested_revision=REPOSITORY_REVISION)
        self.assertEqual(evidence.repository_root, RUNTIME_REPOSITORY_ROOT)
        self.assertEqual(require_verified_revision(evidence), evidence)
        with self.assertRaisesRegex(RevisionEvidenceError, "does not match Git HEAD"):
            verify_runtime_repository_checkout(requested_revision="0" * 40)

    def test_foreign_clean_checkout_evidence_is_rejected(self) -> None:
        foreign = self.root / "foreign"
        foreign.mkdir()
        evidence = VerifiedRepositoryRevision._from_verification(
            REPOSITORY_REVISION, foreign.resolve()
        )
        with self.assertRaisesRegex(RevisionEvidenceError, "foreign repository"):
            require_verified_revision(evidence)

    def test_tracked_dirty_and_untracked_loadable_source_are_rejected(self) -> None:
        with self._checkout_mutation_lock:
            tracked = RUNTIME_REPOSITORY_ROOT / "README.md"
            original = tracked.read_bytes()
            try:
                tracked.write_bytes(original + b"\n")
                with self.assertRaisesRegex(
                    RevisionEvidenceError, "Tracked source changes"
                ):
                    verify_runtime_repository_checkout(
                        requested_revision=REPOSITORY_REVISION
                    )
            finally:
                tracked.write_bytes(original)

            untracked = (
                RUNTIME_REPOSITORY_ROOT
                / "backend"
                / "app"
                / f"recovery_probe_{uuid.uuid4().hex}.py"
            )
            self.assertFalse(untracked.exists())
            try:
                untracked.write_text("LOADABLE = True\n", encoding="utf-8")
                with self.assertRaisesRegex(
                    RevisionEvidenceError, "Untracked application source"
                ):
                    verify_runtime_repository_checkout(
                        requested_revision=REPOSITORY_REVISION
                    )
            finally:
                untracked.unlink(missing_ok=True)

    def test_ignored_private_runtime_data_does_not_invalidate_revision(self) -> None:
        with self._checkout_mutation_lock:
            private = (
                RUNTIME_REPOSITORY_ROOT
                / "backend"
                / "data"
                / f"recovery-private-{uuid.uuid4().hex}.sqlite3"
            )
            private.parent.mkdir(parents=True, exist_ok=True)
            self.assertFalse(private.exists())
            try:
                private.write_bytes(b"private")
                evidence = verify_runtime_repository_checkout(
                    requested_revision=REPOSITORY_REVISION
                )
                self.assertEqual(evidence.revision, REPOSITORY_REVISION)
            finally:
                private.unlink(missing_ok=True)

    def test_autocrlf_checkout_preserves_tool_lock_canonical_bytes(self) -> None:
        clone = self.root / "autocrlf"
        subprocess.run(
            (
                "git", "-c", "core.autocrlf=true", "clone", "--no-local", "-q",
                str(RUNTIME_REPOSITORY_ROOT), str(clone),
            ),
            check=True,
            timeout=60,
        )
        lock = clone / "backend" / "recovery-tools.lock.json"
        raw = lock.read_bytes()
        self.assertNotIn(b"\r\n", raw)
        self.assertTrue(load_tool_lock(lock))

    def test_gitignore_defense_is_narrow(self) -> None:
        ignored = (
            ".mori-silas-backup-deadbeef.staging/private",
            ".mori-silas-restore-deadbeef.staging/private",
            "recovery-identity-primary.txt",
            "recovery-envelope.zip",
        )
        for candidate in ignored:
            result = subprocess.run(
                ("git", "-C", str(RUNTIME_REPOSITORY_ROOT), "check-ignore", "--no-index", "-q", candidate),
                check=False,
                timeout=30,
            )
            self.assertEqual(result.returncode, 0, candidate)
        for candidate in ("ordinary.zip", "ordinary.txt"):
            result = subprocess.run(
                ("git", "-C", str(RUNTIME_REPOSITORY_ROOT), "check-ignore", "--no-index", "-q", candidate),
                check=False,
                timeout=30,
            )
            self.assertEqual(result.returncode, 1, candidate)


if __name__ == "__main__":
    unittest.main()
