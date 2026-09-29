import unittest

from app.whole_mind import memory
from app.whole_mind.memory_runtime import ControlledMemoryAdapter, MemoryComposition
from app.whole_mind.memory_repository import MemoryRepository
from app.whole_mind.scene_runtime import SceneComposition, SceneExecution
from app.whole_mind.subjective_commit import DecisionRepository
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
