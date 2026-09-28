from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from dataclasses import replace
import json
import sqlite3
import threading
import uuid
import unittest

from app.db.connection import connect_existing_database, immediate_transaction
from app.whole_mind.action import ActionId, ActionGateSnapshot, identity
from app.whole_mind.action_runtime import BoundaryCommand
from app.whole_mind.action_repository import ActionRepository
from app.whole_mind.action_scope import CapabilityScopeRepository
from app.whole_mind.action_recovery import audit, history_page
from app.whole_mind.budget_repository import BudgetRepository
from app.whole_mind.identity import CANONICAL_SILAS_SUBJECT_ID as SUBJECT, SubjectId
from app.whole_mind.scene import SceneError, SceneId, canonical
from app.whole_mind.scene_recovery import inspect_effects
from app.whole_mind.subjective_commit import DecisionRepository
from tests import test_action_runtime as fixture
from tests.action_test_support import output
from tests import test_subjective_freshness as freshness


class ActionBoundaryTests(unittest.IsolatedAsyncioTestCase):
    setUp=fixture.ActionRuntimeTests.setUp;body=fixture.ActionRuntimeTests.body;send=fixture.ActionRuntimeTests.send;app=fixture.ActionRuntimeTests.app
    states=fixture.ActionRuntimeTests.states;action_id=fixture.ActionRuntimeTests.action_id
    runtime=fixture.ActionRuntimeTests.runtime;provider_counts=fixture.ActionRuntimeTests.provider_counts

    async def prepared(self, app):
        self.action.authorize=lambda s,a,op:op!="dispatch"
        _,result=await self.send(app,self.body())
        self.assertEqual(result["data"]["turn"]["status"],"completed",result)
        self.action.authorize=lambda s,a,op:True
        return self.action_id()

    async def test_independent_gate_default_and_target_do_not_self_authorize(self):
        app=self.app();self.action.gate=ActionGateSnapshot()
        async with app.router.lifespan_context(app):
            _,result=await self.send(app,self.body())
        self.assertEqual(result["data"]["turn"]["status"],"failed")
        self.assertEqual(self.external.calls,0)
        self.assertEqual(self.c.execute("SELECT COUNT(*) FROM mind_actions").fetchone()[0],0)

    async def test_forged_cross_subject_boundary_rejected_before_writes(self):
        app=self.app()
        async with app.router.lifespan_context(app):
            aid=await self.prepared(app)
            before=self.c.total_changes
            command=BoundaryCommand(SubjectId.from_database(str(uuid.uuid4())),aid,"foreign")
            with self.assertRaises(ValueError):app.state.whole_mind_action_ingress.accept_boundary_event(command)
            self.assertEqual(ActionRepository(self.c).state(aid)["version"],1)
            self.assertEqual(self.c.total_changes,before)

    async def test_cancel_before_handoff_refunds_only_unsent_and_preserves_other_scope(self):
        app=self.app(operation="announce_scope_restriction")
        async with app.router.lifespan_context(app):
            aid=await self.prepared(app);r=self.runtime();a=r.access("dispatch",aid)
            permit=r.claim(aid,"dispatch");reservation,wire=r.reserve(a,permit,"dispatch",False)
            app.state.whole_mind_action_ingress.accept_boundary_event(BoundaryCommand(SUBJECT,aid,"stop","restrict_publish"))
            with self.assertRaises(ValueError):r.handoff(a,permit,reservation,wire)
            self.assertEqual(BudgetRepository(self.c).read(reservation["id"])["state"],"cancelled_unsent")
            self.assertEqual(ActionRepository(self.c).state(aid)["delivery"],"terminal_absent")
            self.assertTrue(CapabilityScopeRepository(self.c).read(SUBJECT.to_database(),"test-inbox")["blocked"])
            self.assertEqual(self.external.calls,0)
        audit(self.c)

    async def test_t3_precedes_cancel_network_may_finish_and_late_receipt_is_accepted(self):
        app=self.app()
        async with app.router.lifespan_context(app):
            aid=await self.prepared(app);r=self.runtime();a=r.access("dispatch",aid)
            permit=r.claim(aid,"dispatch");reservation,wire=r.reserve(a,permit,"dispatch",False)
            self.assertTrue(r.handoff(a,permit,reservation,wire))
            app.state.whole_mind_action_ingress.accept_boundary_event(BoundaryCommand(SUBJECT,aid,"late cancellation"))
            evidence=self.external.invoke(wire)
            got=app.state.whole_mind_action_ingress.accept_evidence(aid,reservation["id"],evidence)
            self.assertEqual(got["fact"],"delivered")
            self.assertEqual(ActionRepository(self.c).state(aid)["delivery"],"delivered")
            with self.assertRaises(ValueError):r.handoff(a,permit,reservation,wire)
        self.assertEqual(self.provider_counts(),(1,1,1,1));audit(self.c)

    async def test_partial_acceptance_query_and_safe_retry_keep_same_action_root_unknown(self):
        app=self.app();self.external.exit_after="accepted"
        async with app.router.lifespan_context(app):
            await self.send(app,self.body());aid=self.action_id()
            self.assertEqual(self.provider_counts(),(1,0,0,1))
            self.external.exit_after=""
            result=app.state.whole_mind_action_ingress.reconcile_action(aid)
            self.assertEqual(result["evidence_scope"],"accepted")
            self.assertEqual(result["continuation"],"reconcile_action")
            result=app.state.whole_mind_action_ingress.retry_action(aid)
            self.assertEqual(result["evidence_scope"],"delivered")
        self.assertEqual(self.provider_counts(),(1,1,1,3))
        self.assertEqual(self.c.execute("SELECT COUNT(*) FROM mind_budget_heads WHERE json_extract(data_json,'$.kind')='chain'").fetchone()[0],1)
        self.assertEqual(self.c.execute("SELECT COUNT(*) FROM mind_budget_heads WHERE json_extract(data_json,'$.state')='unknown'").fetchone()[0],1)
        audit(self.c);BudgetRepository(self.c).audit_recovery_state()

    async def test_no_query_no_idempotency_keeps_unknown_and_never_blind_retries(self):
        app=self.app();self.external.exit_after="effect";self.external.idempotent=False;self.external.queryable=False
        async with app.router.lifespan_context(app):
            await self.send(app,self.body());aid=self.action_id();calls=self.external.calls
            result=app.state.whole_mind_action_ingress.reconcile_action(aid)
            self.assertEqual(result["reason"],"policy_or_resource_refused")
            result=app.state.whole_mind_action_ingress.retry_action(aid)
            self.assertEqual(result["reason"],"policy_or_resource_refused")
            self.assertEqual(self.external.calls,calls)
            report=inspect_effects(self.c,SceneId(uuid.UUID(self.states()[0]["id"])))
            self.assertEqual((report.stage,report.delivery_stage),("completed","unknown"))
        self.assertEqual(self.provider_counts(),(1,1,0,1));audit(self.c)

    async def test_pending_notice_blocks_new_publish_not_unrelated_scope_or_query(self):
        app=self.app(operation="announce_scope_restriction");self.external.exit_after="delivered"
        async with app.router.lifespan_context(app):
            await self.send(app,self.body());aid=self.action_id()
            self.assertEqual(self.c.execute("SELECT COUNT(*) FROM mind_constraint_resolutions").fetchone()[0],0)
            self.adapter.output=canonical(output()).encode()
            _,blocked=await self.send(app,self.body("blocked"))
            self.assertEqual(blocked["data"]["turn"]["status"],"failed")
            self.external.exit_after="";self.adapter.output=canonical(output(target="other-inbox")).encode()
            _,other=await self.send(app,self.body("other"))
            self.assertEqual(other["data"]["turn"]["status"],"completed")
            resolved=app.state.whole_mind_action_ingress.reconcile_action(aid)
            self.assertEqual(resolved["evidence_scope"],"delivered")
        self.assertEqual(self.c.execute("SELECT COUNT(*) FROM mind_constraint_resolutions").fetchone()[0],1)
        audit(self.c)

    async def test_terminal_provider_nonoccurrence_releases_only_its_pending_reason(self):
        app=self.app(operation="announce_scope_restriction");self.external.reject=True
        async with app.router.lifespan_context(app):await self.send(app,self.body())
        self.assertEqual(self.provider_counts(),(1,0,0,1))
        state=ActionRepository(self.c).state(self.action_id())
        self.assertEqual(state["delivery"],"terminal_absent")
        self.assertFalse(CapabilityScopeRepository(self.c).read(SUBJECT.to_database(),"test-inbox")["blocked"])
        audit(self.c)

    async def test_worker_competition_takeover_and_old_fence_rejected(self):
        app=self.app()
        async with app.router.lifespan_context(app):
            aid=await self.prepared(app);barrier=threading.Barrier(2)
            def compete():
                with closing(connect_existing_database(self.path)) as c:
                    r=app.state.whole_mind_action_ingress.bind(c);barrier.wait()
                    try:return r.claim(aid,"dispatch")
                    except SceneError:return None
            with ThreadPoolExecutor(2) as pool:
                results=list(pool.map(lambda _:compete(),range(2)))
            old=next(x for x in results if x is not None)
            self.assertEqual(sum(x is not None for x in results),1)
            state=ActionRepository(self.c).state(aid);self.action.clock=lambda:state["deadline"]+1
            runtime=app.state.whole_mind_action_ingress.bind(self.c);new=runtime.claim(aid,"dispatch")
            self.assertEqual(new.fence,old.fence+1)
            with self.assertRaises(ValueError):runtime.check(runtime.repo.read(aid),old)
        audit(self.c)

    async def test_current_query_and_evidence_permissions_are_independent(self):
        app=self.app()
        async with app.router.lifespan_context(app):
            aid=await self.prepared(app)
            self.action.authorize=lambda s,a,op:op!="query"
            with self.assertRaises(ValueError):app.state.whole_mind_action_ingress.reconcile_action(aid)
            self.assertEqual(self.external.calls,0)
            self.action.authorize=lambda s,a,op:True
            app.state.whole_mind_action_ingress.run_delivery_page()
            receipt=self.external.receipts[-1]
            reservation=self.c.execute("SELECT reservation_id FROM mind_action_outcomes").fetchone()[0]
            self.action.authorize=lambda s,a,op:op!="evidence"
            with self.assertRaises(ValueError):app.state.whole_mind_action_ingress.accept_evidence(aid,reservation,receipt)

    async def test_late_usage_after_128_history_entries_has_indexed_completion(self):
        app=self.app()
        async with app.router.lifespan_context(app):
            aid=await self.prepared(app);r=self.runtime();a=r.access("dispatch",aid);permit=r.claim(aid,"dispatch")
            reservation,wire=r.reserve(a,permit,"dispatch",False);r.handoff(a,permit,reservation,wire)
            evidence=self.external.invoke(wire)
            r.accept_evidence(aid,reservation["id"],replace(evidence,usage=None))
            self.assertEqual(BudgetRepository(self.c).read(reservation["id"])["state"],"unknown")
            with immediate_transaction(self.c):r.repo.append(aid,"release",{},self.action.clock())
            for _ in range(70):
                p=r.claim(aid,"query")
                with immediate_transaction(self.c):r.check(a,p);r.repo.append(aid,"release",{},self.action.clock())
            page=history_page(self.c,aid);self.assertIsNotNone(page["next_cursor"])
            end=history_page(self.c,aid,after=page["next_cursor"])
            self.assertIsNone(end["next_cursor"]);self.assertGreater(end["checked_through"],128)
            app.state.whole_mind_action_ingress.accept_evidence(aid,reservation["id"],evidence)
            app.state.whole_mind_action_ingress.accept_evidence(aid,reservation["id"],evidence)
            self.assertEqual(BudgetRepository(self.c).read(reservation["id"])["state"],"settled")
            self.assertEqual(self.external.calls,1)
        audit(self.c);BudgetRepository(self.c).audit_recovery_state()

    async def test_t3_failure_rolls_back_budget_and_outbox(self):
        app=self.app()
        async with app.router.lifespan_context(app):
            aid=await self.prepared(app);r=self.runtime();a=r.access("dispatch",aid);permit=r.claim(aid,"dispatch")
            reservation,wire=r.reserve(a,permit,"dispatch",False)
            self.action.phase_hook=lambda phase:(_ for _ in ()).throw(RuntimeError("T3 interruption")) if phase=="t3_inside" else None
            with self.assertRaises(RuntimeError):r.handoff(a,permit,reservation,wire)
            self.assertEqual(BudgetRepository(self.c).read(reservation["id"])["state"],"reserved")
            self.assertEqual(r.repo.state(aid)["delivery"],"prepared")
            self.assertEqual(self.external.calls,0)
        audit(self.c)

    async def test_source_changes_after_reserve_block_final_t3_not_history(self):
        app=self.app()
        async with app.router.lifespan_context(app):
            aid=await self.prepared(app);r=self.runtime();a=r.access("dispatch",aid);p=r.claim(aid,"dispatch")
            reservation,wire=r.reserve(a,p,"dispatch",False)
            freshness.SubjectiveFreshnessTests.withdraw(self)
            freshness.SubjectiveFreshnessTests.assert_withdrawn(self)
            self.assertFalse(r.handoff(a,p,reservation,wire))
            r.cleanup_pending(a,p)
            self.assertEqual(BudgetRepository(self.c).read(reservation["id"])["state"],"cancelled_unsent")
            self.assertEqual(self.external.calls,0)
            self.assertEqual(self.c.execute("SELECT COUNT(*) FROM mind_actions").fetchone()[0],1)
        audit(self.c)

    async def test_changed_payload_or_gate_cannot_use_previous_allowed(self):
        from app.whole_mind.budget_dispatch import FrozenRequest
        app=self.app()
        async with app.router.lifespan_context(app):
            aid=await self.prepared(app);r=self.runtime();a=r.access("dispatch",aid);p=r.claim(aid,"dispatch")
            reservation,wire=r.reserve(a,p,"dispatch",False)
            changed=json.loads(wire.wire);changed["content"]="different payload"
            with self.assertRaises(ValueError):r.handoff(a,p,reservation,FrozenRequest(canonical(changed).encode()))
            self.action.gate=replace(self.action.gate,generation="revoked-generation")
            with self.assertRaises(ValueError):r.handoff(a,p,reservation,wire)
            self.assertEqual(self.external.calls,0)
            self.assertEqual(BudgetRepository(self.c).read(reservation["id"])["state"],"reserved")

    async def test_missing_usage_conflicting_evidence_and_no_effect_output_are_not_success_flags(self):
        import hashlib,hmac
        app=self.app()
        async with app.router.lifespan_context(app):
            aid=await self.prepared(app);r=self.runtime();a=r.access("dispatch",aid);p=r.claim(aid,"dispatch")
            reservation,wire=r.reserve(a,p,"dispatch",False);r.handoff(a,p,reservation,wire)
            evidence=self.external.invoke(wire)
            r.accept_evidence(aid,reservation["id"],evidence)
            original=r.repo.outcome(reservation["id"])
            bad=json.loads(evidence.response);bad.update(effect=False,delivered=False,terminal_absent=True)
            response=canonical(bad).encode()
            conflict=replace(evidence,response=response,usage=(1,len(wire.wire),len(response)),
                signature=hmac.new(self.external.key,wire.wire+b"\0"+response,hashlib.sha256).hexdigest())
            got=r.accept_evidence(aid,reservation["id"],conflict)
            self.assertTrue(got["conflict"]);self.assertEqual(r.repo.outcome(reservation["id"]),original)
            self.assertEqual(r.repo.state(aid)["delivery"],"delivered")
            self.assertTrue(r.repo.state(aid)["conflict"])
        audit(self.c)

    async def test_no_candidate_and_unsupported_speech_keep_closed_protocol(self):
        app=self.app();value=output();value.update(effects=[],reply_basis="independent")
        self.adapter.output=canonical(value).encode()
        async with app.router.lifespan_context(app):
            _,result=await self.send(app,self.body())
            self.assertEqual(result["data"]["turn"]["status"],"completed",result)
            self.assertEqual(self.c.execute("SELECT COUNT(*) FROM mind_actions").fetchone()[0],0)
            for op in ("grant","consent","arbitrary_speech"):
                value=output();value["effects"][0]["operation"]=op;self.adapter.output=canonical(value).encode()
                _,result=await self.send(app,self.body(op))
                self.assertEqual(result["data"]["turn"]["status"],"failed",result)
        self.assertEqual(self.external.calls,0)
