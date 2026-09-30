"""Structural dependency contracts; no domain interpretation or production owner."""
from __future__ import annotations

import hashlib
import json
import re
import sqlite3
import uuid
from dataclasses import dataclass
from enum import Enum
from typing import Protocol

from .identity import SubjectId
from .raw_evidence import (EvidenceSourceKind, EvidenceSourceOwner,
                           HomeTurnSubmitMoriMessageSourceRef, RawEvidenceId)
from .source_lineage import EvidenceUsePurpose, EvidenceVersionPin, integer

DEPENDENCY_CONTRACT = "whole-mind-dependency-v1"
FORMATION_DEPENDENCY = "whole-mind-formation-dependency-v1"
FORMATION_TARGETS = {('scene', 'home-scene-v1'), ('formation-material', 'formation-material-v1'),
                     ('memory', 'memory-experience-v1'), ('memory-candidate', 'memory-deferred-candidate-v1'),
                     ('memory-disposition','memory-candidate-disposition-v1')}
MAX_INPUTS = 32
MAX_MANIFEST_BYTES = 65536


class DependencyError(ValueError):
    pass


class RestrictionImpact(str, Enum):
    SUPPORT_REVIEW = "support_review"
    REASON_REVIEW = "reason_review"
    AUTHORITY_BLOCKED = "authority_blocked"
    HISTORY_ONLY = "history_only"
    CONTENT_REVIEW = "content_review"


ROLE_IMPACT = {
    EvidenceUsePurpose.EVIDENTIAL_SUPPORT: RestrictionImpact.SUPPORT_REVIEW,
    EvidenceUsePurpose.DECISION_REASON: RestrictionImpact.REASON_REVIEW,
    EvidenceUsePurpose.AUTHORIZATION_PREREQUISITE: RestrictionImpact.AUTHORITY_BLOCKED,
    EvidenceUsePurpose.CAUSAL_HISTORY: RestrictionImpact.HISTORY_ONLY,
    EvidenceUsePurpose.SEMANTIC_CONTENT: RestrictionImpact.CONTENT_REVIEW,
}


def token(value: str) -> None:
    if type(value) is not str or not re.fullmatch(r"[a-zA-Z0-9_.:-]{1,128}", value):
        raise DependencyError("Invalid typed owner/contract/provenance token.")


def canonical(value: object) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)


@dataclass(frozen=True)
class OwnerPin:
    owner: str
    identity: uuid.UUID
    version: int
    contract: str
    subject: SubjectId

    def __post_init__(self):
        token(self.owner)
        token(self.contract)
        if self.owner == "raw_evidence":
            raise DependencyError("Raw Evidence uses its distinct pin type.")
        if type(self.identity) is not uuid.UUID or type(self.subject) is not SubjectId:
            raise TypeError("Typed identity and SubjectId required.")
        integer(self.version, 1)


@dataclass(frozen=True)
class ReplyExpressionPin:
    """Accepted expression identity; not an independent Evidence root."""
    identity: uuid.UUID
    subject: SubjectId
    use: str
    version: int = 1
    contract: str = 'home-accepted-expression-v1'

    def __post_init__(self):
        if type(self.identity) is not uuid.UUID or type(self.subject) is not SubjectId:
            raise TypeError('Typed accepted-expression identity required.')
        if (type(self.version) is not int or self.version != 1 or self.contract != 'home-accepted-expression-v1'
                or self.use not in ('expression-occurrence', 'semantic-reuse')):
            raise DependencyError('Unknown expression version/use.')


@dataclass(frozen=True)
class DependencyInput:
    pin: EvidenceVersionPin | OwnerPin | ReplyExpressionPin
    role: EvidenceUsePurpose

    def __post_init__(self):
        if type(self.pin) not in (EvidenceVersionPin, OwnerPin, ReplyExpressionPin):
            raise TypeError("A typed, version-pinned direct dependency is required.")
        if type(self.role) is not EvidenceUsePurpose:
            raise TypeError("One of the five dependency roles is required.")
        if (type(self.pin) is ReplyExpressionPin and self.pin.use == 'expression-occurrence'
                and self.role is not EvidenceUsePurpose.CAUSAL_HISTORY):
            raise DependencyError('Occurrence anchor cannot be relabelled as factual/semantic support.')


def pin_value(pin):
    if type(pin) is ReplyExpressionPin:
        return dict(kind='accepted_expression',identity=str(pin.identity),subject=pin.subject.to_database(),
                    version=pin.version,contract=pin.contract,use=pin.use)
    if type(pin) is OwnerPin:
        return dict(kind="owner", owner=pin.owner, identity=str(pin.identity),
                    version=pin.version, contract=pin.contract, subject=pin.subject.to_database())
    if type(pin) is not EvidenceVersionPin:
        raise TypeError("Unknown dependency pin.")
    return dict(kind="evidence", identity=pin.evidence_id.to_database(),
                source=pin.source_ref.to_database(), owner=pin.source_owner.value,
                source_kind=pin.source_kind.value, contract=pin.fingerprint_version,
                fingerprint=pin.fingerprint, version=pin.validity_version,
                lineage=pin.lineage_version)


def decode_pin(v):
    if v['kind'] == 'accepted_expression':
        return ReplyExpressionPin(uuid.UUID(v['identity']),SubjectId.from_database(v['subject']),
                                  v['use'],v['version'],v['contract'])
    if v["kind"] == "owner":
        return OwnerPin(v["owner"], uuid.UUID(v["identity"]), v["version"],
                        v["contract"], SubjectId.from_database(v["subject"]))
    if v["kind"] != "evidence":
        raise DependencyError("Unknown dependency type.")
    return EvidenceVersionPin(RawEvidenceId.from_database(v["identity"]),
                             HomeTurnSubmitMoriMessageSourceRef.from_database(v["source"]),
                             EvidenceSourceOwner(v["owner"]), EvidenceSourceKind(v["source_kind"]),
                             v["contract"], v["fingerprint"], v["version"], v["lineage"])


def input_value(item):
    return dict(pin=pin_value(item.pin), role=item.role.value)


def decode_input(v):
    return DependencyInput(decode_pin(v["pin"]), EvidenceUsePurpose(v["role"]))


def source_key(pin):
    """Index keys only; full pin must always be validated too."""
    if type(pin) is EvidenceVersionPin:
        return "raw_evidence", pin.evidence_id.to_database(), pin.validity_version, pin.lineage_version
    if type(pin) is ReplyExpressionPin:
        return 'home-accepted-expression', str(pin.identity), pin.version, 0
    return pin.owner, str(pin.identity), pin.version, 0


@dataclass(frozen=True)
class InputManifest:
    operation: uuid.UUID
    target: OwnerPin
    inputs: tuple[DependencyInput, ...]
    capture_event: uuid.UUID
    configuration: str
    previous: OwnerPin | None = None
    excluded: tuple[DependencyInput, ...] = ()
    profile: str = DEPENDENCY_CONTRACT
    interpretation: str | None = None

    def __post_init__(self):
        if type(self.operation) is not uuid.UUID or type(self.capture_event) is not uuid.UUID:
            raise TypeError("Capture/audit identities must be UUIDs.")
        if type(self.target) is not OwnerPin:
            raise TypeError("Canonical target identity required.")
        token(self.configuration)
        for items in (self.inputs, self.excluded):
            if type(items) is not tuple or len(items) > MAX_INPUTS:
                raise DependencyError("Unbounded input capture.")
            if any(type(item) is not DependencyInput for item in items) or len(set(items)) != len(items):
                raise DependencyError("Malformed or duplicate input capture.")
        if not self.inputs:
            raise DependencyError("Empty capture is not proof of independence.")
        if self.profile == DEPENDENCY_CONTRACT:
            if self.interpretation is not None or any(type(i.pin) is ReplyExpressionPin for i in (*self.inputs,*self.excluded)):
                raise DependencyError('Legacy dependency profile cannot adopt expression sources.')
        elif self.profile == FORMATION_DEPENDENCY:
            if ((self.target.owner,self.target.contract) not in FORMATION_TARGETS
                    or self.interpretation not in ('expression-only','semantic-content')):
                raise DependencyError('Unsupported formation dependency target/use.')
            if self.interpretation == 'semantic-content' and any(type(i.pin) is ReplyExpressionPin
                    and i.pin.use == 'expression-occurrence' for i in self.inputs):
                raise DependencyError('Expression occurrence is not semantic proof.')
        else:
            raise DependencyError('Unknown dependency profile.')
        if self.previous is not None:
            if (type(self.previous) is not OwnerPin
                    or self.previous != OwnerPin(self.target.owner, self.target.identity,
                        self.target.version - 1, self.target.contract, self.target.subject)):
                raise DependencyError("Revalidation must advance the same owner's version.")
        elif (self.excluded and self.profile != FORMATION_DEPENDENCY) or self.target.version != 1:
            raise DependencyError("A later version requires explicit prior-version disposition.")
        if set(self.inputs) & set(self.excluded):
            raise DependencyError("A premise cannot be accepted and excluded.")
        if len(self.encode().encode()) > MAX_MANIFEST_BYTES:
            raise DependencyError("Manifest exceeds byte bound.")

    def encode(self):
        value = dict(contract=self.profile, operation=str(self.operation),
            target=pin_value(self.target), inputs=[input_value(i) for i in self.inputs],
            capture_event=str(self.capture_event), configuration=self.configuration,
            previous=pin_value(self.previous) if self.previous else None,
            excluded=[input_value(i) for i in self.excluded])
        if self.profile == FORMATION_DEPENDENCY:
            value['interpretation'] = self.interpretation
        return canonical(value)

    @property
    def digest(self):
        return hashlib.sha256(self.encode().encode()).hexdigest()

    @classmethod
    def decode(cls, raw):
        try:
            if type(raw) is not str or len(raw.encode()) > MAX_MANIFEST_BYTES:
                raise DependencyError("Unbounded manifest.")
            v = json.loads(raw)
            m = cls(uuid.UUID(v["operation"]), decode_pin(v["target"]),
                    tuple(decode_input(i) for i in v["inputs"]), uuid.UUID(v["capture_event"]),
                    v["configuration"], decode_pin(v["previous"]) if v["previous"] else None,
                    tuple(decode_input(i) for i in v["excluded"]),v['contract'],v.get('interpretation'))
            if m.encode() != raw:
                raise DependencyError("Noncanonical/unsupported manifest contract.")
            return m
        except (TypeError, ValueError, KeyError, RecursionError) as error:
            raise DependencyError("Corrupt manifest.") from error


@dataclass(frozen=True)
class OwnerHeader:
    pin: OwnerPin
    manifest_digest: str
    current: bool


class DependencyOwner(Protocol):
    """Trusted local server composition, never registered from caller payload.

    All methods bounded/local; no I/O except this Home SQLite connection. The
    owner retains domain interpretation. Capture returns the ACTUAL complete
    input set from an independently authorized operation. read checks canonical
    historical/current state and its immutable manifest binding. commit/use
    write only this owner's state in the caller's transaction, never commit it.
    Active capability, fence and exact operation approval must be rechecked by
    capture/permits_use; no implementation is installed in production.
    """
    contract: str
    enabled: bool  # immutable capability snapshot; false for Off/Shadow/blocked

    def capture(self, connection: sqlite3.Connection, operation: uuid.UUID) -> InputManifest | None: ...
    def read(self, connection: sqlite3.Connection, pin: OwnerPin) -> OwnerHeader | None: ...
    def commit(self, connection: sqlite3.Connection, manifest: InputManifest) -> None: ...
    def permits_use(self, operation: uuid.UUID, pin: OwnerPin) -> bool: ...
    def use(self, connection: sqlite3.Connection, operation: uuid.UUID, pin: OwnerPin) -> None: ...


@dataclass(frozen=True)
class GateLimits:
    nodes: int = 64
    edges: int = 256
    depth: int = 16
    work: int = 4096

    def __post_init__(self):
        for value, maximum in ((self.nodes, 128), (self.edges, 512), (self.depth, 32), (self.work, 8192)):
            if type(value) is not int or not 1 <= value <= maximum:
                raise DependencyError("Invalid gate limit.")


@dataclass(frozen=True)
class DependencyDecision:
    """Audit result only, never a reusable authorization token."""
    allowed: bool
    reason: str
    impacts: tuple[RestrictionImpact, ...] = ()
    historical_existence: str = "retained"
    revalidation: str = "required"
    effect_force: str = "not_granted_by_dependency_infrastructure"
