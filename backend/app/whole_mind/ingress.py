from __future__ import annotations

import uuid
from dataclasses import dataclass
from enum import StrEnum
from typing import Protocol, runtime_checkable

from .identity import SubjectId, SubjectRecord
from .runtime_gate import (
    CapabilityKey,
    GateDecision,
    IngressKind,
    WholeMindMode,
)


INGRESS_ID_NAMESPACE_NAME = "https://mori-silas.invalid/whole-mind/ingress-gate"
INGRESS_ID_NAMESPACE = uuid.uuid5(uuid.NAMESPACE_URL, INGRESS_ID_NAMESPACE_NAME)


class IngressAuthority(StrEnum):
    PRE_ADMISSION_OBSERVATION_ONLY = "pre_admission_observation_only"


class ShadowProvenance(StrEnum):
    DISCARDABLE_SHADOW = "discardable_shadow"


@dataclass(frozen=True, slots=True)
class IngressId:
    value: uuid.UUID

    def __post_init__(self) -> None:
        if type(self.value) is not uuid.UUID:
            raise TypeError("IngressId requires a UUID value.")

    def __str__(self) -> str:
        return str(self.value)


@runtime_checkable
class IngressSourceReference(Protocol):
    @property
    def source_kind(self) -> str: ...

    def correlation_material(self) -> str: ...


@dataclass(frozen=True, slots=True)
class ChatTurnSourceRef:
    session_id: uuid.UUID
    client_turn_id: uuid.UUID
    request_hash: str

    def __post_init__(self) -> None:
        if type(self.session_id) is not uuid.UUID:
            raise TypeError("Chat source session_id must be UUID.")
        if type(self.client_turn_id) is not uuid.UUID:
            raise TypeError("Chat source client_turn_id must be UUID.")
        if (
            type(self.request_hash) is not str
            or len(self.request_hash) != 64
            or any(character not in "0123456789abcdef" for character in self.request_hash)
        ):
            raise ValueError("Chat source request_hash must be lowercase SHA-256 hex.")

    @property
    def source_kind(self) -> str:
        return "home_chat_turn_attempt"

    def correlation_material(self) -> str:
        return ":".join(
            (
                self.source_kind,
                str(self.session_id),
                str(self.client_turn_id),
                self.request_hash,
            )
        )


@dataclass(frozen=True, slots=True)
class IngressGateEnvelope:
    schema_version: str
    ingress_id: IngressId
    ingress_kind: IngressKind
    subject_id: SubjectId
    capability: CapabilityKey
    configuration_generation: str
    source_ref: IngressSourceReference
    authority: IngressAuthority

    def __post_init__(self) -> None:
        if type(self.ingress_id) is not IngressId:
            raise TypeError("Ingress gate envelope requires IngressId.")
        if type(self.ingress_kind) is not IngressKind:
            raise TypeError("Ingress gate envelope requires IngressKind.")
        if type(self.subject_id) is not SubjectId:
            raise TypeError("Ingress gate envelope requires SubjectId.")
        if type(self.capability) is not CapabilityKey:
            raise TypeError("Ingress gate envelope requires CapabilityKey.")
        if not isinstance(self.source_ref, IngressSourceReference):
            raise TypeError("Ingress gate envelope requires typed source provenance.")
        if self.authority is not IngressAuthority.PRE_ADMISSION_OBSERVATION_ONLY:
            raise ValueError("F1-2 ingress material is observation-only.")


@dataclass(frozen=True, slots=True)
class ShadowIngressObservation:
    envelope: IngressGateEnvelope
    provenance: ShadowProvenance = ShadowProvenance.DISCARDABLE_SHADOW

    def __post_init__(self) -> None:
        if type(self.envelope) is not IngressGateEnvelope:
            raise TypeError("Shadow observation requires IngressGateEnvelope.")
        if self.provenance is not ShadowProvenance.DISCARDABLE_SHADOW:
            raise ValueError("F1-2 Shadow material must remain discardable.")


class ShadowIngressObserver(Protocol):
    def observe(self, observation: ShadowIngressObservation) -> None: ...


class NoOpShadowIngressObserver:
    def observe(self, observation: ShadowIngressObservation) -> None:
        if type(observation) is not ShadowIngressObservation:
            raise TypeError("Observer requires ShadowIngressObservation.")


def build_chat_shadow_observation(
    *,
    decision: GateDecision,
    subject: SubjectRecord,
    session_id: uuid.UUID,
    client_turn_id: uuid.UUID,
    request_hash: str,
) -> ShadowIngressObservation:
    if decision.mode is not WholeMindMode.SHADOW:
        raise ValueError("Shadow observation requires a Shadow gate decision.")
    source_ref = ChatTurnSourceRef(
        session_id=session_id,
        client_turn_id=client_turn_id,
        request_hash=request_hash,
    )
    ingress_id = IngressId(
        uuid.uuid5(
            INGRESS_ID_NAMESPACE,
            ":".join(
                (
                    decision.key.ingress_kind.value,
                    source_ref.correlation_material(),
                )
            ),
        )
    )
    envelope = IngressGateEnvelope(
        schema_version="whole-mind-ingress-gate-v1",
        ingress_id=ingress_id,
        ingress_kind=decision.key.ingress_kind,
        subject_id=subject.id,
        capability=decision.key.capability,
        configuration_generation=decision.configuration_generation,
        source_ref=source_ref,
        authority=IngressAuthority.PRE_ADMISSION_OBSERVATION_ONLY,
    )
    return ShadowIngressObservation(envelope=envelope)


def deliver_shadow_observation(
    observer: ShadowIngressObserver,
    observation: ShadowIngressObservation,
) -> bool:
    try:
        observer.observe(observation)
    except Exception:
        return False
    return True
