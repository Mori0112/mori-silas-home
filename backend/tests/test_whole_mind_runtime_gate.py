from __future__ import annotations

import dataclasses
import unittest

from app.whole_mind.runtime_gate import (
    CHAT_INGRESS_MODE_ENV,
    CHAT_TYPED_INGRESS_GATE,
    CapabilityKey,
    ConfigurationErrorClass,
    ConfigurationValidity,
    GateKey,
    IngressKind,
    RuntimeGateSnapshot,
    WholeMindMode,
    build_runtime_gate_snapshot,
)


class RuntimeGateSnapshotTests(unittest.TestCase):
    def test_default_is_valid_scoped_off(self) -> None:
        snapshot = build_runtime_gate_snapshot({})

        decision = snapshot.decide(CHAT_TYPED_INGRESS_GATE)

        self.assertEqual(decision.mode, WholeMindMode.OFF)
        self.assertEqual(snapshot.validity, ConfigurationValidity.VALID)
        self.assertEqual(snapshot.error_class, ConfigurationErrorClass.NONE)
        self.assertEqual(len(snapshot.effective_gates), 1)
        self.assertEqual(snapshot.effective_gates[0][0], CHAT_TYPED_INGRESS_GATE)

    def test_each_legal_mode_is_parsed_from_server_configuration(self) -> None:
        for raw, expected in (
            ("off", WholeMindMode.OFF),
            (" SHADOW ", WholeMindMode.SHADOW),
            ("ACTIVE", WholeMindMode.ACTIVE),
        ):
            with self.subTest(raw=raw):
                snapshot = build_runtime_gate_snapshot(
                    {CHAT_INGRESS_MODE_ENV: raw}
                )
                self.assertEqual(
                    snapshot.decide(CHAT_TYPED_INGRESS_GATE).mode,
                    expected,
                )
                self.assertEqual(snapshot.validity, ConfigurationValidity.VALID)

    def test_snapshot_is_immutable_after_source_changes(self) -> None:
        environment = {CHAT_INGRESS_MODE_ENV: "shadow"}
        snapshot = build_runtime_gate_snapshot(environment)
        generation = snapshot.generation

        environment[CHAT_INGRESS_MODE_ENV] = "active"

        self.assertEqual(
            snapshot.decide(CHAT_TYPED_INGRESS_GATE).mode,
            WholeMindMode.SHADOW,
        )
        self.assertEqual(snapshot.generation, generation)
        with self.assertRaises(dataclasses.FrozenInstanceError):
            snapshot.generation = "changed"  # type: ignore[misc]

    def test_generation_is_deterministic_and_changes_with_effective_mode(self) -> None:
        first = build_runtime_gate_snapshot({CHAT_INGRESS_MODE_ENV: "shadow"})
        second = build_runtime_gate_snapshot({CHAT_INGRESS_MODE_ENV: "shadow"})
        active = build_runtime_gate_snapshot({CHAT_INGRESS_MODE_ENV: "active"})

        self.assertEqual(first.generation, second.generation)
        self.assertNotEqual(first.generation, active.generation)
        self.assertRegex(first.generation, r"^wmcfg-v1:[0-9a-f]{64}$")

    def test_malformed_config_is_observable_effective_off(self) -> None:
        malformed = build_runtime_gate_snapshot(
            {CHAT_INGRESS_MODE_ENV: "private-invalid-value"}
        )
        legal_off = build_runtime_gate_snapshot(
            {CHAT_INGRESS_MODE_ENV: "off"}
        )

        self.assertEqual(
            malformed.decide(CHAT_TYPED_INGRESS_GATE).mode,
            WholeMindMode.OFF,
        )
        self.assertEqual(
            malformed.validity,
            ConfigurationValidity.MALFORMED_EFFECTIVE_OFF,
        )
        self.assertEqual(
            malformed.error_class,
            ConfigurationErrorClass.INVALID_CHAT_INGRESS_MODE,
        )
        self.assertNotEqual(malformed.generation, legal_off.generation)
        self.assertNotIn("private-invalid-value", malformed.generation)

    def test_snapshot_has_no_universal_enable_switch(self) -> None:
        snapshot = build_runtime_gate_snapshot(
            {CHAT_INGRESS_MODE_ENV: "shadow"}
        )

        self.assertFalse(hasattr(snapshot, "whole_mind_enabled"))

    def test_incomplete_scope_map_cannot_form_an_acceptance_snapshot(self) -> None:
        complete = build_runtime_gate_snapshot({})

        with self.assertRaises(ValueError):
            RuntimeGateSnapshot(
                schema_version=complete.schema_version,
                effective_gates=(),
                validity=complete.validity,
                error_class=complete.error_class,
                generation=complete.generation,
            )

    def test_gate_key_rejects_caller_defined_strings(self) -> None:
        with self.assertRaises(TypeError):
            GateKey(
                "chat_typed_ingress",  # type: ignore[arg-type]
                IngressKind.HOME_CHAT_TURN,
            )
        with self.assertRaises(TypeError):
            GateKey(
                CapabilityKey.CHAT_TYPED_INGRESS,
                "home_chat_turn",  # type: ignore[arg-type]
            )


if __name__ == "__main__":
    unittest.main()
