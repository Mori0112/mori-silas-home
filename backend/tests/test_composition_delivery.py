import asyncio
from contextlib import closing
from pathlib import Path
from threading import Event
import unittest
import uuid

from app.db.connection import connect_existing_database
from app.recovery.audit import audit_database
from app.recovery.service import create_encrypted_backup, restore_encrypted_backup
from app.whole_mind.action import ActionId
from app.whole_mind.action_runtime import BoundaryCommand
from app.whole_mind.action_repository import ActionRepository
from app.whole_mind.action_recovery import audit
from app.whole_mind.action_scope import ConstraintRegistry
from app.whole_mind.budget_repository import BudgetRepository
from app.whole_mind.cause_admission import CauseAdmission
from app.whole_mind.cause_receipt import CauseReceiptId, CauseRevocation, RevocationKind
from app.whole_mind.cause_repository import CauseRepository
from app.whole_mind.identity import CANONICAL_SILAS_SUBJECT_ID as SUBJECT
from app.whole_mind.scene import SceneError, SceneId
from app.whole_mind.scene_recovery import inspect_effects
from tests import test_action_runtime as fixture
from tests import test_subjective_freshness as freshness
from tests.cause_test_support import ControlledCauseAuthority
from tests.recovery_test_support import configured_age_tools, create_clean_test_checkout, generate_pq_identity


class CompositionDeliveryTests(unittest.IsolatedAsyncioTestCase):
    setUp = fixture.ActionRuntimeTests.setUp
    app = fixture.ActionRuntimeTests.app
    body = fixture.ActionRuntimeTests.body
    send = fixture.ActionRuntimeTests.send
    action_id = fixture.ActionRuntimeTests.action_id
    provider_counts = fixture.ActionRuntimeTests.provider_counts

    async def test_cause_revocation_after_reserve_blocks_actual_typed_delivery(self):
        witnessed = []

        def revoke(phase):
            if phase != "reserved":
                return
            with closing(connect_existing_database(self.path)) as c:
                rid = CauseReceiptId.parse(c.execute("SELECT id FROM mind_cause_receipts ORDER BY id LIMIT 1").fetchone()[0])
                receipt = CauseRepository(c).get(rid)
                event = CauseRevocation(uuid.uuid4(), SUBJECT, RevocationKind.ROOT, uuid.uuid4(),
                    "controlled-active", "explicit-composition-test", 0, None, receipt.roots[0], None)
                result = CauseAdmission(c, authority=ControlledCauseAuthority(event)).revoke(event.operation)
                witnessed.append((event, result.admitted))

        app = self.app(hook=revoke)
        self.action.authorize = lambda s, a, op: op != "dispatch"
        async with app.router.lifespan_context(app):
            _, response = await self.send(app, self.body())
            self.assertEqual(response["data"]["turn"]["status"], "completed")
            self.action.authorize = lambda s, a, op: True
            result = app.state.whole_mind_action_ingress.run_delivery_page()
        self.assertEqual(len(witnessed), 1, "Cause hook did not complete")
        event, admitted = witnessed[0]
        self.assertTrue(admitted)
        self.assertEqual(CauseRepository(self.c).read_revocation(event.operation), event)
        report = result["reports"][0][1]
        self.assertEqual(report["local_stage"], "not_handed_off")
        self.assertEqual(self.external.calls, 0)
        self.assertEqual(self.c.execute("SELECT COUNT(*) FROM mind_actions").fetchone()[0], 1)
        self.assertEqual(BudgetRepository(self.c).read(report["reservation"])["state"], "cancelled_unsent")
        audit(self.c)

    async def disabled_old_ports(self, mode, accepted):
        entered, release = Event(), Event()
        hook_failures = []

        def pause(phase):
            if phase == "external_returned":
                entered.set()
                if not release.wait(15):
                    hook_failures.append("barrier timeout")
                    raise AssertionError(hook_failures[-1])

        old = self.app(hook=pause)
        ingress = old.state.whole_mind_action_ingress
        async with old.router.lifespan_context(old):
            task = asyncio.create_task(self.send(old, self.body()))
            try:
                self.assertTrue(await asyncio.to_thread(entered.wait, 10))
                aid = self.action_id()
                r = ActionRepository(self.c).state(aid)["reservation"]
                evidence = self.external.receipts[-1]
                newer = self.app(mode=mode, accepted=accepted)
                async with newer.router.lifespan_context(newer):
                    before = self.event_counts()
                    release.set()
                    _, response = await asyncio.wait_for(task, 15)
                    self.assertEqual(response["data"]["turn"]["status"], "completed")
                    for invoke in (
                        lambda: ingress.run_delivery_page(), lambda: ingress.retry_action(aid),
                        lambda: ingress.reconcile_action(aid),
                        lambda: ingress.accept_boundary_event(BoundaryCommand(SUBJECT, aid, "controlled cancellation")),
                        lambda: ingress.accept_evidence(aid, r, evidence)):
                        with self.assertRaises(SceneError):
                            invoke()
                    self.assertEqual(self.event_counts(), before)
                    self.assertEqual(BudgetRepository(self.c).read(r)["state"], "handed_off")
            finally:
                release.set()
                await asyncio.wait_for(task, 15)
        self.assertEqual(hook_failures, [])
        self.assertEqual(self.provider_counts()[:3], (1, 1, 1))
        restored_active = self.app()
        async with restored_active.router.lifespan_context(restored_active):
            restored_active.state.whole_mind_action_ingress.accept_evidence(aid, r, evidence)
            restored_active.state.whole_mind_action_ingress.accept_evidence(aid, r, evidence)
        self.assertEqual(BudgetRepository(self.c).read(r)["state"], "settled")
        self.assertEqual(ActionRepository(self.c).state(aid)["delivery"], "delivered")
        self.assertEqual(self.external.calls, 1)
        audit(self.c)

    async def test_off_old_ports_preserve_inflight_and_authorized_late_receipt(self):
        await self.disabled_old_ports("off", True)

    async def test_shadow_old_ports_preserve_inflight_and_authorized_late_receipt(self):
        await self.disabled_old_ports("shadow", True)

    async def test_blocked_old_ports_preserve_inflight_and_authorized_late_receipt(self):
        await self.disabled_old_ports("active", False)

    def event_counts(self):
        return tuple(self.c.execute("SELECT COUNT(*) FROM " + table).fetchone()[0] for table in
            ("mind_budget_events", "mind_outbox_events", "mind_action_outcomes", "mind_constraint_resolutions"))

    async def test_pending_notice_unknown_restart_withdrawal_and_real_restore(self):
        app = self.app(operation="announce_scope_restriction")
        self.external.exit_after = "effect"
        async with app.router.lifespan_context(app):
            _, response = await self.send(app, self.body())
        self.assertEqual(response["data"]["turn"]["status"], "completed")
        aid = self.action_id()
        action = ActionRepository(self.c).read(aid)
        sid = SceneId(uuid.UUID(action["scene"]))
        chain = action["chain"]
        self.assertEqual(ActionRepository(self.c).state(aid)["delivery"], "unknown")
        self.assertEqual(self.provider_counts()[:3], (1, 1, 0))
        self.assertEqual(len(ConstraintRegistry(self.c).active(SUBJECT.to_database(), "test-inbox")), 1)
        calls = self.external.calls
        restarted = self.app(operation="announce_scope_restriction")
        async with restarted.router.lifespan_context(restarted):
            report = inspect_effects(self.c, sid)
            self.assertEqual((report.stage, report.delivery_stage), ("completed", "unknown"))
            self.assertFalse(report.blockers)
        self.assertEqual(self.external.calls, calls)
        self.assertEqual(ActionRepository(self.c).read(aid)["chain"], chain)
        freshness.SubjectiveFreshnessTests.withdraw(self)
        freshness.SubjectiveFreshnessTests.assert_withdrawn(self)
        self.assertEqual(len(ConstraintRegistry(self.c).active(SUBJECT.to_database(), "test-inbox")), 1)
        expected = audit(self.c)
        tools = configured_age_tools()
        self.assertIsNotNone(tools)
        root = Path(self.tmp.name)
        _, revision = create_clean_test_checkout(root)
        identity = root / "test-identity"
        recipient = generate_pq_identity(tools.keygen, identity)
        artifact, receipt, target = root / "pending.age", root / "receipt.json", root / "restored.sqlite3"
        backup = create_encrypted_backup(source_database_path=self.path, encrypted_artifact_path=artifact,
            receipt_path=receipt, repository_revision=revision, age_tool=tools.verified, recipients=(recipient,), created_at_ms=1000)
        restored = restore_encrypted_backup(encrypted_artifact_path=artifact, receipt_path=receipt, identity_path=identity,
            target_database_path=target, repository_revision=revision, age_tool=tools.verified)
        self.assertEqual(backup.audit, restored.audit)
        self.path = target
        restored_app = self.app(operation="announce_scope_restriction")
        async with restored_app.router.lifespan_context(restored_app):
            with self.assertRaises(SceneError):
                restored_app.state.whole_mind_action_ingress.reconcile_action(aid)
        with closing(connect_existing_database(target)) as c:
            self.assertEqual(audit(c), expected)
            self.assertEqual(len(ConstraintRegistry(c).active(SUBJECT.to_database(), "test-inbox")), 1)
            self.assertTrue(BudgetRepository(c).read("control")["quarantined"])
            self.assertEqual(ActionRepository(c).read(aid)["chain"], chain)
        self.assertEqual(self.external.calls, calls)
        audit_database(target, repository_revision=revision)
