import asyncio
from contextlib import closing
import json
from threading import Event
import unittest

from app.db.connection import connect_existing_database
from app.db.repositories import MessageRepository
from app.whole_mind.budget_dispatch import ControlledFixedAdapter
from app.whole_mind.evidence_admission_repository import EvidenceAdmissionRepository
from app.whole_mind.raw_evidence import RawEvidenceId
from app.whole_mind.raw_evidence_repository import RawEvidenceRepository
from app.whole_mind.scene import SceneError
from app.whole_mind.scene_repository import SceneRepository
from tests import test_scene_dispatch as fixture


class CompositionEntryTests(unittest.IsolatedAsyncioTestCase):
    setUp = fixture.SceneDispatchTests.setUp
    app = fixture.SceneDispatchTests.app
    body = fixture.SceneDispatchTests.body
    send = fixture.SceneDispatchTests.send

    async def race(self, *, nonchat_first):
        entered, release = Event(), Event()

        class Paused(ControlledFixedAdapter):
            pause = False
            failure = None

            def dispatch(inner, request):
                if inner.pause:
                    entered.set()
                    if not release.wait(15):
                        inner.failure = "barrier timeout"
                        raise AssertionError(inner.failure)
                return super().dispatch(request)

        adapter = Paused()
        app = self.app(adapter=adapter)
        async with app.router.lifespan_context(app):
            _, initial = await self.send(app, self.body("seed"))
            self.assertEqual(initial["data"]["turn"]["status"], "completed")
            rows = self.c.execute("SELECT id FROM mind_raw_evidence").fetchall()
            evidence = tuple(RawEvidenceRepository(self.c).get_by_id(RawEvidenceId.from_database(r[0])) for r in rows)
            messages = tuple(MessageRepository(self.c).get(r.source_ref.to_database()) for r in evidence)
            scene, budget = self.scene, self.budget
            fence = app.state.whole_mind_epoch_fence

            def current(c):
                repo = EvidenceAdmissionRepository(c)
                return not repo.is_epoch_disabled(fence.epoch_id) and repo.get_epoch(fence.epoch_id).fence() == fence

            def nonchat():
                with closing(connect_existing_database(self.path)) as c:
                    return scene.run_nonchat(c, budget.bind(c, execution_guard=lambda: current(c)),
                        key="controlled-analysis", messages=messages, evidence=evidence, authorization=current)

            adapter.pause = True
            task = asyncio.create_task(asyncio.to_thread(nonchat) if nonchat_first else self.send(app, self.body("chat")))
            try:
                self.assertTrue(await asyncio.to_thread(entered.wait, 10))
                if nonchat_first:
                    _, response = await self.send(app, self.body("competing chat"))
                    self.assertNotEqual(response["data"]["turn"]["status"], "completed")
                else:
                    with self.assertRaisesRegex(SceneError, "scene_busy"):
                        await asyncio.to_thread(nonchat)
                active = self.c.execute("SELECT COUNT(*) FROM mind_scenes WHERE json_extract(data_json,'$.status') IN ('preparing','running')").fetchone()[0]
                self.assertEqual(active, 1)
            finally:
                release.set()
                winner = await asyncio.wait_for(task, 15)
            self.assertIsNone(adapter.failure)
            self.assertTrue(winner)
            if not nonchat_first:
                self.assertEqual(winner[1]["data"]["turn"]["status"], "completed")
            self.assertEqual(adapter.calls, 2)
            self.assertEqual(self.c.execute("SELECT COUNT(*) FROM turns").fetchone()[0], 2)
            SceneRepository(self.c).audit_recovery_state()

    async def test_chat_claim_blocks_real_nonchat_without_fake_turn(self):
        await self.race(nonchat_first=False)

    async def test_nonchat_claim_blocks_chat_without_fake_turn(self):
        await self.race(nonchat_first=True)

    async def test_action_adapter_without_action_composition_cannot_reach_provider(self):
        from app.whole_mind.action_runtime import ControlledActionAdapter
        from tests.action_test_support import output
        adapter = ControlledActionAdapter(output())
        app = self.app(adapter=adapter)
        with self.assertRaisesRegex(SceneError, "requires its delivery composition"):
            async with app.router.lifespan_context(app):
                self.fail("mismatched startup accepted")
        self.assertEqual(adapter.calls, 0)
        for table in ("mind_scenes", "mind_subjective_commits", "mind_actions", "mind_outbox_events"):
            self.assertEqual(self.c.execute("SELECT COUNT(*) FROM " + table).fetchone()[0], 0)
