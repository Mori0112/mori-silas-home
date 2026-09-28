"""W4 real Home/SQLite witnesses; barriers are asserted outside swallowed hooks."""
import asyncio
import json
from threading import Event
import unittest

from app.whole_mind.budget_dispatch import ControlledFixedAdapter
from app.whole_mind.budget_repository import BudgetRepository
from tests import test_scene_dispatch as fixture


class CompositionModeTests(unittest.IsolatedAsyncioTestCase):
    setUp = fixture.SceneDispatchTests.setUp
    app = fixture.SceneDispatchTests.app
    body = fixture.SceneDispatchTests.body
    send = fixture.SceneDispatchTests.send

    async def stopped_return(self, mode, accepted, *, verified):
        entered, release = Event(), Event()

        class Paused(ControlledFixedAdapter):
            failure = None

            def dispatch(inner, request):
                # The call has already crossed durable handoff. Stopping a new
                # application instance cannot retrospectively unsend it.
                receipt = super().dispatch(request)
                entered.set()
                if not release.wait(15):
                    inner.failure = "barrier timed out"
                    raise AssertionError(inner.failure)
                if not verified:
                    raise TimeoutError("controlled transport result unavailable")
                return receipt

        adapter = Paused()
        old = self.app(adapter=adapter)
        async with old.router.lifespan_context(old):
            task = asyncio.create_task(self.send(old, self.body()))
            try:
                self.assertTrue(await asyncio.to_thread(entered.wait, 10))
                pending = self.reservation()
                self.assertEqual(pending["state"], "handed_off")
                newer = self.app(mode=mode, accepted=accepted)
                async with newer.router.lifespan_context(newer):
                    before = self.c.execute("SELECT COUNT(*) FROM mind_budget_events").fetchone()[0]
                    held = self.c.execute("SELECT data_json FROM mind_budget_heads WHERE id='home:1'").fetchone()[0]
                    release.set()
                    _, reply = await asyncio.wait_for(task, 15)
                    after = self.c.execute("SELECT COUNT(*) FROM mind_budget_events").fetchone()[0]
                    self.assertIsNone(adapter.failure)
                    self.assertEqual(adapter.calls, 1)
                    self.assertNotEqual(reply["data"]["turn"]["status"], "completed")
                    self.assertEqual(after, before, "Disabled old worker acquired budget write authority")
                    self.assertEqual(self.reservation(), pending, "Unaccepted usage must preserve durable hold")
                    self.assertEqual(self.c.execute("SELECT data_json FROM mind_budget_heads WHERE id='home:1'").fetchone()[0], held)
            finally:
                release.set()
                await asyncio.wait_for(task, 15)
        BudgetRepository(self.c).audit_recovery_state()

    def reservation(self):
        rows = self.c.execute("SELECT data_json FROM mind_budget_heads WHERE json_extract(data_json,'$.kind')='reservation'").fetchall()
        self.assertEqual(len(rows), 1)
        return json.loads(rows[0][0])

    async def test_off_after_handoff_cannot_accept_late_usage(self):
        await self.stopped_return("off", True, verified=True)

    async def test_shadow_after_handoff_cannot_accept_late_usage(self):
        await self.stopped_return("shadow", True, verified=True)

    async def test_blocked_after_handoff_cannot_accept_late_usage(self):
        await self.stopped_return("active", False, verified=True)

    async def test_off_after_handoff_cannot_write_unknown(self):
        await self.stopped_return("off", True, verified=False)

    async def test_shadow_after_handoff_cannot_write_unknown(self):
        await self.stopped_return("shadow", True, verified=False)

    async def test_blocked_after_handoff_cannot_write_unknown(self):
        await self.stopped_return("active", False, verified=False)
