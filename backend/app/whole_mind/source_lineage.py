"""Source-change contracts within the Raw Evidence / Validity owner.

No production editor/branch ingress exists. A server-composed local authority
may resolve controlled operations; request fields never confer that authority.
"""
from __future__ import annotations

import re
import uuid
from dataclasses import dataclass
from enum import Enum
from typing import Protocol

from .identity import SubjectId
from .raw_evidence import (
    HOME_MESSAGE_FINGERPRINT_CONTRACT_VERSION, EvidenceSourceKind,
    EvidenceSourceOwner, HomeTurnSubmitMoriMessageSourceRef, RawEvidenceError,
    RawEvidenceId, RawEvidenceRecord,
)

SOURCE_LINEAGE_VERSION = "whole-mind-source-lineage-v1"


class SourceChangeKind(str, Enum):
    WITHDRAWAL = "withdrawal"
    REVISION = "revision"
    TEMPORAL_SUPERSESSION = "temporal_supersession"
    BRANCH_RETIREMENT = "branch_retirement"


class EvidenceUsePurpose(str, Enum):
    EVIDENTIAL_SUPPORT = "evidential_support"
    DECISION_REASON = "decision_reason"
    AUTHORIZATION_PREREQUISITE = "authorization_prerequisite"
    SEMANTIC_CONTENT = "semantic_content"
    CAUSAL_HISTORY = "causal_history"


class SourceChangeOrigin(str, Enum):
    # Explicitly NOT a production edit/branch authority. Extend only with an
    # accepted real source/ingress contract; there is no runtime config for this.
    CONTROLLED_TEST = "controlled_source_change_test_v1"


class SourceLineageError(RawEvidenceError):
    pass


class SourceChangeRejected(SourceLineageError):
    pass


class SourceChangeConflict(SourceLineageError):
    pass


def integer(value: object, minimum: int = 0) -> None:
    if type(value) is not int or not minimum <= value <= 2**63 - 1:
        raise ValueError("Expected a bounded integer.")


@dataclass(frozen=True, slots=True)
class EvidenceUse:
    purpose: EvidenceUsePurpose
    at_ms: int

    def __post_init__(self):
        if type(self.purpose) is not EvidenceUsePurpose:
            raise TypeError("A typed use purpose is required.")
        integer(self.at_ms)


@dataclass(frozen=True, slots=True)
class SourceChangeScope:
    purpose: EvidenceUsePurpose | None  # None means all purposes, not unknown.
    from_ms: int = 0
    until_ms: int | None = None  # half-open [from, until)

    def __post_init__(self):
        if self.purpose is not None and type(self.purpose) is not EvidenceUsePurpose:
            raise TypeError("Invalid scope purpose.")
        integer(self.from_ms)
        if self.until_ms is not None:
            integer(self.until_ms, self.from_ms + 1)

    def restricts(self, use: EvidenceUse | None) -> bool:
        # The legacy API cannot express a scope: conservative, including future
        # restrictions. This does not rewrite global source lifecycle/validity.
        return use is None or (
            (self.purpose is None or self.purpose is use.purpose)
            and self.from_ms <= use.at_ms
            and (self.until_ms is None or use.at_ms < self.until_ms)
        )


@dataclass(frozen=True, slots=True)
class EvidenceVersionPin:
    evidence_id: RawEvidenceId
    source_ref: HomeTurnSubmitMoriMessageSourceRef
    source_owner: EvidenceSourceOwner
    source_kind: EvidenceSourceKind
    fingerprint_version: str
    fingerprint: str
    validity_version: int
    lineage_version: int

    def __post_init__(self):
        for value, kind in (
            (self.evidence_id, RawEvidenceId),
            (self.source_ref, HomeTurnSubmitMoriMessageSourceRef),
            (self.source_owner, EvidenceSourceOwner),
            (self.source_kind, EvidenceSourceKind),
        ):
            if type(value) is not kind:
                raise TypeError("Invalid source pin type.")
        if self.fingerprint_version != HOME_MESSAGE_FINGERPRINT_CONTRACT_VERSION:
            raise ValueError("Unsupported content version contract.")
        if type(self.fingerprint) is not str or not re.fullmatch("[0-9a-f]{64}", self.fingerprint):
            raise ValueError("Invalid source fingerprint.")
        integer(self.validity_version, 1)
        integer(self.lineage_version)

    @classmethod
    def of(cls, record: RawEvidenceRecord) -> EvidenceVersionPin:
        return cls(record.id, record.source_ref, record.source_owner,
                   record.source_kind, record.fingerprint_contract_version,
                   record.source_fingerprint, record.current_head_version,
                   len(record.lineage_restrictions))


@dataclass(frozen=True, slots=True)
class SourceChangeRequest:
    operation_id: uuid.UUID
    subject_id: SubjectId
    kind: SourceChangeKind
    original: EvidenceVersionPin
    replacement: EvidenceVersionPin | None
    scope: SourceChangeScope
    contract_version: str = SOURCE_LINEAGE_VERSION

    def __post_init__(self):
        for value, kind in ((self.operation_id, uuid.UUID), (self.subject_id, SubjectId),
                            (self.kind, SourceChangeKind), (self.original, EvidenceVersionPin),
                            (self.scope, SourceChangeScope)):
            if type(value) is not kind:
                raise TypeError("Invalid source change type.")
        if self.contract_version != SOURCE_LINEAGE_VERSION:
            raise ValueError("Unsupported source change contract.")
        replacing = self.kind in (SourceChangeKind.REVISION, SourceChangeKind.TEMPORAL_SUPERSESSION)
        if replacing != (self.replacement is not None):
            raise ValueError("Only revision/supersession must name a replacement.")
        if self.replacement is not None:
            if type(self.replacement) is not EvidenceVersionPin:
                raise TypeError("Replacement must be pinned Evidence, not a message.")
            if self.replacement.evidence_id == self.original.evidence_id:
                raise ValueError("A replacement must be a distinct admitted occurrence.")


@dataclass(frozen=True, slots=True)
class AuthorizedSourceChange:
    request: SourceChangeRequest
    origin: SourceChangeOrigin
    source_event_id: uuid.UUID
    configuration_generation: str

    def __post_init__(self):
        if (type(self.request) is not SourceChangeRequest
                or type(self.origin) is not SourceChangeOrigin
                or type(self.source_event_id) is not uuid.UUID):
            raise TypeError("Invalid resolved authority material.")
        if (type(self.configuration_generation) is not str
                or not re.fullmatch(r"[A-Za-z0-9_.:-]{1,128}", self.configuration_generation)):
            raise ValueError("Invalid authority configuration generation.")


class SourceChangeAuthority(Protocol):
    def resolve(self, operation_id: uuid.UUID) -> AuthorizedSourceChange | None:
        """Local, server-controlled exact approval lookup, under the owner lock.

        Must return None when disabled, unapproved, wrong scope or expired.
        No network/model calls; never derive approvals from the request payload.
        Only a controlled test adapter is supported in this first package.
        """


@dataclass(frozen=True, slots=True)
class SourceLineageRecord:
    authorization: AuthorizedSourceChange
    lineage_version: int
    recorded_at_ms: int


@dataclass(frozen=True, slots=True)
class EvidenceUseDecision:
    """Checked snapshot, NOT a transferable permission or presentation grant.

    Final consumers must recheck inside their short accepting transaction and
    commit source restrictions even on a denied result. No consumer is added here.
    """
    record: RawEvidenceRecord
    use: EvidenceUse | None
    allowed: bool
    restrictions: tuple[SourceLineageRecord, ...]
