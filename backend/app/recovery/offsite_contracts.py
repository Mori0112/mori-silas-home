from __future__ import annotations

import base64
import binascii
import hashlib
import json
import uuid
from dataclasses import dataclass
from typing import Mapping

from .contracts import (
    MAX_ENCRYPTED_ARTIFACT_BYTES,
    MAX_RECOVERY_RECEIPT_BYTES,
    RECOVERY_RECEIPT_CONTRACT_VERSION,
    canonical_json_bytes,
)


SIGNED_COMMIT_ENVELOPE_CONTRACT_VERSION = "home-offsite-signed-commit-v1"
OFFSITE_COMMIT_RECORD_CONTRACT_VERSION = "home-offsite-commit-record-v1"
OFFSITE_PROVIDER = "backblaze-b2-native"
OFFSITE_REALM = "production"
OFFSITE_PREFIX = "home-recovery-b2-v1/"
OFFSITE_RETENTION_POLICY = "home-b2-governance-30d-v1"
OFFSITE_SIGNATURE_SCHEME = "ed25519-rfc8032-v1"
OFFSITE_SIGNATURE_DOMAIN = b"home-offsite-signed-commit-v1\n"
MAX_SIGNED_COMMIT_BYTES = 16_384
MAX_CANONICAL_RECORD_BYTES = 8_192
MAX_RECORD_DEPTH = 4
MAX_PROVIDER_IDENTIFIER_BYTES = 256
MAX_DERIVED_OBJECT_NAME_BYTES = 128
MAX_JSON_SAFE_INTEGER = (1 << 53) - 1


class OffsiteContractError(ValueError):
    """Raised when D-1B signed material violates the frozen wire contract."""


def _reject_constant(value: str) -> None:
    raise OffsiteContractError(f"Unsupported JSON constant: {value}")


def _reject_float(value: str) -> None:
    raise OffsiteContractError(f"Floating-point JSON value is unsupported: {value}")


def _unique_object(pairs: list[tuple[str, object]]) -> dict[str, object]:
    value: dict[str, object] = {}
    for key, item in pairs:
        if key in value:
            raise OffsiteContractError("D-1B JSON contains a duplicate key.")
        value[key] = item
    return value


def _depth_exceeds(value: object, maximum: int) -> bool:
    stack = [(value, 1)]
    while stack:
        current, depth = stack.pop()
        if depth > maximum:
            return True
        if type(current) is dict:
            stack.extend((item, depth + 1) for item in current.values())
        elif type(current) is list:
            stack.extend((item, depth + 1) for item in current)
    return False


def _parse_canonical_json(
    raw: bytes,
    *,
    maximum_bytes: int,
    maximum_depth: int,
    name: str,
) -> object:
    if type(raw) is not bytes or not raw or len(raw) > maximum_bytes:
        raise OffsiteContractError(f"{name} violates its encoded-size bound.")
    try:
        value = json.loads(
            raw.decode("utf-8"),
            object_pairs_hook=_unique_object,
            parse_constant=_reject_constant,
            parse_float=_reject_float,
        )
    except (UnicodeDecodeError, json.JSONDecodeError, TypeError, ValueError) as error:
        if isinstance(error, OffsiteContractError):
            raise
        raise OffsiteContractError(f"{name} is malformed.") from error
    if _depth_exceeds(value, maximum_depth):
        raise OffsiteContractError(f"{name} is too deeply nested.")
    try:
        canonical = canonical_json_bytes(value)
    except UnicodeEncodeError as error:
        raise OffsiteContractError(f"{name} contains invalid Unicode.") from error
    if canonical != raw:
        raise OffsiteContractError(f"{name} is not canonically encoded.")
    return value


def _require_mapping(value: object, name: str) -> dict[str, object]:
    if type(value) is not dict or any(type(key) is not str for key in value):
        raise OffsiteContractError(f"{name} must be a JSON object.")
    return value


def _require_exact_keys(
    value: Mapping[str, object], expected: set[str], name: str
) -> None:
    if set(value) != expected:
        raise OffsiteContractError(f"{name} has an unexpected field set.")


def _require_exact_text(value: object, expected: str, name: str) -> str:
    if type(value) is not str or value != expected:
        raise OffsiteContractError(f"{name} has an unsupported value.")
    return value


def _require_printable_ascii(
    value: object, name: str, *, maximum_bytes: int
) -> str:
    if type(value) is not str or not value:
        raise OffsiteContractError(f"{name} is invalid.")
    try:
        encoded = value.encode("ascii")
    except UnicodeEncodeError as error:
        raise OffsiteContractError(f"{name} must be printable ASCII.") from error
    if len(encoded) > maximum_bytes or any(byte < 0x20 or byte > 0x7E for byte in encoded):
        raise OffsiteContractError(f"{name} must be bounded printable ASCII.")
    return value


def _require_bounded_integer(value: object, name: str, *, maximum: int) -> int:
    if type(value) is not int or value < 0 or value > maximum:
        raise OffsiteContractError(f"{name} is outside its allowed integer range.")
    return value


def _require_sha256(value: object, name: str) -> str:
    digest = _require_printable_ascii(value, name, maximum_bytes=64)
    if len(digest) != 64 or any(character not in "0123456789abcdef" for character in digest):
        raise OffsiteContractError(f"{name} is not a lowercase SHA-256 digest.")
    return digest


def _require_revision(value: object, name: str) -> str:
    revision = _require_printable_ascii(value, name, maximum_bytes=40)
    if len(revision) != 40 or any(
        character not in "0123456789abcdef" for character in revision
    ):
        raise OffsiteContractError(f"{name} is not a lowercase full commit SHA.")
    return revision


def _require_backup_id(value: object) -> str:
    backup_id = _require_printable_ascii(value, "backup_id", maximum_bytes=36)
    try:
        parsed = uuid.UUID(backup_id)
    except ValueError as error:
        raise OffsiteContractError("backup_id is not a UUID.") from error
    if parsed.version != 4 or str(parsed) != backup_id:
        raise OffsiteContractError("backup_id is not a canonical UUIDv4.")
    return backup_id


def _require_key_fingerprint(value: object) -> str:
    fingerprint = _require_printable_ascii(
        value, "signer_key_fingerprint", maximum_bytes=71
    )
    if not fingerprint.startswith("sha256:"):
        raise OffsiteContractError("signer_key_fingerprint has an unsupported scheme.")
    _require_sha256(fingerprint.removeprefix("sha256:"), "signer key digest")
    return fingerprint


def _derived_object_name(backup_id: str, suffix: str) -> str:
    value = f"{OFFSITE_PREFIX}{backup_id}/{suffix}"
    if len(value.encode("ascii")) > MAX_DERIVED_OBJECT_NAME_BYTES:
        raise OffsiteContractError("Derived object name exceeds its size bound.")
    return value


@dataclass(frozen=True, slots=True)
class OffsiteObjectVersion:
    object_name: str
    file_id: str
    size_bytes: int
    sha256: str

    def as_value(self) -> dict[str, object]:
        return {
            "file_id": self.file_id,
            "object_name": self.object_name,
            "sha256": self.sha256,
            "size_bytes": self.size_bytes,
        }

    @classmethod
    def parse(
        cls,
        value: object,
        *,
        name: str,
        maximum_size: int,
    ) -> OffsiteObjectVersion:
        mapping = _require_mapping(value, name)
        _require_exact_keys(
            mapping, {"object_name", "file_id", "size_bytes", "sha256"}, name
        )
        return cls(
            object_name=_require_printable_ascii(
                mapping["object_name"],
                f"{name} object_name",
                maximum_bytes=MAX_DERIVED_OBJECT_NAME_BYTES,
            ),
            file_id=_require_printable_ascii(
                mapping["file_id"],
                f"{name} file_id",
                maximum_bytes=MAX_PROVIDER_IDENTIFIER_BYTES,
            ),
            size_bytes=_require_bounded_integer(
                mapping["size_bytes"], f"{name} size_bytes", maximum=maximum_size
            ),
            sha256=_require_sha256(mapping["sha256"], f"{name} sha256"),
        )


@dataclass(frozen=True, slots=True)
class OffsiteCommitRecord:
    backup_id: str
    backup_created_at_ms: int
    repository_revision: str
    publisher_repository_revision: str
    account_id: str
    bucket_id: str
    bucket_name: str
    commit_object_name: str
    artifact: OffsiteObjectVersion
    receipt: OffsiteObjectVersion
    signer_key_fingerprint: str
    contract_version: str = OFFSITE_COMMIT_RECORD_CONTRACT_VERSION
    receipt_contract_version: str = RECOVERY_RECEIPT_CONTRACT_VERSION
    provider: str = OFFSITE_PROVIDER
    realm: str = OFFSITE_REALM
    prefix: str = OFFSITE_PREFIX
    retention_policy: str = OFFSITE_RETENTION_POLICY
    signature_scheme: str = OFFSITE_SIGNATURE_SCHEME

    def __post_init__(self) -> None:
        _require_exact_text(
            self.contract_version,
            OFFSITE_COMMIT_RECORD_CONTRACT_VERSION,
            "record contract_version",
        )
        backup_id = _require_backup_id(self.backup_id)
        _require_bounded_integer(
            self.backup_created_at_ms,
            "backup_created_at_ms",
            maximum=MAX_JSON_SAFE_INTEGER,
        )
        _require_revision(self.repository_revision, "repository_revision")
        _require_revision(
            self.publisher_repository_revision, "publisher_repository_revision"
        )
        _require_exact_text(
            self.receipt_contract_version,
            RECOVERY_RECEIPT_CONTRACT_VERSION,
            "receipt_contract_version",
        )
        _require_exact_text(self.provider, OFFSITE_PROVIDER, "provider")
        _require_exact_text(self.realm, OFFSITE_REALM, "realm")
        for name, value in (
            ("account_id", self.account_id),
            ("bucket_id", self.bucket_id),
            ("bucket_name", self.bucket_name),
        ):
            _require_printable_ascii(
                value, name, maximum_bytes=MAX_PROVIDER_IDENTIFIER_BYTES
            )
        _require_exact_text(self.prefix, OFFSITE_PREFIX, "prefix")
        _require_exact_text(
            self.retention_policy, OFFSITE_RETENTION_POLICY, "retention_policy"
        )
        _require_exact_text(
            self.signature_scheme, OFFSITE_SIGNATURE_SCHEME, "signature_scheme"
        )
        _require_key_fingerprint(self.signer_key_fingerprint)
        if type(self.artifact) is not OffsiteObjectVersion:
            raise OffsiteContractError("artifact must be a validated object version.")
        if type(self.receipt) is not OffsiteObjectVersion:
            raise OffsiteContractError("receipt must be a validated object version.")
        _require_bounded_integer(
            self.artifact.size_bytes,
            "artifact size_bytes",
            maximum=MAX_ENCRYPTED_ARTIFACT_BYTES,
        )
        _require_bounded_integer(
            self.receipt.size_bytes,
            "receipt size_bytes",
            maximum=MAX_RECOVERY_RECEIPT_BYTES,
        )
        _require_sha256(self.artifact.sha256, "artifact sha256")
        _require_sha256(self.receipt.sha256, "receipt sha256")
        _require_printable_ascii(
            self.artifact.file_id,
            "artifact file_id",
            maximum_bytes=MAX_PROVIDER_IDENTIFIER_BYTES,
        )
        _require_printable_ascii(
            self.receipt.file_id,
            "receipt file_id",
            maximum_bytes=MAX_PROVIDER_IDENTIFIER_BYTES,
        )
        expected_names = {
            "commit": _derived_object_name(backup_id, "commit"),
            "artifact": _derived_object_name(backup_id, "artifact"),
            "receipt": _derived_object_name(backup_id, "receipt"),
        }
        if self.commit_object_name != expected_names["commit"]:
            raise OffsiteContractError("commit_object_name is not derived from backup_id.")
        if self.artifact.object_name != expected_names["artifact"]:
            raise OffsiteContractError("artifact object_name is not derived from backup_id.")
        if self.receipt.object_name != expected_names["receipt"]:
            raise OffsiteContractError("receipt object_name is not derived from backup_id.")
        if len(self.to_bytes()) > MAX_CANONICAL_RECORD_BYTES:
            raise OffsiteContractError("Canonical offsite record exceeds its size bound.")

    def as_value(self) -> dict[str, object]:
        return {
            "account_id": self.account_id,
            "artifact": self.artifact.as_value(),
            "backup_created_at_ms": self.backup_created_at_ms,
            "backup_id": self.backup_id,
            "bucket_id": self.bucket_id,
            "bucket_name": self.bucket_name,
            "commit_object_name": self.commit_object_name,
            "contract_version": self.contract_version,
            "prefix": self.prefix,
            "provider": self.provider,
            "publisher_repository_revision": self.publisher_repository_revision,
            "realm": self.realm,
            "receipt": self.receipt.as_value(),
            "receipt_contract_version": self.receipt_contract_version,
            "repository_revision": self.repository_revision,
            "retention_policy": self.retention_policy,
            "signature_scheme": self.signature_scheme,
            "signer_key_fingerprint": self.signer_key_fingerprint,
        }

    def to_bytes(self) -> bytes:
        return canonical_json_bytes(self.as_value())

    @property
    def record_digest(self) -> str:
        return hashlib.sha256(self.to_bytes()).hexdigest()

    @classmethod
    def parse(cls, raw: bytes) -> OffsiteCommitRecord:
        value = _parse_canonical_json(
            raw,
            maximum_bytes=MAX_CANONICAL_RECORD_BYTES,
            maximum_depth=MAX_RECORD_DEPTH,
            name="offsite commit record",
        )
        return cls.from_value(value)

    @classmethod
    def from_value(cls, value: object) -> OffsiteCommitRecord:
        mapping = _require_mapping(value, "offsite commit record")
        if _depth_exceeds(mapping, MAX_RECORD_DEPTH):
            raise OffsiteContractError("offsite commit record is too deeply nested.")
        if len(canonical_json_bytes(mapping)) > MAX_CANONICAL_RECORD_BYTES:
            raise OffsiteContractError("Canonical offsite record exceeds its size bound.")
        _require_exact_keys(
            mapping,
            {
                "contract_version",
                "backup_id",
                "backup_created_at_ms",
                "repository_revision",
                "publisher_repository_revision",
                "receipt_contract_version",
                "provider",
                "realm",
                "account_id",
                "bucket_id",
                "bucket_name",
                "prefix",
                "commit_object_name",
                "artifact",
                "receipt",
                "retention_policy",
                "signature_scheme",
                "signer_key_fingerprint",
            },
            "offsite commit record",
        )
        return cls(
            contract_version=mapping["contract_version"],  # type: ignore[arg-type]
            backup_id=mapping["backup_id"],  # type: ignore[arg-type]
            backup_created_at_ms=mapping["backup_created_at_ms"],  # type: ignore[arg-type]
            repository_revision=mapping["repository_revision"],  # type: ignore[arg-type]
            publisher_repository_revision=mapping["publisher_repository_revision"],  # type: ignore[arg-type]
            receipt_contract_version=mapping["receipt_contract_version"],  # type: ignore[arg-type]
            provider=mapping["provider"],  # type: ignore[arg-type]
            realm=mapping["realm"],  # type: ignore[arg-type]
            account_id=mapping["account_id"],  # type: ignore[arg-type]
            bucket_id=mapping["bucket_id"],  # type: ignore[arg-type]
            bucket_name=mapping["bucket_name"],  # type: ignore[arg-type]
            prefix=mapping["prefix"],  # type: ignore[arg-type]
            commit_object_name=mapping["commit_object_name"],  # type: ignore[arg-type]
            artifact=OffsiteObjectVersion.parse(
                mapping["artifact"],
                name="artifact",
                maximum_size=MAX_ENCRYPTED_ARTIFACT_BYTES,
            ),
            receipt=OffsiteObjectVersion.parse(
                mapping["receipt"],
                name="receipt",
                maximum_size=MAX_RECOVERY_RECEIPT_BYTES,
            ),
            retention_policy=mapping["retention_policy"],  # type: ignore[arg-type]
            signature_scheme=mapping["signature_scheme"],  # type: ignore[arg-type]
            signer_key_fingerprint=mapping["signer_key_fingerprint"],  # type: ignore[arg-type]
        )


def canonical_signing_payload(record: OffsiteCommitRecord) -> bytes:
    if type(record) is not OffsiteCommitRecord:
        raise OffsiteContractError("Signing payload requires an offsite commit record.")
    return OFFSITE_SIGNATURE_DOMAIN + record.to_bytes()


def _require_signature_b64(value: object) -> tuple[str, bytes]:
    encoded = _require_printable_ascii(value, "signature_b64", maximum_bytes=88)
    try:
        signature = base64.b64decode(encoded, validate=True)
    except (binascii.Error, ValueError) as error:
        raise OffsiteContractError("signature_b64 is not canonical base64.") from error
    if len(signature) != 64 or base64.b64encode(signature).decode("ascii") != encoded:
        raise OffsiteContractError("signature_b64 is not a canonical 64-byte signature.")
    return encoded, signature


@dataclass(frozen=True, slots=True)
class SignedOffsiteCommit:
    record: OffsiteCommitRecord
    signature_b64: str
    envelope_contract_version: str = SIGNED_COMMIT_ENVELOPE_CONTRACT_VERSION

    def __post_init__(self) -> None:
        _require_exact_text(
            self.envelope_contract_version,
            SIGNED_COMMIT_ENVELOPE_CONTRACT_VERSION,
            "envelope_contract_version",
        )
        if type(self.record) is not OffsiteCommitRecord:
            raise OffsiteContractError("Signed commit record is invalid.")
        _require_signature_b64(self.signature_b64)
        if len(self.to_bytes()) > MAX_SIGNED_COMMIT_BYTES:
            raise OffsiteContractError("Signed commit exceeds its encoded-size bound.")

    @property
    def signature(self) -> bytes:
        return _require_signature_b64(self.signature_b64)[1]

    def as_value(self) -> dict[str, object]:
        return {
            "envelope_contract_version": self.envelope_contract_version,
            "record": self.record.as_value(),
            "signature_b64": self.signature_b64,
        }

    def to_bytes(self) -> bytes:
        return canonical_json_bytes(self.as_value())

    @classmethod
    def parse(cls, raw: bytes) -> SignedOffsiteCommit:
        value = _require_mapping(
            _parse_canonical_json(
                raw,
                maximum_bytes=MAX_SIGNED_COMMIT_BYTES,
                maximum_depth=MAX_RECORD_DEPTH + 1,
                name="signed offsite commit",
            ),
            "signed offsite commit",
        )
        _require_exact_keys(
            value,
            {"envelope_contract_version", "record", "signature_b64"},
            "signed offsite commit",
        )
        return cls(
            envelope_contract_version=value["envelope_contract_version"],  # type: ignore[arg-type]
            record=OffsiteCommitRecord.from_value(value["record"]),
            signature_b64=value["signature_b64"],  # type: ignore[arg-type]
        )
