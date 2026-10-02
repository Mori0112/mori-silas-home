"""G0 limited candidate: real Home/SQLite, no C1 proof fallback."""
import unittest
from unittest.mock import patch

from app.whole_mind.context_runtime import ContextAdapter, ContextComposition
from app.whole_mind.scene_runtime import SceneComposition
from tests import test_scene_dispatch as fixture


class RecentDisclosureTests(unittest.IsolatedAsyncioTestCase):
    setUp = fixture.SceneDispatchTests.setUp
    body = fixture.SceneDispatchTests.body
    send = fixture.SceneDispatchTests.send

    def app(self):
        self.adapter = ContextAdapter()
        self.context = ContextComposition(lambda *args: True, enabled=True)
        # Trusted app composition only; not a request/provider field. The initial
        # red witness proves that the old runtime ignores this proposed profile.
        self.context.recent_disclosure = True
        self.scene = SceneComposition(enabled=True, context=self.context)
        return fixture.SceneDispatchTests.app(self, adapter=self.adapter, scene=self.scene)

    async def test_real_home_g0_never_enters_frozen_c1(self):
        app = self.app()
        with patch('app.whole_mind.context_checks.CheckService.prepare',
                   side_effect=AssertionError('Frozen C1 reached')) as frozen:
            async with app.router.lifespan_context(app):
                _, result = await self.send(app, self.body('受控近期阅读，不使用旧C1'))
        self.assertEqual(result['data']['turn']['status'], 'completed', result)
        self.assertEqual(frozen.call_count, 0)
        self.assertEqual(self.adapter.calls, 1)
        self.assertEqual(self.provider.calls, 0)
        self.assertEqual(self.c.execute('SELECT COUNT(*) FROM mind_context_uses').fetchone()[0], 1)
