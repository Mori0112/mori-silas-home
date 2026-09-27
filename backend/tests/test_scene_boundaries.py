import asyncio
from contextlib import closing
from dataclasses import replace
import json
from threading import Event
import time
import unittest
import uuid
from unittest.mock import patch

from app.db.connection import connect_existing_database, immediate_transaction
from app.db.message_authority import TurnRepository
from app.db.repositories import DEFAULT_SESSION_ID
from app.whole_mind.budget_dispatch import ControlledFixedAdapter
from app.whole_mind.budget_repository import BudgetRepository
from app.whole_mind.scene import SceneId, SceneError
from app.whole_mind.scene_repository import SceneRepository
from app.whole_mind.scene_recovery import inspect_effects, EffectReadback
from app.whole_mind.scene_runtime import SceneComposition
from tests import test_scene_dispatch as fixture
from tests.asgi import request


class SceneBoundaryTests(unittest.IsolatedAsyncioTestCase):
    setUp = fixture.SceneDispatchTests.setUp
    app = fixture.SceneDispatchTests.app
    body = fixture.SceneDispatchTests.body
    send = fixture.SceneDispatchTests.send
    states = fixture.SceneDispatchTests.states

    def used(self):
        return sum(json.loads(r[0])["used"][0] for r in self.c.execute("SELECT data_json FROM mind_budget_heads WHERE id LIKE 'home:%'"))

    async def test_cancel_after_handoff_blocks_reply_but_settles_late_usage(self):
        entered,release=Event(),Event()
        class Waiting(ControlledFixedAdapter):
            def dispatch(inner,frozen):
                entered.set()
                if not release.wait(10): raise TimeoutError("fixture stalled")
                return super().dispatch(frozen)
        app=self.app(adapter=Waiting()); body=self.body()
        async with app.router.lifespan_context(app):
            task=asyncio.create_task(self.send(app,body))
            self.assertTrue(await asyncio.to_thread(entered.wait,5))
            try:
                status,cancel=await request(app,"POST",f"/api/sessions/{DEFAULT_SESSION_ID}/turns/{body['client_turn_id']}/cancel",
                    {"expected_attempt_no":1})
                self.assertEqual(status,200,cancel)
            finally: release.set()
            _,response=await task
        self.assertEqual(response["data"]["turn"]["status"],"canceled",response)
        self.assertEqual(self.used(),1)
        self.assertEqual(self.c.execute("SELECT COUNT(*) FROM messages WHERE role='silas'").fetchone()[0],0)
        self.assertEqual(self.states()[0]["status"],"suspended")
        SceneRepository(self.c).audit_recovery_state()

    async def test_current_source_rechecked_in_reply_transaction(self):
        def hook(phase):
            if phase=="before_reply":
                with closing(connect_existing_database(self.path)) as c:
                    c.execute("UPDATE messages SET deleted_at_ms=99,delete_reason='withdrawn',version=version+1 WHERE role='mori'")
        app=self.app(scene=SceneComposition(enabled=True,phase_hook=hook))
        async with app.router.lifespan_context(app):
            _,response=await self.send(app,self.body())
        self.assertEqual(response["data"]["turn"]["status"],"failed",response)
        self.assertEqual(self.used(),1)
        self.assertEqual(self.c.execute("SELECT COUNT(*) FROM messages WHERE role='silas'").fetchone()[0],0)
        self.assertGreater(self.c.execute("SELECT COUNT(*) FROM mind_dependency_obligations").fetchone()[0],0)
        SceneRepository(self.c).audit_recovery_state()

    async def test_input_changed_before_seal_is_not_readmitted(self):
        def hook(phase):
            if phase=="claimed":
                with closing(connect_existing_database(self.path)) as c:
                    c.execute("UPDATE messages SET content='changed',version=version+1 WHERE role='mori'")
        app=self.app(scene=SceneComposition(enabled=True,phase_hook=hook))
        async with app.router.lifespan_context(app):
            _,response=await self.send(app,self.body())
        self.assertEqual(response["data"]["turn"]["status"],"failed",response)
        self.assertEqual(self.adapter.calls,0)
        self.assertEqual(self.c.execute("SELECT COUNT(*) FROM mind_scene_inputs").fetchone()[0],0)

    async def test_missing_effect_reader_and_checkpoint_cannot_prove_absence(self):
        app=self.app()
        async with app.router.lifespan_context(app): await self.send(app,self.body())
        identity=SceneId(uuid.UUID(self.states()[0]["id"]))
        report=inspect_effects(self.c,identity,required_readers=("subjective_commit",))
        self.assertEqual(report.stage,"completed")
        self.assertTrue(report.blockers)
        malformed=lambda c,i:EffectReadback("subjective_commit","bad",i.encode(),True,"verified_absent",())
        self.assertTrue(inspect_effects(self.c,identity,required_readers=("subjective_commit",),
            readers={"subjective_commit":malformed}).blockers)
        trusted=lambda c,i:EffectReadback("subjective_commit","scene-effect-readback-v1",i.encode(),True,"verified_absent",())
        self.assertFalse(inspect_effects(self.c,identity,required_readers=("subjective_commit",),
            readers={"subjective_commit":trusted}).blockers)

    async def test_history_immutable_replace_hidden_keys_and_missing_snapshot(self):
        app=self.app()
        async with app.router.lifespan_context(app): await self.send(app,self.body())
        repo=SceneRepository(self.c)
        for table in ("mind_scene_events","mind_scenes","mind_scene_inputs"):
            for sql in (f"DELETE FROM {table}",f"INSERT OR REPLACE INTO {table} SELECT * FROM {table}",
                        f"UPDATE {table} SET rowid=1"):
                with self.assertRaises(Exception): self.c.execute(sql)
        identity=SceneId(uuid.UUID(self.states()[0]["id"]))
        self.c.execute("DROP TRIGGER mind_scene_inputs_no_delete")
        self.c.execute("DELETE FROM mind_scene_inputs")
        with self.assertRaises(SceneError): repo.snapshot(identity)
        with self.assertRaises(SceneError): repo.audit_recovery_state()

    async def test_no_scene_access_in_off_shadow_even_with_existing_records(self):
        app=self.app()
        async with app.router.lifespan_context(app): await self.send(app,self.body())
        before=self.c.execute("SELECT COUNT(*) FROM mind_scene_events").fetchone()[0]
        for mode in ("off","shadow"):
            app=self.app(mode=mode)
            with patch.object(SceneRepository,"read",side_effect=AssertionError("mode touched Scene")), \
                 patch.object(SceneComposition,"recover_page",side_effect=AssertionError("mode scanned Scene")):
                async with app.router.lifespan_context(app):
                    await self.send(app,self.body())
        self.assertEqual(self.c.execute("SELECT COUNT(*) FROM mind_scene_events").fetchone()[0],before)

    async def test_busy_other_batch_cannot_enter_running_payload(self):
        entered,release=Event(),Event()
        class Waiting(ControlledFixedAdapter):
            wire=None
            def dispatch(inner,frozen):
                inner.wire=json.loads(frozen.wire); entered.set()
                if not release.wait(10): raise TimeoutError("fixture stalled")
                return super().dispatch(frozen)
        adapter=Waiting();app=self.app(adapter=adapter)
        async with app.router.lifespan_context(app):
            first=asyncio.create_task(self.send(app,self.body("first")))
            self.assertTrue(await asyncio.to_thread(entered.wait,5))
            try:
                _,second=await self.send(app,self.body("later"))
                self.assertEqual(second["data"]["turn"]["status"],"failed",second)
            finally: release.set()
            _,result=await first
        self.assertEqual(result["data"]["turn"]["status"],"completed",result)
        self.assertEqual([m["content"] for m in adapter.wire["messages"]],["first"])
        self.assertEqual(adapter.calls,1)
        self.assertEqual(self.c.execute("SELECT COUNT(*) FROM mind_raw_evidence").fetchone()[0],2)

    async def test_nonchat_real_dispatch_and_shared_subject_busy(self):
        from app.whole_mind.raw_evidence import RawEvidenceId
        from app.whole_mind.raw_evidence_repository import RawEvidenceRepository
        from app.db.repositories import MessageRepository
        app=self.app()
        async with app.router.lifespan_context(app):
            await self.send(app,self.body())
            rows=self.c.execute("SELECT id FROM mind_raw_evidence").fetchall()
            evidence=tuple(RawEvidenceRepository(self.c).get_by_id(RawEvidenceId.from_database(r[0])) for r in rows)
            messages=tuple(MessageRepository(self.c).get(r.source_ref.to_database()) for r in evidence)
            def nonchat():
                with closing(connect_existing_database(self.path)) as c:
                    return self.scene.run_nonchat(c,self.budget.bind(c,execution_guard=lambda:True),key="fixture-analysis",
                        messages=messages,evidence=evidence,authorization=lambda c:True)
            result=await asyncio.to_thread(nonchat)
            self.assertTrue(result)
            # Non-chat creates no fake turn, and replays do not send again.
            with self.assertRaises(SceneError): await asyncio.to_thread(nonchat)
        self.assertEqual(self.c.execute("SELECT COUNT(*) FROM turns").fetchone()[0],1)
        self.assertEqual(len(self.states()),2)
        self.assertEqual(self.adapter.calls,2)
        SceneRepository(self.c).audit_recovery_state()

    async def test_new_epoch_rejects_old_reply_but_preserves_settlement(self):
        entered,release=Event(),Event()
        class Waiting(ControlledFixedAdapter):
            def dispatch(inner,frozen):
                entered.set()
                if not release.wait(10): raise TimeoutError("fixture stalled")
                return super().dispatch(frozen)
        app=self.app(adapter=Waiting());body=self.body()
        async with app.router.lifespan_context(app):
            task=asyncio.create_task(self.send(app,body))
            self.assertTrue(await asyncio.to_thread(entered.wait,5))
            try:
                restarted=self.app()
                async with restarted.router.lifespan_context(restarted):
                    release.set();_,result=await task
                    self.assertNotEqual(result["data"]["turn"]["status"],"completed")
            finally:release.set()
        self.assertEqual(self.used(),1)
        self.assertEqual(self.c.execute("SELECT COUNT(*) FROM messages WHERE role='silas'").fetchone()[0],0)
