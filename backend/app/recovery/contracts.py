from __future__ import annotations

import hashlib
import json
import uuid
from dataclasses import dataclass
from typing import Mapping, Sequence


RECOVERY_ENVELOPE_CONTRACT_VERSION = "mori-silas-home-recovery-envelope-v1"
PRIVATE_MANIFEST_CONTRACT_VERSION = "mori-silas-home-private-recovery-manifest-v13"
RECOVERY_SET_CONTRACT_VERSION = "mori-silas-home-authoritative-recovery-set-v13"
RECOVERY_RECEIPT_CONTRACT_VERSION = "mori-silas-home-recovery-receipt-v1"
RECOVERY_TOOL_LOCK_CONTRACT_VERSION = "mori-silas-home-recovery-tools-lock-v1"
RECOVERY_TOOL_VERIFICATION_CONTRACT_VERSION = "mori-silas-home-age-tool-verification-v1"
RECOVERY_STAGING_CONTRACT_VERSION = "mori-silas-home-recovery-staging-v1"
AGE_ENCRYPTION_CONTRACT_VERSION = "age-cli-encryption-v1"
AGE_RECIPIENT_PROFILE = "native-public-recipient-v1"
AGE_TOOL_VERSION = "1.3.2"
DATABASE_MEMBER_NAME = "home.sqlite3"
MANIFEST_MEMBER_NAME = "manifest.json"
MAX_PRIVATE_MANIFEST_BYTES = 65_536
MAX_RECOVERY_RECEIPT_BYTES = 16_384
MAX_DATABASE_BYTES = 8 * 1024 * 1024 * 1024
# The envelope is ZIP_STORED and contains exactly the database and manifest.
# One MiB is a conservative bound for ZIP/ZIP64 framing around those members.
MAX_RECOVERY_ENVELOPE_BYTES = (
    MAX_DATABASE_BYTES + MAX_PRIVATE_MANIFEST_BYTES + 1024 * 1024
)
# age framing is bounded independently from the plaintext envelope. This margin
# is deliberately much larger than age's chunk/tag and recipient stanza overhead.
MAX_ENCRYPTED_ARTIFACT_BYTES = MAX_RECOVERY_ENVELOPE_BYTES + 32 * 1024 * 1024
MAX_CONTRACT_DEPTH = 8

RECOVERY_CLASS_NAMES = (
    "home_sessions",
    "home_messages",
    "home_session_settings",
    "home_turns",
    "whole_mind_subjects",
    "whole_mind_raw_evidence",
    "whole_mind_validity_events",
    "whole_mind_admission_epochs",
    "whole_mind_admission_obligations",
    "whole_mind_source_lineage",
    "whole_mind_dependency_manifests",
    "whole_mind_dependency_edges",
    "whole_mind_dependency_obligations",
    "whole_mind_dependency_revalidations",
    "whole_mind_cause_receipts",
    "whole_mind_cause_revocations",
    "whole_mind_budget_events",
    "whole_mind_budget_projections",
    "whole_mind_scene_events",
    "whole_mind_scenes",
    "whole_mind_scene_attempts",
    "whole_mind_scene_inputs",
    "whole_mind_subjective_commits",
    "whole_mind_decisions",
    "whole_mind_decision_uses",
    "whole_mind_decision_scope_events",
    "whole_mind_intents",
    "whole_mind_actions",
    "whole_mind_outbox_events",
    "whole_mind_action_outcomes",
    "whole_mind_capability_scope_events",
    "whole_mind_pending_scope_effects",
    "whole_mind_provisional_constraints",
    "whole_mind_constraint_resolutions",
    "whole_mind_memory_versions",
    "whole_mind_memory_heads",
    "whole_mind_memory_candidates",
    "whole_mind_memory_candidate_events",
    "whole_mind_memory_candidate_heads",
    "whole_mind_memory_uses",
    "home_reply_acceptances",
    "whole_mind_reply_bindings",
    "whole_mind_formation_materials",
    "whole_mind_formation_work",
    "whole_mind_formation_pages",
    "whole_mind_formation_opportunities",
    "whole_mind_formation_coverage",
    "whole_mind_formation_results",
    "whole_mind_formation_uses",
    "whole_mind_recall_requests",
    "whole_mind_recall_events",
    "home_history_revision",
    "whole_mind_context_revision",
    "whole_mind_context_calls",
    "whole_mind_context_uses",
    "whole_mind_context_checks",
    "whole_mind_context_check_edges",
    "whole_mind_context_rechecks",
    "home_recent_changes",
    "whole_mind_recent_coverage",
    "whole_mind_recent_edges",
    "whole_mind_recent_pending_coverage",
    "whole_mind_recent_owner_coverage",
    "whole_mind_recent_restrictions",
    "whole_mind_recent_walk",
    "whole_mind_recent_closed",
    "whole_mind_recent_basis_changes",
)


class RecoveryContractError(ValueError):
    """Raised when recovery material violates a frozen contract."""


@dataclass(frozen=True, slots=True)
class RecoveryStagingMarker:
    operation: str
    target_fingerprint: str
    operation_id: str

    def to_bytes(self) -> bytes:
        return canonical_json_bytes(
            {
                "contract_version": RECOVERY_STAGING_CONTRACT_VERSION,
                "operation": self.operation,
                "operation_id": self.operation_id,
                "target_fingerprint": self.target_fingerprint,
            }
        )

    @classmethod
    def create(
        cls,
        *,
        operation: str,
        target_fingerprint: str,
        operation_id: str,
    ) -> RecoveryStagingMarker:
        if operation not in ("backup", "restore"):
            raise RecoveryContractError("Recovery staging operation is invalid.")
        target_fingerprint = _require_sha256(
            target_fingerprint, "staging target fingerprint"
        )
        operation_id = _require_backup_id(operation_id)
        return cls(operation, target_fingerprint, operation_id)

    @classmethod
    def parse(cls, raw: bytes) -> RecoveryStagingMarker:
        value = _require_mapping(
            _parse_canonical_json(raw, maximum_bytes=4_096),
            "recovery staging marker",
        )
        _require_exact_keys(
            value,
            {
                "contract_version",
                "operation",
                "operation_id",
                "target_fingerprint",
            },
            "recovery staging marker",
        )
        _require_text(
            value["contract_version"],
            "recovery staging contract",
            exact=RECOVERY_STAGING_CONTRACT_VERSION,
        )
        return cls.create(
            operation=value["operation"],
            target_fingerprint=value["target_fingerprint"],
            operation_id=value["operation_id"],
        )


def canonical_json_bytes(value: object) -> bytes:
    try:
        encoded = json.dumps(
            value,
            ensure_ascii=False,
            allow_nan=False,
            separators=(",", ":"),
            sort_keys=True,
        )
    except (TypeError, ValueError) as error:
        raise RecoveryContractError("Recovery material is not canonical JSON.") from error
    return encoded.encode("utf-8")


def sha256_file(path, *, chunk_size: int = 1024 * 1024) -> tuple[int, str]:
    digest = hashlib.sha256()
    size = 0
    with path.open("rb") as source:
        while chunk := source.read(chunk_size):
            size += len(chunk)
            digest.update(chunk)
    return size, digest.hexdigest()


def read_bounded_file(path, *, maximum_bytes: int, name: str) -> bytes:
    """Read a regular file only after enforcing a strict encoded-size bound."""
    try:
        if not path.is_file() or path.is_symlink():
            raise RecoveryContractError(f"{name} must be a regular file.")
        declared_size = path.stat().st_size
        if declared_size < 0 or declared_size > maximum_bytes:
            raise RecoveryContractError(f"{name} exceeds its size bound.")
        with path.open("rb") as source:
            raw = source.read(maximum_bytes + 1)
            if len(raw) > maximum_bytes or source.read(1):
                raise RecoveryContractError(f"{name} exceeds its size bound.")
        if len(raw) != declared_size:
            raise RecoveryContractError(f"{name} changed while it was read.")
        return raw
    except OSError as error:
        raise RecoveryContractError(f"{name} is unavailable.") from error


def sha256_file_bounded(
    path,
    *,
    maximum_bytes: int,
    name: str,
    chunk_size: int = 1024 * 1024,
) -> tuple[int, str]:
    """Hash a regular file without allowing it to cross a frozen size bound."""
    try:
        if not path.is_file() or path.is_symlink():
            raise RecoveryContractError(f"{name} must be a regular file.")
        declared_size = path.stat().st_size
        if declared_size < 0 or declared_size > maximum_bytes:
            raise RecoveryContractError(f"{name} exceeds its size bound.")
        digest = hashlib.sha256()
        size = 0
        with path.open("rb") as source:
            while chunk := source.read(chunk_size):
                size += len(chunk)
                if size > maximum_bytes:
                    raise RecoveryContractError(f"{name} exceeds its size bound.")
                digest.update(chunk)
        if size != declared_size:
            raise RecoveryContractError(f"{name} changed while it was hashed.")
        return size, digest.hexdigest()
    except OSError as error:
        raise RecoveryContractError(f"{name} is unavailable.") from error


def _reject_constant(value: str) -> None:
    raise RecoveryContractError(f"Unsupported JSON constant: {value}")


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


def _parse_canonical_json(raw: bytes, *, maximum_bytes: int) -> object:
    if not raw or len(raw) > maximum_bytes:
        raise RecoveryContractError("Recovery JSON material violates its size bound.")
    try:
        text = raw.decode("utf-8")
        value = json.loads(text, parse_constant=_reject_constant)
    except (UnicodeDecodeError, json.JSONDecodeError, TypeError, ValueError) as error:
        raise RecoveryContractError("Recovery JSON material is malformed.") from error
    if _depth_exceeds(value, MAX_CONTRACT_DEPTH):
        raise RecoveryContractError("Recovery JSON material is too deeply nested.")
    if canonical_json_bytes(value) != raw:
        raise RecoveryContractError("Recovery JSON material is not canonically encoded.")
    return value


def _require_mapping(value: object, name: str) -> dict[str, object]:
    if type(value) is not dict or any(type(key) is not str for key in value):
        raise RecoveryContractError(f"{name} must be a JSON object.")
    return value


def _require_exact_keys(value: Mapping[str, object], expected: set[str], name: str) -> None:
    if set(value) != expected:
        raise RecoveryContractError(f"{name} has an unexpected field set.")


def _require_text(
    value: object,
    name: str,
    *,
    maximum: int = 256,
    exact: str | None = None,
) -> str:
    if type(value) is not str or not value or len(value.encode("utf-8")) > maximum:
        raise RecoveryContractError(f"{name} is invalid.")
    if exact is not None and value != exact:
        raise RecoveryContractError(f"{name} has an unsupported contract value.")
    return value


def _require_nonnegative_integer(value: object, name: str) -> int:
    if type(value) is not int or value < 0:
        raise RecoveryContractError(f"{name} must be a non-negative integer.")
    return value


def _require_bounded_nonnegative_integer(
    value: object,
    name: str,
    *,
    maximum: int,
) -> int:
    integer = _require_nonnegative_integer(value, name)
    if integer > maximum:
        raise RecoveryContractError(f"{name} exceeds its size bound.")
    return integer


def _require_sha256(value: object, name: str) -> str:
    text = _require_text(value, name, maximum=64)
    if len(text) != 64 or any(character not in "0123456789abcdef" for character in text):
        raise RecoveryContractError(f"{name} is not a lowercase SHA-256 digest.")
    return text


def _require_revision(value: object) -> str:
    revision = _require_text(value, "repository_revision", maximum=40)
    if len(revision) != 40 or any(character not in "0123456789abcdef" for character in revision):
        raise RecoveryContractError("repository_revision is not a full lowercase commit SHA.")
    return revision


def _require_backup_id(value: object) -> str:
    text = _require_text(value, "backup_id", maximum=36)
    try:
        parsed = uuid.UUID(text)
    except ValueError as error:
        raise RecoveryContractError("backup_id is not a UUID.") from error
    if str(parsed) != text or parsed.version != 4:
        raise RecoveryContractError("backup_id is not a canonical UUIDv4.")
    return text


@dataclass(frozen=True, slots=True)
class MigrationManifestEntry:
    version: int
    name: str
    checksum: str

    def as_value(self) -> dict[str, object]:
        return {
            "checksum": self.checksum,
            "name": self.name,
            "version": self.version,
        }

    @classmethod
    def parse(cls, value: object) -> MigrationManifestEntry:
        mapping = _require_mapping(value, "migration entry")
        _require_exact_keys(mapping, {"version", "name", "checksum"}, "migration entry")
        version = _require_nonnegative_integer(mapping["version"], "migration version")
        if version < 1:
            raise RecoveryContractError("migration version must be positive.")
        name = _require_text(mapping["name"], "migration name", maximum=128)
        if any(character not in "abcdefghijklmnopqrstuvwxyz0123456789_" for character in name):
            raise RecoveryContractError("migration name is invalid.")
        return cls(version, name, _require_sha256(mapping["checksum"], "migration checksum"))


@dataclass(frozen=True, slots=True)
class PrivateRecoveryManifest:
    backup_id: str
    created_at_ms: int
    repository_revision: str
    database_size_bytes: int
    database_sha256: str
    migrations: tuple[MigrationManifestEntry, ...]
    recovery_counts: tuple[tuple[str, int], ...]

    def as_value(self) -> dict[str, object]:
        return {
            "backup_id": self.backup_id,
            "contract_version": PRIVATE_MANIFEST_CONTRACT_VERSION,
            "created_at_ms": self.created_at_ms,
            "database": {
                "member_name": DATABASE_MEMBER_NAME,
                "sha256": self.database_sha256,
                "size_bytes": self.database_size_bytes,
            },
            "encryption": {
                "contract_version": AGE_ENCRYPTION_CONTRACT_VERSION,
                "recipient_profile": AGE_RECIPIENT_PROFILE,
                "tool": "age",
                "tool_version": AGE_TOOL_VERSION,
            },
            "envelope_contract_version": RECOVERY_ENVELOPE_CONTRACT_VERSION,
            "migrations": [entry.as_value() for entry in self.migrations],
            "recovery_set": {
                "classes": list(RECOVERY_CLASS_NAMES),
                "contract_version": RECOVERY_SET_CONTRACT_VERSION,
                "counts": dict(self.recovery_counts),
            },
            "repository_revision": self.repository_revision,
        }

    def to_bytes(self) -> bytes:
        raw = canonical_json_bytes(self.as_value())
        if len(raw) > MAX_PRIVATE_MANIFEST_BYTES:
            raise RecoveryContractError("Private recovery manifest exceeds its byte limit.")
        return raw

    @classmethod
    def create(
        cls,
        *,
        backup_id: str,
        created_at_ms: int,
        repository_revision: str,
        database_size_bytes: int,
        database_sha256: str,
        migrations: Sequence[MigrationManifestEntry],
        recovery_counts: Mapping[str, int],
    ) -> PrivateRecoveryManifest:
        manifest = cls(
            backup_id=_require_backup_id(backup_id),
            created_at_ms=_require_nonnegative_integer(created_at_ms, "created_at_ms"),
            repository_revision=_require_revision(repository_revision),
            database_size_bytes=_require_nonnegative_integer(
                database_size_bytes, "database size"
            ),
            database_sha256=_require_sha256(database_sha256, "database sha256"),
            migrations=_validate_migrations(tuple(migrations)),
            recovery_counts=_validate_recovery_counts(recovery_counts),
        )
        manifest.to_bytes()
        return manifest

    @classmethod
    def parse(cls, raw: bytes) -> PrivateRecoveryManifest:
        value = _require_mapping(
            _parse_canonical_json(raw, maximum_bytes=MAX_PRIVATE_MANIFEST_BYTES),
            "private recovery manifest",
        )
        _require_exact_keys(
            value,
            {
                "backup_id",
                "contract_version",
                "created_at_ms",
                "database",
                "encryption",
                "envelope_contract_version",
                "migrations",
                "recovery_set",
                "repository_revision",
            },
            "private recovery manifest",
        )
        _require_text(
            value["contract_version"],
            "private manifest contract",
            exact=PRIVATE_MANIFEST_CONTRACT_VERSION,
        )
        _require_text(
            value["envelope_contract_version"],
            "envelope contract",
            exact=RECOVERY_ENVELOPE_CONTRACT_VERSION,
        )
        database = _require_mapping(value["database"], "database member")
        _require_exact_keys(database, {"member_name", "sha256", "size_bytes"}, "database member")
        _require_text(database["member_name"], "database member name", exact=DATABASE_MEMBER_NAME)
        encryption = _require_mapping(value["encryption"], "encryption contract")
        _require_exact_keys(
            encryption,
            {"contract_version", "recipient_profile", "tool", "tool_version"},
            "encryption contract",
        )
        _require_text(
            encryption["contract_version"],
            "encryption contract version",
            exact=AGE_ENCRYPTION_CONTRACT_VERSION,
        )
        _require_text(encryption["recipient_profile"], "recipient profile", exact=AGE_RECIPIENT_PROFILE)
        _require_text(encryption["tool"], "encryption tool", exact="age")
        _require_text(encryption["tool_version"], "age tool version", exact=AGE_TOOL_VERSION)
        migrations_raw = value["migrations"]
        if type(migrations_raw) is not list:
            raise RecoveryContractError("migrations must be an array.")
        migrations = _validate_migrations(
            tuple(MigrationManifestEntry.parse(item) for item in migrations_raw)
        )
        recovery_set = _require_mapping(value["recovery_set"], "recovery set")
        _require_exact_keys(recovery_set, {"classes", "contract_version", "counts"}, "recovery set")
        _require_text(
            recovery_set["contract_version"],
            "recovery set contract",
            exact=RECOVERY_SET_CONTRACT_VERSION,
        )
        if recovery_set["classes"] != list(RECOVERY_CLASS_NAMES):
            raise RecoveryContractError("recovery set class declaration is invalid.")
        counts = _require_mapping(recovery_set["counts"], "recovery set counts")
        return cls.create(
            backup_id=_require_backup_id(value["backup_id"]),
            created_at_ms=_require_nonnegative_integer(value["created_at_ms"], "created_at_ms"),
            repository_revision=_require_revision(value["repository_revision"]),
            database_size_bytes=_require_nonnegative_integer(database["size_bytes"], "database size"),
            database_sha256=_require_sha256(database["sha256"], "database sha256"),
            migrations=migrations,
            recovery_counts={key: value for key, value in counts.items()},
        )


def _validate_migrations(
    migrations: tuple[MigrationManifestEntry, ...],
) -> tuple[MigrationManifestEntry, ...]:
    if not migrations:
        raise RecoveryContractError("Recovery manifest must declare migrations.")
    migrations = tuple(MigrationManifestEntry.parse(entry.as_value()) for entry in migrations)
    if [entry.version for entry in migrations] != list(range(1, len(migrations) + 1)):
        raise RecoveryContractError("Recovery migration history is not consecutive.")
    return migrations


def _validate_recovery_counts(
    counts: Mapping[str, int],
) -> tuple[tuple[str, int], ...]:
    if type(counts) is not dict or set(counts) != set(RECOVERY_CLASS_NAMES):
        raise RecoveryContractError("Recovery set counts do not match the declared classes.")
    normalized = []
    for name in RECOVERY_CLASS_NAMES:
        normalized.append((name, _require_nonnegative_integer(counts[name], name)))
    return tuple(normalized)


@dataclass(frozen=True, slots=True)
class RecoveryReceipt:
    """Sanitized pair-binding evidence, not a producer signature."""
    backup_id: str
    created_at_ms: int
    repository_revision: str
    encrypted_size_bytes: int
    encrypted_sha256: str
    age_tool_evidence: tuple[tuple[str, str], ...]

    def as_value(self) -> dict[str, object]:
        return {
            "backup_id": self.backup_id,
            "contract_version": RECOVERY_RECEIPT_CONTRACT_VERSION,
            "created_at_ms": self.created_at_ms,
            "encrypted_artifact": {
                "sha256": self.encrypted_sha256,
                "size_bytes": self.encrypted_size_bytes,
            },
            "envelope_contract_version": RECOVERY_ENVELOPE_CONTRACT_VERSION,
            "repository_revision": self.repository_revision,
            "tool_lock_contract_version": RECOVERY_TOOL_LOCK_CONTRACT_VERSION,
            "encryption_tool_evidence": dict(self.age_tool_evidence),
        }

    def to_bytes(self) -> bytes:
        return canonical_json_bytes(self.as_value())

    @classmethod
    def create(
        cls,
        *,
        backup_id: str,
        created_at_ms: int,
        repository_revision: str,
        encrypted_size_bytes: int,
        encrypted_sha256: str,
        age_tool_evidence: Mapping[str, str],
    ) -> RecoveryReceipt:
        return cls(
            _require_backup_id(backup_id),
            _require_nonnegative_integer(created_at_ms, "created_at_ms"),
            _require_revision(repository_revision),
            _require_bounded_nonnegative_integer(
                encrypted_size_bytes,
                "encrypted size",
                maximum=MAX_ENCRYPTED_ARTIFACT_BYTES,
            ),
            _require_sha256(encrypted_sha256, "encrypted sha256"),
            _validate_age_tool_evidence(age_tool_evidence),
        )

    @classmethod
    def parse(cls, raw: bytes) -> RecoveryReceipt:
        value = _require_mapping(
            _parse_canonical_json(raw, maximum_bytes=MAX_RECOVERY_RECEIPT_BYTES),
            "recovery receipt",
        )
        _require_exact_keys(
            value,
            {
                "backup_id",
                "contract_version",
                "created_at_ms",
                "encrypted_artifact",
                "envelope_contract_version",
                "repository_revision",
                "tool_lock_contract_version",
                "encryption_tool_evidence",
            },
            "recovery receipt",
        )
        _require_text(value["contract_version"], "receipt contract", exact=RECOVERY_RECEIPT_CONTRACT_VERSION)
        _require_text(
            value["envelope_contract_version"],
            "receipt envelope contract",
            exact=RECOVERY_ENVELOPE_CONTRACT_VERSION,
        )
        _require_text(
            value["tool_lock_contract_version"],
            "tool lock contract",
            exact=RECOVERY_TOOL_LOCK_CONTRACT_VERSION,
        )
        encrypted = _require_mapping(value["encrypted_artifact"], "encrypted artifact")
        _require_exact_keys(encrypted, {"sha256", "size_bytes"}, "encrypted artifact")
        encryption_tool = _require_mapping(
            value["encryption_tool_evidence"], "encryption tool evidence"
        )
        return cls.create(
            backup_id=value["backup_id"],
            created_at_ms=value["created_at_ms"],
            repository_revision=value["repository_revision"],
            encrypted_size_bytes=encrypted["size_bytes"],
            encrypted_sha256=encrypted["sha256"],
            age_tool_evidence={key: value for key, value in encryption_tool.items()},
        )


def _validate_age_tool_evidence(
    value: Mapping[str, str],
) -> tuple[tuple[str, str], ...]:
    expected = (
        "artifact_name",
        "artifact_sha256",
        "contract_version",
        "executable_sha256",
        "platform",
        "proof_sha256",
        "tool",
        "version",
    )
    if type(value) is not dict or set(value) != set(expected):
        raise RecoveryContractError("Producer age tool evidence is invalid.")
    normalized = {
        "artifact_name": _require_text(value["artifact_name"], "age artifact name"),
        "artifact_sha256": _require_sha256(value["artifact_sha256"], "age artifact sha256"),
        "contract_version": _require_text(
            value["contract_version"],
            "age tool verification contract",
            exact=RECOVERY_TOOL_VERIFICATION_CONTRACT_VERSION,
        ),
        "executable_sha256": _require_sha256(
            value["executable_sha256"], "age executable sha256"
        ),
        "platform": _require_text(value["platform"], "age platform", maximum=64),
        "proof_sha256": _require_sha256(value["proof_sha256"], "age proof sha256"),
        "tool": _require_text(value["tool"], "encryption tool", exact="age"),
        "version": _require_text(
            value["version"], "encryption age version", exact=AGE_TOOL_VERSION
        ),
    }
    if any(character not in "abcdefghijklmnopqrstuvwxyz0123456789-" for character in normalized["platform"]):
        raise RecoveryContractError("Producer age platform is invalid.")
    return tuple((key, normalized[key]) for key in expected)
