"""Proposed F1-8 final-review regressions; NOT RUN in the review sandbox.

Run with the project's EXISTING supported backend launcher and a disposable,
fully migrated Home. Based on submitted HEAD 503cc54919c9d9b84035f13b58b6fde9d0937607.
This file is a proposed witness, not proof of supported-environment failure.

The expiry test wraps the REAL final gate and advances only the trusted test
clock after that gate finishes. It does not substitute an allowed result, bypass
owners, suppress SQL guards, or sleep for an entire lease. Assertions/markers
are checked outside hooks so the application's failure handling cannot hide them.
"""
from __future__ import annotations

import unittest
import uuid
import sqlite3
from dataclasses import replace
from unittest.mock import patch

from app.whole_mind.action import ActionId
from app.whole_mind.action_recovery import audit
from app.whole_mind.budget import BudgetError
from app.whole_mind.budget_repository import BudgetRepository
from app.whole_mind.scene import SceneError, canonical
from app.db.connection import immediate_transaction
from app.whole_mind.runtime_gate import build_runtime_gate_snapshot, CHAT_INGRESS_MODE_ENV
from tests import test_action_runtime as fixture
from tests.action_test_support import output


class ActionFinalReviewTests(unittest.IsolatedAsyncioTestCase):
    # Import the module rather than its TestCase class; do not rediscover all
    # inherited fixture tests and report them as new review tests.
    setUp = fixture.ActionRuntimeTests.setUp
    app = fixture.ActionRuntimeTests.app
    body = fixture.ActionRuntimeTests.body
    send = fixture.ActionRuntimeTests.send
    states = fixture.ActionRuntimeTests.states
    action_id = fixture.ActionRuntimeTests.action_id
    provider_counts = fixture.ActionRuntimeTests.provider_counts

    async def prepare_one(self, app):
        self.action.authorize = lambda subject, action, op: op != "dispatch"
        try:
            _, result = await self.send(app, self.body("final review: prepare only"))
            self.assertEqual(result["data"]["turn"]["status"], "completed", result)
            self.assertEqual(self.c.execute("SELECT COUNT(*) FROM mind_actions").fetchone()[0], 1)
            self.assertEqual(self.external.calls, 0)
            return self.action_id()
        finally:
            self.action.authorize = lambda subject, action, op: True

    def handoffs(self, aid):
        return self.c.execute(
            "SELECT COUNT(*) FROM mind_outbox_events WHERE action_id=? "
            "AND json_extract(command_json,'$.kind')='handoff'", (aid.encode(),)
        ).fetchone()[0]

    def try_handoff(self, runtime, action, permit, reservation, wire):
        # Only named expected refusals are permitted. Unrelated errors remain
        # actual test errors rather than being counted as successful rejection.
        try:
            return runtime.handoff(action, permit, reservation, wire) is True
        except (SceneError, BudgetError):
            return False

    async def test_r1_expiry_after_real_final_gate_refuses_atomic_handoff(self):
        app = self.app()
        async with app.router.lifespan_context(app):
            aid = await self.prepare_one(app)
            tick = [self.action.clock()]
            self.action.clock = lambda: tick[0]
            runtime = app.state.whole_mind_action_ingress.bind(self.c)
            action = runtime.access("dispatch", aid, spending=True)
            permit = runtime.claim(aid, "dispatch")
            reservation, wire = runtime.reserve(action, permit, "dispatch", False)
            deadline = runtime.repo.state(aid)["deadline"]
            real_gate = runtime.gate
            completed_gate = []

            def cross_deadline(*args, **kwargs):
                allowed = real_gate(*args, **kwargs)
                if allowed:
                    completed_gate.append(True)
                    tick[0] = deadline
                return allowed

            with patch.object(runtime, "gate", side_effect=cross_deadline):
                accepted = self.try_handoff(runtime, action, permit, reservation, wire)

            self.assertEqual(completed_gate, [True], "Real authority gate did not finish")
            self.assertFalse(accepted, "Expired delivery holder accepted a new handoff")
            self.assertEqual(self.handoffs(aid), 0, "Outbox handoff survived refusal")
            self.assertIn(BudgetRepository(self.c).read(reservation["id"])["state"],
                          ("reserved", "cancelled_unsent"), "Budget handoff survived refusal")
            self.assertEqual(self.external.calls, 0)
            self.assertFalse(self.c.in_transaction)
            audit(self.c)
            BudgetRepository(self.c).audit_recovery_state()

    async def test_r1_live_final_gate_control_keeps_valid_handoff_auditable(self):
        app = self.app()
        async with app.router.lifespan_context(app):
            aid = await self.prepare_one(app)
            tick = [self.action.clock()]
            self.action.clock = lambda: tick[0]
            runtime = app.state.whole_mind_action_ingress.bind(self.c)
            action = runtime.access("dispatch", aid, spending=True)
            permit = runtime.claim(aid, "dispatch")
            reservation, wire = runtime.reserve(action, permit, "dispatch", False)
            deadline = runtime.repo.state(aid)["deadline"]
            real_gate = runtime.gate
            completed_gate = []

            def finish_before_deadline(*args, **kwargs):
                allowed = real_gate(*args, **kwargs)
                if allowed:
                    completed_gate.append(True)
                    tick[0] = deadline - 1
                return allowed

            with patch.object(runtime, "gate", side_effect=finish_before_deadline):
                accepted = runtime.handoff(action, permit, reservation, wire)
            self.assertEqual(completed_gate, [True])
            self.assertTrue(accepted)
            self.assertEqual(self.handoffs(aid), 1)
            self.assertEqual(BudgetRepository(self.c).read(reservation["id"])["state"], "handed_off")
            # Deliberately do not call the provider: valid handoff may remain
            # unknown, and the historical audit must still accept its evidence.
            self.assertEqual(self.external.calls, 0)
            audit(self.c)
            BudgetRepository(self.c).audit_recovery_state()

    async def test_r1_already_expired_control_still_refuses(self):
        app = self.app()
        async with app.router.lifespan_context(app):
            aid = await self.prepare_one(app)
            tick = [self.action.clock()]
            self.action.clock = lambda: tick[0]
            runtime = app.state.whole_mind_action_ingress.bind(self.c)
            action = runtime.access("dispatch", aid, spending=True)
            permit = runtime.claim(aid, "dispatch")
            reservation, wire = runtime.reserve(action, permit, "dispatch", False)
            tick[0] = runtime.repo.state(aid)["deadline"]
            self.assertFalse(self.try_handoff(runtime, action, permit, reservation, wire))
            self.assertEqual(self.handoffs(aid), 0)
            self.assertIn(BudgetRepository(self.c).read(reservation["id"])["state"],
                          ("reserved", "cancelled_unsent"))
            self.assertEqual(self.external.calls, 0)
            audit(self.c)
            BudgetRepository(self.c).audit_recovery_state()

    async def prepare_two(self, app):
        self.action.authorize = lambda subject, action, op: op != "dispatch"
        try:
            for target in ("test-inbox", "other-inbox"):
                self.adapter.output = canonical(output(target=target)).encode()
                _, result = await self.send(app, self.body("final review: " + target))
                self.assertEqual(result["data"]["turn"]["status"], "completed", result)
        finally:
            self.action.authorize = lambda subject, action, op: True
        rows = self.c.execute("SELECT id FROM mind_actions ORDER BY id").fetchall()
        self.assertEqual(len(rows), 2)
        self.assertEqual(self.external.calls, 0)
        return tuple(ActionId(uuid.UUID(row[0])) for row in rows)

    def drive_bounded_pages(self, ingress, runtime, second):
        cursor = ""
        visited = set()
        for _ in range(3):
            calls_before = self.external.calls
            # A raw exception here must remain a failure; do not swallow busy or
            # denied-item errors in the fixture and call that pagination success.
            page = ingress.run_delivery_page(after=cursor)
            self.assertIsInstance(page, dict)
            self.assertIn("reports", page)
            self.assertIn("next_cursor", page)
            self.assertLessEqual(self.external.calls - calls_before, 1)
            if runtime.repo.state(second)["delivery"] == "delivered":
                return
            next_cursor = page["next_cursor"]
            self.assertIsInstance(next_cursor, str, "Unrelated pending Action lost continuation")
            self.assertTrue(next_cursor)
            self.assertGreater(next_cursor, cursor)
            self.assertNotIn(next_cursor, visited)
            visited.add(next_cursor)
            cursor = next_cursor
        self.fail("Returned continuation did not reach the second eligible Action")

    async def test_r2_busy_first_item_does_not_starve_next_action(self):
        app = self.app()
        async with app.router.lifespan_context(app):
            first, second = await self.prepare_two(app)
            tick = [self.action.clock()]
            self.action.clock = lambda: tick[0]  # first remains legitimately held
            ingress = app.state.whole_mind_action_ingress
            runtime = ingress.bind(self.c)
            permit = runtime.claim(first, "dispatch")
            action = runtime.access("dispatch", first, spending=True)
            reservation, _ = runtime.reserve(action, permit, "dispatch", False)
            before = runtime.repo.state(first)
            page = ingress.run_delivery_page()
            self.assertEqual(page["reports"][0][1]["reason"], "busy")
            self.assertEqual(page["reports"][0][1]["local_stage"], "not_handed_off")
            self.assertEqual(page["next_cursor"], first.encode())
            self.assertEqual(self.external.calls, 0)
            self.drive_bounded_pages(ingress, runtime, second)
            after = runtime.repo.state(first)
            self.assertEqual((after["worker"], after["fence"]), (permit.worker, permit.fence))
            self.assertEqual(after["delivery"], "prepared")
            self.assertEqual(after["reservation"], before["reservation"])
            self.assertEqual(BudgetRepository(self.c).read(reservation["id"])["state"], "reserved")
            self.assertEqual(self.handoffs(first), 0)
            self.assertEqual(self.provider_counts(), (1, 1, 1, 1))
            audit(self.c)
            BudgetRepository(self.c).audit_recovery_state()

    async def test_r2_denied_first_item_does_not_starve_next_action(self):
        app = self.app()
        async with app.router.lifespan_context(app):
            first, second = await self.prepare_two(app)
            self.action.authorize = lambda subject, action, op: not (op == "dispatch" and action == first)
            ingress = app.state.whole_mind_action_ingress
            runtime = ingress.bind(self.c)
            page = ingress.run_delivery_page()
            self.assertEqual(page["reports"][0][1]["reason"], "operation_refused")
            self.assertEqual(page["next_cursor"], first.encode())
            self.assertEqual(self.external.calls, 0)
            self.drive_bounded_pages(ingress, runtime, second)
            self.assertEqual(runtime.repo.state(first)["delivery"], "prepared")
            self.assertEqual(self.handoffs(first), 0)
            self.assertEqual(self.provider_counts(), (1, 1, 1, 1))
            audit(self.c)
            BudgetRepository(self.c).audit_recovery_state()

    async def test_r1_checked_instant_is_recorded_and_late_evidence_survives_lease_loss(self):
        app = self.app()
        async with app.router.lifespan_context(app):
            aid = await self.prepare_one(app)
            tick = [self.action.clock()]
            self.action.clock = lambda: tick[0]
            runtime = app.state.whole_mind_action_ingress.bind(self.c)
            action = runtime.access("dispatch", aid, spending=True)
            permit = runtime.claim(aid, "dispatch")
            reservation, wire = runtime.reserve(action, permit, "dispatch", False)
            deadline = runtime.repo.state(aid)["deadline"]
            tick[0] = deadline - 1
            real_budget = runtime.budget

            def cross_after_acceptance(*args, **kwargs):
                result = real_budget(*args, **kwargs)
                tick[0] = deadline
                return result

            with patch.object(runtime, "budget", side_effect=cross_after_acceptance):
                self.assertTrue(runtime.handoff(action, permit, reservation, wire))
            self.assertEqual(runtime.repo.state(aid)["updated"], deadline - 1)
            with self.assertRaises(SceneError):
                runtime.check(action, permit)
            evidence = self.external.invoke(wire)
            result = runtime.accept_evidence(aid, reservation["id"], evidence)
            self.assertEqual(result["fact"], "delivered")
            self.assertEqual(BudgetRepository(self.c).read(reservation["id"])["state"], "settled")
            self.assertEqual(self.provider_counts(), (1, 1, 1, 1))
            audit(self.c)
            BudgetRepository(self.c).audit_recovery_state()

    async def test_r1_owner_rejects_expired_handoff_even_without_runtime_check(self):
        app = self.app()
        async with app.router.lifespan_context(app):
            aid = await self.prepare_one(app)
            runtime = app.state.whole_mind_action_ingress.bind(self.c)
            action = runtime.access("dispatch", aid, spending=True)
            permit = runtime.claim(aid, "dispatch")
            reservation, _ = runtime.reserve(action, permit, "dispatch", False)
            before = runtime.repo.state(aid)
            with self.assertRaisesRegex(SceneError, "holder expired"):
                with immediate_transaction(self.c):
                    runtime.repo.append(aid, "handoff", dict(reservation=reservation["id"]), before["deadline"])
            self.assertEqual(runtime.repo.state(aid), before)
            self.assertEqual(self.handoffs(aid), 0)
            audit(self.c)

    async def test_r2_global_grant_or_deployment_revocation_is_not_item_refusal(self):
        app = self.app()
        async with app.router.lifespan_context(app):
            first, _ = await self.prepare_two(app)
            ingress = app.state.whole_mind_action_ingress
            runtime = ingress.bind(self.c)
            runtime.claim(first, "dispatch")
            before = runtime.repo.state(first)
            gate = self.action.gate
            self.action.gate = replace(gate, operations=gate.operations - {"dispatch"})
            with self.assertRaises(SceneError):
                ingress.run_delivery_page()
            self.action.gate = gate
            self.action.authorize = lambda subject, action, op: op != "dispatch"
            with self.assertRaises(SceneError):
                ingress.run_delivery_page()
            self.action.authorize = lambda subject, action, op: True
            for mode in ("off", "shadow"):
                app.state.whole_mind_runtime_gate = build_runtime_gate_snapshot({CHAT_INGRESS_MODE_ENV: mode})
                with self.assertRaises(SceneError):
                    ingress.run_delivery_page()
            app.state.whole_mind_runtime_gate = build_runtime_gate_snapshot({CHAT_INGRESS_MODE_ENV: "active"})
            app.state.whole_mind_scene_admitted = False
            with self.assertRaises(SceneError):
                ingress.run_delivery_page()
            self.assertEqual(runtime.repo.state(first), before)
            self.assertEqual(self.external.calls, 0)

    async def test_r2_sql_and_missing_owner_evidence_are_not_busy(self):
        app = self.app()
        async with app.router.lifespan_context(app):
            first, _ = await self.prepare_two(app)
            runtime = app.state.whole_mind_action_ingress.bind(self.c)
            runtime.claim(first, "dispatch")
            before = runtime.repo.state(first)
            for failure in (sqlite3.OperationalError("injected SQL failure"), SceneError("Missing owner evidence")):
                with patch.object(runtime.repo, "read", side_effect=failure):
                    with self.assertRaises(type(failure)):
                        runtime.run_delivery_page()
            with patch.object(runtime, "source", side_effect=SceneError("Missing source acceptance")):
                with self.assertRaisesRegex(SceneError, "Missing source acceptance"):
                    runtime.run_delivery_page()
            self.assertEqual(runtime.repo.state(first), before)
            self.assertEqual(self.external.calls, 0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
