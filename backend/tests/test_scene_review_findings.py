"""Independent pre-review red witnesses plus boundary regressions."""
import asyncio
from contextlib import closing
from dataclasses import replace
from threading import Event
import json
import time
import unittest
import uuid
from unittest.mock import patch
from tests import test_scene_dispatch as fixture
from tests.asgi import request
from app.db.repositories import DEFAULT_SESSION_ID
from app.whole_mind.budget_dispatch import ControlledFixedAdapter
from app.whole_mind.scene import SceneError, SceneId
from app.whole_mind.scene_repository import SceneRepository
from app.whole_mind.scene_recovery import inspect_effects
from app.whole_mind.raw_evidence import RawEvidenceId
from app.whole_mind.raw_evidence_repository import RawEvidenceRepository
from app.whole_mind.source_lineage import SourceChangeKind
from tests.source_lineage_test_support import ControlledSourceChangeAuthority,approval,change_for
from app.db.connection import connect_existing_database
from app.whole_mind.scene_runtime import SceneComposition,HomeSceneRuntime


class PreReviewTests(unittest.IsolatedAsyncioTestCase):
    setUp=fixture.SceneDispatchTests.setUp
    app=fixture.SceneDispatchTests.app
    body=fixture.SceneDispatchTests.body
    send=fixture.SceneDispatchTests.send
    states=fixture.SceneDispatchTests.states

    async def test_retry_response_loss_replays_without_new_claim_or_dispatch(self):
        class Once(ControlledFixedAdapter):
            failed=False
            def prepare(inner,*args):
                if not inner.failed:
                    inner.failed=True;raise RuntimeError("fixture prepare failure")
                return super().prepare(*args)
        adapter=Once();app=self.app(adapter=adapter);body=self.body()
        path=f"/api/sessions/{DEFAULT_SESSION_ID}/turns/{body['client_turn_id']}/retry"
        async with app.router.lifespan_context(app):
            await self.send(app,body)
            code,result=await request(app,"POST",path,{"expected_attempt_no":1})
            self.assertEqual(code,200,result)
            count=self.c.execute("SELECT COUNT(*) FROM mind_scene_events").fetchone()[0]
            code,replay=await request(app,"POST",path,{"expected_attempt_no":1})
            self.assertEqual(code,200,replay)
            self.assertTrue(replay["data"]["replayed"])
            self.assertEqual(self.c.execute("SELECT COUNT(*) FROM mind_scene_events").fetchone()[0],count)
        self.assertEqual(adapter.calls,1)

    async def test_foreground_history_work_bound_is_not_a_full_audit_limit(self):
        app=self.app()
        async with app.router.lifespan_context(app):await self.send(app,self.body())
        raw=RawEvidenceRepository(self.c)
        identity=RawEvidenceId.from_database(self.c.execute("SELECT id FROM mind_raw_evidence").fetchone()[0])
        for _ in range(8):
            change=change_for(raw.get_by_id(identity),kind=SourceChangeKind.WITHDRAWAL)
            RawEvidenceRepository(self.c,source_change_authority=ControlledSourceChangeAuthority(approval(change))).record_source_change(change)
        scene=SceneId(uuid.UUID(self.states()[0]["id"]))
        with patch("app.whole_mind.scene_recovery.FOREGROUND_HISTORY_LIMIT",4,create=True):
            with self.assertRaisesRegex(SceneError,"history.*bound"):
                inspect_effects(self.c,scene)
            self.assertEqual(SceneRepository(self.c).audit_recovery_state()[1],1)

    async def test_old_instance_create_and_get_return_structured_epoch_refusal(self):
        old=self.app();body=self.body()
        async with old.router.lifespan_context(old):
            await self.send(old,body)
            new=self.app()
            async with new.router.lifespan_context(new):
                for method,path,payload in (("POST",f"/api/sessions/{DEFAULT_SESSION_ID}/turns",self.body()),
                    ("GET",f"/api/sessions/{DEFAULT_SESSION_ID}/turns/{body['client_turn_id']}",None)):
                    code,result=await request(old,method,path,payload)
                    self.assertEqual(code,409,result)
                    self.assertEqual(result["error"]["code"],"WHOLE_MIND_SCENE_RECOVERY_REQUIRED")

    async def test_concurrent_retry_replays_pending_attempt(self):
        entered,release=Event(),Event()
        class Once(ControlledFixedAdapter):
            failed=False
            def prepare(inner,*args):
                if not inner.failed:
                    inner.failed=True;raise RuntimeError("fixture failure")
                return super().prepare(*args)
            def dispatch(inner,frozen):
                entered.set()
                if not release.wait(10):raise TimeoutError("fixture stalled")
                return super().dispatch(frozen)
        adapter=Once();app=self.app(adapter=adapter);body=self.body()
        path=f"/api/sessions/{DEFAULT_SESSION_ID}/turns/{body['client_turn_id']}/retry"
        async with app.router.lifespan_context(app):
            await self.send(app,body)
            task=asyncio.create_task(request(app,"POST",path,{"expected_attempt_no":1}))
            self.assertTrue(await asyncio.to_thread(entered.wait,5))
            try:
                code,replay=await request(app,"POST",path,{"expected_attempt_no":1})
                self.assertEqual(code,202,replay)
                self.assertTrue(replay["data"]["replayed"])
                self.assertEqual(replay["data"]["turn"]["status"],"pending")
            finally:
                release.set()
                code,result=await task
            self.assertEqual(code,200,result)
        self.assertEqual(adapter.calls,1)

    async def test_last_attempt_retry_replay_precedes_history_bound(self):
        class Once(ControlledFixedAdapter):
            def prepare(inner,*args):raise RuntimeError("fixture failure")
        app=self.app(adapter=Once());body=self.body()
        async with app.router.lifespan_context(app):
            await self.send(app,body)
            # Home has independently indexed attempts (some can fail before a
            # Scene claim). No new Scene/dispatch is requested by this replay.
            self.c.execute("UPDATE turns SET attempt_no=129")
            code,replay=await request(app,"POST",f"/api/sessions/{DEFAULT_SESSION_ID}/turns/{body['client_turn_id']}/retry",
                {"expected_attempt_no":128})
            self.assertEqual(code,200,replay);self.assertTrue(replay["data"]["replayed"])
            self.assertEqual(self.states()[0]["fence"],1)

    async def test_recovery_cursor_visits_65_entries_without_provider(self):
        from app.db.message_authority import TurnRepository,MoriMessageInput
        app=self.app()
        async with app.router.lifespan_context(app):
            for _ in range(65):
                TurnRepository(self.c).begin(session_id=DEFAULT_SESSION_ID,client_turn_id=str(uuid.uuid4()),kind="submit",
                    request_hash="a"*64,mori_messages=(MoriMessageInput(str(uuid.uuid4()),"text","controlled",None,None,{}),),
                    regenerate_from_message_id=None,expected_message_version=None,now_ms=1,execution_protocol="scene-v1")
            cursor=self.scene.recover_page(self.c,lambda c:True)
            self.assertIsNotNone(cursor)
            self.assertEqual(self.c.execute("SELECT COUNT(*) FROM turns WHERE status='failed'").fetchone()[0],64)
            self.assertIsNone(self.scene.recover_page(self.c,lambda c:True,after=cursor))
        self.assertEqual(self.adapter.calls,0)
        self.assertEqual(self.c.execute("SELECT COUNT(*) FROM turns WHERE status='failed'").fetchone()[0],65)

    async def test_source_change_before_reserve_and_handoff_commits_restriction(self):
        for boundary in ("reserve","handoff"):
            body=self.body(boundary)
            test=self
            class Mutate(ControlledFixedAdapter):
                validations=0
                def validate(inner,*args):
                    inner.validations+=1
                    if inner.validations==(1 if boundary=="reserve" else 2):
                        with closing(connect_existing_database(test.path)) as c:
                            c.execute("UPDATE messages SET deleted_at_ms=99,delete_reason='withdrawn',version=version+1 "
                                "WHERE client_id=?",(body["mori_messages"][0]["client_id"],))
                    return super().validate(*args)
            adapter=Mutate();app=self.app(adapter=adapter)
            async with app.router.lifespan_context(app):
                _,result=await self.send(app,body)
                self.assertEqual(result["data"]["turn"]["status"],"failed",result)
            self.assertEqual(adapter.calls,0)
        self.assertGreaterEqual(self.c.execute("SELECT COUNT(*) FROM mind_dependency_obligations").fetchone()[0],2)
        self.assertEqual(self.c.execute("SELECT COUNT(DISTINCT manifest_id) FROM mind_dependency_obligations").fetchone()[0],2)
        reservations=[json.loads(r[0]) for r in self.c.execute("SELECT data_json FROM mind_budget_heads WHERE json_extract(data_json,'$.kind')='reservation'")]
        self.assertEqual(len(reservations),1)
        self.assertEqual(reservations[0]["state"],"cancelled_unsent")

    async def test_preseal_recovery_reads_real_a2_and_admitted_chain(self):
        reports=[]
        def hook(phase):
            if phase=="claimed":
                with closing(connect_existing_database(self.path)) as c:
                    identity=SceneId(uuid.UUID(c.execute("SELECT id FROM mind_scenes").fetchone()[0]))
                    reports.append(inspect_effects(c,identity))
        from app.whole_mind.scene_runtime import SceneExecution
        seal=SceneExecution.seal
        def before_seal(execution,*args):
            reports.append(inspect_effects(execution.connection,execution.permit.scene))
            return seal(execution,*args)
        app=self.app(scene=SceneComposition(enabled=True,phase_hook=hook))
        with patch.object(SceneExecution,"seal",before_seal):
            async with app.router.lifespan_context(app):await self.send(app,self.body())
        self.assertEqual([r.stage for r in reports],["prepare","prepare"])
        for report in reports:
            self.assertEqual(next(o for o in report.observations if o.owner=="a2_admission").state,"present")
        self.assertEqual(next(o for o in reports[1].observations if o.owner=="budget").state,"present")

    async def test_sql_readback_limit_is_local_and_does_not_stop_full_audit(self):
        app=self.app()
        async with app.router.lifespan_context(app):await self.send(app,self.body())
        identity=SceneId(uuid.UUID(self.states()[0]["id"]))
        before=self.c.execute("SELECT COUNT(*) FROM mind_scene_events").fetchone()[0]
        with patch("app.whole_mind.scene_recovery.FOREGROUND_SQL_STEPS",1):
            with self.assertRaisesRegex(SceneError,"SQL work bound"):
                inspect_effects(self.c,identity)
            self.assertEqual(SceneRepository(self.c).audit_recovery_state()[1],1)
        self.assertEqual(self.c.execute("SELECT COUNT(*) FROM mind_scene_events").fetchone()[0],before)

    async def test_cancel_before_handoff_releases_only_proved_unsent_reservation(self):
        entered,release=Event(),Event()
        class Waiting(ControlledFixedAdapter):
            validations=0
            def validate(inner,*args):
                inner.validations+=1
                if inner.validations==2:
                    entered.set()
                    if not release.wait(10):raise TimeoutError("fixture stalled")
                return super().validate(*args)
        adapter=Waiting();app=self.app(adapter=adapter);body=self.body()
        async with app.router.lifespan_context(app):
            task=asyncio.create_task(self.send(app,body))
            self.assertTrue(await asyncio.to_thread(entered.wait,5))
            try:
                code,result=await request(app,"POST",f"/api/sessions/{DEFAULT_SESSION_ID}/turns/{body['client_turn_id']}/cancel",
                    {"expected_attempt_no":1})
                self.assertEqual(code,200,result)
            finally:
                release.set();await task
        self.assertEqual(adapter.calls,0)
        row=self.c.execute("SELECT data_json FROM mind_budget_heads WHERE json_extract(data_json,'$.kind')='reservation'").fetchone()
        self.assertEqual(json.loads(row[0])["state"],"cancelled_unsent")
