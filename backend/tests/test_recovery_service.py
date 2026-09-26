from __future__ import annotations

import tempfile
import threading
import time
import unittest
import shutil
import sqlite3
from pathlib import Path
from unittest.mock import patch

from app.main import create_app
from app.db.connection import connect_database
from app.db.repositories import DEFAULT_SESSION_ID, MessageRepository
from app.recovery.age_tool import AgeToolError
from app.recovery.audit import audit_database
from app.recovery.contracts import (
    MAX_ENCRYPTED_ARTIFACT_BYTES,
    MAX_RECOVERY_ENVELOPE_BYTES,
    MAX_RECOVERY_RECEIPT_BYTES,
    RecoveryReceipt,
    RecoveryStagingMarker,
    canonical_json_bytes,
    sha256_file,
)
from app.recovery.service import (
    RecoveryCleanupError,
    RecoveryServiceError,
    RecoveryStagingConflictError,
    RecoveryTargetNamespaceError,
    _stage_name,
    _target_fingerprint,
    cleanup_stale_staging,
    create_encrypted_backup,
    restore_encrypted_backup,
)
from app.recovery.revision import RevisionEvidenceError, VerifiedRepositoryRevision
from recovery_test_support import (
    configured_age_tools,
    create_authoritative_recovery_database,
    create_clean_test_checkout,
    generate_pq_identity,
)


class RecoveryServiceTests(unittest.IsolatedAsyncioTestCase):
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
        _, self.revision_evidence = create_clean_test_checkout(self.root)
        self.identity = self.root / "identity.txt"
        self.recipient = generate_pq_identity(self.keygen, self.identity)
        self.artifact = self.root / "backup.age"
        self.receipt = self.root / "backup.receipt.json"

    def backup(self):
        return create_encrypted_backup(
            source_database_path=self.database,
            encrypted_artifact_path=self.artifact,
            receipt_path=self.receipt,
            repository_revision=self.revision_evidence,
            age_tool=self.age_tool,
            recipients=(self.recipient,),
            created_at_ms=1_000,
        )

    def restore(self, target: Path, *, identity: Path | None = None):
        return restore_encrypted_backup(
            encrypted_artifact_path=self.artifact,
            receipt_path=self.receipt,
            identity_path=self.identity if identity is None else identity,
            target_database_path=target,
            repository_revision=self.revision_evidence,
            age_tool=self.age_tool,
        )

    def test_real_encrypted_backup_restore_and_authoritative_readback(self) -> None:
        before = audit_database(
            self.database, repository_revision=self.revision_evidence
        )
        source_before = self.database.read_bytes()
        backup = self.backup()
        target = self.root / "restored.sqlite3"
        restored = self.restore(target)
        self.assertEqual(restored.audit, before)
        self.assertEqual(backup.audit, before)
        self.assertEqual(
            audit_database(target, repository_revision=self.revision_evidence), before
        )
        self.assertEqual(self.database.read_bytes(), source_before)
        self.assertTrue(self.artifact.is_file())
        self.assertTrue(self.receipt.is_file())
        self.assertNotIn(b"controlled recovery evidence", self.artifact.read_bytes())

    def test_source_lineage_survives_real_encrypted_restore_and_old_gate(self) -> None:
        from source_lineage_test_support import create_pair, change_for, approval, ControlledSourceChangeAuthority
        from app.whole_mind.raw_evidence_repository import RawEvidenceRepository
        from app.whole_mind.raw_evidence import RawEvidenceNotCurrentError

        self.database = self.root / "lineage.sqlite3"
        original, replacement = create_pair(self.database)
        change = change_for(original, replacement)
        connection = connect_database(self.database)
        try:
            record = RawEvidenceRepository(connection,
                source_change_authority=ControlledSourceChangeAuthority(approval(change))).record_source_change(change)
        finally:
            connection.close()
        backup = self.backup()
        target = self.root / "lineage-restored.sqlite3"
        restored = self.restore(target)
        self.assertEqual(backup.audit, restored.audit)
        self.assertEqual(restored.audit.counts["whole_mind_source_lineage"], 1)
        connection = connect_database(target)
        try:
            repo = RawEvidenceRepository(connection)
            # Restored schema retains the INSERT guard even on the default
            # connection where REPLACE's implicit delete bypasses DELETE triggers.
            self.assertEqual(connection.execute("PRAGMA recursive_triggers").fetchone()[0], 0)
            with self.assertRaisesRegex(sqlite3.IntegrityError, "Source lineage is immutable"):
                connection.execute("INSERT OR REPLACE INTO mind_evidence_source_lineage "
                                   "SELECT * FROM mind_evidence_source_lineage")
            for alias in ("rowid", "_rowid_", "oid"):
                with self.assertRaisesRegex(sqlite3.OperationalError, "no such column: " + alias):
                    connection.execute(f"SELECT {alias} FROM mind_evidence_source_lineage")
            self.assertEqual(repo.source_lineage_history(original.id), (record,))
            self.assertEqual(repo.get_by_id(original.id).source_fingerprint, original.source_fingerprint)
            with self.assertRaises(RawEvidenceNotCurrentError):
                repo.require_current_use(original.id)
            self.assertEqual(repo.require_current_use(replacement.id), replacement)
        finally:
            connection.close()

    def test_dependency_structural_authority_survives_real_encrypted_restore(self) -> None:
        import uuid
        from tests.source_lineage_test_support import create_pair, change_for, approval, ControlledSourceChangeAuthority
        from tests.dependency_test_support import ControlledOwner, OWNER, edge, manifest_for
        from app.whole_mind.raw_evidence_repository import RawEvidenceRepository
        from app.whole_mind.dependency_gate import DependencyGate
        from app.whole_mind.dependency_repository import DependencyRepository

        self.database = self.root / "dependency.sqlite3"
        a, b = create_pair(self.database)
        connection = connect_database(self.database)
        try:
            # Fixture domain state is TEMP, not smuggled into canonical schema
            # or backed up as a new production Mind owner. This test proves the
            # four real structural classes; no domain activation after restore.
            owner = ControlledOwner(connection, temporary=True)
            gate = DependencyGate(connection, owners={OWNER: owner})
            old = owner.approve(manifest_for(edge(a)))
            self.assertTrue(gate.capture_and_commit(OWNER, old.operation).allowed)
            change = change_for(a, b)
            RawEvidenceRepository(connection,
                source_change_authority=ControlledSourceChangeAuthority(approval(change))).record_source_change(change)
            new = owner.approve(manifest_for(edge(b), previous=old, excluded=old.inputs))
            self.assertTrue(gate.capture_and_commit(OWNER, new.operation).allowed)
        finally:
            connection.close()
        backup = self.backup()
        target = self.root / "dependency-restored.sqlite3"
        restored = self.restore(target)
        self.assertEqual(backup.audit, restored.audit)
        connection = connect_database(target)
        try:
            repo = DependencyRepository(connection)
            self.assertEqual(repo.audit_recovery_state(), (2, 2, 1, 1))
            self.assertEqual(repo.get(old.target), old)
            self.assertEqual(repo.get(new.target), new)
            self.assertEqual(repo.restrictions(old.target)[0]["interval_disposition"], "superseded_not_restored")
            self.assertFalse(DependencyGate(connection).use(uuid.uuid4(), new.target).allowed)
            self.assertIsNone(connection.execute("SELECT 1 FROM sqlite_master WHERE name='fixture_owner'").fetchone())
        finally:
            connection.close()

    def test_cause_receipt_and_root_revocation_survive_real_encrypted_restore(self) -> None:
        import uuid
        from tests.source_lineage_test_support import create_pair
        from tests.dependency_test_support import OWNER, edge, manifest_for
        from tests.cause_test_support import CauseOwner, ControlledCauseAuthority
        from app.whole_mind.cause_admission import CauseAdmission, CauseReceiptGate
        from app.whole_mind.cause_receipt import CauseRequest, CauseRevocation, CauseUseRequirement, RevocationKind
        from app.whole_mind.cause_repository import CauseRepository
        from app.whole_mind.dependency import GateLimits
        from app.whole_mind.dependency_gate import DependencyGate
        from app.whole_mind.source_lineage import EvidenceUsePurpose

        self.database = self.root / "causes.sqlite3"
        a, _ = create_pair(self.database)
        c = connect_database(self.database)
        try:
            owner = CauseOwner(c, temporary=True)
            m = owner.approve(manifest_for(edge(a)))
            limits = GateLimits(nodes=128, edges=512, depth=32, work=8192)
            gate = DependencyGate(c, owners={OWNER: owner}, limits=limits)
            self.assertTrue(gate.capture_and_commit(OWNER, m.operation).allowed)
            for _ in range(31):
                m = owner.approve(manifest_for(edge(m.target)))
                self.assertTrue(gate.capture_and_commit(OWNER, m.operation).allowed)
            request = CauseRequest(uuid.uuid4(), m.target, m.digest, EvidenceUsePurpose.DECISION_REASON,
                uuid.uuid4(), "controlled-active")
            authority = ControlledCauseAuthority(request)
            service = CauseAdmission(c, owners={OWNER: owner}, authority=authority, limits=limits)
            result = service.admit(request.operation)
            self.assertTrue(result.admitted)
            receipt = result.receipt
            rev = CauseRevocation(uuid.uuid4(), m.target.subject, RevocationKind.ROOT,
                uuid.uuid4(), "controlled-active", "explicit-review", 0, root=receipt.roots[0])
            authority.requests[rev.operation] = rev
            self.assertTrue(service.revoke(rev.operation).admitted)
        finally:
            c.close()
        backup = self.backup()
        target = self.root / "causes-restored.sqlite3"
        restored = self.restore(target)
        self.assertEqual(backup.audit, restored.audit)
        self.assertEqual(restored.audit.counts["whole_mind_cause_receipts"], 1)
        self.assertEqual(restored.audit.counts["whole_mind_cause_revocations"], 1)
        c = connect_database(target)
        try:
            self.assertEqual(CauseRepository(c).get(receipt.id), receipt)
            self.assertEqual(CauseRepository(c).audit_recovery_state(), (1, 1))
            self.assertFalse(CauseAdmission(c).admit(request.operation).admitted)
            self.assertFalse(DependencyGate(c).use(uuid.uuid4(), m.target).allowed)
            self.assertIsNone(c.execute("SELECT 1 FROM sqlite_master WHERE name='fixture_owner'").fetchone())
            # Recompose only a TEMP controlled owner to prove stored revocation
            # remains decisive even with otherwise valid owner authorization.
            owner = CauseOwner(c, temporary=True)
            c.execute("INSERT INTO fixture_owner VALUES (?,?,?)", (str(m.target.identity), m.target.version, m.digest))
            op = uuid.uuid4()
            owner.uses.add((op, m.target))
            owner.requirements[op, m.target] = CauseUseRequirement(receipt.id, 1, request.purpose)
            self.assertFalse(DependencyGate(c, owners={OWNER: owner}, cause_gate=CauseReceiptGate()).use(op, m.target).allowed)
            self.assertEqual(c.execute("SELECT count(*) FROM fixture_uses").fetchone()[0], 0)
        finally:
            c.close()

    async def test_restored_database_passes_real_application_lifespan_startup(self) -> None:
        self.backup()
        target = self.root / "startup.sqlite3"
        self.restore(target)
        application = create_app(target)
        async with application.router.lifespan_context(application):
            self.assertEqual(application.state.database_path, target.resolve())

    def test_wrong_identity_tampered_ciphertext_revision_and_existing_target_fail(self) -> None:
        self.backup()
        wrong_identity = self.root / "wrong.txt"
        generate_pq_identity(self.keygen, wrong_identity)
        with self.assertRaises(AgeToolError):
            self.restore(self.root / "wrong.sqlite3", identity=wrong_identity)

        original = self.artifact.read_bytes()
        self.artifact.write_bytes(original[:-1] + bytes((original[-1] ^ 1,)))
        tampered_size, tampered_digest = sha256_file(self.artifact)
        old_receipt = RecoveryReceipt.parse(self.receipt.read_bytes())
        self.receipt.write_bytes(
            RecoveryReceipt.create(
                backup_id=old_receipt.backup_id,
                created_at_ms=old_receipt.created_at_ms,
                repository_revision=old_receipt.repository_revision,
                encrypted_size_bytes=tampered_size,
                encrypted_sha256=tampered_digest,
                age_tool_evidence=dict(old_receipt.age_tool_evidence),
            ).to_bytes()
        )
        with self.assertRaises(AgeToolError):
            self.restore(self.root / "tampered.sqlite3")
        self.artifact.write_bytes(original)
        self.receipt.write_bytes(old_receipt.to_bytes())

        with self.assertRaises(Exception):
            restore_encrypted_backup(
                encrypted_artifact_path=self.artifact,
                receipt_path=self.receipt,
                identity_path=self.identity,
                target_database_path=self.root / "revision.sqlite3",
                repository_revision="0" * 40,
                age_tool=self.age_tool,
            )

        existing = self.root / "existing.sqlite3"
        existing.write_bytes(b"keep")
        with self.assertRaises(FileExistsError):
            self.restore(existing)
        self.assertEqual(existing.read_bytes(), b"keep")

    def test_failed_snapshot_audit_publishes_nothing_and_cleans_staging(self) -> None:
        connection = connect_database(self.database)
        try:
            connection.execute("PRAGMA ignore_check_constraints = ON")
            connection.execute(
                "UPDATE mind_raw_evidence SET current_head_version = 99"
            )
        finally:
            connection.close()
        with self.assertRaises(Exception):
            self.backup()
        self.assertFalse(self.artifact.exists())
        self.assertFalse(self.receipt.exists())
        self.assertFalse(tuple(self.root.glob(".mori-silas-backup-*.staging")))

    def test_foreign_revision_evidence_cannot_label_service_output(self) -> None:
        foreign = self.root / "foreign-checkout"
        foreign.mkdir()
        evidence = VerifiedRepositoryRevision._from_verification(
            self.revision_evidence.revision,
            foreign.resolve(),
        )
        with self.assertRaisesRegex(RevisionEvidenceError, "foreign repository"):
            create_encrypted_backup(
                source_database_path=self.database,
                encrypted_artifact_path=self.artifact,
                receipt_path=self.receipt,
                repository_revision=evidence,
                age_tool=self.age_tool,
                recipients=(self.recipient,),
            )
        self.assertFalse(self.artifact.exists())
        self.assertFalse(self.receipt.exists())
        self.assertFalse(tuple(self.root.glob(".mori-silas-backup-*.staging")))

    def test_caught_interruption_before_encryption_cleans_private_material(self) -> None:
        def interrupt(stage: str) -> None:
            if stage == "snapshot_verified":
                raise RuntimeError("interrupted")

        with self.assertRaisesRegex(RuntimeError, "interrupted"):
            create_encrypted_backup(
                source_database_path=self.database,
                encrypted_artifact_path=self.artifact,
                receipt_path=self.receipt,
                repository_revision=self.revision_evidence,
                age_tool=self.age_tool,
                recipients=(self.recipient,),
                _stage_observer=interrupt,
            )
        self.assertFalse(self.artifact.exists())
        self.assertFalse(self.receipt.exists())
        self.assertFalse(tuple(self.root.glob(".mori-silas-backup-*.staging")))

    def test_receipt_without_artifact_is_not_a_committed_backup_pair(self) -> None:
        self.backup()
        self.artifact.unlink()
        target = self.root / "receipt-only.sqlite3"
        with self.assertRaises(FileNotFoundError):
            self.restore(target)
        self.assertFalse(target.exists())
        self.assertTrue(self.receipt.is_file())

    def test_snapshot_during_online_writes_is_consistent(self) -> None:
        started = threading.Event()
        finished = threading.Event()

        def writer() -> None:
            connection = connect_database(self.database)
            try:
                repository = MessageRepository(connection)
                base_time = int(time.time() * 1_000) + 10
                started.set()
                for index in range(40):
                    repository.create(
                        session_id=DEFAULT_SESSION_ID,
                        role="mori",
                        message_type="text",
                        content=f"concurrent-{index}",
                        client_id=f"concurrent-{index}",
                        created_at_ms=base_time + index,
                    )
            finally:
                connection.close()
                finished.set()

        thread = threading.Thread(target=writer)
        thread.start()
        self.assertTrue(started.wait(5))
        self.backup()
        self.assertTrue(finished.wait(10))
        thread.join()
        restored = self.restore(self.root / "online.sqlite3")
        self.assertGreaterEqual(restored.audit.counts["home_messages"], 1)
        audit_database(
            restored.restored_database_path,
            repository_revision=self.revision_evidence,
        )

    def test_caught_failure_cleans_owned_stage_and_stale_cleanup_is_collision_safe(self) -> None:
        self.backup()
        wrong_identity = self.root / "wrong.txt"
        generate_pq_identity(self.keygen, wrong_identity)
        target = self.root / "failure.sqlite3"
        unrelated = self.root / ".mori-silas-restore-not-ours"
        unrelated.mkdir()
        with self.assertRaises(AgeToolError):
            self.restore(target, identity=wrong_identity)
        self.assertFalse(target.exists())
        self.assertTrue(unrelated.exists())
        self.assertEqual(cleanup_stale_staging(target, operation="restore"), 0)

    def test_concurrent_same_target_refuses_without_deleting_live_staging(self) -> None:
        stage_live = threading.Event()
        release = threading.Event()
        failures: list[BaseException] = []

        def observer(stage: str) -> None:
            if stage == "backup_stage_created":
                stage_live.set()
                if not release.wait(10):
                    raise RuntimeError("test coordination timeout")

        def first_backup() -> None:
            try:
                create_encrypted_backup(
                    source_database_path=self.database,
                    encrypted_artifact_path=self.artifact,
                    receipt_path=self.receipt,
                    repository_revision=self.revision_evidence,
                    age_tool=self.age_tool,
                    recipients=(self.recipient,),
                    _stage_observer=observer,
                )
            except BaseException as error:
                failures.append(error)

        thread = threading.Thread(target=first_backup)
        thread.start()
        self.assertTrue(stage_live.wait(10))
        stage_path = self.root / _stage_name(self.artifact, "backup")
        self.assertTrue(stage_path.is_dir())
        with self.assertRaises(RecoveryStagingConflictError):
            self.backup()
        self.assertTrue(stage_path.is_dir())
        release.set()
        thread.join(20)
        self.assertFalse(thread.is_alive())
        self.assertEqual(failures, [])
        self.assertTrue(self.artifact.is_file())
        self.assertTrue(self.receipt.is_file())

    def test_explicit_stale_cleanup_requires_exact_valid_ownership_marker(self) -> None:
        def make_stage(target: Path, marker: bytes | None) -> Path:
            stage = target.parent / _stage_name(target, "restore")
            stage.mkdir()
            if marker is not None:
                (stage / ".recovery-staging-owner.json").write_bytes(marker)
            return stage

        valid_target = self.root / "valid-target.sqlite3"
        valid_marker = RecoveryStagingMarker.create(
            operation="restore",
            target_fingerprint=_target_fingerprint(valid_target),
            operation_id="11111111-1111-4111-8111-111111111111",
        ).to_bytes()
        valid_stage = make_stage(valid_target, valid_marker)
        self.assertEqual(cleanup_stale_staging(valid_target, operation="restore"), 1)
        self.assertFalse(valid_stage.exists())

        unmarked_target = self.root / "unmarked.sqlite3"
        unmarked = make_stage(unmarked_target, None)
        self.assertEqual(cleanup_stale_staging(unmarked_target, operation="restore"), 0)
        self.assertTrue(unmarked.exists())

        wrong_target = self.root / "wrong-marker.sqlite3"
        wrong_marker = RecoveryStagingMarker.create(
            operation="restore",
            target_fingerprint=_target_fingerprint(self.root / "another.sqlite3"),
            operation_id="22222222-2222-4222-8222-222222222222",
        ).to_bytes()
        wrong = make_stage(wrong_target, wrong_marker)
        self.assertEqual(cleanup_stale_staging(wrong_target, operation="restore"), 0)
        self.assertTrue(wrong.exists())

        malformed_target = self.root / "malformed.sqlite3"
        malformed = make_stage(malformed_target, b"not-json")
        self.assertEqual(cleanup_stale_staging(malformed_target, operation="restore"), 0)
        self.assertTrue(malformed.exists())

        final_target = self.root / "final.sqlite3"
        final_target.write_bytes(b"legitimate")
        final_stage = make_stage(
            final_target,
            RecoveryStagingMarker.create(
                operation="restore",
                target_fingerprint=_target_fingerprint(final_target),
                operation_id="33333333-3333-4333-8333-333333333333",
            ).to_bytes(),
        )
        self.assertEqual(cleanup_stale_staging(final_target, operation="restore"), 1)
        self.assertFalse(final_stage.exists())
        self.assertEqual(final_target.read_bytes(), b"legitimate")

    def test_symlink_staging_is_never_followed(self) -> None:
        target = self.root / "symlink.sqlite3"
        outside = self.root / "outside"
        outside.mkdir()
        (outside / "keep").write_bytes(b"keep")
        masquerade = self.root / _stage_name(target, "restore")
        masquerade.mkdir()
        original_is_symlink = Path.is_symlink

        def report_masquerade_as_symlink(path: Path) -> bool:
            return path == masquerade or original_is_symlink(path)

        with patch("pathlib.Path.is_symlink", new=report_masquerade_as_symlink), patch(
            "app.recovery.service.shutil.rmtree"
        ) as recursive_delete:
            self.assertEqual(cleanup_stale_staging(target, operation="restore"), 0)
            recursive_delete.assert_not_called()
        self.assertEqual((outside / "keep").read_bytes(), b"keep")

    def test_permission_and_publication_failures_leave_no_new_target(self) -> None:
        self.backup()
        target = self.root / "permission.sqlite3"

        import app.recovery.service as service_module

        real_restrict = service_module._restrict_file

        def fail_database_permission(path: Path) -> None:
            if path.name == "home.sqlite3":
                raise RecoveryServiceError("permission failure")
            real_restrict(path)

        with patch(
            "app.recovery.service._restrict_file",
            side_effect=fail_database_permission,
        ):
            with self.assertRaisesRegex(RecoveryServiceError, "permission failure"):
                self.restore(target)
        self.assertFalse(target.exists())

        publish_target = self.root / "publish.sqlite3"
        with patch(
            "app.recovery.service._publish_no_replace",
            side_effect=RecoveryServiceError("publication failure"),
        ):
            with self.assertRaisesRegex(RecoveryServiceError, "publication failure"):
                self.restore(publish_target)
        self.assertFalse(publish_target.exists())

        observer_target = self.root / "observer.sqlite3"
        with self.assertRaisesRegex(RuntimeError, "before publish"):
            restore_encrypted_backup(
                encrypted_artifact_path=self.artifact,
                receipt_path=self.receipt,
                identity_path=self.identity,
                target_database_path=observer_target,
                repository_revision=self.revision_evidence,
                age_tool=self.age_tool,
                _stage_observer=lambda stage: (
                    (_ for _ in ()).throw(RuntimeError("before publish"))
                    if stage == "restore_verified"
                    else None
                ),
            )
        self.assertFalse(observer_target.exists())

    def test_hostile_input_bounds_fail_before_unbounded_processing(self) -> None:
        self.backup()

        oversized_receipt = self.root / "oversized.receipt.json"
        oversized_receipt.write_bytes(b"x" * (MAX_RECOVERY_RECEIPT_BYTES + 1))
        with patch.object(
            Path,
            "read_bytes",
            side_effect=AssertionError("unbounded read_bytes must not be used"),
        ):
            with self.assertRaisesRegex(Exception, "size bound"):
                restore_encrypted_backup(
                    encrypted_artifact_path=self.artifact,
                    receipt_path=oversized_receipt,
                    identity_path=self.identity,
                    target_database_path=self.root / "oversized-receipt.sqlite3",
                    repository_revision=self.revision_evidence,
                    age_tool=self.age_tool,
                )

        receipt_value = RecoveryReceipt.parse(self.receipt.read_bytes()).as_value()
        receipt_value["encrypted_artifact"]["size_bytes"] = (
            MAX_ENCRYPTED_ARTIFACT_BYTES + 1
        )
        absurd_receipt = self.root / "absurd.receipt.json"
        absurd_receipt.write_bytes(canonical_json_bytes(receipt_value))
        with self.assertRaisesRegex(Exception, "size bound"):
            restore_encrypted_backup(
                encrypted_artifact_path=self.artifact,
                receipt_path=absurd_receipt,
                identity_path=self.identity,
                target_database_path=self.root / "absurd.sqlite3",
                repository_revision=self.revision_evidence,
                age_tool=self.age_tool,
            )

        self.artifact.unlink()
        with self.artifact.open("wb") as oversized:
            oversized.truncate(MAX_ENCRYPTED_ARTIFACT_BYTES + 1)
        with patch(
            "app.recovery.service.decrypt_with_age",
            side_effect=AssertionError("age must not run"),
        ):
            with self.assertRaisesRegex(Exception, "size bound"):
                self.restore(self.root / "oversized-artifact.sqlite3")
        self.assertFalse(tuple(self.root.glob(".mori-silas-restore-*.staging")))

    def test_oversized_decrypted_envelope_fails_without_publication_and_cleans_stage(self) -> None:
        self.backup()
        target = self.root / "oversized-envelope.sqlite3"

        def write_oversized_output(**arguments) -> None:
            with arguments["plaintext_path"].open("wb") as output:
                output.truncate(MAX_RECOVERY_ENVELOPE_BYTES + 1)

        with patch(
            "app.recovery.service.decrypt_with_age",
            side_effect=write_oversized_output,
        ):
            with self.assertRaisesRegex(Exception, "encoded size limit"):
                self.restore(target)
        self.assertFalse(target.exists())

    def test_restore_rejects_every_preexisting_sqlite_sidecar(self) -> None:
        self.backup()
        for suffix in ("-wal", "-shm", "-journal"):
            with self.subTest(suffix=suffix):
                target = self.root / f"occupied-{suffix[1:]}.sqlite3"
                sidecar = Path(f"{target}{suffix}")
                sidecar.write_bytes(b"foreign evidence")
                with self.assertRaises(RecoveryTargetNamespaceError):
                    self.restore(target)
                self.assertFalse(target.exists())
                self.assertEqual(sidecar.read_bytes(), b"foreign evidence")

    def test_real_residual_wal_is_preserved_and_blocks_restore(self) -> None:
        self.backup()
        seed = self.root / "wal-seed.sqlite3"
        connection = sqlite3.connect(seed)
        try:
            connection.execute("PRAGMA journal_mode = WAL")
            connection.execute("PRAGMA wal_autocheckpoint = 0")
            connection.execute("CREATE TABLE evidence(value TEXT)")
            connection.execute("INSERT INTO evidence VALUES ('baseline')")
            connection.commit()
            connection.execute("PRAGMA wal_checkpoint(TRUNCATE)")
            connection.execute("INSERT INTO evidence VALUES ('residual')")
            connection.commit()

            target = self.root / "wal-contaminated.sqlite3"
            sidecar = Path(f"{target}-wal")
            saved_main = self.root / "saved-main.sqlite3"
            shutil.copyfile(seed, saved_main)
            shutil.copyfile(Path(f"{seed}-wal"), sidecar)

            control = self.root / "wal-control.sqlite3"
            shutil.copyfile(saved_main, control)
            shutil.copyfile(sidecar, Path(f"{control}-wal"))
            control_connection = sqlite3.connect(control)
            try:
                count = control_connection.execute(
                    "SELECT COUNT(*) FROM evidence"
                ).fetchone()[0]
            finally:
                control_connection.close()
            self.assertEqual(count, 2)

            original_wal = sidecar.read_bytes()
            with self.assertRaises(RecoveryTargetNamespaceError):
                self.restore(target)
            self.assertFalse(target.exists())
            self.assertEqual(sidecar.read_bytes(), original_wal)
        finally:
            connection.close()

    def test_sidecar_race_after_publication_preserves_reconcilable_namespace(self) -> None:
        self.backup()
        target = self.root / "publication-race.sqlite3"
        sidecar = Path(f"{target}-wal")

        def observer(stage: str) -> None:
            if stage == "restore_target_published":
                sidecar.write_bytes(b"foreign race evidence")

        with self.assertRaises(RecoveryTargetNamespaceError):
            restore_encrypted_backup(
                encrypted_artifact_path=self.artifact,
                receipt_path=self.receipt,
                identity_path=self.identity,
                target_database_path=target,
                repository_revision=self.revision_evidence,
                age_tool=self.age_tool,
                _stage_observer=observer,
            )
        self.assertTrue(target.is_file())
        self.assertEqual(sidecar.read_bytes(), b"foreign race evidence")
        self.assertFalse(tuple(self.root.glob(".mori-silas-restore-*.staging")))

    def test_target_replacement_race_is_never_deleted_by_recovery(self) -> None:
        self.backup()
        target = self.root / "replacement-race.sqlite3"
        sidecar = Path(f"{target}-wal")
        replacement = b"foreign replacement must survive"

        def observer(stage: str) -> None:
            if stage == "restore_target_published":
                target.unlink()
                target.write_bytes(replacement)
                sidecar.write_bytes(b"foreign sidecar")

        with self.assertRaises(RecoveryTargetNamespaceError):
            restore_encrypted_backup(
                encrypted_artifact_path=self.artifact,
                receipt_path=self.receipt,
                identity_path=self.identity,
                target_database_path=target,
                repository_revision=self.revision_evidence,
                age_tool=self.age_tool,
                _stage_observer=observer,
            )
        self.assertEqual(target.read_bytes(), replacement)
        self.assertEqual(sidecar.read_bytes(), b"foreign sidecar")

    def test_plaintext_cleanup_is_prepublication_and_failures_are_observable(self) -> None:
        stage = self.root / _stage_name(self.artifact, "backup")

        def verify_plaintext_removed(event: str) -> None:
            if event == "backup_artifact_published":
                self.assertFalse((stage / "home.sqlite3").exists())
                self.assertFalse((stage / "recovery-envelope.zip").exists())

        create_encrypted_backup(
            source_database_path=self.database,
            encrypted_artifact_path=self.artifact,
            receipt_path=self.receipt,
            repository_revision=self.revision_evidence,
            age_tool=self.age_tool,
            recipients=(self.recipient,),
            _stage_observer=verify_plaintext_removed,
        )

        failed_artifact = self.root / "cleanup-failed.age"
        failed_receipt = self.root / "cleanup-failed.receipt.json"
        with patch(
            "app.recovery.service._remove_sensitive_file",
            side_effect=RecoveryCleanupError("injected unlink failure"),
        ):
            with self.assertRaisesRegex(RecoveryCleanupError, "injected unlink failure"):
                create_encrypted_backup(
                    source_database_path=self.database,
                    encrypted_artifact_path=failed_artifact,
                    receipt_path=failed_receipt,
                    repository_revision=self.revision_evidence,
                    age_tool=self.age_tool,
                    recipients=(self.recipient,),
                )
        self.assertFalse(failed_artifact.exists())
        self.assertFalse(failed_receipt.exists())

        restore_target = self.root / "restore-cleanup-failed.sqlite3"
        with patch(
            "app.recovery.service._remove_sensitive_file",
            side_effect=RecoveryCleanupError("injected restore unlink failure"),
        ):
            with self.assertRaisesRegex(
                RecoveryCleanupError, "injected restore unlink failure"
            ):
                self.restore(restore_target)
        self.assertFalse(restore_target.exists())

    def test_stage_cleanup_failure_is_reported_and_left_for_explicit_cleanup(self) -> None:
        def interrupt(stage: str) -> None:
            if stage == "snapshot_verified":
                raise RuntimeError("stop before encryption")

        with patch(
            "app.recovery.service.shutil.rmtree",
            side_effect=OSError("injected rmtree failure"),
        ):
            with self.assertRaisesRegex(RecoveryCleanupError, "explicit reconciliation"):
                create_encrypted_backup(
                    source_database_path=self.database,
                    encrypted_artifact_path=self.artifact,
                    receipt_path=self.receipt,
                    repository_revision=self.revision_evidence,
                    age_tool=self.age_tool,
                    recipients=(self.recipient,),
                    _stage_observer=interrupt,
                )
        stage = self.root / _stage_name(self.artifact, "backup")
        self.assertTrue((stage / "home.sqlite3").is_file())
        self.assertEqual(cleanup_stale_staging(self.artifact, operation="backup"), 1)


if __name__ == "__main__":
    unittest.main()
