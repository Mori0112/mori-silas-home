"""Current Home entry must never select the frozen C1 runtime."""
import unittest
from unittest.mock import patch

from app.whole_mind.scene import SceneError
from tests import test_recent_disclosure as fixture


class ContextEntryIsolationTests(unittest.IsolatedAsyncioTestCase):
    setUp=fixture.RecentDisclosureTests.setUp
    app=fixture.RecentDisclosureTests.app
    body=fixture.RecentDisclosureTests.body
    send=fixture.RecentDisclosureTests.send

    async def test_initial_missing_false_unknown_profile_refuses_startup(self):
        for value in (None, False, 'unknown', {'contract':'unknown-profile'}):
            with self.subTest(profile=value):
                app=self.app()
                if value is None:
                    del self.context.recent_disclosure
                else:
                    self.context.recent_disclosure=value
                with self.assertRaisesRegex(SceneError, 'Context.*profile'):
                    async with app.router.lifespan_context(app):
                        pass
                self.assertEqual((self.adapter.calls,self.provider.calls),(0,0))
        for table in ('mind_context_calls','mind_context_uses','mind_context_checks'):
            self.assertEqual(self.c.execute('SELECT count(*) FROM '+table).fetchone()[0],0)

    async def test_profile_removed_after_startup_refuses_before_source_or_dispatch(self):
        app=self.app()
        async with app.router.lifespan_context(app):
            del self.context.recent_disclosure
            with patch('app.whole_mind.recent_disclosure.DisclosureService',
                       side_effect=AssertionError('Source reader before profile acceptance')) as reads:
                _,result=await self.send(app,self.body('新执行必须有明确档案'))
            self.assertEqual(result['data']['turn']['status'],'failed',result)
            self.assertFalse(result['data']['silas_messages'])
            self.assertEqual(reads.call_count,0)
        self.assertEqual((self.adapter.calls,self.provider.calls),(0,0))
        for table in ('mind_context_calls','mind_context_uses','mind_context_checks'):
            self.assertEqual(self.c.execute('SELECT count(*) FROM '+table).fetchone()[0],0)
        self.assertEqual(self.c.execute("SELECT count(*) FROM mind_budget_heads WHERE json_extract(data_json,'$.kind')='reservation'").fetchone()[0],0)

    async def test_normal_current_g0_does_not_construct_or_execute_c1(self):
        with patch('app.whole_mind.context_checks.CheckRuntime',
                   side_effect=AssertionError('Frozen C1 constructed')) as runtime, \
             patch('app.whole_mind.context_checks.CheckService',
                   side_effect=AssertionError('Frozen C1 selected')) as service:
            app=self.app()
            async with app.router.lifespan_context(app):
                _,result=await self.send(app,self.body('正常近期披露仍然工作'))
            self.assertEqual(result['data']['turn']['status'],'completed',result)
            self.assertEqual((runtime.call_count,service.call_count),(0,0))
        self.assertEqual((self.adapter.calls,self.provider.calls),(1,0))

    async def test_current_authority_lost_after_real_preparation(self):
        from app.whole_mind.context_input import RecentReader
        original=RecentReader.prepare
        def revoke(reader,refs):
            result=original(reader,refs)
            reader.e.composition.context.authorize=lambda *a:False
            return result
        app=self.app()
        with patch.object(RecentReader,'prepare',revoke):
            async with app.router.lifespan_context(app):
                _,result=await self.send(app,self.body('准备完成并不缓存当前授权'))
        self.assertEqual(result['data']['turn']['status'],'failed',result)
        self.assertEqual((self.adapter.calls,self.provider.calls),(0,0))
        self.assertEqual(self.c.execute('SELECT count(*) FROM mind_context_uses').fetchone()[0],0)

    async def test_off_shadow_and_blocked_need_no_context_profile(self):
        from tests import test_scene_dispatch as scene_fixture
        from app.whole_mind.context_runtime import ContextAdapter,ContextComposition
        from app.whole_mind.scene_runtime import SceneComposition
        with patch('app.whole_mind.context_checks.CheckRuntime',side_effect=AssertionError('C1 constructed')):
            for mode,accepted in (('off',True),('shadow',True),('active',False)):
                adapter=ContextAdapter()
                scene=SceneComposition(enabled=True,context=ContextComposition(lambda *a:True,enabled=True))
                app=scene_fixture.SceneDispatchTests.app(self,adapter=adapter,scene=scene,mode=mode,accepted=accepted)
                async with app.router.lifespan_context(app):await self.send(app,self.body('原普通模式'))
                self.assertEqual(adapter.calls,0)
        self.assertEqual(self.provider.calls,2)
        self.assertEqual(self.c.execute('SELECT count(*) FROM mind_context_calls').fetchone()[0],0)
