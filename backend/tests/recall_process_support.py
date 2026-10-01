"""Real exit boundaries, disposable synthetic Home only."""
import asyncio
import json
import os
from pathlib import Path
import sys

from app.main import create_app
from app.db.repositories import DEFAULT_SESSION_ID
from app.whole_mind.budget_dispatch import BudgetComposition
from app.whole_mind.recall import RecallQuery
from app.whole_mind.recall_runtime import RecallComposition, RecallAdapter
from app.whole_mind.scene_runtime import SceneComposition
from app.whole_mind.runtime_gate import build_runtime_gate_snapshot, CHAT_INGRESS_MODE_ENV
from tests.test_recall_runtime import proposal
from tests.test_budget_dispatch import policy, ready
from tests.asgi import request


async def run(path,phase,body):
    def hook(current):
        if current==phase: os._exit(23)
    adapter=RecallAdapter(proposal(RecallQuery(phrase='没有匹配的受控短语')))
    budget=BudgetComposition(policy(),adapter,lambda p:p==path,enabled=True)
    scene=SceneComposition(enabled=True,phase_hook=hook,
        recall=RecallComposition(lambda c,s,scene,op,q:True,enabled=True))
    app=create_app(path,whole_mind_runtime_gate=build_runtime_gate_snapshot({CHAT_INGRESS_MODE_ENV:'active'}),
        whole_mind_durable_activation=ready(),whole_mind_budget=budget,whole_mind_scene=scene)
    async with app.router.lifespan_context(app):
        await request(app,'POST',f'/api/sessions/{DEFAULT_SESSION_ID}/turns',body)
    raise AssertionError('Recall crash point not reached: '+phase)


if __name__=='__main__':
    asyncio.run(run(Path(sys.argv[1]),sys.argv[2],json.loads(sys.argv[3])))
