from __future__ import annotations

import dataclasses
import os
import unittest
from unittest import mock

from app.whole_mind.durable_activation import (
    DURABLE_ACTIVE_GATE_ENV,
    DURABLE_ACTIVATION_SCHEMA_VERSION,
    DurableActivationSnapshot,
    DurableActivationState,
    DurableActivationValidity,
    _generation_for,
    build_durable_activation_snapshot,
)


class DurableActivationTests(unittest.TestCase):
    def test_absent_configuration_is_blocked(self) -> None:
        snapshot = build_durable_activation_snapshot({})
        self.assertIs(snapshot.state, DurableActivationState.BLOCKED)
        self.assertIs(snapshot.validity, DurableActivationValidity.VALID)

    def test_explicit_blocked_is_valid_and_deterministic(self) -> None:
        first = build_durable_activation_snapshot({})
        second = build_durable_activation_snapshot({DURABLE_ACTIVE_GATE_ENV: " BLOCKED "})
        self.assertEqual(first, second)

    def test_ready_request_is_not_production_acceptance(self) -> None:
        for value in ("ready", " READY ", "Ready"):
            with self.subTest(value=value):
                snapshot = build_durable_activation_snapshot({DURABLE_ACTIVE_GATE_ENV: value})
                self.assertIs(snapshot.state, DurableActivationState.BLOCKED)
                self.assertIs(
                    snapshot.validity,
                    DurableActivationValidity.ACCEPTANCE_PENDING_EFFECTIVE_BLOCKED,
                )

    def test_actual_environment_ready_is_also_blocked(self) -> None:
        with mock.patch.dict(os.environ, {DURABLE_ACTIVE_GATE_ENV: "ready"}):
            snapshot = build_durable_activation_snapshot()
        self.assertIs(snapshot.state, DurableActivationState.BLOCKED)

    def test_invalid_input_is_blocked_without_leaking_value(self) -> None:
        for value in ("private-invalid-value", "", 123, None):
            with self.subTest(value=value):
                snapshot = build_durable_activation_snapshot({DURABLE_ACTIVE_GATE_ENV: value})
                self.assertIs(snapshot.state, DurableActivationState.BLOCKED)
                self.assertNotIn("private-invalid-value", repr(snapshot))

    def test_pending_and_malformed_are_distinguishable(self) -> None:
        pending = build_durable_activation_snapshot({DURABLE_ACTIVE_GATE_ENV: "ready"})
        malformed = build_durable_activation_snapshot({DURABLE_ACTIVE_GATE_ENV: "bad-mode"})
        self.assertNotEqual(pending.validity, malformed.validity)
        self.assertNotEqual(pending.generation, malformed.generation)

    def test_configuration_snapshot_is_immutable(self) -> None:
        snapshot = build_durable_activation_snapshot({})
        with self.assertRaises(dataclasses.FrozenInstanceError):
            snapshot.state = DurableActivationState.READY

    def test_bad_generation_is_rejected(self) -> None:
        snapshot = build_durable_activation_snapshot({})
        with self.assertRaises(ValueError):
            dataclasses.replace(snapshot, generation="not-the-content-hash")

    def test_unaccepted_state_cannot_claim_ready_even_with_matching_hash(self) -> None:
        for validity in (
            DurableActivationValidity.MALFORMED_EFFECTIVE_BLOCKED,
            DurableActivationValidity.ACCEPTANCE_PENDING_EFFECTIVE_BLOCKED,
        ):
            with self.subTest(validity=validity):
                with self.assertRaises(ValueError):
                    DurableActivationSnapshot(
                        schema_version=DURABLE_ACTIVATION_SCHEMA_VERSION,
                        state=DurableActivationState.READY,
                        validity=validity,
                        generation=_generation_for(
                            schema_version=DURABLE_ACTIVATION_SCHEMA_VERSION,
                            state=DurableActivationState.READY,
                            validity=validity,
                        ),
                    )


if __name__ == "__main__":
    unittest.main()
