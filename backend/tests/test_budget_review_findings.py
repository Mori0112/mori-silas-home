"""Read-only review findings: regression probes retained from their red run."""
import asyncio
from contextlib import closing
import unittest
import uuid
import subprocess
import sys

from app.db.connection import connect_existing_database
from app.db.repositories import DEFAULT_SESSION_ID
from app.whole_mind.budget import BudgetError
from app.whole_mind.budget_dispatch import ControlledFixedAdapter
from app.whole_mind.budget_repository import BudgetRepository
from tests.asgi import request
from tests import test_budget_runtime as ledger_fixture
from tests import test_budget_dispatch as dispatch_fixture


class BudgetReviewLedgerTests(unittest.TestCase):
    setUp = ledger_fixture.BudgetLedgerTests.setUp
    audit = ledger_fixture.BudgetLedgerTests.audit

    def test_overrun_and_unknown_floor_block_already_reserved_handoff(self):
        for evidence in ("settle", "unknown"):
            with self.subTest(evidence=evidence):
                chain=self.d.admit(evidence,cap=[10,10000,200])
                first=self.d.handoff(self.d.reserve(chain,"first"))
                second=self.d.reserve(chain,"second")
                if evidence=="settle":
                    self.d.settle(first,[1,100,201])
                else:
                    self.d.do("unknown",reservation=first["id"],expected_version=first["version"],
                              reason="lost",floor=[1,100,201],evidence="partial")
                with self.assertRaises(BudgetError):
                    self.d.handoff(second)
        self.audit()


class BudgetReviewDispatchTests(unittest.IsolatedAsyncioTestCase):
    setUp=dispatch_fixture.BudgetDispatchTests.setUp
    make_app=dispatch_fixture.BudgetDispatchTests.make_app
    body=dispatch_fixture.BudgetDispatchTests.body
    send=dispatch_fixture.BudgetDispatchTests.send
    audit=dispatch_fixture.BudgetDispatchTests.audit

    async def test_initial_disabled_budget_is_not_an_admitted_budget_path(self):
        app=self.make_app()
        self.composition.enabled=False
        async with app.router.lifespan_context(app):
            _,result=await self.send(app,self.body())
        self.assertEqual(result["data"]["turn"]["status"],"completed",result)
        self.assertEqual(self.provider.calls,1)
        self.assertEqual(self.adapter.calls,0)
        self.assertEqual(self.c.execute("SELECT COUNT(*) FROM mind_budget_events").fetchone()[0],0)

    async def test_admitted_budget_later_disabled_cannot_fallback(self):
        app=self.make_app()
        async with app.router.lifespan_context(app):
            self.composition.enabled=False
            with self.assertRaises(BudgetError):
                await self.send(app,self.body())
        self.assertEqual((self.provider.calls,self.adapter.calls),(0,0))

    async def test_real_restart_retry_reclaims_only_durably_unsent_attempt(self):
        from app.db.message_authority import TurnRepository
        result=await asyncio.to_thread(subprocess.run,
            [sys.executable,"-B","-m","tests.budget_test_support",str(self.path),
             "dispatch-crash","before_handoff",str(self.path)+".unused-proof"],
            capture_output=True,timeout=40)
        self.assertEqual(result.returncode,23,result.stderr)
        row=self.c.execute("SELECT client_turn_id,attempt_expires_at_ms FROM turns").fetchone()
        self.assertEqual(TurnRepository(self.c).recover_all_expired(now_ms=row[1]+1),1)
        app=self.make_app()
        async with app.router.lifespan_context(app):
            _,retried=await request(app,"POST",f"/api/sessions/{DEFAULT_SESSION_ID}/turns/{row[0]}/retry",
                                    dict(expected_attempt_no=1))
        self.assertEqual(retried["data"]["turn"]["status"],"completed",retried)
        self.assertEqual(self.adapter.calls,1)
        self.assertEqual(BudgetRepository(self.c).read("home:1")["held"],[0,0,0])
        self.audit()

    async def test_other_instance_disable_blocks_old_active_before_reserve_and_handoff(self):
        for mode,accepted in (("off",True),("shadow",True),("active",False)):
            for boundary in ("reserve","handoff"):
                with self.subTest(mode=mode,boundary=boundary):
                    entered=asyncio.Event(); resume=__import__("threading").Event()
                    loop=asyncio.get_running_loop()
                    class Pause(ControlledFixedAdapter):
                        checks=0
                        def validate(inner,frozen,rules):
                            inner.checks+=1
                            if inner.checks==(1 if boundary=="reserve" else 2):
                                loop.call_soon_threadsafe(entered.set)
                                if not resume.wait(15):
                                    raise AssertionError("fixture timeout")
                            return super(Pause,inner).validate(frozen,rules)
                    adapter=Pause(); old=self.make_app(adapter=adapter)
                    async with old.router.lifespan_context(old):
                        task=asyncio.create_task(self.send(old,self.body()))
                        await asyncio.wait_for(entered.wait(),15)
                        try:
                            newer=self.make_app(mode=mode,accepted=accepted)
                            async with newer.router.lifespan_context(newer):
                                pass
                        finally:
                            resume.set()
                        await task
                    self.assertEqual(adapter.calls,0)
        self.audit()

    async def test_payload_rejection_releases_proven_unsent_hold(self):
        class Changed(ControlledFixedAdapter):
            checks=0
            def validate(inner,frozen,rules):
                inner.checks+=1
                if inner.checks==2:
                    raise BudgetError("controlled post-reservation rejection")
                super(Changed,inner).validate(frozen,rules)
        adapter=Changed(); app=self.make_app(adapter=adapter)
        body=self.body()
        async with app.router.lifespan_context(app):
            await self.send(app,body)
            self.assertEqual(BudgetRepository(self.c).read("home:1")["held"],[0,0,0])
            _,retried=await request(app,"POST",f"/api/sessions/{DEFAULT_SESSION_ID}/turns/{body['client_turn_id']}/retry",
                                    dict(expected_attempt_no=1))
            self.assertEqual(retried["data"]["turn"]["status"],"completed",retried)
        self.assertEqual(adapter.calls,1)
        self.assertEqual(BudgetRepository(self.c).read("home:1")["held"],[0,0,0])
        states={row[0] for row in self.c.execute("SELECT json_extract(data_json,'$.state') FROM mind_budget_heads "
            "WHERE json_extract(data_json,'$.kind')='reservation'")}
        self.assertEqual(states,{"cancelled_unsent","settled"})
        self.audit()

    async def test_blocked_regenerate_retry_keeps_original_nonadmission_path(self):
        off=self.make_app(mode="off")
        async with off.router.lifespan_context(off):
            _,submitted=await self.send(off,self.body())
        target=submitted["data"]["silas_messages"][-1]
        body=dict(client_turn_id=str(uuid.uuid4()),kind="regenerate",mori_messages=[],
                  regenerate_from_message_id=target["id"],expected_message_version=target["version"])
        app=self.make_app(accepted=False)
        async with app.router.lifespan_context(app):
            self.provider.fail=True
            status,result=await self.send(app,body)
            self.assertEqual(status,201,result)
            self.provider.fail=False
            status,result=await request(app,"POST",f"/api/sessions/{DEFAULT_SESSION_ID}/turns/{body['client_turn_id']}/retry",
                                        dict(expected_attempt_no=1))
            self.assertEqual(status,200,result)
            self.assertEqual(result["data"]["turn"]["status"],"completed")
        self.assertEqual(self.c.execute("SELECT COUNT(*) FROM mind_budget_events").fetchone()[0],0)
        self.assertEqual(self.adapter.calls,0)
