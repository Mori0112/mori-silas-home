"""Narrow witnesses for the one independent pre-review, including original reds."""
from dataclasses import replace
import hashlib
import hmac
import json
import unittest

from app.db.connection import immediate_transaction
from app.whole_mind.action_recovery import audit
from app.whole_mind.action_runtime import BoundaryCommand
from app.whole_mind.budget_repository import BudgetRepository
from app.whole_mind.identity import CANONICAL_SILAS_SUBJECT_ID as SUBJECT
from app.whole_mind.scene import canonical
from tests import test_action_boundaries as fixture
from tests.action_test_support import LocalInboxProvider
from tests.test_budget_dispatch import policy


class ActionReviewFindingTests(unittest.IsolatedAsyncioTestCase):
    setUp=fixture.ActionBoundaryTests.setUp;app=fixture.ActionBoundaryTests.app
    body=fixture.ActionBoundaryTests.body;send=fixture.ActionBoundaryTests.send
    prepared=fixture.ActionBoundaryTests.prepared;runtime=fixture.ActionBoundaryTests.runtime
    action_id=fixture.ActionBoundaryTests.action_id;provider_counts=fixture.ActionBoundaryTests.provider_counts

    async def test_long_utf8_provider_identity_refuses_insufficient_output_before_dispatch(self):
        self.external=LocalInboxProvider(self.path.parent/"inbox.sqlite3",identity="界"*128)
        app=self.app(rules=policy(output_limit=512))
        async with app.router.lifespan_context(app):
            _,result=await self.send(app,self.body())
            self.assertEqual(result["data"]["turn"]["status"],"completed",result)
            self.assertEqual(self.adapter.calls,1)
            self.assertEqual(self.c.execute("SELECT COUNT(*) FROM mind_actions").fetchone()[0],1)
            self.assertEqual(self.external.calls,0)
            self.assertEqual(self.runtime().repo.state(self.action_id())["delivery"],"prepared")
        audit(self.c)

    async def test_long_utf8_provider_identity_exact_closed_response_upper_bound_is_usable(self):
        self.external=LocalInboxProvider(self.path.parent/"inbox.sqlite3",identity="界"*128)
        app=self.app(rules=policy(output_limit=567))
        async with app.router.lifespan_context(app):
            _,result=await self.send(app,self.body())
            self.assertEqual(result["data"]["turn"]["status"],"completed",result)
            self.assertEqual(self.runtime().repo.state(self.action_id())["delivery"],"delivered")
            self.assertEqual(self.external.calls,1)
            self.assertLessEqual(len(self.external.receipts[0].response),567)
        audit(self.c)

    async def test_effect_then_distinct_terminal_absence_retains_fact_and_constraint(self):
        app=self.app(operation="announce_scope_restriction");self.external.exit_after="effect"
        async with app.router.lifespan_context(app):
            await self.send(app,self.body());aid=self.action_id();self.external.exit_after=""
            observed=app.state.whole_mind_action_ingress.reconcile_action(aid)
            self.assertEqual(observed["reason"],"evidence_accepted")
            self.assertEqual(observed["evidence_scope"],"effect")
            runtime=self.runtime();action=runtime.repo.read(aid);permit=runtime.claim(aid,"query")
            reservation,wire=runtime.reserve(action,permit,"query",False);runtime.handoff(action,permit,reservation,wire)
            evidence=self.external.invoke(wire)
            result=json.loads(evidence.response);result.update(effect=False,delivered=False,terminal_absent=True)
            response=canonical(result).encode()
            contradictory=replace(evidence,response=response,usage=(1,len(wire.wire),len(response)),
                signature=hmac.new(self.external.key,wire.wire+b"\0"+response,hashlib.sha256).hexdigest())
            runtime.accept_evidence(aid,reservation["id"],contradictory)
            state=runtime.repo.state(aid)
            self.assertEqual(state["delivery"],"effect")
            self.assertTrue(state["conflict"])
            self.assertEqual(self.c.execute("SELECT COUNT(*) FROM mind_constraint_resolutions").fetchone()[0],0)
            self.assertEqual(BudgetRepository(self.c).read(reservation["id"])["state"],"settled")
            self.assertEqual(self.provider_counts(),(1,1,0,3))
        audit(self.c)

    async def test_retry_grant_revocation_after_t2_prevents_t3(self):
        app=self.app();self.external.exit_after="accepted"
        async with app.router.lifespan_context(app):
            await self.send(app,self.body());aid=self.action_id();self.external.exit_after=""
            runtime=self.runtime();action=runtime.repo.read(aid);permit=runtime.claim(aid,"dispatch")
            reservation,wire=runtime.reserve(action,permit,"dispatch",True)
            self.action.authorize=lambda s,a,op:op!="retry"
            with self.assertRaises(ValueError):runtime.handoff(action,permit,reservation,wire)
            self.assertEqual(BudgetRepository(self.c).read(reservation["id"])["state"],"reserved")
            self.assertEqual(self.external.calls,1)
            self.assertEqual(self.c.execute("SELECT COUNT(*) FROM mind_outbox_events WHERE json_extract(command_json,'$.kind')='handoff'").fetchone()[0],1)

    async def test_absent_query_does_not_require_retry_for_first_dispatch(self):
        app=self.app()
        async with app.router.lifespan_context(app):
            aid=await self.prepared(app)
            query=app.state.whole_mind_action_ingress.reconcile_action(aid)
            self.assertEqual(query["reason"],"evidence_accepted")
            self.assertEqual(self.runtime().repo.state(aid)["delivery"],"prepared")
            reports=app.state.whole_mind_action_ingress.run_delivery_page()["reports"]
            self.assertEqual(len(reports),1)
            self.assertEqual(reports[0][1]["reason"],"evidence_accepted")
            self.assertEqual(reports[0][1]["evidence_scope"],"delivered")
            self.assertEqual(self.provider_counts(),(1,1,1,2))
        audit(self.c)

    async def test_absent_query_can_cancel_unsent_notice_without_refunding_query(self):
        app=self.app(operation="announce_scope_restriction")
        async with app.router.lifespan_context(app):
            aid=await self.prepared(app)
            query=app.state.whole_mind_action_ingress.reconcile_action(aid)
            self.assertEqual(query["reason"],"evidence_accepted")
            app.state.whole_mind_action_ingress.accept_boundary_event(BoundaryCommand(SUBJECT,aid,"stop before dispatch"))
            self.assertEqual(self.runtime().repo.state(aid)["delivery"],"terminal_absent")
            self.assertEqual(self.c.execute("SELECT COUNT(*) FROM mind_constraint_resolutions").fetchone()[0],1)
            self.assertEqual(BudgetRepository(self.c).read(query["reservation"])["state"],"settled")
            self.assertEqual(self.provider_counts(),(0,0,0,1))
        audit(self.c)
