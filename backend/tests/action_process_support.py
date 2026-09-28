"""Real process exits against explicitly supplied disposable test datastores."""
import asyncio
import json
import os
from pathlib import Path
import sys
import time
import uuid
from contextlib import closing
from types import SimpleNamespace
from app.db.connection import connect_existing_database
from app.main import create_app
from app.whole_mind.action import ActionId, ActionGateSnapshot, PERMISSIONS
from app.whole_mind.action_runtime import ActionComposition, ControlledActionAdapter
from app.whole_mind.budget_dispatch import BudgetComposition
from app.whole_mind.scene_runtime import SceneComposition
from app.whole_mind.runtime_gate import build_runtime_gate_snapshot, CHAT_INGRESS_MODE_ENV
from app.db.repositories import DEFAULT_SESSION_ID
from tests.action_test_support import LocalInboxProvider, output
from tests.test_budget_dispatch import policy,ready
from tests.asgi import request


async def run(v):
    path=Path(v["database"])
    def hook(phase):
        if phase==v["phase"]:os._exit(23)
    provider=LocalInboxProvider(Path(v["provider"]),identity=v["provider_id"],key=bytes.fromhex(v["key"]))
    action=ActionComposition(provider,lambda s,a,op:True,enabled=True,phase_hook=hook,
        gate=ActionGateSnapshot(PERMISSIONS,frozenset(("test-inbox","other-inbox")),"controlled-action-test-v1"))
    budget=BudgetComposition(policy(),ControlledActionAdapter(output()),lambda p:p==path,enabled=True)
    scene=SceneComposition(enabled=True,action=action,phase_hook=hook)
    app=create_app(path,whole_mind_budget=budget,whole_mind_scene=scene,
        whole_mind_runtime_gate=build_runtime_gate_snapshot({CHAT_INGRESS_MODE_ENV:"active"}),whole_mind_durable_activation=ready())
    async with app.router.lifespan_context(app):
        result=await request(app,"POST",f"/api/sessions/{DEFAULT_SESSION_ID}/turns",v["body"])
    raise AssertionError("Exit point not reached: "+v["phase"]+" "+str(result))


def claim_worker(v):
    """Already admitted deployment epoch shared by two real worker processes."""
    provider=LocalInboxProvider(Path(v["provider"]),identity=v["provider_id"],key=bytes.fromhex(v["key"]))
    action=ActionComposition(provider,lambda s,a,op:True,enabled=True,
        gate=ActionGateSnapshot(PERMISSIONS,frozenset(("test-inbox","other-inbox")),"controlled-action-test-v1"))
    budget=SimpleNamespace(enabled=True,epoch=v["epoch"],policy=policy(),adapter=ControlledActionAdapter(output()))
    while time.time()<v["start"]:time.sleep(0.005)
    with closing(connect_existing_database(v["database"])) as connection:
        try:
            p=action.bind(connection,budget,lambda c:True).claim(ActionId(uuid.UUID(v["action"])),"dispatch")
            result=dict(claimed=True,fence=p.fence,worker=p.worker)
        except ValueError as error:
            result=dict(claimed=False,reason=str(error))
    sys.stdout.write(json.dumps(result))


if __name__=="__main__":
    value=json.loads(sys.stdin.buffer.read())
    if value.get("operation")=="claim":claim_worker(value)
    else:asyncio.run(run(value))
