"""Independent I4 discovery and explicit retrieval of one signed backup.

No producer/journal, uploader, signing key, age identity, or original pair is
accepted. Results describe a bounded provider view, never cryptographic newest.
"""
from __future__ import annotations

import asyncio
import hashlib
import sys
import time
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

from .contracts import canonical_json_bytes
from .offsite_contracts import (
    MAX_SIGNED_COMMIT_BYTES, MAX_CANONICAL_RECORD_BYTES, OFFSITE_SIGNATURE_DOMAIN,
    OffsiteContractError, _parse_canonical_json, _require_exact_keys,
    _require_signature_b64, _require_backup_id, _require_sha256,
)
from .offsite_crypto import OffsiteSignatureError, verify_signed_commit
from .offsite_http import TransportBoundaryError
from .offsite_readback import (
    ReadbackError, ScanIncomplete, ScanLimits, ScanBudget, ProtectionReport,
    checked_transport, restore_operation, check_deployment, versions, download, download_bytes,
    output_path, write_staged, verify_staged_pair, retention_report,
)
from .offsite_transport import object_size_limit
from .offsite_supervisor import RestoreCleanupError
from .service import _new_stage_directory, _cleanup_owned_stage, _publish_no_replace


@dataclass(frozen=True, slots=True)
class SignedCandidate:
    backup_id: str
    record_digest: str
    backup_created_at_ms: int
    signed_bytes: bytes
    commit_file_ids: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class SelectedBackup:
    candidate: SignedCandidate
    discovery_completion_status: str


@dataclass(frozen=True, slots=True)
class DiscoveryResult:
    candidates: tuple[SignedCandidate, ...]
    conflicts: tuple[str, ...]
    completion_status: str
    stop_reason: str | None
    rejected: tuple[tuple[str, int], ...]
    versions_scanned: int
    pages_scanned: int
    commit_bytes_downloaded: int
    scope: str

    def select(self, *, backup_id: str, record_digest: str) -> SelectedBackup:
        _require_backup_id(backup_id)
        _require_sha256(record_digest, 'selected record digest')
        if backup_id in self.conflicts:
            raise ReadbackError('CONFLICT: distinct valid signed records require security reconciliation.')
        for candidate in self.candidates:
            if (candidate.backup_id, candidate.record_digest) == (backup_id, record_digest):
                return SelectedBackup(candidate, self.completion_status)
        raise ReadbackError('Explicit selected backup is not in this discovery result.')


def _authenticated_unsupported(raw, trusted):
    """Classify only: this never admits unsupported material as a candidate.

    I1 remains the sole accepted-record parser. Within the current signature
    domain, authenticate bounded canonical bytes to distinguish a signed but
    unsupported record from unsigned garbage without executing its fields.
    """
    try:
        value = _parse_canonical_json(raw, maximum_bytes=MAX_SIGNED_COMMIT_BYTES,
                                      maximum_depth=5, name='unsupported commit')
        _require_exact_keys(value, {'envelope_contract_version', 'record', 'signature_b64'}, 'envelope')
        if value['envelope_contract_version'] != 'home-offsite-signed-commit-v1':
            return False
        record = value['record']
        if type(record) is not dict or record.get('signer_key_fingerprint') != trusted.fingerprint:
            return False
        encoded = canonical_json_bytes(record)
        if len(encoded) > MAX_CANONICAL_RECORD_BYTES:
            return False
        signature = _require_signature_b64(value['signature_b64'])[1]
        trusted.verifier().verify(signature, OFFSITE_SIGNATURE_DOMAIN + encoded)
        return True
    except (Exception, RecursionError):
        return False


def discover(*, transport, deployment, trusted_public_key, requested_revision,
             limits: ScanLimits = ScanLimits(), cancel_event=None) -> DiscoveryResult:
    checked_transport(transport, deployment, trusted_public_key, requested_revision)
    budget, groups, rejected = ScanBudget(limits), {}, Counter()
    status, reason = 'complete', None
    budget.cancel_event = cancel_event
    try:
        with restore_operation(transport, budget, requested_revision) as reader:
            for version in versions(reader, budget):
                if version.action != 'upload':
                    rejected['non_upload'] += 1
                    continue
                try:
                    object_size_limit(version.object_name)
                    if not version.object_name.endswith('/commit'):
                        continue
                    if type(version.size_bytes) is not int or not 0 < version.size_bytes <= MAX_SIGNED_COMMIT_BYTES:
                        rejected['commit_size'] += 1
                        continue
                except (OffsiteContractError, TransportBoundaryError):
                    rejected['invalid_name'] += 1
                    continue
                raw = b''
                try:
                    raw, _ = download_bytes(reader, file_id=version.file_id,
                                            object_name=version.object_name, size=version.size_bytes, budget=budget)
                    verified = verify_signed_commit(raw, trusted_public_key=trusted_public_key)
                    check_deployment(verified.commit.record, deployment)
                    record = verified.commit.record
                    if record.commit_object_name != version.object_name:
                        raise ReadbackError('Listed commit name differs from signed name.')
                except OffsiteContractError:
                    rejected['authenticated_unsupported_record' if _authenticated_unsupported(raw, trusted_public_key)
                             else 'invalid_contract'] += 1
                    continue
                except (ReadbackError, OffsiteSignatureError, RecursionError):
                    rejected['invalid_binding_or_signature'] += 1
                    continue
                key = (record.backup_id, verified.record_digest)
                if key not in groups:
                    groups[key] = [record, raw, {version.file_id}, version.file_id]
                else:
                    previous = groups[key]
                    if version.file_id < previous[3]:
                        previous[1] = raw
                        previous[3] = version.file_id
                    previous[2].add(version.file_id)
    except ScanIncomplete as error:
        status, reason = 'incomplete', str(error)
    except (TransportBoundaryError, OSError, KeyboardInterrupt, asyncio.CancelledError):
        status, reason = 'incomplete', 'provider_or_interruption'
    counts = Counter(backup_id for backup_id, _ in groups)
    candidates = tuple(sorted((SignedCandidate(record.backup_id, digest, record.backup_created_at_ms,
                                               raw, tuple(sorted(ids)))
                               for (_, digest), (record, raw, ids, _) in groups.items()),
                              key=lambda c: (-c.backup_created_at_ms, c.backup_id, c.record_digest)))
    return DiscoveryResult(candidates, tuple(sorted(k for k, n in counts.items() if n > 1)),
                           status, reason, tuple(sorted(rejected.items())), budget.versions,
                           budget.pages, budget.commit_bytes, deployment.prefix)


@dataclass(frozen=True, slots=True)
class DownloadedPair:
    artifact_path: Path
    receipt_path: Path
    backup_id: str
    record_digest: str
    commit_file_id: str
    content_status: str
    protection: ProtectionReport
    discovery_completion_status: str


def download_selected(*, selection: SelectedBackup, transport, deployment,
                      trusted_public_key, requested_revision, artifact_path, receipt_path,
                      limits: ScanLimits = ScanLimits(), _stage_observer=None, cancel_event=None,
                      _wall_clock_ms=None):
    checked_transport(transport, deployment, trusted_public_key, requested_revision)
    if type(selection) is not SelectedBackup or selection.discovery_completion_status not in ('complete', 'incomplete'):
        raise ReadbackError('Explicit discovery selection required.')
    candidate = selection.candidate
    verified = verify_signed_commit(candidate.signed_bytes, trusted_public_key=trusted_public_key)
    record = verified.commit.record
    check_deployment(record, deployment)
    if candidate.backup_id != record.backup_id or candidate.record_digest != verified.record_digest or not candidate.commit_file_ids:
        raise ReadbackError('Selection identity mismatch.')
    artifact, receipt = output_path(artifact_path), output_path(receipt_path)
    if artifact == receipt or artifact.parent != receipt.parent:
        raise ReadbackError('Pair outputs must be distinct names in one output directory.')
    budget = ScanBudget(limits, cancel_event=cancel_event)
    commit_id = min(candidate.commit_file_ids)
    stage = None
    notify = _stage_observer or (lambda stage: None)
    try:
        with restore_operation(transport, budget, requested_revision) as reader:
            raw, commit_observation = download_bytes(reader, file_id=commit_id,
                object_name=record.commit_object_name, size=len(candidate.signed_bytes), budget=budget,
                sha256=hashlib.sha256(candidate.signed_bytes).hexdigest())
            if raw != candidate.signed_bytes:
                raise ReadbackError('Selected exact commit bytes changed.')
            stage = _new_stage_directory(artifact, 'backup')
            notify('download_stage_created')
            artifact_staged, receipt_staged = stage / 'artifact', stage / 'receipt'
            artifact_observation = write_staged(artifact_staged, lambda stream: download(reader,
                file_id=record.artifact.file_id, object_name=record.artifact.object_name,
                size=record.artifact.size_bytes, sha256=record.artifact.sha256, budget=budget, target=stream))
            receipt_observation = write_staged(receipt_staged, lambda stream: download(reader,
                file_id=record.receipt.file_id, object_name=record.receipt.object_name,
                size=record.receipt.size_bytes, sha256=record.receipt.sha256, budget=budget, target=stream))
            # Timestamp the completed exact-version observations, before local
            # publication. Only tests inject a clock; CLI accepts no timestamp.
            observed_at_ms = (time.time_ns() // 1_000_000 if _wall_clock_ms is None
                              else _wall_clock_ms())
        # The worker and its SDK threads/connections have been reaped BEFORE
        # any publication. It never receives these paths or file descriptors.
        verify_staged_pair(artifact_staged, receipt_staged, record)
        protection = retention_report((artifact_observation.version, receipt_observation.version,
                                       commit_observation.version), observed_at_ms=observed_at_ms)
        notify('download_pair_verified')
        _publish_no_replace(artifact_staged, artifact)
        notify('download_artifact_published')
        _publish_no_replace(receipt_staged, receipt)
        notify('download_receipt_published')
        return DownloadedPair(artifact, receipt, record.backup_id, record.record_digest, commit_id,
                              'OFFSITE_COMMITTED_VERIFIED', protection, selection.discovery_completion_status)
    finally:
        # Worker never opens staging. A failed reap is nevertheless a hard stop:
        # preserve the marked stage for explicit inspection, do not publish.
        if stage is not None and not isinstance(sys.exc_info()[1], RestoreCleanupError):
            _cleanup_owned_stage(stage)
