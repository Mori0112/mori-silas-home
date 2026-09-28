"""Real process exits against explicitly supplied disposable test datastores."""
import asyncio
import json
import os
from pathlib import Path
import sys
from app.main import create_app
from app.whole_mind.action import ActionGateSnapshot, PERMISSIONS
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


if __name__=="__main__":asyncio.run(run(json.loads(sys.stdin.buffer.read())))
