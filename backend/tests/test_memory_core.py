import unittest
import asyncio
import uuid
import json

from app.whole_mind import memory
from app.whole_mind.memory_runtime import ControlledMemoryAdapter, MemoryComposition
from app.whole_mind.memory_repository import MemoryRepository
from app.whole_mind.scene_runtime import SceneComposition, SceneExecution
from app.whole_mind.subjective_commit import DecisionRepository
from app.whole_mind.memory_input import MemoryContinuation
from app.whole_mind.identity import CANONICAL_SILAS_SUBJECT_ID as SUBJECT
from app.whole_mind.budget import canonical as wire_canonical
from app.whole_mind.scene_repository import SceneRepository
from app.whole_mind.budget_repository import BudgetRepository
from tests import test_scene_dispatch as fixture


def output(operation='create', basis='memory'):
    return dict(contract=memory.OUTPUT,reply=[dict(role='silas',type='text',content='受控接受结果。',metadata={})],
        effects=[dict(type='memory-operation-v1',operation=operation,target=None,expected=None,
                      content='今天一起看了一小会儿雨。',occurred_at_ms=None,
                      premises=[dict(index=0,role='semantic_content')],excluded=[])],
        reply_basis=basis,speech='ordinary')


class MemoryCoreTests(unittest.IsolatedAsyncioTestCase):
    setUp = fixture.SceneDispatchTests.setUp
    body = fixture.SceneDispatchTests.body
    send = fixture.SceneDispatchTests.send

    def app(self, value=None, hook=None, **kwargs):
        self.adapter = ControlledMemoryAdapter(output() if value is None else value)
        self.memory = MemoryComposition(lambda c,s,op,target: True,enabled=True)
        self.scene = SceneComposition(enabled=True,memory=self.memory,phase_hook=hook)
        return fixture.SceneDispatchTests.app(self,adapter=self.adapter,scene=self.scene,**kwargs)

    async def test_real_home_memory_without_fake_decision_and_replay(self):
        app = self.app()
        body = self.body('平常的小事，无情绪评分。')
        async with app.router.lifespan_context(app):
            _, result = await self.send(app,body)
            self.assertEqual(result['data']['turn']['status'],'completed',result)
            await self.send(app,body)
        self.assertEqual((self.adapter.calls,self.provider.calls),(1,0))
        self.assertEqual(DecisionRepository(self.c).audit_recovery_state(),(1,0,0))
        self.assertEqual(MemoryRepository(self.c).audit_recovery_state(),(1,1,0,0,0,1))

    async def test_defer_is_not_memory_and_operation_confirmation_is_bound(self):
        app = self.app(output('defer','operation'))
        async with app.router.lifespan_context(app):
            _, result = await self.send(app,self.body())
        self.assertEqual(result['data']['turn']['status'],'completed',result)
        self.assertEqual(MemoryRepository(self.c).audit_recovery_state(),(0,0,1,1,1,1))
        with self.assertRaises(ValueError):
            memory.validate_output(output('defer','memory'))

    async def test_owner_failure_rolls_back_and_dependent_reply_is_not_sent(self):
        def fail(phase):
            if phase=='memory_owner_group':
                raise RuntimeError('controlled group failure')
        app = self.app(hook=fail)
        async with app.router.lifespan_context(app):
            _, result = await self.send(app,self.body())
        self.assertEqual(result['data']['turn']['status'],'failed',result)
        self.assertEqual(MemoryRepository(self.c).audit_recovery_state(),(0,0,0,0,0,0))
        self.assertEqual(self.c.execute('SELECT COUNT(*) FROM mind_subjective_commits').fetchone()[0],0)

    async def test_real_typed_deferred_adoption_same_root_no_fake_turn(self):
        app = self.app(output('defer','operation'))
        async with app.router.lifespan_context(app):
            _, first = await self.send(app,self.body())
            self.assertEqual(first['data']['turn']['status'],'completed',first)
            repo = MemoryRepository(self.c)
            identity = memory.CandidateId(uuid.UUID(self.c.execute('SELECT id FROM mind_memory_candidates').fetchone()[0]))
            candidate = repo.candidate(identity,SUBJECT)
            pin = repo.pin(candidate)
            proposal = MemoryContinuation(SUBJECT,pin,'adopt',(pin,))
            self.memory.continuation_authority = lambda c,r: r==proposal
            value = output('adopt','memory')
            value['effects'][0].update(target=identity.encode(),expected=1)
            self.adapter.output = wire_canonical(value).encode()
            accepted = await asyncio.to_thread(app.state.whole_mind_memory_ingress.run,proposal)
            repeated = await asyncio.to_thread(app.state.whole_mind_memory_ingress.run,proposal)
            self.assertEqual(accepted['phase'],'accepted')
            self.assertTrue(repeated['replayed'])
            self.assertEqual(accepted['commit'],repeated['commit'])
        self.assertEqual(self.adapter.calls,2)
        self.assertEqual(self.c.execute('SELECT COUNT(*) FROM turns').fetchone()[0],1)
        self.assertEqual(self.c.execute('SELECT COUNT(*) FROM mind_raw_evidence').fetchone()[0],1)
        self.assertEqual(repo.audit_recovery_state(),(1,1,1,2,1,2))
        chains = [json.loads(r[0]) for r in self.c.execute("SELECT data_json FROM mind_budget_heads WHERE json_extract(data_json,'$.kind')='chain'")]
        child = next(c for c in chains if c['parent'])
        self.assertEqual(child['parent'],candidate['origin_chain'])
        self.assertEqual(child['root'],candidate['origin_chain'])
        self.assertEqual(DecisionRepository(self.c).audit_recovery_state(),(2,0,0))
        SceneRepository(self.c).audit_recovery_state()
        BudgetRepository(self.c).audit_recovery_state()
