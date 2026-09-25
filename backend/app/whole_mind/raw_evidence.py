from __future__ import annotations

import uuid
from dataclasses import dataclass
from enum import Enum
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .source_lineage import SourceLineageRecord

from .identity import SubjectId


RAW_EVIDENCE_RECORD_CONTRACT_VERSION = "whole-mind-raw-evidence-record-v1"
VALIDITY_EVENT_CONTRACT_VERSION = "whole-mind-evidence-validity-event-v1"
HOME_MESSAGE_FINGERPRINT_CONTRACT_VERSION = (
    "home-turn-submit-mori-message-fingerprint-v1"
)
VALIDITY_TRANSITION_KEY_PREFIX = "wm-evidence-validity-v1:"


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
class RawEvidenceId(_TypedUuid):
    value: uuid.UUID

    def __post_init__(self) -> None:
        if type(self.value) is not uuid.UUID:
            raise TypeError("RawEvidenceId requires a UUID value, not a raw string.")

    @classmethod
    def from_database(cls, value: object) -> RawEvidenceId:
        return cls._from_database(value)

    @classmethod
    def new(cls) -> RawEvidenceId:
        return cls._new()


@dataclass(frozen=True, slots=True)
class ValidityEventId(_TypedUuid):
    value: uuid.UUID

    def __post_init__(self) -> None:
        if type(self.value) is not uuid.UUID:
            raise TypeError("ValidityEventId requires a UUID value, not a raw string.")

    @classmethod
    def from_database(cls, value: object) -> ValidityEventId:
        return cls._from_database(value)

    @classmethod
    def new(cls) -> ValidityEventId:
        return cls._new()


@dataclass(frozen=True, slots=True)
class HomeTurnSubmitMoriMessageSourceRef:
    """Typed soft reference to a Home-owned accepted message occurrence."""

    message_id: uuid.UUID

    def __post_init__(self) -> None:
        if type(self.message_id) is not uuid.UUID:
            raise TypeError("Home source reference requires a UUID message_id.")

    @classmethod
    def from_database(
        cls,
        value: object,
    ) -> HomeTurnSubmitMoriMessageSourceRef:
        if type(value) is not str:
            raise TypeError("Database Home message reference must be a string.")
        try:
            parsed = uuid.UUID(value)
        except (ValueError, AttributeError) as error:
            raise ValueError("Database Home message reference is not a UUID.") from error
        if str(parsed) != value:
            raise ValueError(
                "Database Home message reference is not canonically encoded."
            )
        return cls(parsed)

    def to_database(self) -> str:
        return str(self.message_id)


class EvidenceSourceOwner(str, Enum):
    HOME_MESSAGE_AUTHORITY = "home_message_authority"


class EvidenceSourceKind(str, Enum):
    HOME_TURN_SUBMIT_MORI_TEXT_LINK_V1 = (
        "home_turn_submit_mori_text_link_v1"
    )


class ObservedActor(str, Enum):
    HOME_ASSERTED_MORI_ROLE = "home_asserted_mori_role"


class ProvenanceKind(str, Enum):
    HOME_SERVER_ACCEPTED_MESSAGE = "home_server_accepted_message"


class SourceLifecycle(str, Enum):
    CURRENT = "current"
    RECALLED = "recalled"
    SOFT_DELETED = "soft_deleted"
    MISSING = "missing"
    FINGERPRINT_MISMATCH = "fingerprint_mismatch"


class CurrentUseEligibility(str, Enum):
    ELIGIBLE = "eligible"
    INELIGIBLE = "ineligible"
    QUARANTINED = "quarantined"


class RevalidationState(str, Enum):
    NOT_REQUIRED = "not_required"
    PENDING = "pending"


class EffectForce(str, Enum):
    NOT_APPLICABLE = "not_applicable"


class ValidityTransitionKind(str, Enum):
    ADMISSION_CURRENT = "admission_current"
    SOURCE_RECALL_WITHDRAWAL = "source_recall_withdrawal"
    SOURCE_DELETE_CURRENT_USE_BLOCKED = "source_delete_current_use_blocked"
    SOURCE_MISSING_QUARANTINED = "source_missing_quarantined"
    SOURCE_FINGERPRINT_MISMATCH_QUARANTINED = (
        "source_fingerprint_mismatch_quarantined"
    )


class SourceValidationResult(str, Enum):
    VERIFIED = "verified"
    MISSING = "missing"
    FINGERPRINT_MISMATCH = "fingerprint_mismatch"
    STRUCTURE_CORRUPT = "structure_corrupt"


@dataclass(frozen=True, slots=True)
class RawEvidenceRecord:
    id: RawEvidenceId
    subject_id: SubjectId
    source_ref: HomeTurnSubmitMoriMessageSourceRef
    source_owner: EvidenceSourceOwner
    source_kind: EvidenceSourceKind
    source_session_id: str
    source_turn_id: str
    source_client_id: str
    source_turn_request_hash: str
    source_message_type: str
    observed_actor: ObservedActor
    provenance_kind: ProvenanceKind
    source_time_ms: int
    ingested_at_ms: int
    fingerprint_contract_version: str
    source_fingerprint: str
    historical_existence: str
    current_source_lifecycle: SourceLifecycle
    current_use_eligibility: CurrentUseEligibility
    revalidation_state: RevalidationState
    effect_force: EffectForce
    current_head_version: int
    head_updated_at_ms: int
    source_lineage_version: int = 0
    # History is not a permission. current_use_eligibility above is the A1
    # source-validity axis; current consumers must use the combined owner gate.
    lineage_restrictions: tuple[SourceLineageRecord, ...] = ()


@dataclass(frozen=True, slots=True)
class ValidityEventRecord:
    id: ValidityEventId
    evidence_id: RawEvidenceId
    logical_transition_key: str
    transition_kind: ValidityTransitionKind
    source_validation_result: SourceValidationResult
    source_event_at_ms: int | None
    source_delete_reason: str | None
    observed_source_fingerprint: str | None
    from_head_version: int
    to_head_version: int
    from_source_lifecycle: SourceLifecycle | None
    to_source_lifecycle: SourceLifecycle
    from_use_eligibility: CurrentUseEligibility | None
    to_use_eligibility: CurrentUseEligibility
    from_revalidation_state: RevalidationState | None
    to_revalidation_state: RevalidationState
    effect_force: EffectForce
    recorded_at_ms: int


class RawEvidenceError(RuntimeError):
    """Base error for the Raw Evidence & Validity authority."""


class RawEvidenceNotFoundError(RawEvidenceError):
    """The canonical Evidence record does not exist."""


class RawEvidenceAdmissionError(RawEvidenceError):
    """The Home source cannot establish a legitimate new occurrence."""


class RawEvidenceConflictError(RawEvidenceError):
    """Persisted immutable Evidence identity conflicts with its source."""


class RawEvidenceHeadInvariantError(RawEvidenceError):
    """The current head and append-only event history disagree."""


class RawEvidenceStaleHeadError(RawEvidenceError):
    """The requested compare-and-commit head version is stale."""


class RawEvidenceNotCurrentError(RawEvidenceError):
    """Evidence is historical but not eligible for current use."""
