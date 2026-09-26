from __future__ import annotations

import hashlib
import os
import shutil
import time
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Sequence

from ..db.connection import backup_database
from ..whole_mind.budget_restore import restore_boundary_bytes, restore_boundary_path
from .age_tool import VerifiedAgeTool, decrypt_with_age, encrypt_with_age
from .archive import create_recovery_envelope, extract_recovery_envelope
from .audit import RecoveryAuditError, RecoveryAuditSummary, audit_database
from .contracts import (
    MAX_ENCRYPTED_ARTIFACT_BYTES,
    MAX_RECOVERY_ENVELOPE_BYTES,
    MAX_RECOVERY_RECEIPT_BYTES,
    PrivateRecoveryManifest,
    RecoveryContractError,
    RecoveryReceipt,
    RecoveryStagingMarker,
    read_bounded_file,
    sha256_file,
    sha256_file_bounded,
)
from .permissions import restrict_private_path
from .revision import VerifiedRepositoryRevision, require_verified_revision


class RecoveryServiceError(RuntimeError):
    """Raised when a local recovery operation fails closed."""


class RecoveryStagingConflictError(RecoveryServiceError):
    """Raised when target-bound staging already exists and may still be live."""


class RecoveryCleanupError(RecoveryServiceError):
    """Raised when ordinary recovery cleanup cannot prove plaintext removal."""


class RecoveryTargetNamespaceError(RecoveryServiceError):
    """Raised when a restore target or SQLite sidecar is already present."""


StageObserver = Callable[[str], None]


@dataclass(frozen=True, slots=True)
class BackupResult:
    encrypted_artifact_path: Path
    receipt_path: Path
    receipt: RecoveryReceipt
    audit: RecoveryAuditSummary


@dataclass(frozen=True, slots=True)
class RestoreResult:
    restored_database_path: Path
    manifest: PrivateRecoveryManifest
    audit: RecoveryAuditSummary


def create_encrypted_backup(
    *,
    source_database_path: str | Path,
    encrypted_artifact_path: str | Path,
    receipt_path: str | Path,
    repository_revision: VerifiedRepositoryRevision,
    age_tool: VerifiedAgeTool,
    recipients: Sequence[str],
    created_at_ms: int | None = None,
    _stage_observer: StageObserver | None = None,
) -> BackupResult:
    revision = require_verified_revision(repository_revision).revision
    source = Path(source_database_path).expanduser().resolve(strict=True)
    artifact = Path(encrypted_artifact_path).expanduser().resolve()
    receipt_target = Path(receipt_path).expanduser().resolve()
    _require_distinct_nonexistent_outputs(source, artifact, receipt_target)
    stage = _new_stage_directory(artifact, "backup")
    snapshot = stage / "home.sqlite3"
    envelope = stage / "recovery-envelope.zip"
    ciphertext = stage / "recovery-envelope.age"
    receipt_staged = stage / "receipt.json"
    try:
        _notify(_stage_observer, "backup_stage_created")
        backup_database(source, snapshot)
        _restrict_file(snapshot)
        _notify(_stage_observer, "snapshot_created")
        audit = audit_database(snapshot, repository_revision=repository_revision)
        _notify(_stage_observer, "snapshot_verified")
        database_size, database_digest = sha256_file(snapshot)
        timestamp = int(time.time() * 1_000) if created_at_ms is None else created_at_ms
        manifest = PrivateRecoveryManifest.create(
            backup_id=str(uuid.uuid4()),
            created_at_ms=timestamp,
            repository_revision=revision,
            database_size_bytes=database_size,
            database_sha256=database_digest,
            migrations=audit.migrations,
            recovery_counts=audit.counts,
        )
        create_recovery_envelope(
            database_path=snapshot,
            manifest=manifest,
            output_path=envelope,
        )
        _restrict_file(envelope)
        encrypt_with_age(
            age_tool=age_tool,
            recipients=recipients,
            plaintext_path=envelope,
            ciphertext_path=ciphertext,
        )
        _restrict_file(ciphertext)
        _notify(_stage_observer, "ciphertext_created")
        encrypted_size, encrypted_digest = sha256_file_bounded(
            ciphertext,
            maximum_bytes=MAX_ENCRYPTED_ARTIFACT_BYTES,
            name="Encrypted recovery artifact",
        )
        receipt = RecoveryReceipt.create(
            backup_id=manifest.backup_id,
            created_at_ms=manifest.created_at_ms,
            repository_revision=manifest.repository_revision,
            encrypted_size_bytes=encrypted_size,
            encrypted_sha256=encrypted_digest,
            age_tool_evidence=age_tool.receipt_evidence(),
        )
        receipt_staged.write_bytes(receipt.to_bytes())
        _restrict_file(receipt_staged)
        _remove_sensitive_file(snapshot)
        _remove_sensitive_file(envelope)
        _publish_no_replace(ciphertext, artifact)
        _notify(_stage_observer, "backup_artifact_published")
        _publish_no_replace(receipt_staged, receipt_target)
        return BackupResult(artifact, receipt_target, receipt, audit)
    finally:
        _cleanup_owned_stage(stage)


def restore_encrypted_backup(
    *,
    encrypted_artifact_path: str | Path,
    receipt_path: str | Path,
    identity_path: str | Path,
    target_database_path: str | Path,
    repository_revision: VerifiedRepositoryRevision,
    age_tool: VerifiedAgeTool,
    _stage_observer: StageObserver | None = None,
) -> RestoreResult:
    revision = require_verified_revision(repository_revision).revision
    artifact = Path(encrypted_artifact_path).expanduser().resolve(strict=True)
    receipt_source = Path(receipt_path).expanduser().resolve(strict=True)
    identity = Path(identity_path).expanduser().resolve(strict=True)
    target = Path(target_database_path).expanduser().resolve()
    _require_unused_sqlite_namespace(target)
    if artifact in (receipt_source, identity) or receipt_source == identity:
        raise RecoveryServiceError("Recovery inputs must be distinct files.")
    receipt = RecoveryReceipt.parse(
        read_bounded_file(
            receipt_source,
            maximum_bytes=MAX_RECOVERY_RECEIPT_BYTES,
            name="Recovery receipt",
        )
    )
    encrypted_size, encrypted_digest = sha256_file_bounded(
        artifact,
        maximum_bytes=MAX_ENCRYPTED_ARTIFACT_BYTES,
        name="Encrypted recovery artifact",
    )
    if (
        encrypted_size != receipt.encrypted_size_bytes
        or encrypted_digest != receipt.encrypted_sha256
    ):
        raise RecoveryServiceError("Encrypted artifact does not match its receipt.")
    if receipt.repository_revision != revision:
        raise RecoveryServiceError("Recovery artifact targets a different repository revision.")

    stage = _new_stage_directory(target, "restore")
    decrypted_envelope = stage / "recovery-envelope.zip"
    extraction_directory = stage / "extracted"
    try:
        _notify(_stage_observer, "restore_stage_created")
        decrypt_with_age(
            age_tool=age_tool,
            identity_path=identity,
            ciphertext_path=artifact,
            plaintext_path=decrypted_envelope,
            maximum_plaintext_bytes=MAX_RECOVERY_ENVELOPE_BYTES,
        )
        _restrict_file(decrypted_envelope)
        _notify(_stage_observer, "ciphertext_decrypted_and_integrity_verified")
        extracted = extract_recovery_envelope(
            envelope_path=decrypted_envelope,
            destination_directory=extraction_directory,
        )
        _remove_sensitive_file(decrypted_envelope)
        _notify(_stage_observer, "database_extracted")
        manifest = extracted.manifest
        if (
            manifest.backup_id != receipt.backup_id
            or manifest.created_at_ms != receipt.created_at_ms
            or manifest.repository_revision != revision
        ):
            raise RecoveryServiceError("Private manifest does not match the recovery receipt.")
        audit = audit_database(
            extracted.database_path,
            repository_revision=repository_revision,
        )
        if (
            audit.migrations != manifest.migrations
            or audit.recovery_counts != manifest.recovery_counts
        ):
            raise RecoveryAuditError("Restored recovery set does not match its private manifest.")
        _restrict_file(extracted.database_path)
        _notify(_stage_observer, "restore_verified")
        target.parent.mkdir(parents=True, exist_ok=True)
        result = RestoreResult(target, manifest, audit)
        _require_unused_sqlite_namespace(target)
        # Publish the deployment quarantine BEFORE the restored DB can be used.
        # A crash between these publications leaves a blocked namespace, never a
        # spend-ready rollback. This receipt contains no private payload or key.
        boundary = stage / "budget-restore.json"
        boundary.write_bytes(restore_boundary_bytes(manifest))
        _restrict_file(boundary)
        _publish_no_replace(boundary, restore_boundary_path(target))
        _publish_no_replace(extracted.database_path, target)
        _notify(_stage_observer, "restore_target_published")
        foreign_sidecars = tuple(
            path for path in _sqlite_sidecars(target) if os.path.lexists(path)
        )
        if foreign_sidecars:
            raise RecoveryTargetNamespaceError(
                "A foreign SQLite sidecar appeared during restore publication; "
                "the published namespace requires explicit reconciliation."
            )
        return result
    finally:
        _cleanup_owned_stage(stage)


def cleanup_stale_staging(target_path: str | Path, *, operation: str) -> int:
    target = Path(target_path).expanduser().resolve()
    parent = target.parent
    if operation not in ("backup", "restore"):
        raise ValueError("Unsupported recovery staging operation.")
    candidate = parent / _stage_name(target, operation)
    if not candidate.exists() or candidate.is_symlink() or not candidate.is_dir():
        return 0
    marker_path = candidate / _STAGING_MARKER_NAME
    if (
        not marker_path.is_file()
        or marker_path.is_symlink()
        or marker_path.stat().st_size > 4_096
    ):
        return 0
    try:
        marker = RecoveryStagingMarker.parse(
            read_bounded_file(
                marker_path,
                maximum_bytes=4_096,
                name="Recovery staging marker",
            )
        )
    except (OSError, RecoveryContractError):
        return 0
    if (
        marker.operation != operation
        or marker.target_fingerprint != _target_fingerprint(target)
    ):
        return 0
    shutil.rmtree(candidate)
    return 1


def _new_stage_directory(target: Path, operation: str) -> Path:
    target.parent.mkdir(parents=True, exist_ok=True)
    stage = target.parent / _stage_name(target, operation)
    operation_id = str(uuid.uuid4())
    try:
        stage.mkdir(mode=0o700, parents=False, exist_ok=False)
    except FileExistsError as error:
        raise RecoveryStagingConflictError(
            "Target-bound recovery staging already exists; explicit inspection "
            "and cleanup are required."
        ) from error
    try:
        marker = RecoveryStagingMarker.create(
            operation=operation,
            target_fingerprint=_target_fingerprint(target),
            operation_id=operation_id,
        )
        marker_path = stage / _STAGING_MARKER_NAME
        marker_path.write_bytes(marker.to_bytes())
        restrict_private_path(marker_path, directory=False)
        restrict_private_path(stage, directory=True)
    except Exception:
        try:
            _cleanup_owned_stage(stage)
        except RecoveryCleanupError as cleanup_error:
            raise RecoveryServiceError(
                "Recovery staging setup and cleanup both failed."
            ) from cleanup_error
        raise RecoveryServiceError("Recovery staging permissions could not be restricted.")
    return stage


_STAGING_MARKER_NAME = ".recovery-staging-owner.json"


def _stage_name(target: Path, operation: str) -> str:
    return f".mori-silas-{operation}-{_target_fingerprint(target)[:16]}.staging"


def _target_fingerprint(target: Path) -> str:
    canonical = os.path.normcase(str(target.resolve()))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _publish_no_replace(source: Path, target: Path) -> None:
    source_stat = source.stat()
    try:
        target.hardlink_to(source)
    except FileExistsError:
        raise FileExistsError("Recovery output already exists; overwrite is forbidden.")
    except OSError as error:
        raise RecoveryServiceError(
            "Atomic no-overwrite publication is unavailable on this filesystem."
        ) from error
    try:
        source.unlink()
    except OSError:
        # The hard link already published the complete file. Staging cleanup
        # may remove the remaining name without changing the published inode.
        pass
    target_stat = target.stat()
    if not os.path.samestat(source_stat, target_stat):
        raise RecoveryServiceError("Published recovery file identity changed unexpectedly.")


def _sqlite_sidecars(target: Path) -> tuple[Path, Path, Path]:
    return (
        Path(f"{target}-wal"),
        Path(f"{target}-shm"),
        Path(f"{target}-journal"),
    )


def _require_unused_sqlite_namespace(target: Path) -> None:
    if os.path.lexists(target):
        raise FileExistsError("Restore target already exists; overwrite is forbidden.")
    if any(os.path.lexists(path) for path in (*_sqlite_sidecars(target), restore_boundary_path(target))):
        raise RecoveryTargetNamespaceError(
            "Restore target SQLite namespace is already occupied."
        )


def _remove_sensitive_file(path: Path) -> None:
    try:
        path.unlink()
    except OSError as error:
        raise RecoveryCleanupError(
            f"Sensitive recovery material could not be removed: {path.name}."
        ) from error
    if path.exists():
        raise RecoveryCleanupError(
            f"Sensitive recovery material still exists after cleanup: {path.name}."
        )


def _cleanup_owned_stage(stage: Path) -> None:
    if not stage.exists():
        return
    try:
        shutil.rmtree(stage)
    except OSError as error:
        raise RecoveryCleanupError(
            "Recovery staging cleanup failed and requires explicit reconciliation."
        ) from error
    if stage.exists():
        raise RecoveryCleanupError(
            "Recovery staging remains after cleanup and requires explicit reconciliation."
        )


def _require_distinct_nonexistent_outputs(source: Path, artifact: Path, receipt: Path) -> None:
    if artifact == receipt or source in (artifact, receipt):
        raise RecoveryServiceError("Backup source and outputs must be distinct.")
    for path in (artifact, receipt):
        if path.exists():
            raise FileExistsError("Backup output already exists; overwrite is forbidden.")


def _restrict_file(path: Path) -> None:
    restrict_private_path(path, directory=False)


def _notify(observer: StageObserver | None, stage: str) -> None:
    if observer is not None:
        observer(stage)
