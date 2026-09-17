from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path

from app.recovery.service import (
    RecoveryStagingConflictError,
    cleanup_stale_staging,
    create_encrypted_backup,
    restore_encrypted_backup,
)
from recovery_test_support import (
    configured_age_tools,
    create_authoritative_recovery_database,
    create_clean_test_checkout,
    generate_pq_identity,
)


class RecoveryProcessCrashTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        tools = configured_age_tools()
        if tools is None:
            raise unittest.SkipTest(
                "HOME_RECOVERY_AGE_DIR does not name the pinned age tools."
            )
        cls.age_tools = tools
        cls.age_tool = tools.verified
        cls.keygen = tools.keygen

    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.database = self.root / "source.sqlite3"
        create_authoritative_recovery_database(self.database)
        self.checkout, self.revision_evidence = create_clean_test_checkout(self.root)
        self.identity = self.root / "identity.txt"
        self.recipient = generate_pq_identity(self.keygen, self.identity)
        self.artifact = self.root / "backup.age"
        self.receipt = self.root / "backup.receipt.json"
        create_encrypted_backup(
            source_database_path=self.database,
            encrypted_artifact_path=self.artifact,
            receipt_path=self.receipt,
            repository_revision=self.revision_evidence,
            age_tool=self.age_tool,
            recipients=(self.recipient,),
        )

    def test_real_process_exit_never_publishes_unverified_restore_and_retry_converges(self) -> None:
        script = textwrap.dedent(
            """
            import os
            import sys
            from pathlib import Path
            from app.recovery.age_tool import verify_age_tool_installation
            from app.recovery.revision import verify_runtime_repository_checkout
            from app.recovery.service import restore_encrypted_backup

            crash_at = sys.argv[1]
            def observer(stage):
                if stage == crash_at:
                    os._exit(23)

            age_tool = verify_age_tool_installation(
                lock_path=Path(sys.argv[7]),
                platform=sys.argv[8],
                artifact_path=Path(sys.argv[9]),
                proof_path=Path(sys.argv[10]),
                age_binary=Path(sys.argv[11]),
            )
            revision = verify_runtime_repository_checkout(
                requested_revision=sys.argv[6],
            )
            restore_encrypted_backup(
                encrypted_artifact_path=Path(sys.argv[2]),
                receipt_path=Path(sys.argv[3]),
                identity_path=Path(sys.argv[4]),
                target_database_path=Path(sys.argv[5]),
                repository_revision=revision,
                age_tool=age_tool,
                _stage_observer=observer,
            )
            """
        )
        for stage in ("database_extracted", "restore_verified"):
            with self.subTest(stage=stage):
                target = self.root / f"{stage}.sqlite3"
                environment = dict(os.environ)
                environment["PYTHONDONTWRITEBYTECODE"] = "1"
                result = subprocess.run(
                    (
                        sys.executable,
                        "-c",
                        script,
                        stage,
                        str(self.artifact),
                        str(self.receipt),
                        str(self.identity),
                        str(target),
                        self.revision_evidence.revision,
                        str(self.age_tools.lock),
                        self.age_tools.platform,
                        str(self.age_tools.archive),
                        str(self.age_tools.proof),
                        str(self.age_tool.binary_path),
                        str(self.checkout),
                    ),
                    cwd=Path(__file__).resolve().parents[1],
                    env=environment,
                    capture_output=True,
                    text=True,
                    check=False,
                    timeout=60,
                )
                self.assertEqual(
                    result.returncode,
                    23,
                    msg=f"stdout={result.stdout!r} stderr={result.stderr!r}",
                )
                self.assertFalse(target.exists())
                stale = tuple(self.root.glob(".mori-silas-restore-*.staging"))
                self.assertTrue(stale)

                with self.assertRaises(RecoveryStagingConflictError):
                    restore_encrypted_backup(
                        encrypted_artifact_path=self.artifact,
                        receipt_path=self.receipt,
                        identity_path=self.identity,
                        target_database_path=target,
                        repository_revision=self.revision_evidence,
                        age_tool=self.age_tool,
                    )
                self.assertEqual(cleanup_stale_staging(target, operation="restore"), 1)
                restored = restore_encrypted_backup(
                    encrypted_artifact_path=self.artifact,
                    receipt_path=self.receipt,
                    identity_path=self.identity,
                    target_database_path=target,
                    repository_revision=self.revision_evidence,
                    age_tool=self.age_tool,
                )
                self.assertTrue(restored.restored_database_path.is_file())
                self.assertFalse(tuple(self.root.glob(".mori-silas-restore-*.staging")))

    def test_process_exit_between_artifact_and_receipt_leaves_uncommitted_pair(self) -> None:
        artifact = self.root / "interrupted.age"
        receipt = self.root / "interrupted.receipt.json"
        script = textwrap.dedent(
            """
            import os
            import sys
            from pathlib import Path
            from app.recovery.age_tool import verify_age_tool_installation
            from app.recovery.revision import verify_runtime_repository_checkout
            from app.recovery.service import create_encrypted_backup

            age_tool = verify_age_tool_installation(
                lock_path=Path(sys.argv[1]), platform=sys.argv[2],
                artifact_path=Path(sys.argv[3]), proof_path=Path(sys.argv[4]),
                age_binary=Path(sys.argv[5]),
            )
            def observer(stage):
                if stage == "backup_artifact_published":
                    os._exit(23)
            revision = verify_runtime_repository_checkout(
                requested_revision=sys.argv[9],
            )
            create_encrypted_backup(
                source_database_path=Path(sys.argv[6]),
                encrypted_artifact_path=Path(sys.argv[7]),
                receipt_path=Path(sys.argv[8]),
                repository_revision=revision,
                age_tool=age_tool,
                recipients=(sys.argv[10],),
                _stage_observer=observer,
            )
            """
        )
        environment = dict(os.environ)
        environment["PYTHONDONTWRITEBYTECODE"] = "1"
        result = subprocess.run(
            (
                sys.executable,
                "-c",
                script,
                str(self.age_tools.lock),
                self.age_tools.platform,
                str(self.age_tools.archive),
                str(self.age_tools.proof),
                str(self.age_tool.binary_path),
                str(self.database),
                str(artifact),
                str(receipt),
                self.revision_evidence.revision,
                self.recipient,
                str(self.checkout),
            ),
            cwd=Path(__file__).resolve().parents[1],
            env=environment,
            capture_output=True,
            text=True,
            check=False,
            timeout=60,
        )
        self.assertEqual(
            result.returncode,
            23,
            msg=f"stdout={result.stdout!r} stderr={result.stderr!r}",
        )
        self.assertTrue(artifact.is_file())
        self.assertFalse(receipt.exists())
        with self.assertRaises(FileNotFoundError):
            restore_encrypted_backup(
                encrypted_artifact_path=artifact,
                receipt_path=receipt,
                identity_path=self.identity,
                target_database_path=self.root / "not-accepted.sqlite3",
                repository_revision=self.revision_evidence,
                age_tool=self.age_tool,
            )
        self.assertEqual(cleanup_stale_staging(artifact, operation="backup"), 1)
        self.assertTrue(artifact.is_file())
        self.assertFalse(receipt.exists())


if __name__ == "__main__":
    unittest.main()
