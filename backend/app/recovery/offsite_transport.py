"""I2 role-isolated B2 transport. Provider observations are not backup authority.

No producer journal, discovery decision, signing, or local-pair publication lives
here. Upload inputs must be privately frozen by the later producer coordinator.
Download sinks are caller-owned staging; partial output never means success.
"""
from __future__ import annotations

import asyncio
import hashlib
import io
import os
import re
import threading
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import BinaryIO

from b2sdk.v3 import B2Api, B2HttpApiConfig, Bucket, InMemoryAccountInfo, InMemoryCache, UploadMode
from logfury.v1 import disable_trace

from .contracts import MAX_ENCRYPTED_ARTIFACT_BYTES, MAX_RECOVERY_RECEIPT_BYTES
from .offsite_contracts import (
    MAX_SIGNED_COMMIT_BYTES, OFFSITE_PREFIX, OFFSITE_PROVIDER, OFFSITE_REALM,
    OFFSITE_RETENTION_POLICY, OFFSITE_COMMIT_RECORD_CONTRACT_VERSION,
    SIGNED_COMMIT_ENVELOPE_CONTRACT_VERSION, _require_backup_id,
    _require_key_fingerprint, _require_printable_ascii, _require_sha256,
)
from .offsite_http import BoundedSdkSession, TRANSFER_CHUNK_BYTES, TransportBoundaryError


LIST_PAGE_SIZE = 100
MAX_UPLOAD_WORKERS = 2


class Role(Enum):
    UPLOADER = "uploader"
    RESTORE = "restore-verifier"


CAPABILITIES = {
    Role.UPLOADER: frozenset({"writeFiles"}),
    Role.RESTORE: frozenset({"listFiles", "readFiles", "readFileRetentions"}),
}


class DispatchEvidence(Enum):
    NOT_DISPATCHED = "not_dispatched"
    RESULT_UNKNOWN = "result_unknown"


class UploadFailure(TransportBoundaryError):
    def __init__(self, evidence: DispatchEvidence) -> None:
        self.evidence = evidence
        super().__init__(f"B2 upload did not return a usable acknowledgement: {evidence.value}.")


def _identifier(value: str) -> str:
    return _require_printable_ascii(value, "provider identifier", maximum_bytes=256)


def _listed_name(value: str, config: B2Deployment) -> str:
    # Raw provider names/cursors are not accepted backup candidates. Preserve
    # UTF-8 exactly; never normalize, decode a path, or use it as a local path.
    if type(value) is not str or not 1 <= len(value) <= 1024:
        raise TransportBoundaryError("Invalid listed name.")
    try:
        encoded = value.encode("utf-8")
    except UnicodeEncodeError:
        raise TransportBoundaryError("Invalid listed name encoding.") from None
    if len(encoded) > 1024 or any(ord(c) < 32 or ord(c) == 127 for c in value):
        raise TransportBoundaryError("Invalid listed name.")
    if not value.startswith(config.prefix):
        raise TransportBoundaryError("Provider returned a foreign namespace.")
    return value


def _size(value: int, maximum: int) -> int:
    if type(value) is not int or not 0 <= value <= maximum:
        raise TransportBoundaryError("Provider size exceeds its bound or has invalid type.")
    return value


def _file_stamp(value: os.stat_result) -> tuple[int, int, int, int, int]:
    # Reading a file may update atime, particularly on Linux. That is not a
    # mutation of the frozen input. Identity, size, mtime and ctime must agree.
    return (value.st_dev, value.st_ino, value.st_size, value.st_mtime_ns, value.st_ctime_ns)


def object_size_limit(name: str) -> int:
    if type(name) is not str or len(name) > 128 or not name.startswith(OFFSITE_PREFIX):
        raise TransportBoundaryError("Invalid D-1B object name.")
    parts = name[len(OFFSITE_PREFIX):].split("/")
    if len(parts) != 2:
        raise TransportBoundaryError("Invalid D-1B object name.")
    _require_backup_id(parts[0])
    limits = {"artifact": MAX_ENCRYPTED_ARTIFACT_BYTES,
              "receipt": MAX_RECOVERY_RECEIPT_BYTES, "commit": MAX_SIGNED_COMMIT_BYTES}
    if parts[1] not in limits:
        raise TransportBoundaryError("Invalid D-1B object suffix.")
    return limits[parts[1]]


@dataclass(frozen=True, slots=True)
class B2Deployment:
    account_id: str
    bucket_id: str
    bucket_name: str
    signer_key_fingerprint: str
    provider: str = OFFSITE_PROVIDER
    realm: str = OFFSITE_REALM
    prefix: str = OFFSITE_PREFIX
    retention_policy: str = OFFSITE_RETENTION_POLICY
    record_contract_version: str = OFFSITE_COMMIT_RECORD_CONTRACT_VERSION
    envelope_contract_version: str = SIGNED_COMMIT_ENVELOPE_CONTRACT_VERSION

    def __post_init__(self) -> None:
        for name in ("account_id", "bucket_id", "bucket_name"):
            _identifier(getattr(self, name))
        if not re.fullmatch(r"[A-Za-z0-9-]{6,63}", self.bucket_name):
            raise TransportBoundaryError("Invalid B2 bucket name.")
        _require_key_fingerprint(self.signer_key_fingerprint)
        for name, expected in (
            ("provider", OFFSITE_PROVIDER), ("realm", OFFSITE_REALM),
            ("prefix", OFFSITE_PREFIX), ("retention_policy", OFFSITE_RETENTION_POLICY),
            ("record_contract_version", OFFSITE_COMMIT_RECORD_CONTRACT_VERSION),
            ("envelope_contract_version", SIGNED_COMMIT_ENVELOPE_CONTRACT_VERSION),
        ):
            if getattr(self, name) != expected:
                raise TransportBoundaryError("Unsupported deployment contract.")


@dataclass(frozen=True, slots=True)
class B2Credentials:
    role: Role
    application_key_id: str = field(repr=False)
    application_key: str = field(repr=False)

    def __post_init__(self) -> None:
        if type(self.role) is not Role:
            raise TransportBoundaryError("Invalid credential role.")
        for value in (self.application_key_id, self.application_key):
            if type(value) is not str or not 1 <= len(value) <= 1024 or not value.isascii() or any(ord(c) < 33 or ord(c) > 126 for c in value):
                raise TransportBoundaryError("Invalid runtime credential material.")


def _validate_authorization(config: B2Deployment, role: Role, account: str, realm: str, allowed: dict) -> None:
    if account != config.account_id or realm != config.realm or type(allowed) is not dict:
        raise TransportBoundaryError("B2 authorization binding mismatch.")
    caps = allowed.get("capabilities")
    if type(caps) is not list or any(type(c) is not str for c in caps) or len(caps) != len(set(caps)) or set(caps) != CAPABILITIES[role]:
        raise TransportBoundaryError("B2 authorization capabilities mismatch.")
    if allowed.get("namePrefix") != config.prefix or allowed.get("buckets") != [{"id": config.bucket_id, "name": config.bucket_name}]:
        raise TransportBoundaryError("B2 authorization restriction mismatch.")


class _RoleAccountInfo(InMemoryAccountInfo):
    def __init__(self, config: B2Deployment, role: Role) -> None:
        super().__init__()
        self._config = config
        self._role = role

    @disable_trace
    def set_auth_data(self, **kwargs):
        # Public account-info extension point also checks SDK token renewal.
        _validate_authorization(self._config, self._role, kwargs.get("account_id"), kwargs.get("realm"), kwargs.get("allowed"))
        return super().set_auth_data(**kwargs)


@dataclass(frozen=True, slots=True)
class UploadAcknowledgement:
    file_id: str
    object_name: str
    size_bytes: int
    action: str
    # Deliberately no remote SHA-256, retention verification or commit verdict.


@dataclass(frozen=True, slots=True)
class RetentionObservation:
    mode: str
    retain_until_timestamp: int | None


@dataclass(frozen=True, slots=True)
class VersionObservation:
    file_id: str
    object_name: str
    size_bytes: int
    action: str
    upload_timestamp_ms: int | None
    retention: RetentionObservation


@dataclass(frozen=True, slots=True)
class VersionCursor:
    file_name: str
    file_id: str


@dataclass(frozen=True, slots=True)
class VersionPage:
    versions: tuple[VersionObservation, ...]
    next_cursor: VersionCursor | None


def _retention(version) -> RetentionObservation:
    retention = version.file_retention
    mode = retention.mode.value
    if mode not in (None, "governance", "compliance", "unknown"):
        raise TransportBoundaryError("Invalid retention observation.")
    until = retention.retain_until
    if until is not None:
        _size(until, (1 << 53) - 1)
    return RetentionObservation(mode or "none", until)


def _observation(version, config: B2Deployment) -> VersionObservation:
    if version.account_id != config.account_id or version.bucket_id != config.bucket_id:
        raise TransportBoundaryError("Provider returned a foreign deployment.")
    _identifier(version.id_)
    name = _listed_name(version.file_name, config)
    action = _require_printable_ascii(version.action, "provider action", maximum_bytes=32)
    uploaded = version.upload_timestamp
    if uploaded is not None:
        _size(uploaded, (1 << 53) - 1)
    return VersionObservation(
        # A bounded metadata integer does not authorize transferring these bytes.
        # _metadata/upload/download independently enforce Home object ceilings.
        version.id_, name, _size(version.size, (1 << 63) - 1),
        action, uploaded, _retention(version),
    )


class _RoleTransport:
    def __init__(self, config: B2Deployment, credentials: B2Credentials, role: Role, *, deadline=None) -> None:
        if type(config) is not B2Deployment or type(credentials) is not B2Credentials or credentials.role is not role:
            raise TransportBoundaryError("Role-specific deployment and credentials required.")
        self._config = config
        self._role = role
        self._lock = threading.Lock()
        self._account = _RoleAccountInfo(config, role)
        self._cache = InMemoryCache()
        self._http = BoundedSdkSession()
        self._http.deadline = deadline
        self._api = B2Api(
            account_info=self._account, cache=self._cache,
            api_config=B2HttpApiConfig(http_session_factory=lambda: self._http),
            max_upload_workers=MAX_UPLOAD_WORKERS, max_copy_workers=1,
            max_download_workers=1, max_download_streams_per_file=1,
            save_to_buffer_size=TRANSFER_CHUNK_BYTES,
        )
        try:
            self._api.authorize_account(credentials.application_key_id, credentials.application_key, realm=config.realm)
            self._check_scope()
            # Construct the public Bucket directly from validated authorization
            # and both cache directions. This has NO list_buckets miss path.
            self._bucket = Bucket(self._api, config.bucket_id, name=config.bucket_name)
        except Exception:
            self.close()
            raise TransportBoundaryError("B2 role authorization failed.") from None

    def _check_scope(self) -> None:
        _validate_authorization(self._config, self._role, self._account.get_account_id(), self._account.get_realm(), self._account.get_allowed())
        if self._cache.get_bucket_name_or_none_from_bucket_id(self._config.bucket_id) != self._config.bucket_name or self._cache.get_bucket_id_or_none_from_bucket_name(self._config.bucket_name) != self._config.bucket_id:
            raise TransportBoundaryError("Restricted bucket cache mapping mismatch.")

    def close(self) -> None:
        self._http.close()
        self._account.clear()
        self._cache.clear()


class B2Uploader(_RoleTransport):
    def __init__(self, config: B2Deployment, credentials: B2Credentials) -> None:
        super().__init__(config, credentials, Role.UPLOADER)

    def upload_file(self, path: Path, *, object_name: str, size_bytes: int, sha256: str) -> UploadAcknowledgement:
        """Upload coordinator-frozen bytes; an acknowledgement is not readback.

        The later producer owns immutability/exclusive staging throughout this
        call. Checks here detect accidental changes, not hostile local writers.
        After handing off to the SDK, every failure is conservatively UNKNOWN.
        """
        with self._lock:
            try:
                self._check_scope()
                _size(size_bytes, object_size_limit(object_name))
                _require_sha256(sha256, "local upload digest")
                path = Path(path)
                before = path.stat()
                if not path.is_file() or path.is_symlink() or before.st_size != size_bytes:
                    raise TransportBoundaryError("Invalid frozen upload file.")
                digest = hashlib.sha256()
                with path.open("rb") as stream:
                    remaining = size_bytes
                    while chunk := stream.read(min(TRANSFER_CHUNK_BYTES, remaining + 1)):
                        remaining -= len(chunk)
                        if remaining < 0:
                            raise TransportBoundaryError("Frozen upload size changed.")
                        digest.update(chunk)
                if remaining or digest.hexdigest() != sha256 or _file_stamp(path.stat()) != _file_stamp(before):
                    raise TransportBoundaryError("Frozen upload evidence mismatch.")
            except (Exception, KeyboardInterrupt, asyncio.CancelledError):
                raise UploadFailure(DispatchEvidence.NOT_DISPATCHED) from None
            try:
                result = self._bucket.upload_local_file(
                    str(path), object_name, content_type="application/octet-stream",
                    file_info={}, upload_mode=UploadMode.FULL,
                )
                _identifier(result.id_)
                if result.account_id != self._config.account_id or result.bucket_id != self._config.bucket_id or result.file_name != object_name or type(result.size) is not int or result.size != size_bytes or result.action != "upload" or _file_stamp(path.stat()) != _file_stamp(before):
                    raise TransportBoundaryError("Upload acknowledgement mismatch.")
                return UploadAcknowledgement(result.id_, result.file_name, result.size, result.action)
            except (Exception, KeyboardInterrupt, asyncio.CancelledError):
                raise UploadFailure(DispatchEvidence.RESULT_UNKNOWN) from None


class _BoundedSink(io.RawIOBase):
    def __init__(self, target: BinaryIO, maximum: int) -> None:
        self.target = target
        self.maximum = maximum
        self.count = 0
        self.digest = hashlib.sha256()

    def writable(self) -> bool:
        return True

    def write(self, value: bytes) -> int:
        if self.count + len(value) > self.maximum:
            raise TransportBoundaryError("Downloaded bytes exceed expected size.")
        written = self.target.write(value)
        if written != len(value):
            raise TransportBoundaryError("Incomplete staging write.")
        self.count += written
        self.digest.update(value)
        return written


@dataclass(frozen=True, slots=True)
class DownloadObservation:
    version: VersionObservation
    actual_size_bytes: int
    actual_sha256: str


class B2RestoreTransport(_RoleTransport):
    def __init__(self, config: B2Deployment, credentials: B2Credentials, *, deadline=None) -> None:
        super().__init__(config, credentials, Role.RESTORE, deadline=deadline)

    def list_version_page(self, cursor: VersionCursor | None = None) -> VersionPage:
        """One Native versions page, equivalent to recursive/non-latest listing.

        Public B2Session pagination preserves both cursors and hide/start rows;
        it does not group, select, verify signatures, or claim scan completion.
        Unrelated in-prefix names and oversized objects remain observations for
        the later bounded discovery layer to count/skip, never download grants.
        """
        with self._lock:
            try:
                self._check_scope()
                if cursor is not None:
                    if type(cursor) is not VersionCursor:
                        raise TransportBoundaryError("Invalid version cursor.")
                    _listed_name(cursor.file_name, self._config)
                    _identifier(cursor.file_id)
                raw = self._api.session.list_file_versions(
                    self._config.bucket_id, start_file_name=cursor.file_name if cursor else None,
                    start_file_id=cursor.file_id if cursor else None,
                    max_file_count=LIST_PAGE_SIZE, prefix=self._config.prefix,
                )
                rows = raw["files"]
                if type(rows) is not list or len(rows) > LIST_PAGE_SIZE:
                    raise TransportBoundaryError("Version page exceeds entry bound.")
                versions = tuple(_observation(self._api.file_version_factory.from_api_response(row), self._config) for row in rows)
                name, file_id = raw.get("nextFileName"), raw.get("nextFileId")
                if (name is None) != (file_id is None):
                    raise TransportBoundaryError("Incomplete pagination cursor.")
                next_cursor = None
                if name is not None:
                    _listed_name(name, self._config)
                    _identifier(file_id)
                    next_cursor = VersionCursor(name, file_id)
                    if next_cursor == cursor:
                        raise TransportBoundaryError("Repeated pagination cursor.")
                return VersionPage(versions, next_cursor)
            except Exception:
                raise TransportBoundaryError("B2 version page could not be read.") from None

    def _metadata(self, file_id: str, object_name: str) -> VersionObservation:
        _identifier(file_id)
        maximum = object_size_limit(object_name)
        result = _observation(self._api.get_file_info(file_id), self._config)
        if result.file_id != file_id or result.object_name != object_name or result.action != "upload":
            raise TransportBoundaryError("Exact version metadata mismatch.")
        _size(result.size_bytes, maximum)
        return result

    def get_version(self, file_id: str, *, object_name: str) -> VersionObservation:
        with self._lock:
            try:
                self._check_scope()
                return self._metadata(file_id, object_name)
            except Exception:
                raise TransportBoundaryError("B2 exact version could not be read.") from None

    def download_version(self, file_id: str, *, object_name: str, expected_size: int, sink: BinaryIO) -> DownloadObservation:
        """Write to owned staging only; caller must handle partial-output cleanup."""
        with self._lock:
            download = None
            try:
                self._check_scope()
                _size(expected_size, object_size_limit(object_name))
                version = self._metadata(file_id, object_name)
                if version.size_bytes != expected_size:
                    raise TransportBoundaryError("Download size binding mismatch.")
                self._http.download_limit = expected_size
                download = self._api.download_file_by_id(file_id)
                received = download.download_version
                if received.id_ != file_id or received.file_name != object_name or received.size != expected_size:
                    raise TransportBoundaryError("Download response binding mismatch.")
                bounded = _BoundedSink(sink, expected_size)
                download.save(bounded, allow_seeking=False)
                if bounded.count != expected_size:
                    raise TransportBoundaryError("Incomplete exact-version download.")
                return DownloadObservation(version, bounded.count, bounded.digest.hexdigest())
            except Exception:
                raise TransportBoundaryError("B2 exact download failed; staging may be partial.") from None
            finally:
                self._http.close_responses()
                self._http.download_limit = MAX_ENCRYPTED_ARTIFACT_BYTES
