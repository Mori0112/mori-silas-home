"""Real exits in disposable Home; controlled responses, never a model."""
import asyncio
import json
import os
from pathlib import Path
import sys

from app.main import create_app
from app.db.repositories import DEFAULT_SESSION_ID
from app.whole_mind.context_runtime import ContextComposition
from app.whole_mind.recall_runtime import RecallComposition
from app.whole_mind.recall import RecallQuery
from app.whole_mind.scene_runtime import SceneComposition
from app.whole_mind.budget_dispatch import BudgetComposition
from app.whole_mind.runtime_gate import build_runtime_gate_snapshot,CHAT_INGRESS_MODE_ENV
from tests.test_context_search import TwoPhaseAdapter
from tests.test_budget_dispatch import policy,ready
from tests.asgi import request


async def run(path,phase,body):
    def hook(current):
        if phase==current: os._exit(23)
    class Adapter(TwoPhaseAdapter):
        def dispatch(self,frozen):
            kind=json.loads(frozen.wire)['kind']
            hook(kind+'_handoff')
            value=super().dispatch(frozen)
            with path.with_suffix('.dispatch.jsonl').open('a',encoding='utf-8') as log:
                log.write(json.dumps(dict(phase=kind,wire=json.loads(frozen.wire)))+'\n');log.flush();os.fsync(log.fileno())
            hook(kind+'_returned')
            return value
    adapter=Adapter(RecallQuery(phrase='雨'))
    context=ContextComposition(lambda *a:True,enabled=True);context.recent_disclosure=True
    scene=SceneComposition(enabled=True,context=context,recall=RecallComposition(lambda *a:True,enabled=True),phase_hook=hook)
    if phase=='reply_uncommitted':
        from app.whole_mind.context_repository import ContextRepository
        original=ContextRepository.accept_reply
        def stop(self,*args):
            original(self,*args)
            os._exit(23)
        ContextRepository.accept_reply=stop
    app=create_app(path,whole_mind_runtime_gate=build_runtime_gate_snapshot({CHAT_INGRESS_MODE_ENV:'active'}),
        whole_mind_durable_activation=ready(),whole_mind_scene=scene,
        whole_mind_budget=BudgetComposition(policy(),adapter,lambda p:p==path,enabled=True))
    async with app.router.lifespan_context(app):
        await request(app,'POST',f'/api/sessions/{DEFAULT_SESSION_ID}/turns',body)
    raise AssertionError('Missing Context exit boundary: '+phase)


if __name__=='__main__': asyncio.run(run(Path(sys.argv[1]),sys.argv[2],json.loads(sys.argv[3])))
