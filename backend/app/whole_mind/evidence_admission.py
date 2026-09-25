from __future__ import annotations

import hashlib
import json
import uuid
from dataclasses import dataclass
from enum import Enum

from .identity import SubjectId


ADMISSION_EPOCH_RECORD_CONTRACT_VERSION = (
    "whole-mind-evidence-admission-epoch-v1"
)
ADMISSION_OBLIGATION_RECORD_CONTRACT_VERSION = (
    "whole-mind-evidence-admission-obligation-v1"
)
ADMISSION_EPOCH_KEY_FINGERPRINT_CONTRACT_VERSION = (
    "whole-mind-admission-epoch-key-fingerprint-v1"
)
RUNTIME_CONFIGURATION_GENERATION_REF_CONTRACT_VERSION = (
    "whole-mind-runtime-configuration-generation-ref-v1"
)
HOME_SUBMIT_REQUEST_HASH_CONTRACT_VERSION = "home-turn-submit-request-hash-v1"
ADMISSION_SETTLEMENT_MANIFEST_CONTRACT_VERSION = (
    "whole-mind-evidence-admission-settlement-manifest-v1"
)
DEFAULT_HOME_SESSION_ID = "1ae8d3af-f948-5171-b094-e5b3aa06cede"
MAX_ADMISSION_EPOCH_KEY_BYTES = 128
MAX_RUNTIME_CONFIGURATION_GENERATION_LENGTH = 256
MAX_ADMISSION_MORI_MESSAGES = 16


class _TypedUuid:
    value: uuid.UUID

    @classmethod
    def _from_database(cls, value: object):
        if type(value) is not str:
            raise TypeError(f"Database {cls.__name__} must be a string.")
        try:
            parsed = uuid.UUID(value)
        except (ValueError, AttributeError) as error:
            raise ValueError(f"Database {cls.__name__} is not a UUID.") from error
        if str(parsed) != value:
            raise ValueError(
                f"Database {cls.__name__} is not canonically encoded."
            )
        return cls(parsed)

    @classmethod
    def _new(cls):
        return cls(uuid.uuid4())

    def to_database(self) -> str:
        return str(self.value)


@dataclass(frozen=True, slots=True)
class AdmissionEpochId(_TypedUuid):
    value: uuid.UUID

    def __post_init__(self) -> None:
        if type(self.value) is not uuid.UUID:
            raise TypeError("AdmissionEpochId requires a UUID value.")

    @classmethod
    def from_database(cls, value: object) -> AdmissionEpochId:
        return cls._from_database(value)

    @classmethod
    def new(cls) -> AdmissionEpochId:
        return cls._new()


@dataclass(frozen=True, slots=True)
class AdmissionObligationId(_TypedUuid):
    value: uuid.UUID

    def __post_init__(self) -> None:
        if type(self.value) is not uuid.UUID:
            raise TypeError("AdmissionObligationId requires a UUID value.")

    @classmethod
    def from_database(cls, value: object) -> AdmissionObligationId:
        return cls._from_database(value)

    @classmethod
    def new(cls) -> AdmissionObligationId:
        return cls._new()


@dataclass(frozen=True, slots=True)
class HomeSessionId:
    value: uuid.UUID

    def __post_init__(self) -> None:
        if type(self.value) is not uuid.UUID:
            raise TypeError("HomeSessionId requires a UUID value.")

    @classmethod
    def from_database(cls, value: object) -> HomeSessionId:
        if type(value) is not str:
            raise TypeError("Database HomeSessionId must be a string.")
        try:
            parsed = uuid.UUID(value)
        except (ValueError, AttributeError) as error:
            raise ValueError("Database HomeSessionId is not a UUID.") from error
        if str(parsed) != value:
            raise ValueError("Database HomeSessionId is not canonically encoded.")
        return cls(parsed)

    def to_database(self) -> str:
        return str(self.value)


CANONICAL_DEFAULT_HOME_SESSION_ID = HomeSessionId(
    uuid.UUID(DEFAULT_HOME_SESSION_ID)
)


class AdmissionSourceScope(str, Enum):
    HOME_TURN_SUBMIT_ACCEPTED_MORI_MESSAGE_V1 = (
        "home_turn_submit_accepted_mori_message_v1"
    )


class AdmissionEpochLifecycle(str, Enum):
    CURRENT = "current"
    SUPERSEDED = "superseded"


class AdmissionObligationState(str, Enum):
    PREPARED = "prepared"
    SETTLED = "settled"


class HomeReconciliationClassification(str, Enum):
    UNRESOLVED_NO_HOME_TURN = "unresolved_no_home_turn"
    MATCHING_ACCEPTED_BATCH = "matching_accepted_batch"
    PRE_EPOCH_HISTORICAL_OCCURRENCE = "pre_epoch_historical_occurrence"
    UNOBLIGATED_EXISTING_OCCURRENCE = "unobligated_existing_occurrence"
    REQUEST_HASH_CONFLICT = "request_hash_conflict"
    WRONG_TURN_KIND = "wrong_turn_kind"
    SOURCE_BATCH_MISSING = "source_batch_missing"
    SOURCE_BATCH_CORRUPT = "source_batch_corrupt"
    SOURCE_BATCH_BOUNDARY_CORRUPT = "source_batch_boundary_corrupt"
    STALE_EPOCH_UNRESOLVED_HISTORY = "stale_epoch_unresolved_history"


@dataclass(frozen=True, slots=True)
class RuntimeConfigurationGenerationRef:
    value: str

    def __post_init__(self) -> None:
        if type(self.value) is not str:
            raise TypeError("Runtime configuration generation must be text.")
        if not self.value or len(self.value) > MAX_RUNTIME_CONFIGURATION_GENERATION_LENGTH:
            raise ValueError("Runtime configuration generation violates its bounds.")

    @classmethod
    def from_database(cls, value: object) -> RuntimeConfigurationGenerationRef:
        if type(value) is not str:
            raise TypeError("Database runtime configuration generation must be text.")
        return cls(value)

    def to_database(self) -> str:
        return self.value


@dataclass(frozen=True, slots=True)
class AdmissionEpochKeyFingerprint:
    value: str

    def __post_init__(self) -> None:
        if (
            type(self.value) is not str
            or len(self.value) != 64
            or any(character not in "0123456789abcdef" for character in self.value)
        ):
            raise ValueError("Admission epoch key fingerprint is invalid.")

    @classmethod
    def from_database(cls, value: object) -> AdmissionEpochKeyFingerprint:
        if type(value) is not str:
            raise TypeError("Database epoch key fingerprint must be text.")
        return cls(value)

    def to_database(self) -> str:
        return self.value


def _canonical_json_bytes(value: object) -> bytes:
    return json.dumps(
        value,
        ensure_ascii=False,
        allow_nan=False,
        separators=(",", ":"),
        sort_keys=True,
    ).encode("utf-8")


def fingerprint_admission_epoch_key(raw_key: str) -> AdmissionEpochKeyFingerprint:
    if type(raw_key) is not str:
        raise TypeError("Admission epoch key must be text.")
    encoded_key = raw_key.encode("ascii", errors="strict")
    if not encoded_key or len(encoded_key) > MAX_ADMISSION_EPOCH_KEY_BYTES:
        raise ValueError("Admission epoch key violates its byte bounds.")
    if not raw_key[0].isalnum() or any(
        not (character.isalnum() or character in "._:-") for character in raw_key
    ):
        raise ValueError("Admission epoch key violates its format contract.")
    digest = hashlib.sha256(
        _canonical_json_bytes(
            {
                "admission_epoch_key": raw_key,
                "contract_version": ADMISSION_EPOCH_KEY_FINGERPRINT_CONTRACT_VERSION,
            }
        )
    ).hexdigest()
    return AdmissionEpochKeyFingerprint(digest)


def require_request_hash(value: object) -> str:
    if (
        type(value) is not str
        or len(value) != 64
        or any(character not in "0123456789abcdef" for character in value)
    ):
        raise ValueError("Home submit request hash is invalid.")
    return value


@dataclass(frozen=True, slots=True)
class AdmissionEpochAuthorization:
    subject_id: SubjectId
    source_scope: AdmissionSourceScope
    covered_session_id: HomeSessionId
    runtime_configuration_generation: RuntimeConfigurationGenerationRef

    def __post_init__(self) -> None:
        if type(self.subject_id) is not SubjectId:
            raise TypeError("Epoch authorization requires SubjectId.")
        if type(self.source_scope) is not AdmissionSourceScope:
            raise TypeError("Epoch authorization requires AdmissionSourceScope.")
        if type(self.covered_session_id) is not HomeSessionId:
            raise TypeError("Epoch authorization requires HomeSessionId.")
        if self.covered_session_id != CANONICAL_DEFAULT_HOME_SESSION_ID:
            raise ValueError("The v1 scope only covers the canonical Home session.")
        if type(self.runtime_configuration_generation) is not RuntimeConfigurationGenerationRef:
            raise TypeError("Epoch authorization requires a generation reference.")


@dataclass(frozen=True, slots=True)
class AdmissionEpochFence:
    epoch_id: AdmissionEpochId
    expected_owner_version: int
    epoch_key_fingerprint: AdmissionEpochKeyFingerprint
    subject_id: SubjectId
    source_scope: AdmissionSourceScope
    covered_session_id: HomeSessionId
    runtime_configuration_generation: RuntimeConfigurationGenerationRef


@dataclass(frozen=True, slots=True)
class AdmissionSettlementAuthority:
    epoch_fence: AdmissionEpochFence

    def __post_init__(self) -> None:
        if type(self.epoch_fence) is not AdmissionEpochFence:
            raise TypeError("Settlement authority requires an AdmissionEpochFence.")


@dataclass(frozen=True, slots=True)
class AdmissionEpochRecord:
    id: AdmissionEpochId
    subject_id: SubjectId
    source_scope: AdmissionSourceScope
    covered_session_id: HomeSessionId
    epoch_key_fingerprint: AdmissionEpochKeyFingerprint
    runtime_configuration_generation: RuntimeConfigurationGenerationRef
    start_watermark_created_at_ms: int | None
    start_watermark_message_id: str | None
    lifecycle: AdmissionEpochLifecycle
    owner_version: int
    created_at_ms: int
    superseded_at_ms: int | None
    superseded_by_epoch_id: AdmissionEpochId | None

    def fence(self) -> AdmissionEpochFence:
        return AdmissionEpochFence(
            epoch_id=self.id,
            expected_owner_version=self.owner_version,
            epoch_key_fingerprint=self.epoch_key_fingerprint,
            subject_id=self.subject_id,
            source_scope=self.source_scope,
            covered_session_id=self.covered_session_id,
            runtime_configuration_generation=self.runtime_configuration_generation,
        )


@dataclass(frozen=True, slots=True)
class AdmissionObligationRecord:
    id: AdmissionObligationId
    epoch_id: AdmissionEpochId
    subject_id: SubjectId
    source_scope: AdmissionSourceScope
    covered_session_id: HomeSessionId
    client_turn_id: uuid.UUID
    request_hash: str
    expected_mori_message_count: int
    state: AdmissionObligationState
    current_version: int
    created_at_ms: int
    head_updated_at_ms: int
    settled_home_turn_id: str | None
    settled_home_turn_created_at_ms: int | None
    settlement_manifest_digest: str | None
    settled_message_count: int | None
    settled_at_ms: int | None


@dataclass(frozen=True, slots=True)
class AdmissionObligationReplay:
    record: AdmissionObligationRecord


@dataclass(frozen=True, slots=True)
class PreparedObligationCursor:
    created_at_ms: int
    obligation_id: AdmissionObligationId

    def __post_init__(self) -> None:
        if type(self.created_at_ms) is not int or self.created_at_ms < 0:
            raise ValueError("Recovery cursor time must be non-negative.")
        if type(self.obligation_id) is not AdmissionObligationId:
            raise TypeError("Recovery cursor requires AdmissionObligationId.")


@dataclass(frozen=True, slots=True)
class CurrentPreparedObligation:
    record: AdmissionObligationRecord
    epoch: AdmissionEpochRecord


class EvidenceAdmissionError(RuntimeError):
    """Base error for the scoped Evidence Admission authority."""


class EvidenceAdmissionNotFoundError(EvidenceAdmissionError):
    pass


class EvidenceAdmissionConflictError(EvidenceAdmissionError):
    pass


class EvidenceAdmissionRequestConflictError(EvidenceAdmissionConflictError):
    """The client turn identity was reused with a different request payload."""


class EvidenceAdmissionStaleFenceError(EvidenceAdmissionError):
    pass


class EvidenceAdmissionInvariantError(EvidenceAdmissionError):
    pass


class EvidenceAdmissionOutOfScopeError(EvidenceAdmissionError):
    pass


class EvidenceAdmissionOuterTransactionRequiredError(EvidenceAdmissionError):
    pass
