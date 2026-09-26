from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from dataclasses import replace
from pathlib import Path
import sqlite3
import tempfile
import unittest
import uuid

from app.db.connection import connect_existing_database
from app.db.migrator import initialize_database
from app.whole_mind.budget import BudgetError, BudgetOperationId, UNIT, MAX_INTEGER, canonical
from app.whole_mind.budget_repository import BudgetRepository
from app.whole_mind.budget_runtime import BudgetRuntime
from app.whole_mind.identity import SubjectId
from tests.budget_test_support import Driver, Authority


class BudgetLedgerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / "home.sqlite3"
        initialize_database(self.path)
        self.c = connect_existing_database(self.path)
        self.addCleanup(self.c.close)
        self.d = Driver(self.c)
        self.d.start()
        self.chain = self.d.admit()

    def snapshot(self):
        return tuple(self.c.execute("SELECT * FROM mind_budget_events")), tuple(self.c.execute("SELECT * FROM mind_budget_heads"))

    def audit(self):
        return BudgetRepository(self.c).audit_recovery_state()

    def test_reservation_handoff_settlement_and_idempotent_evidence(self):
        r = self.d.reserve(self.chain)
        r = self.d.handoff(r)
        op = self.d.authority.issue("settle", reservation=r["id"], expected_version=r["version"],
                                    usage=[1, 100, 20], evidence="usage-1", unit=UNIT)
        first = self.d.runtime.execute(op)
        replay = self.d.runtime.execute(op)
        self.assertEqual(first.value, replay.value)
        self.assertTrue(replay.replayed)
        p = BudgetRepository(self.c).read("home:1")
        self.assertEqual((p["held"], p["used"]), ([0, 0, 0], [1, 100, 20]))
        self.audit()

    def test_repeat_admission_and_attempt_payload_conflict_do_not_refill(self):
        self.assertEqual(self.chain, self.d.admit())
        r = self.d.reserve(self.chain)
        self.assertEqual(r, self.d.reserve(self.chain))
        before = self.snapshot()
        with self.assertRaises(BudgetError):
            self.d.reserve(self.chain, payload="b" * 64)
        self.assertEqual(before, self.snapshot())
        self.audit()

    def test_subject_and_disabled_authority_are_rejected_before_writes(self):
        before = self.snapshot()
        for action, args in [("admit", dict(epoch=1,work="bad",issuer="x",parent=None,background=False,
                                           capability="x",cap=[1,1,1])),
                             ("reserve", self.d.reserve_args(self.chain))]:
            with self.assertRaises(BudgetError):
                self.d.do(action, subject=SubjectId(uuid.uuid4()), **args)
        self.d.authority.enabled = False
        sql = []
        self.c.set_trace_callback(sql.append)
        with self.assertRaises(BudgetError):
            self.d.admit("disabled")
        self.c.set_trace_callback(None)
        self.assertEqual(sql, [])
        self.assertEqual(before, self.snapshot())

    def test_concurrent_reservations_share_home_and_commit_no_partial_pool(self):
        other = self.d.admit("other")
        def reserve(index):
            with closing(connect_existing_database(self.path)) as c:
                d = Driver(c); d.control = self.d.control
                try:
                    d.reserve(self.chain if index % 2 else other, str(index), home_cap=[1,1000,1000])
                    return True
                except BudgetError:
                    return False
        with ThreadPoolExecutor(max_workers=4) as pool:
            self.assertEqual(sum(pool.map(reserve, range(8))), 1)
        p = BudgetRepository(self.c).read("home:1")
        self.assertEqual(p["held"], [1,100,100])
        self.audit()

    def test_children_and_shared_background_cannot_escape(self):
        parent = self.d.admit("parent", cap=[1,1000,1000], background=True)
        child = self.d.admit("child", parent=parent["id"], cap=[1,1000,1000], background=True)
        self.d.reserve(child)
        before = self.snapshot()
        with self.assertRaises(BudgetError):
            self.d.reserve(parent)
        with self.assertRaises(BudgetError):
            self.d.admit("escape", parent=parent["id"], background=False)
        self.assertEqual(before, self.snapshot())
        self.assertEqual(BudgetRepository(self.c).read("home:1")["held"], [1,100,100])
        self.audit()

    def test_window_rollover_late_settlement_and_clock_rollback(self):
        r = self.d.handoff(self.d.reserve(self.chain))
        self.d.reserve(self.chain, "next", now_ms=2000)
        late = self.d.reserve(self.chain, "backward", now_ms=0)
        self.assertEqual(late["window"], 2)
        self.d.settle(r)
        self.assertEqual(BudgetRepository(self.c).read("home:1")["used"], [1,100,20])
        self.assertEqual(BudgetRepository(self.c).read("home:2")["held"], [2,200,200])
        self.audit()

    def test_cancel_handoff_linearization(self):
        r = self.d.reserve(self.chain)
        self.d.do("cancel", reservation=r["id"], expected_version=r["version"], reason="not-handed-off")
        with self.assertRaises(BudgetError):
            self.d.handoff(r)
        r2 = self.d.handoff(self.d.reserve(self.chain,"two"))
        with self.assertRaises(BudgetError):
            self.d.do("cancel", reservation=r2["id"], expected_version=r2["version"], reason="timeout")
        self.audit()

    def test_unknown_keeps_debit_partial_floor_and_late_final_evidence(self):
        r = self.d.handoff(self.d.reserve(self.chain))
        r = self.d.do("unknown",reservation=r["id"],expected_version=r["version"],
                      reason="lost-response",floor=[1,100,150],evidence="partial-usage")
        self.assertEqual(BudgetRepository(self.c).read("home:1")["held"],[1,100,150])
        with self.assertRaises(BudgetError):
            self.d.settle(r)
        self.d.settle(r,[1,100,160],"final-usage")
        self.audit()

    def test_overrun_records_full_actual_and_blocks_new_spend(self):
        chain = self.d.admit("small",cap=[10,200,200])
        r = self.d.handoff(self.d.reserve(chain))
        self.d.settle(r,[1,100,300])
        self.assertEqual(BudgetRepository(self.c).read("pool:"+chain["id"])["used"],[1,100,300])
        with self.assertRaises(BudgetError):
            self.d.reserve(chain,"second")
        self.audit()

    def test_restart_fences_old_permit_and_restore_quarantine_persists(self):
        r = self.d.reserve(self.chain)
        self.d.start()
        with self.assertRaises(BudgetError):
            self.d.handoff(r)
        self.d.reserve(self.chain,"new-legitimate-try")
        self.d.start("restored","backup-1")
        self.d.start()
        with self.assertRaises(BudgetError):
            self.d.reserve(self.chain,"restore-escape")
        self.d.do("reconcile_restore",epoch=self.d.control["epoch"],backup="backup-1",proof="trusted-no-spend-proof",
                  conclusion="verified_no_post_snapshot_spend")
        self.d.reserve(self.chain,"after-reconciliation")
        self.audit()

    def test_expansion_denial_is_audited_and_acceptance_keeps_chain(self):
        args=dict(epoch=1,chain=self.chain["id"],expected_version=1,cap=[11,10000,10000],reason="missing-optional-material",
                  approved=False,home_cap=[100,100000,100000],background_cap=[2,1000,1000])
        result=self.d.do("escalate",**args)
        self.assertFalse(result["approved"])
        args["approved"]=True
        self.assertTrue(self.d.do("escalate",**args)["approved"])
        self.audit()

    def test_invalid_units_types_limits_and_immutable_history(self):
        for overrides in ({"unit":"tokens"},{"input":True},{"output":-1},{"input":MAX_INTEGER,"output":1},
                          {"request_limit":199}):
            before=self.snapshot()
            with self.assertRaises(BudgetError):
                self.d.reserve(self.chain,**overrides)
            self.assertEqual(before,self.snapshot())
        for query in ("DELETE FROM mind_budget_events", "UPDATE mind_budget_events SET digest='x'",
                      "INSERT OR REPLACE INTO mind_budget_events SELECT * FROM mind_budget_events",
                      "DELETE FROM mind_budget_heads", "UPDATE mind_budget_heads SET data_json='{}'",
                      "INSERT OR REPLACE INTO mind_budget_heads SELECT * FROM mind_budget_heads",
                      "SELECT rowid FROM mind_budget_events", "SELECT rowid FROM mind_budget_heads"):
            with self.assertRaises(sqlite3.DatabaseError):
                self.c.execute(query)
        self.audit()
