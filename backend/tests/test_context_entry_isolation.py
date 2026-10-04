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
