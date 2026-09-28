"""Disposable process fault witness; no private Home is used."""
import asyncio
import json
import os
from pathlib import Path
import sys
from unittest.mock import patch

from app.main import create_app
from app.db.repositories import DEFAULT_SESSION_ID
from app.whole_mind.budget_dispatch import BudgetComposition
from app.whole_mind.subjective_runtime import ControlledSubjectiveAdapter
from app.whole_mind.subjective_commit import SubjectiveCoordinator
from app.whole_mind.scene_runtime import SceneComposition
from app.whole_mind.runtime_gate import build_runtime_gate_snapshot, CHAT_INGRESS_MODE_ENV
from tests.test_budget_dispatch import policy, ready
from tests.test_subjective_commit import output
from tests.asgi import request


async def run(path, phase, body):
    def hook(current):
        if current == phase: os._exit(23)
    class Adapter(ControlledSubjectiveAdapter):
        def dispatch(self, frozen):
            hook("handed_off")
            result=super().dispatch(frozen)
            hook("returned")
            return result
    original=SubjectiveCoordinator.write
    def write(coordinator, manifest):
        hook("accepting_before_write")
        original(coordinator,manifest)
        hook("accepting_after_write")
    adapter=Adapter(output())
    budget=BudgetComposition(policy(),adapter,lambda p:p==path,enabled=True)
    scene=SceneComposition(enabled=True,phase_hook=hook)
    app=create_app(path,whole_mind_runtime_gate=build_runtime_gate_snapshot({CHAT_INGRESS_MODE_ENV:"active"}),
        whole_mind_durable_activation=ready(),whole_mind_budget=budget,whole_mind_scene=scene)
    with patch.object(SubjectiveCoordinator,"write",write):
        async with app.router.lifespan_context(app):
            await request(app,"POST",f"/api/sessions/{DEFAULT_SESSION_ID}/turns",body)
    raise AssertionError("Crash point not reached: "+phase)


if __name__=="__main__":
    asyncio.run(run(Path(sys.argv[1]),sys.argv[2],json.loads(sys.argv[3])))
