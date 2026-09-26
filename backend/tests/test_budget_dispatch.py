from dataclasses import replace
from pathlib import Path
import tempfile
import unittest
import uuid

from app.db.connection import connect_existing_database
from app.db.migrator import initialize_database
from app.db.repositories import DEFAULT_SESSION_ID
from app.main import create_app
from app.whole_mind.budget import BudgetError, canonical
from app.whole_mind.budget_dispatch import BudgetComposition, BudgetPolicy, ControlledFixedAdapter, FrozenRequest
from app.whole_mind.budget_repository import BudgetRepository
from app.whole_mind.durable_activation import (DURABLE_ACTIVATION_SCHEMA_VERSION, DurableActivationSnapshot,
    DurableActivationState, DurableActivationValidity, _generation_for)
from app.whole_mind.runtime_gate import build_runtime_gate_snapshot, CHAT_INGRESS_MODE_ENV
from tests.asgi import request
from tests.test_whole_mind_accepted_occurrence import RecordingProvider


def policy(**changes):
    base = BudgetPolicy("controlled-byte-config-v1", (4,100000,10000), (8,1000000,100000),
                        (2,10000,1000), 10000, 1000, 1000)
    return replace(base, **changes)


def ready():
    return DurableActivationSnapshot(DURABLE_ACTIVATION_SCHEMA_VERSION,DurableActivationState.READY,
        DurableActivationValidity.VALID,_generation_for(schema_version=DURABLE_ACTIVATION_SCHEMA_VERSION,
            state=DurableActivationState.READY,validity=DurableActivationValidity.VALID))


class BudgetDispatchTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.path=Path(self.tmp.name)/"home.sqlite3"
        initialize_database(self.path)
        self.c=connect_existing_database(self.path); self.addCleanup(self.c.close)
        self.provider=RecordingProvider()
        self.adapter=ControlledFixedAdapter()

    def make_app(self, *, mode="active", accepted=True, rules=None, adapter=None):
        self.composition=BudgetComposition(rules or policy(),adapter or self.adapter,
                                           lambda path: path == self.path,enabled=True,clock=lambda:1000)
        return create_app(self.path,turn_provider=self.provider,
            whole_mind_runtime_gate=build_runtime_gate_snapshot({CHAT_INGRESS_MODE_ENV:mode}),
            whole_mind_durable_activation=ready() if accepted else None,
            whole_mind_budget=self.composition)

    def body(self, content="input"):
        return dict(client_turn_id=str(uuid.uuid4()),kind="submit",mori_messages=[
            dict(client_id=str(uuid.uuid4()),type="text",content=content,metadata={})])

    async def send(self, app, body):
        return await request(app,"POST",f"/api/sessions/{DEFAULT_SESSION_ID}/turns",body)

    def audit(self):
        return BudgetRepository(self.c).audit_recovery_state()

    async def test_actual_create_replay_reaches_budget_and_same_frozen_request(self):
        app=self.make_app(); body=self.body()
        async with app.router.lifespan_context(app):
            status,result=await self.send(app,body)
            self.assertEqual(status,201,result)
            self.assertEqual(result["data"]["turn"]["status"],"completed",result)
            await self.send(app,body)
        self.assertEqual(self.adapter.calls,1)
        self.assertEqual(self.provider.calls,0)
        rows=list(self.c.execute("SELECT data_json FROM mind_budget_heads WHERE json_extract(data_json,'$.kind')='reservation'"))
        self.assertEqual(len(rows),1)
        import json
        r=json.loads(rows[0][0]); self.assertEqual(r["state"],"settled")
        self.assertGreater(r["usage"][1],len("input"))
        self.audit()

    async def test_aggregate_exhaustion_refuses_without_unmetered_fallback(self):
        app=self.make_app(rules=policy(request_limit=1200))
        async with app.router.lifespan_context(app):
            status,result=await self.send(app,self.body("a"*300))
        self.assertEqual(result["data"]["turn"]["status"],"failed",result)
        self.assertEqual((self.adapter.calls,self.provider.calls),(0,0))
        self.audit()

    async def test_output_cannot_fit_is_rejected_before_call_not_clipped(self):
        app=self.make_app(rules=policy(output_limit=1))
        async with app.router.lifespan_context(app):
            await self.send(app,self.body())
        self.assertEqual((self.adapter.calls,self.provider.calls),(0,0))
        self.audit()

    async def test_retry_charges_same_work_chain_and_retains_previous_unknown(self):
        class FailFirst(ControlledFixedAdapter):
            def dispatch(inner, frozen):
                response=super(FailFirst,inner).dispatch(frozen)
                if inner.calls==1:
                    raise TimeoutError("controlled lost response")
                return response
        adapter=FailFirst(); app=self.make_app(adapter=adapter); body=self.body()
        async with app.router.lifespan_context(app):
            _,first=await self.send(app,body)
            self.assertEqual(first["data"]["turn"]["status"],"failed")
            status,second=await request(app,"POST",f"/api/sessions/{DEFAULT_SESSION_ID}/turns/{body['client_turn_id']}/retry",
                                        {"expected_attempt_no":1})
            self.assertEqual(second["data"]["turn"]["status"],"completed",second)
        self.assertEqual(adapter.calls,2)
        self.assertEqual(self.c.execute("SELECT COUNT(*) FROM mind_budget_heads WHERE json_extract(data_json,'$.kind')='chain'").fetchone()[0],1)
        self.assertEqual(BudgetRepository(self.c).read("home:1")["held"][0],1)
        self.audit()

    async def test_normal_restart_keeps_used_quota_and_accepts_new_legitimate_work(self):
        app=self.make_app()
        async with app.router.lifespan_context(app):
            await self.send(app,self.body())
        app2=self.make_app()
        async with app2.router.lifespan_context(app2):
            _,result=await self.send(app2,self.body("another"))
        self.assertEqual(result["data"]["turn"]["status"],"completed")
        self.assertEqual(BudgetRepository(self.c).read("home:1")["used"][0],2)
        self.audit()

    async def test_off_shadow_blocked_zero_budget_access_and_off_reply_unchanged(self):
        for mode,accepted in (("off",True),("shadow",True),("active",False)):
            app=self.make_app(mode=mode,accepted=accepted)
            async with app.router.lifespan_context(app):
                status,result=await self.send(app,self.body())
            self.assertEqual(self.c.execute("SELECT COUNT(*) FROM mind_budget_events").fetchone()[0],0)
            self.assertEqual(self.adapter.calls,0)
        self.assertEqual(self.provider.calls,2)

    async def test_tool_mutation_between_measurement_and_handoff_refuses(self):
        class Mutating(ControlledFixedAdapter):
            checks=0
            def validate(inner, frozen, rules):
                inner.checks+=1
                if inner.checks==2:
                    inner.tools=canonical([{"forged":"late tool"}])
                super(Mutating,inner).validate(frozen,rules)
        adapter=Mutating(); app=self.make_app(adapter=adapter)
        async with app.router.lifespan_context(app):
            await self.send(app,self.body())
        self.assertEqual((adapter.calls,self.provider.calls),(0,0))
        self.audit()
