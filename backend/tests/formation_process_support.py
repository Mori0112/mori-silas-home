"""Actual process exits at accepting boundaries; synthetic Home only."""
import asyncio
from contextlib import closing
import json
import os
from pathlib import Path
import sys

from app.main import create_app
from app.db.connection import connect_existing_database
from app.db.repositories import DEFAULT_SESSION_ID
from app.whole_mind.budget_dispatch import BudgetComposition
from app.whole_mind.scene_runtime import SceneComposition
from app.whole_mind.formation_runtime import FormationAdapter,FormationComposition
from app.whole_mind.formation_work import FormationWork,source_read
from app.whole_mind.identity import SubjectIdentityRepository
from app.whole_mind.runtime_gate import build_runtime_gate_snapshot,CHAT_INGRESS_MODE_ENV
from tests.test_formation_runtime import PacketResponder
from tests.test_budget_dispatch import policy,ready
from tests.asgi import request


async def run(path,kind,phase,payload):
    def hook(value):
        if value==phase: os._exit(23)
    class Adapter(FormationAdapter):
        def dispatch(self,wire):
            hook('handed_off')
            value=super().dispatch(wire)
            hook('returned')
            return value
    adapter=Adapter(PacketResponder('no_proposal' if kind=='review' else 'create'))
    budget=BudgetComposition(policy(),adapter,lambda p:p==path,enabled=True)
    formation=FormationComposition(lambda c,s,o,t:True,lambda c,g:True,enabled=True,
        work_authority=lambda c,w:True,review_authority=lambda c,o:True)
    scene=SceneComposition(enabled=True,phase_hook=hook,formation=formation)
    app=create_app(path,whole_mind_runtime_gate=build_runtime_gate_snapshot({CHAT_INGRESS_MODE_ENV:'active'}),
        whole_mind_durable_activation=ready(),whole_mind_budget=budget,whole_mind_scene=scene)
    async with app.router.lifespan_context(app):
        if kind=='home': await request(app,'POST',f'/api/sessions/{DEFAULT_SESSION_ID}/turns',payload)
        elif kind=='review': await asyncio.to_thread(app.state.whole_mind_formation_ingress.run,payload)
        else:
            with closing(connect_existing_database(path)) as c: subject=SubjectIdentityRepository(c).resolve_silas().id
            work=FormationWork(subject,tuple(source_read(s) for s in payload))
            await asyncio.to_thread(app.state.whole_mind_formation_ingress.process_page,work)
    raise AssertionError('Required real exit not reached: '+phase)


if __name__=='__main__':
    asyncio.run(run(Path(sys.argv[1]),sys.argv[2],sys.argv[3],json.loads(sys.argv[4])))
