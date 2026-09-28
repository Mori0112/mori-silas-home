from contextlib import closing
import json
import subprocess
import sys
import sqlite3
import time
from concurrent.futures import ThreadPoolExecutor
import unittest
import uuid
from app.db.connection import connect_existing_database
from app.db.migrator import initialize_database
from app.db.repositories import DEFAULT_SESSION_ID
from app.whole_mind.action import ActionId
from app.whole_mind.action_repository import ActionRepository
from app.whole_mind.action_recovery import audit
from app.whole_mind.budget_repository import BudgetRepository
from app.whole_mind.subjective_commit import DecisionRepository
from tests import test_action_runtime as fixture
from tests.action_test_support import LocalInboxProvider
from tests.asgi import request


class ActionProcessTests(unittest.IsolatedAsyncioTestCase):
    setUp=fixture.ActionRuntimeTests.setUp;app=fixture.ActionRuntimeTests.app
    body=fixture.ActionRuntimeTests.body;send=fixture.ActionRuntimeTests.send

    async def test_two_process_delivery_claim_same_epoch_has_one_holder(self):
        app=self.app();self.action.authorize=lambda s,a,op:op!="dispatch"
        async with app.router.lifespan_context(app):
            _,result=await self.send(app,self.body())
            self.assertEqual(result["data"]["turn"]["status"],"completed",result)
            aid=fixture.ActionRuntimeTests.action_id(self)
            data=dict(operation="claim",database=str(self.path),provider=str(self.external.path),provider_id=self.external.identity,
                key=self.external.key.hex(),epoch=self.budget.epoch,action=aid.encode(),start=time.time()+1)
            def compete(_):
                p=subprocess.run([sys.executable,"-B","-m","tests.action_process_support"],input=json.dumps(data).encode(),capture_output=True,timeout=15)
                self.assertEqual(p.returncode,0,p.stderr.decode(errors="replace"))
                return json.loads(p.stdout)
            with ThreadPoolExecutor(2) as pool:results=list(pool.map(compete,range(2)))
            self.assertEqual(sum(r["claimed"] for r in results),1,results)
            loser=next(r for r in results if not r["claimed"])
            self.assertEqual(loser["reason"],"Delivery already held")
            winner=next(r for r in results if r["claimed"])
            self.assertEqual(ActionRepository(self.c).state(aid)["worker"],winner["worker"])
            self.assertEqual(self.external.calls,0)
        audit(self.c)

    async def test_real_home_exit_boundaries_same_action_chain_and_no_automatic_resend(self):
        root=self.path.parent
        for phase in ("t1_owner_group","subjective_committed","completed","reserved","t3_inside","t3_committed","external_returned","t4_inside","t4_committed"):
            with self.subTest(phase=phase):
                self.path=root/(phase+".sqlite3");initialize_database(self.path)
                self.external=LocalInboxProvider(root/(phase+"-provider.sqlite3"));body=self.body()
                data=dict(database=str(self.path),provider=str(self.external.path),provider_id=self.external.identity,
                    key=self.external.key.hex(),phase=phase,body=body)
                result=subprocess.run([sys.executable,"-B","-m","tests.action_process_support"],input=json.dumps(data).encode(),
                    capture_output=True,timeout=40)
                self.assertEqual(result.returncode,23,result.stderr.decode(errors="replace"))
                with closing(connect_existing_database(self.path)) as c:
                    before=c.execute("SELECT id FROM mind_actions").fetchone()
                    self.assertEqual(before is not None,phase!="t1_owner_group")
                    chain=c.execute("SELECT id FROM mind_budget_heads WHERE json_extract(data_json,'$.kind')='chain'").fetchone()[0]
                    app=self.app()
                    async with app.router.lifespan_context(app):
                        if phase in ("t1_owner_group","subjective_committed"):
                            status,response=await request(app,"POST",f"/api/sessions/{DEFAULT_SESSION_ID}/turns/{body['client_turn_id']}/retry",{"expected_attempt_no":1})
                            if phase=="t1_owner_group":self.assertEqual(status,409,response)
                            else:self.assertEqual(response["data"]["turn"]["status"],"completed",response)
                        elif phase in ("completed","reserved","t3_inside"):
                            reports=app.state.whole_mind_action_ingress.run_delivery_page()["reports"]
                            self.assertEqual(len(reports),1)
                            self.assertEqual(reports[0][1]["reason"],"evidence_accepted")
                            self.assertEqual(reports[0][1]["evidence_scope"],"delivered")
                            self.assertEqual(BudgetRepository(c).read(reports[0][1]["reservation"])["state"],"settled")
                        elif phase in ("t3_committed","external_returned","t4_inside"):
                            aid=ActionId(uuid.UUID(before[0]));state=ActionRepository(c).state(aid)
                            self.assertEqual(state["delivery"],"unknown")
                            outcome=app.state.whole_mind_action_ingress.reconcile_action(aid)
                            self.assertEqual(outcome["reason"],"evidence_accepted")
                            self.assertEqual(BudgetRepository(c).read(outcome["reservation"])["state"],"settled")
                            self.assertEqual(outcome["evidence_scope"],"unknown" if phase=="t3_committed" else "delivered")
                        else:
                            self.assertEqual(app.state.whole_mind_action_ingress.run_delivery_page()["reports"],[])
                    self.assertEqual(self.adapter.calls,0)
                    self.assertEqual(c.execute("SELECT id FROM mind_budget_heads WHERE json_extract(data_json,'$.kind')='chain'").fetchone()[0],chain)
                    self.assertEqual(c.execute("SELECT id FROM mind_actions").fetchone(),before)
                    if before:
                        final=ActionRepository(c).state(ActionId(uuid.UUID(before[0])))
                        self.assertEqual(final["delivery"],"unknown" if phase=="t3_committed" else "delivered")
                        with closing(sqlite3.connect(self.external.path)) as provider:
                            counts=tuple(provider.execute("SELECT COUNT(*) FROM "+table).fetchone()[0]
                                for table in ("operations","effects","deliveries","calls"))
                        expected=(0,0,0,1) if phase=="t3_committed" else (1,1,1,2) if phase in ("external_returned","t4_inside") else (1,1,1,1)
                        self.assertEqual(counts,expected)
                        reservations=[json.loads(row[0]) for row in c.execute("SELECT data_json FROM mind_budget_heads "
                            "WHERE json_extract(data_json,'$.kind')='reservation' AND json_extract(data_json,'$.binding.attempt') LIKE 'action:%'")]
                        expected_states=["settled"]
                        if phase in ("reserved","t3_inside"):expected_states+=["cancelled_unsent"]
                        if phase in ("t3_committed","external_returned","t4_inside"):expected_states+=["unknown"]
                        self.assertEqual(sorted(r["state"] for r in reservations),sorted(expected_states))
                    audit(c);BudgetRepository(c).audit_recovery_state();DecisionRepository(c).audit_recovery_state()
