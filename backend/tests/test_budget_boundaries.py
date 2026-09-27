"""Adversarial accounting boundaries against the real SQLite owner."""
import threading
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from dataclasses import replace
import json
import unittest

from app.db.connection import connect_existing_database
from app.whole_mind.budget import BudgetError, MAX_DEPTH, MAX_POOLS, UNIT, canonical
from app.whole_mind.budget_repository import BudgetRepository
from tests.budget_test_support import Driver
from tests import test_budget_runtime as ledger_fixture
from tests import test_budget_dispatch as dispatch_fixture


class BudgetBoundaryTests(unittest.TestCase):
    setUp = ledger_fixture.BudgetLedgerTests.setUp
    snapshot = ledger_fixture.BudgetLedgerTests.snapshot
    audit = ledger_fixture.BudgetLedgerTests.audit
    def test_cancel_and_handoff_connections_have_one_winner(self):
        r = self.d.reserve(self.chain)
        barrier = threading.Barrier(2)
        def compete(action):
            with closing(connect_existing_database(self.path)) as c:
                d = Driver(c); d.control = self.d.control
                barrier.wait()
                try:
                    if action == "handoff":
                        return d.handoff(r)["state"]
                    return d.do("cancel", reservation=r["id"], expected_version=r["version"],
                                reason="proved-unsent")["state"]
                except BudgetError:
                    return None
        with ThreadPoolExecutor(2) as executor:
            results = list(executor.map(compete, ("handoff", "cancel")))
        self.assertEqual(len([r for r in results if r]), 1)
        state = BudgetRepository(self.c).read(r["id"])["state"]
        self.assertEqual(BudgetRepository(self.c).read("home:1")["held"][0],
                         0 if state == "cancelled_unsent" else 1)
        self.audit()

    def test_generation_new_chain_and_background_chain_cannot_refill(self):
        self.d.reserve(self.chain, home_cap=[1,10000,10000])
        self.d.start(configuration="new-controlled-generation")
        other = self.d.admit("different-name", background=True)
        before = self.snapshot()
        with self.assertRaises(BudgetError):
            self.d.reserve(other, home_cap=[1,10000,10000])
        with self.assertRaises(BudgetError):
            self.d.reserve(other, home_cap=[999,10000,10000])
        self.assertEqual(before, self.snapshot())
        self.audit()

    def test_maximum_ancestor_pool_shape_and_limits_read_back(self):
        chain = self.d.admit("maximum-root", background=True)
        for depth in range(1, MAX_DEPTH):
            chain = self.d.admit("child-" + str(depth), parent=chain["id"], background=True)
        r = self.d.reserve(chain)
        self.assertEqual(len(r["pools"]), MAX_POOLS)
        before = self.snapshot()
        for parent, work in ((chain["id"], "too-deep"), (chain["id"], "maximum-root"),
                             ("chain:missing", "unknown-parent")):
            with self.assertRaises(BudgetError):
                self.d.admit(work, parent=parent, background=True)
        self.assertEqual(before, self.snapshot())
        self.d.settle(self.d.handoff(r))
        self.audit()

    def test_settlement_allowed_when_spend_quarantined_and_evidence_conflicts_reject(self):
        r = self.d.handoff(self.d.reserve(self.chain))
        self.d.start("restored", "older-snapshot")
        self.d.settle(r, [1,100,100000], "late-trusted-actual")
        before = self.snapshot()
        with self.assertRaises(BudgetError):
            self.d.settle(r, [0,0,0], "late-trusted-actual")
        self.assertEqual(before, self.snapshot())
        self.assertEqual(BudgetRepository(self.c).read("home:1")["used"][2],100000)
        self.audit()

    def test_audit_detects_deleted_projection(self):
        self.c.execute("DROP TRIGGER mind_budget_heads_no_delete")
        self.c.execute("DELETE FROM mind_budget_heads WHERE id='control'")
        with self.assertRaises(BudgetError):
            self.audit()

    def test_audit_rejects_unknown_version_even_with_recomputed_digest(self):
        from app.whole_mind.budget import digest
        self.c.execute("DROP TRIGGER mind_budget_events_no_update")
        row=self.c.execute("SELECT * FROM mind_budget_events WHERE seq=1").fetchone()
        command=json.loads(row["command_json"]); command["contract"]="future-budget-v999"
        self.c.execute("UPDATE mind_budget_events SET command_json=?,digest=? WHERE seq=1",
            (canonical(command),digest([1,command,json.loads(row["changes_json"]),json.loads(row["result_json"])])))
        with self.assertRaises(BudgetError):
            self.audit()

    def test_approval_revoked_at_final_transaction_performs_zero_writes(self):
        before = self.snapshot()
        op = self.d.authority.issue("reserve", **self.d.reserve_args(self.chain))
        original = self.d.authority.resolve
        calls = []
        def revoke(operation):
            calls.append(operation)
            return original(operation) if len(calls) == 1 else None
        self.d.authority.resolve = revoke
        with self.assertRaises(BudgetError):
            self.d.runtime.execute(op)
        self.assertEqual(before, self.snapshot())


class BudgetPayloadBoundaryTests(unittest.IsolatedAsyncioTestCase):
    setUp = dispatch_fixture.BudgetDispatchTests.setUp
    make_app = dispatch_fixture.BudgetDispatchTests.make_app
    body = dispatch_fixture.BudgetDispatchTests.body
    send = dispatch_fixture.BudgetDispatchTests.send
    audit = dispatch_fixture.BudgetDispatchTests.audit
    async def test_mutated_payload_refuses_before_dispatch(self):
        from app.whole_mind.budget_dispatch import ControlledFixedAdapter
        class Mutation(ControlledFixedAdapter):
            checks = 0
            def validate(inner, frozen, rules):
                inner.checks += 1
                if inner.checks == 2:
                    body = json.loads(frozen.wire)
                    body["messages"].append({"forged": "after measurement"})
                    object.__setattr__(frozen, "wire", canonical(body).encode())
                super(Mutation,inner).validate(frozen,rules)
        adapter = Mutation(); app = self.make_app(adapter=adapter)
        async with app.router.lifespan_context(app):
            await self.send(app,self.body())
        self.assertEqual((adapter.calls,self.provider.calls),(0,0))
        self.audit()

    async def test_missing_usage_or_malformed_reply_never_refunds(self):
        from app.whole_mind.budget_dispatch import ControlledFixedAdapter
        class NoUsage(ControlledFixedAdapter):
            def dispatch(inner,frozen):
                super(NoUsage,inner).dispatch(frozen)
                return None
        adapter = NoUsage(); app = self.make_app(adapter=adapter)
        async with app.router.lifespan_context(app):
            await self.send(app,self.body())
        self.assertEqual(BudgetRepository(self.c).read("home:1")["held"][0],1)
        self.assertEqual(adapter.calls,1)
        self.audit()

    async def test_external_dispatch_is_outside_transaction_and_replay_does_not_send(self):
        from app.whole_mind.budget_dispatch import ControlledFixedAdapter
        outer = self
        class CheckTransaction(ControlledFixedAdapter):
            def dispatch(inner,frozen):
                # A second connection can acquire the writer lock immediately.
                with closing(connect_existing_database(outer.path)) as check:
                    check.execute("BEGIN IMMEDIATE")
                    check.rollback()
                return super(CheckTransaction,inner).dispatch(frozen)
        adapter=CheckTransaction(); app=self.make_app(adapter=adapter); body=self.body()
        async with app.router.lifespan_context(app):
            await self.send(app,body)
            await self.send(app,body)
        self.assertEqual(adapter.calls,1)
        self.audit()
