"""I4 bounded observation and local publication; no producer authority.

The only provider boundary is I2's restore role. D-1A owns pair parsing and
marked staging/publication. Nothing here decrypts or opens Home SQLite.
"""
from __future__ import annotations

import hashlib
import io
import os
import time
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

from .contracts import (
    MAX_ENCRYPTED_ARTIFACT_BYTES, MAX_RECOVERY_RECEIPT_BYTES, RecoveryReceipt,
    read_bounded_file, sha256_file_bounded,
)
from .offsite_contracts import MAX_JSON_SAFE_INTEGER, _require_bounded_integer
from .offsite_crypto import TrustedEd25519PublicKey
from .offsite_journal import plain_path
from .offsite_transport import (
    B2Deployment, B2RestoreTransport, DownloadObservation, LIST_PAGE_SIZE,
    VersionCursor, VersionObservation, VersionPage, object_size_limit,
)
from .permissions import restrict_private_path
from .offsite_supervisor import RestoreSource, RestoreStopped
from .revision import verify_runtime_repository_checkout
from .service import _cleanup_owned_stage, _new_stage_directory, _publish_no_replace


class ReadbackError(ValueError):
    """Selected content/binding is invalid; never silently select another backup."""


class ScanIncomplete(RuntimeError):
    """A finite scan or download stopped without proving its scoped completion."""


@dataclass(frozen=True, slots=True)
class ScanLimits:
    max_versions: int = 100_000
    max_commit_bytes: int = 128 * 1024 * 1024
    max_pages: int = 10_000
    max_seconds: int = 3600
    # Reconciliation may read duplicate artifacts. This additional finite budget
    # prevents version-count bounds from permitting 100,000 full-size downloads.
    max_download_bytes: int = 2 * MAX_ENCRYPTED_ARTIFACT_BYTES + 128 * 1024 * 1024

    def __post_init__(self):
        for name, ceiling in (
            ('max_versions', 100_000), ('max_commit_bytes', 128 * 1024 * 1024),
            ('max_pages', 100_000), ('max_seconds', 86400),
            ('max_download_bytes', 2 * MAX_ENCRYPTED_ARTIFACT_BYTES + 128 * 1024 * 1024),
        ):
            _require_bounded_integer(getattr(self, name), name, maximum=ceiling)
            if getattr(self, name) == 0:
                raise ValueError('Scan budgets must be positive and finite.')


class ScanBudget:
    def __init__(self, limits: ScanLimits, *, clock=time.monotonic, cancel_event=None):
        if type(limits) is not ScanLimits:
            raise TypeError('Explicit finite scan limits required.')
        self.limits, self.clock, self.started = limits, clock, clock()
        self.deadline = self.started + limits.max_seconds
        self.cancel_event = cancel_event
        self.versions = self.pages = self.commit_bytes = self.download_bytes = 0

    def check_time(self):
        if self.cancel_event is not None and self.cancel_event.is_set():
            raise ScanIncomplete('cancelled')
        if self.clock() >= self.deadline:
            raise ScanIncomplete('time_budget')

    def reserve_download(self, size: int, *, commit: bool):
        self.check_time()
        if self.download_bytes + size > self.limits.max_download_bytes:
            raise ScanIncomplete('download_byte_budget')
        if commit and self.commit_bytes + size > self.limits.max_commit_bytes:
            raise ScanIncomplete('commit_byte_budget')

    def charge(self, size: int, *, commit: bool):
        self.reserve_download(size, commit=commit)
        self.download_bytes += size
        if commit:
            self.commit_bytes += size


def checked_transport(transport, deployment, trusted, requested_revision):
    if (type(deployment) is not B2Deployment or
            type(trusted) is not TrustedEd25519PublicKey or
            deployment.signer_key_fingerprint != trusted.fingerprint or
            not isinstance(transport, RestoreSource) or transport._config != deployment):
        raise ReadbackError('Independent restore transport/deployment/trust binding mismatch.')
    return verify_runtime_repository_checkout(requested_revision=requested_revision)


@contextmanager
def restore_operation(source, budget, revision):
    try:
        with source.operation(budget, revision) as transport:
            yield transport
    except RestoreStopped as error:
        # Deadline/cancellation is reported after confirmed process reaping.
        budget.check_time()
        raise ScanIncomplete(str(error)) from None


def check_deployment(record, deployment):
    for name in ('provider', 'realm', 'account_id', 'bucket_id', 'bucket_name',
                 'prefix', 'signer_key_fingerprint', 'retention_policy'):
        if getattr(record, name) != getattr(deployment, name):
            raise ReadbackError('Signed deployment binding mismatch.')


def versions(transport: B2RestoreTransport, budget: ScanBudget):
    """Exhaust I2's prefix listing, retaining both cursor fields and all rows.

    Exact-name reconciliation filters this iterator; it cannot claim whole-
    bucket scope, nor assume an empty query rules out a late upload completion.
    """
    cursor, seen = None, set()
    while True:
        budget.check_time()
        if budget.pages >= budget.limits.max_pages:
            raise ScanIncomplete('page_budget')
        page = transport.list_version_page(cursor)
        budget.pages += 1
        budget.check_time()
        if type(page) is not VersionPage or len(page.versions) > LIST_PAGE_SIZE:
            raise ScanIncomplete('invalid_page')
        for version in page.versions:
            budget.check_time()
            if budget.versions >= budget.limits.max_versions:
                raise ScanIncomplete('version_budget')
            budget.versions += 1
            if type(version) is not VersionObservation:
                raise ScanIncomplete('invalid_version_observation')
            yield version
        cursor = page.next_cursor
        if cursor is None:
            return
        if type(cursor) is not VersionCursor or cursor in seen:
            raise ScanIncomplete('repeated_cursor')
        seen.add(cursor)


class _HashingSink(io.RawIOBase):
    def __init__(self, target, expected_size, budget, commit):
        self.target, self.maximum = target, expected_size
        self.budget, self.commit = budget, commit
        self.count, self.digest = 0, hashlib.sha256()

    def writable(self):
        return True

    def write(self, raw):
        if self.count + len(raw) > self.maximum:
            raise ReadbackError('Actual download exceeds selected size.')
        self.budget.charge(len(raw), commit=self.commit)
        if self.target is not None and self.target.write(raw) != len(raw):
            raise OSError('Incomplete local staging write.')
        self.count += len(raw)
        self.digest.update(raw)
        return len(raw)


def check_metadata(version, file_id, object_name, size):
    # I2 has already checked bucket/account against its fixed deployment; those
    # fields are intentionally not duplicated in VersionObservation.
    if (type(version) is not VersionObservation or version.file_id != file_id or
            version.object_name != object_name or version.action != 'upload' or
            type(version.size_bytes) is not int or version.size_bytes != size):
        raise ReadbackError('Exact version metadata mismatch.')


def download(transport, *, file_id, object_name, size, budget, target=None, sha256=None):
    _require_bounded_integer(size, 'download size', maximum=object_size_limit(object_name))
    commit = object_name.endswith('/commit')
    budget.reserve_download(size, commit=commit)
    metadata = transport.get_version(file_id, object_name=object_name)
    budget.check_time()
    check_metadata(metadata, file_id, object_name, size)
    sink = _HashingSink(target, size, budget, commit)
    observation = transport.download_version(file_id, object_name=object_name,
                                             expected_size=size, sink=sink)
    budget.check_time()
    if type(observation) is not DownloadObservation:
        raise ReadbackError('Missing complete download observation.')
    check_metadata(observation.version, file_id, object_name, size)
    digest = sink.digest.hexdigest()
    if sink.count < size:
        raise ScanIncomplete('incomplete_download')
    if (type(observation.actual_size_bytes) is not int or
            observation.actual_size_bytes != sink.count or observation.actual_sha256 != digest or
            (sha256 is not None and sha256 != digest)):
        raise ReadbackError('Actual downloaded bytes do not match the selected binding.')
    return observation


def download_bytes(transport, *, file_id, object_name, size, budget, sha256=None):
    if size > MAX_RECOVERY_RECEIPT_BYTES:
        raise ReadbackError('Only bounded receipt/commit bytes may be buffered.')
    buffer = io.BytesIO()
    observation = download(transport, file_id=file_id, object_name=object_name,
                           size=size, budget=budget, target=buffer, sha256=sha256)
    return buffer.getvalue(), observation


def validate_receipt(raw, record):
    receipt = RecoveryReceipt.parse(raw)
    if (receipt.backup_id != record.backup_id or receipt.created_at_ms != record.backup_created_at_ms or
            receipt.repository_revision != record.repository_revision or
            receipt.encrypted_size_bytes != record.artifact.size_bytes or
            receipt.encrypted_sha256 != record.artifact.sha256 or
            len(raw) != record.receipt.size_bytes or hashlib.sha256(raw).hexdigest() != record.receipt.sha256):
        raise ReadbackError('Original receipt/pair/signed record binding mismatch.')
    return receipt


DAY_MS = 86400 * 1000


@dataclass(frozen=True, slots=True)
class RetentionCheck:
    file_id: str
    mode: str
    upload_timestamp_ms: int | None
    retain_until_ms: int | None
    observed_at_ms: int
    status: str


@dataclass(frozen=True, slots=True)
class ProtectionReport:
    versions: tuple[RetentionCheck, ...]
    status: str
    protected_until_ms: int | None


def retention_report(observations, *, observed_at_ms):
    _require_bounded_integer(observed_at_ms, 'observation time', maximum=MAX_JSON_SAFE_INTEGER)
    checks = []
    for version in observations:
        mode, until, uploaded = version.retention.mode, version.retention.retain_until_timestamp, version.upload_timestamp_ms
        valid_time = lambda v: type(v) is int and 0 <= v <= MAX_JSON_SAFE_INTEGER
        if mode == 'unknown' or (mode == 'governance' and (not valid_time(until) or not valid_time(uploaded))):
            status = 'UNAVAILABLE'
        elif mode != 'governance':
            status = 'POLICY_NOT_MET'
        elif until <= observed_at_ms:
            status = 'EXPIRED'
        elif uploaded > observed_at_ms or until - uploaded < 30 * DAY_MS or until - observed_at_ms < 29 * DAY_MS:
            status = 'POLICY_NOT_MET'
        else:
            status = 'POLICY_MET'
        checks.append(RetentionCheck(version.file_id, mode, uploaded, until, observed_at_ms, status))
    if len(checks) != 3:
        raise ReadbackError('Protection requires three independent version observations.')
    statuses = {c.status for c in checks}
    status = next(s for s in ('UNAVAILABLE', 'POLICY_NOT_MET', 'EXPIRED', 'POLICY_MET') if s in statuses)
    horizon = min(c.retain_until_ms for c in checks) if all(c.mode == 'governance' and type(c.retain_until_ms) is int for c in checks) else None
    return ProtectionReport(tuple(checks), status, horizon)


def output_path(path):
    path = plain_path(Path(path))
    if any((p / '.git').exists() for p in (path, *path.parents)):
        raise ReadbackError('Readback outputs must be outside Git checkouts.')
    if os.path.lexists(path):
        raise FileExistsError('Readback output exists; overwrite is forbidden.')
    return path


def write_staged(path, writer):
    with path.open('xb') as stream:
        restrict_private_path(path, directory=False)
        result = writer(stream)
        stream.flush()
        os.fsync(stream.fileno())
    return result


def publish_evidence(path, raw, *, observer=None):
    target = output_path(path)
    # Reuse the existing D-1A backup marker/cleanup contract for a download
    # output. A lingering marker always requires explicit inspection.
    stage = _new_stage_directory(target, 'backup')
    try:
        staged = stage / 'evidence.json'
        def write(stream):
            if stream.write(raw) != len(raw):
                raise OSError('Incomplete evidence write.')
        write_staged(staged, write)
        if observer:
            observer('evidence_staged')
        _publish_no_replace(staged, target)
        if observer:
            observer('evidence_published')
    finally:
        _cleanup_owned_stage(stage)


def verify_staged_pair(artifact, receipt, record):
    raw = read_bounded_file(receipt, maximum_bytes=MAX_RECOVERY_RECEIPT_BYTES, name='downloaded receipt')
    parsed = validate_receipt(raw, record)
    size, digest = sha256_file_bounded(artifact, maximum_bytes=MAX_ENCRYPTED_ARTIFACT_BYTES, name='downloaded ciphertext')
    if (size, digest) != (parsed.encrypted_size_bytes, parsed.encrypted_sha256):
        raise ReadbackError('Staged ciphertext/receipt mismatch.')
    return parsed
