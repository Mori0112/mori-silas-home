"""Reuse the existing real-process failure harness with the Memory owners."""
import asyncio
import json
import os
import uuid
from contextlib import closing
from pathlib import Path
import sys

from app.whole_mind.memory_runtime import ControlledMemoryAdapter, MemoryCoordinator, MemoryComposition
from app.whole_mind.scene_runtime import SceneComposition
from tests.test_memory_core import output
from tests import subjective_process_support as harness
from app.db.connection import connect_existing_database
from app.whole_mind.memory_input import MemoryContinuation
from app.whole_mind.memory_repository import MemoryRepository
from app.whole_mind.memory import CandidateId
from app.whole_mind.identity import CANONICAL_SILAS_SUBJECT_ID as SUBJECT


async def continuation(path, phase):
    def hook(current):
        if current==phase: os._exit(23)
    with closing(connect_existing_database(path)) as c:
        cid = CandidateId(uuid.UUID(c.execute('SELECT id FROM mind_memory_candidates').fetchone()[0]))
        pin = MemoryRepository.pin(MemoryRepository(c).candidate(cid,SUBJECT))
    proposal = MemoryContinuation(SUBJECT,pin,'adopt',(pin,))
    value = output('adopt'); value['effects'][0].update(target=cid.encode(),expected=1)
    class Adapter(ControlledMemoryAdapter):
        def dispatch(self,frozen):
            hook('handed_off')
            result = super().dispatch(frozen)
            hook('returned')
            return result
    budget = harness.BudgetComposition(harness.policy(),Adapter(value),lambda p:p==path,enabled=True)
    scene = SceneComposition(enabled=True,phase_hook=hook,memory=MemoryComposition(
        lambda c,s,o,t:True,enabled=True,continuation_authority=lambda c,r:r==proposal))
    app = harness.create_app(path,whole_mind_runtime_gate=harness.build_runtime_gate_snapshot({harness.CHAT_INGRESS_MODE_ENV:'active'}),
        whole_mind_durable_activation=harness.ready(),whole_mind_budget=budget,whole_mind_scene=scene)
    async with app.router.lifespan_context(app):
        await asyncio.to_thread(app.state.whole_mind_memory_ingress.run,proposal)
    raise AssertionError('Continuation crash point not reached: '+phase)


def composition(**kwargs):
    return SceneComposition(memory=MemoryComposition(lambda c,s,o,t:True,enabled=True),**kwargs)


if __name__=='__main__':
    if sys.argv[2]=='continuation':
        asyncio.run(continuation(Path(sys.argv[1]),sys.argv[3]))
        raise SystemExit(0)
    harness.ControlledSubjectiveAdapter = ControlledMemoryAdapter
    harness.SubjectiveCoordinator = MemoryCoordinator
    harness.SceneComposition = composition
    harness.output = output
    asyncio.run(harness.run(Path(sys.argv[1]),sys.argv[2],json.loads(sys.argv[3])))
