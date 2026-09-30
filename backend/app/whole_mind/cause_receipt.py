"""Scoped cause admission contracts, never psychological or truth authority."""
from __future__ import annotations

import hashlib
import json
import re
import uuid
from dataclasses import dataclass
from enum import Enum
from typing import Protocol

from .dependency import DependencyError, OwnerPin, canonical, decode_pin, pin_value, token
from .identity import SubjectId
from .source_lineage import EvidenceUsePurpose, EvidenceVersionPin, integer

CAUSE_CONTRACT = "whole-mind-cause-receipt-v1"
REQUEST_AUTHORITY_CONTRACT = "whole-mind-cause-request-authority-v1"
MAX_CAUSE_BYTES = 65536


class CauseError(DependencyError):
    pass


def digest(raw):
    return hashlib.sha256(raw.encode()).hexdigest()


def uuid_value(value):
    result = uuid.UUID(value)
    if str(result) != value:
        raise CauseError("Noncanonical identity.")
    return result


@dataclass(frozen=True)
class CauseReceiptId:
    value: uuid.UUID

    def __post_init__(self):
        if type(self.value) is not uuid.UUID:
            raise TypeError("Distinct CauseReceiptId required.")

    def __str__(self):
        return str(self.value)

    @classmethod
    def parse(cls, value):
        return cls(uuid_value(value))


@dataclass(frozen=True)
class CauseScope:
    subject: SubjectId
    owner: str
    identity: uuid.UUID
    owner_contract: str
    purpose: EvidenceUsePurpose

    def __post_init__(self):
        if (type(self.subject) is not SubjectId or type(self.identity) is not uuid.UUID
                or type(self.purpose) is not EvidenceUsePurpose):
            raise TypeError("Typed cause scope required.")
        token(self.owner)
        token(self.owner_contract)

    @classmethod
    def of(cls, pin, purpose):
        if type(pin) is not OwnerPin:
            raise TypeError("Canonical owner pin required.")
        return cls(pin.subject, pin.owner, pin.identity, pin.contract, purpose)

    def value(self):
        return dict(subject=self.subject.to_database(), owner=self.owner,
                    identity=str(self.identity), owner_contract=self.owner_contract,
                    purpose=self.purpose.value)

    @property
    def key(self):
        # Stable through request/receipt/owner version changes; not a new cause.
        return canonical(self.value())


def decode_scope(v):
    return CauseScope(SubjectId.from_database(v["subject"]), v["owner"],
                      uuid_value(v["identity"]), v["owner_contract"], EvidenceUsePurpose(v["purpose"]))


@dataclass(frozen=True)
class CauseRequest:
    operation: uuid.UUID
    target: OwnerPin
    manifest_digest: str
    purpose: EvidenceUsePurpose
    authorization_event: uuid.UUID
    configuration: str
    previous: CauseReceiptId | None = None
    profile: str = CAUSE_CONTRACT

    def __post_init__(self):
        if (type(self.operation) is not uuid.UUID or type(self.authorization_event) is not uuid.UUID
                or type(self.target) is not OwnerPin or type(self.purpose) is not EvidenceUsePurpose):
            raise TypeError("Exact typed cause request required.")
        if not isinstance(self.manifest_digest, str) or not re.fullmatch("[0-9a-f]{64}", self.manifest_digest):
            raise CauseError("Actual input manifest digest required.")
        if self.previous is not None and type(self.previous) is not CauseReceiptId:
            raise TypeError("Typed prior receipt required.")
        token(self.configuration)
        if self.profile not in (CAUSE_CONTRACT,'whole-mind-formation-cause-v1'):
            raise CauseError('Unsupported Cause profile.')

    @property
    def scope(self):
        return CauseScope.of(self.target, self.purpose)

    def encode(self):
        return canonical(dict(contract=self.profile, operation=str(self.operation),
            target=pin_value(self.target), manifest_digest=self.manifest_digest,
            purpose=self.purpose.value, authorization_event=str(self.authorization_event),
            configuration=self.configuration, previous=str(self.previous) if self.previous else None))

    @classmethod
    def decode(cls, raw):
        try:
            if type(raw) is not str or len(raw.encode()) > MAX_CAUSE_BYTES:
                raise CauseError("Unbounded cause request.")
            v = json.loads(raw)
            result = cls(uuid_value(v["operation"]), decode_pin(v["target"]), v["manifest_digest"],
                         EvidenceUsePurpose(v["purpose"]), uuid_value(v["authorization_event"]),
                         v["configuration"], CauseReceiptId.parse(v["previous"]) if v["previous"] else None,v['contract'])
            if result.encode() != raw:
                raise CauseError("Noncanonical or unsupported request.")
            return result
        except (TypeError, ValueError, KeyError, RecursionError) as error:
            raise CauseError("Invalid cause request.") from error


class RevocationKind(str, Enum):
    RECEIPT = "receipt"
    ROOT_SCOPE = "root_scope"
    ROOT = "root"


@dataclass(frozen=True)
class CauseRevocation:
    operation: uuid.UUID
    subject: SubjectId
    kind: RevocationKind
    authorization_event: uuid.UUID
    configuration: str
    reason: str
    expected_revision: int
    receipt: CauseReceiptId | None = None
    root: EvidenceVersionPin | None = None
    scope: CauseScope | None = None

    def __post_init__(self):
        if (type(self.operation) is not uuid.UUID or type(self.authorization_event) is not uuid.UUID
                or type(self.subject) is not SubjectId or type(self.kind) is not RevocationKind):
            raise TypeError("Typed revocation required.")
        token(self.configuration)
        token(self.reason)
        integer(self.expected_revision)
        if self.kind is RevocationKind.RECEIPT:
            if type(self.receipt) is not CauseReceiptId or self.root is not None or self.scope is not None:
                raise CauseError("Receipt revocation cannot impersonate a root restriction.")
        elif type(self.root) is not EvidenceVersionPin or self.receipt is not None:
            raise CauseError("Root restriction requires canonical pinned Evidence.")
        if self.kind is RevocationKind.ROOT_SCOPE:
            if type(self.scope) is not CauseScope or self.scope.subject != self.subject:
                raise CauseError("Explicit matching scope required.")
        elif self.scope is not None:
            raise CauseError("Unexpected revocation scope.")

    @property
    def key(self):
        return canonical(dict(kind=self.kind.value, receipt=str(self.receipt) if self.receipt else None,
            root=self.root.evidence_id.to_database() if self.root else None,
            scope=self.scope.value() if self.scope else None))

    def encode(self):
        return canonical(dict(contract=CAUSE_CONTRACT, operation=str(self.operation),
            subject=self.subject.to_database(), kind=self.kind.value,
            authorization_event=str(self.authorization_event), configuration=self.configuration,
            reason=self.reason, expected_revision=self.expected_revision,
            receipt=str(self.receipt) if self.receipt else None,
            root=pin_value(self.root) if self.root else None, scope=self.scope.value() if self.scope else None))

    @classmethod
    def decode(cls, raw):
        try:
            if type(raw) is not str or len(raw.encode()) > MAX_CAUSE_BYTES:
                raise CauseError("Unbounded revocation.")
            v = json.loads(raw)
            result = cls(uuid_value(v["operation"]), SubjectId.from_database(v["subject"]),
                RevocationKind(v["kind"]), uuid_value(v["authorization_event"]), v["configuration"],
                v["reason"], v["expected_revision"],
                CauseReceiptId.parse(v["receipt"]) if v["receipt"] else None,
                decode_pin(v["root"]) if v["root"] else None,
                decode_scope(v["scope"]) if v["scope"] else None)
            if result.encode() != raw:
                raise CauseError("Noncanonical or unsupported revocation.")
            return result
        except (TypeError, ValueError, KeyError, RecursionError) as error:
            raise CauseError("Invalid revocation.") from error


@dataclass(frozen=True)
class CauseReceipt:
    id: CauseReceiptId
    request: CauseRequest
    manifest_operation: uuid.UUID
    roots: tuple[EvidenceVersionPin, ...]
    sequence: int
    issued_at_ms: int
    anchors: tuple[dict, ...] = ()


@dataclass(frozen=True)
class CauseUseRequirement:
    """Resolved by the target owner for an exact operation; never caller authority."""
    receipt: CauseReceiptId
    state_version: int
    purpose: EvidenceUsePurpose

    def __post_init__(self):
        if type(self.receipt) is not CauseReceiptId or type(self.purpose) is not EvidenceUsePurpose:
            raise TypeError("Typed cause-use requirement required.")
        integer(self.state_version, 1)


@dataclass(frozen=True)
class CauseResult:
    admitted: bool
    reason: str
    receipt: CauseReceipt | None = None
    # Even a successful replay/issue is audit evidence, not a use token.


class CauseRequestAuthority(Protocol):
    """Trusted local exact-operation approvals; no default/production adapter.

    Server composition owns capability, Subject, scope and configuration checks.
    Resolution is bounded, read-only and local; cannot commit or call a model.
    The adapter proposes, while CauseAdmission alone persists the result.
    """
    enabled: bool
    contract: str

    def admission(self, operation: uuid.UUID) -> CauseRequest | None: ...
    def revocation(self, operation: uuid.UUID) -> CauseRevocation | None: ...
