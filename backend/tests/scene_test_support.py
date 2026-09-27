"""Disposable real-process fixture. Never opens the user's Home."""
import asyncio
import json
import os
from pathlib import Path
import sys
import uuid

from app.db.connection import connect_existing_database
from app.db.repositories import DEFAULT_SESSION_ID
from app.main import create_app
from app.whole_mind.budget_dispatch import BudgetComposition, ControlledFixedAdapter
from app.whole_mind.budget_repository import BudgetRepository
from app.whole_mind.scene_repository import SceneAccess, SceneRepository
from app.whole_mind.scene_runtime import SceneComposition
from app.whole_mind.identity import CANONICAL_SILAS_SUBJECT_ID as SUBJECT
from app.whole_mind.runtime_gate import build_runtime_gate_snapshot, CHAT_INGRESS_MODE_ENV
from tests.asgi import request
from tests.test_budget_dispatch import policy, ready


async def crash(path, phase, body):
    def hook(current):
        if current == phase:
            os._exit(23)

    class Adapter(ControlledFixedAdapter):
        validations = 0
        def validate(self, request, policy):
            self.validations += 1
            if self.validations == 2:
                hook("reserved")
            return super().validate(request,policy)

        def dispatch(self, frozen):
            hook("handed_off")
            result = super().dispatch(frozen)
            path.with_suffix(".proof").write_text("controlled-call", encoding="utf-8")
            hook("returned")
            return result

    adapter = Adapter()
    budget = BudgetComposition(policy(),adapter,lambda p:p==path,enabled=True)
    scene = SceneComposition(enabled=True,lease_ms=1000,heartbeat_ms=30,phase_hook=hook)
    app = create_app(path,whole_mind_runtime_gate=build_runtime_gate_snapshot({CHAT_INGRESS_MODE_ENV:"active"}),
        whole_mind_durable_activation=ready(),whole_mind_budget=budget,whole_mind_scene=scene)
    async with app.router.lifespan_context(app):
        await request(app,"POST",f"/api/sessions/{DEFAULT_SESSION_ID}/turns",body)
    raise AssertionError("Crash point was not reached: "+phase)


if __name__ == "__main__":
    path, mode = Path(sys.argv[1]), sys.argv[2]
    if mode == "claim":
        c = connect_existing_database(path)
        epoch = BudgetRepository(c).read("control")["epoch"]
        access = SceneAccess(SUBJECT,"controlled_nonchat",sys.argv[3],"nonchat:"+sys.argv[3],
            "config-v1","controlled-provider-v1",epoch,str(uuid.uuid4()),lambda c:True,enabled=True)
        try:
            SceneRepository(c,lease_ms=300000).claim(access)
        except ValueError:
            sys.exit(24)
        os._exit(23)
    asyncio.run(crash(path,mode,json.loads(sys.argv[3])))
