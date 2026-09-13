from __future__ import annotations

import hashlib
import json
import os
from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum


RUNTIME_GATE_CONFIG_SCHEMA_VERSION = "whole-mind-runtime-gate-v1"
CHAT_INGRESS_MODE_ENV = "WHOLE_MIND_RUNTIME_TYPED_INGRESS_CHAT_MODE"
_GENERATION_PREFIX = "wmcfg-v1:"


class WholeMindMode(StrEnum):
    OFF = "off"
    SHADOW = "shadow"
    ACTIVE = "active"


class CapabilityKey(StrEnum):
    CHAT_TYPED_INGRESS = "chat_typed_ingress"


class IngressKind(StrEnum):
    HOME_CHAT_TURN = "home_chat_turn"


class ConfigurationValidity(StrEnum):
    VALID = "valid"
    MALFORMED_EFFECTIVE_OFF = "malformed_effective_off"


class ConfigurationErrorClass(StrEnum):
    NONE = "none"
    INVALID_CHAT_INGRESS_MODE = "invalid_chat_ingress_mode"


@dataclass(frozen=True, slots=True)
class GateKey:
    capability: CapabilityKey
    ingress_kind: IngressKind

    def __post_init__(self) -> None:
        if type(self.capability) is not CapabilityKey:
            raise TypeError("GateKey capability must come from the closed catalog.")
        if type(self.ingress_kind) is not IngressKind:
            raise TypeError("GateKey ingress kind must come from the closed catalog.")


CHAT_TYPED_INGRESS_GATE = GateKey(
    CapabilityKey.CHAT_TYPED_INGRESS,
    IngressKind.HOME_CHAT_TURN,
)
_COMPLETE_GATE_CATALOG = (CHAT_TYPED_INGRESS_GATE,)


@dataclass(frozen=True, slots=True)
class GateDecision:
    key: GateKey
    mode: WholeMindMode
    configuration_generation: str
    configuration_validity: ConfigurationValidity
    configuration_error_class: ConfigurationErrorClass


@dataclass(frozen=True, slots=True)
class RuntimeGateSnapshot:
    schema_version: str
    effective_gates: tuple[tuple[GateKey, WholeMindMode], ...]
    validity: ConfigurationValidity
    error_class: ConfigurationErrorClass
    generation: str

    def __post_init__(self) -> None:
        if self.schema_version != RUNTIME_GATE_CONFIG_SCHEMA_VERSION:
            raise ValueError("Runtime gate snapshot schema version is invalid.")
        if tuple(key for key, _ in self.effective_gates) != _COMPLETE_GATE_CATALOG:
            raise ValueError("Runtime gate snapshot must contain the complete catalog.")
        if any(type(mode) is not WholeMindMode for _, mode in self.effective_gates):
            raise TypeError("Runtime gate snapshot modes must use WholeMindMode.")
        valid_pair = (
            self.validity is ConfigurationValidity.VALID
            and self.error_class is ConfigurationErrorClass.NONE
        )
        malformed_pair = (
            self.validity is ConfigurationValidity.MALFORMED_EFFECTIVE_OFF
            and self.error_class
            is ConfigurationErrorClass.INVALID_CHAT_INGRESS_MODE
            and all(
                mode is WholeMindMode.OFF for _, mode in self.effective_gates
            )
        )
        if not (valid_pair or malformed_pair):
            raise ValueError("Runtime gate validity metadata is inconsistent.")
        expected_generation = _generation_for(
            schema_version=self.schema_version,
            effective_gates=self.effective_gates,
            validity=self.validity,
            error_class=self.error_class,
        )
        if self.generation != expected_generation:
            raise ValueError("Runtime gate snapshot generation does not match content.")

    def decide(self, key: GateKey) -> GateDecision:
        if type(key) is not GateKey:
            raise TypeError("Runtime gate lookup requires GateKey.")
        mode = WholeMindMode.OFF
        for configured_key, configured_mode in self.effective_gates:
            if configured_key == key:
                mode = configured_mode
                break
        return GateDecision(
            key=key,
            mode=mode,
            configuration_generation=self.generation,
            configuration_validity=self.validity,
            configuration_error_class=self.error_class,
        )


def _generation_for(
    *,
    schema_version: str,
    effective_gates: tuple[tuple[GateKey, WholeMindMode], ...],
    validity: ConfigurationValidity,
    error_class: ConfigurationErrorClass,
) -> str:
    material = {
        "schema_version": schema_version,
        "effective_gates": [
            {
                "capability": key.capability.value,
                "ingress_kind": key.ingress_kind.value,
                "mode": mode.value,
            }
            for key, mode in effective_gates
        ],
        "validity": validity.value,
        "error_class": error_class.value,
    }
    encoded = json.dumps(
        material,
        ensure_ascii=True,
        allow_nan=False,
        separators=(",", ":"),
        sort_keys=True,
    ).encode("utf-8")
    return _GENERATION_PREFIX + hashlib.sha256(encoded).hexdigest()


def build_runtime_gate_snapshot(
    environment: Mapping[str, str] | None = None,
) -> RuntimeGateSnapshot:
    source = os.environ if environment is None else environment
    configured_value = source.get(CHAT_INGRESS_MODE_ENV)
    validity = ConfigurationValidity.VALID
    error_class = ConfigurationErrorClass.NONE

    if configured_value is None:
        chat_mode = WholeMindMode.OFF
    else:
        try:
            chat_mode = WholeMindMode(configured_value.strip().lower())
        except (AttributeError, ValueError):
            chat_mode = WholeMindMode.OFF
            validity = ConfigurationValidity.MALFORMED_EFFECTIVE_OFF
            error_class = ConfigurationErrorClass.INVALID_CHAT_INGRESS_MODE

    configured = {CHAT_TYPED_INGRESS_GATE: chat_mode}
    effective_gates = tuple(
        (key, configured.get(key, WholeMindMode.OFF))
        for key in _COMPLETE_GATE_CATALOG
    )
    generation = _generation_for(
        schema_version=RUNTIME_GATE_CONFIG_SCHEMA_VERSION,
        effective_gates=effective_gates,
        validity=validity,
        error_class=error_class,
    )
    return RuntimeGateSnapshot(
        schema_version=RUNTIME_GATE_CONFIG_SCHEMA_VERSION,
        effective_gates=effective_gates,
        validity=validity,
        error_class=error_class,
        generation=generation,
    )
