from __future__ import annotations

import hashlib
import json
import os
from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum


DURABLE_ACTIVE_GATE_ENV = "WHOLE_MIND_PRIVATE_DURABLE_ACTIVE_GATE"
DURABLE_ACTIVATION_SCHEMA_VERSION = "whole-mind-private-durable-activation-v1"
_GENERATION_PREFIX = "wmdurable-v1:"


class DurableActivationState(StrEnum):
    BLOCKED = "blocked"
    READY = "ready"


class DurableActivationValidity(StrEnum):
    VALID = "valid"
    MALFORMED_EFFECTIVE_BLOCKED = "malformed_effective_blocked"
    ACCEPTANCE_PENDING_EFFECTIVE_BLOCKED = "acceptance_pending_effective_blocked"


@dataclass(frozen=True, slots=True)
class DurableActivationSnapshot:
    schema_version: str
    state: DurableActivationState
    validity: DurableActivationValidity
    generation: str

    def __post_init__(self) -> None:
        if self.schema_version != DURABLE_ACTIVATION_SCHEMA_VERSION:
            raise ValueError("Durable activation schema version is invalid.")
        if type(self.state) is not DurableActivationState:
            raise TypeError("Durable activation state must use DurableActivationState.")
        if type(self.validity) is not DurableActivationValidity:
            raise TypeError(
                "Durable activation validity must use DurableActivationValidity."
            )
        if (
            self.validity is not DurableActivationValidity.VALID
            and self.state is not DurableActivationState.BLOCKED
        ):
            raise ValueError("Unaccepted durable activation must fail closed.")
        if self.generation != _generation_for(
            schema_version=self.schema_version,
            state=self.state,
            validity=self.validity,
        ):
            raise ValueError("Durable activation generation does not match content.")


def _generation_for(
    *,
    schema_version: str,
    state: DurableActivationState,
    validity: DurableActivationValidity,
) -> str:
    material = json.dumps(
        {
            "schema_version": schema_version,
            "state": state.value,
            "validity": validity.value,
        },
        ensure_ascii=True,
        allow_nan=False,
        separators=(",", ":"),
        sort_keys=True,
    ).encode("utf-8")
    return _GENERATION_PREFIX + hashlib.sha256(material).hexdigest()


def build_durable_activation_snapshot(
    environment: Mapping[str, str] | None = None,
) -> DurableActivationSnapshot:
    source = os.environ if environment is None else environment
    raw = source.get(DURABLE_ACTIVE_GATE_ENV)
    validity = DurableActivationValidity.VALID
    if raw is None:
        state = DurableActivationState.BLOCKED
    else:
        try:
            state = DurableActivationState(raw.strip().lower())
        except (AttributeError, ValueError):
            state = DurableActivationState.BLOCKED
            validity = DurableActivationValidity.MALFORMED_EFFECTIVE_BLOCKED

    # F1-3B remains unaccepted and Stage 2D is INCOMPLETE. Configuration is
    # only a request, not proof of recovery or capability acceptance. Until a
    # separately reviewed activation contract exists, ordinary startup cannot
    # mint READY. Controlled tests may inject synthetic snapshots into create_app;
    # those snapshots are not production authorization or recovery evidence.
    if state is DurableActivationState.READY:
        state = DurableActivationState.BLOCKED
        validity = DurableActivationValidity.ACCEPTANCE_PENDING_EFFECTIVE_BLOCKED

    generation = _generation_for(
        schema_version=DURABLE_ACTIVATION_SCHEMA_VERSION,
        state=state,
        validity=validity,
    )
    return DurableActivationSnapshot(
        schema_version=DURABLE_ACTIVATION_SCHEMA_VERSION,
        state=state,
        validity=validity,
        generation=generation,
    )
