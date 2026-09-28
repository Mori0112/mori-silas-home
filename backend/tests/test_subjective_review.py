import json
import unittest
import uuid

from app.db.repositories import DEFAULT_SESSION_ID, MessageRepository
from app.whole_mind.subjective_commit import DecisionRepository
from app.whole_mind.scene import canonical, digest
from app.whole_mind.scene_runtime import SceneComposition
from tests import test_subjective_commit as f
from tests.asgi import request


class SubjectiveReviewTests(unittest.IsolatedAsyncioTestCase):
    setUp=f.SubjectiveCommitTests.setUp
    app=f.SubjectiveCommitTests.app
    body=f.SubjectiveCommitTests.body
    send=f.SubjectiveCommitTests.send
    counts=f.SubjectiveCommitTests.counts

    def corrupt(self,table,mutate):
        # Storage-corruption fixture only: recompute canonical encoding/digest,
        # so a passing negative must prove semantic binding, not hash mismatch.
        guard=self.c.execute("SELECT sql FROM sqlite_master WHERE name=?",(table+"_no_update",)).fetchone()[0]
        self.c.execute(f"DROP TRIGGER {table}_no_update")
        value=json.loads(self.c.execute(f"SELECT data_json FROM {table}").fetchone()[0])
        mutate(value)
        self.c.execute(f"UPDATE {table} SET data_json=?,digest=?",(canonical(value),digest(value)))
        self.c.execute(guard)

    async def completed(self):
        app=self.app()
        async with app.router.lifespan_context(app): _,result=await self.send(app,self.body())
        self.assertEqual(result["data"]["turn"]["status"],"completed",result)
        return result

    async def test_p1_legal_home_recall_preserves_accepted_history_readback(self):
        app=self.app()
        async with app.router.lifespan_context(app):
            _,result=await self.send(app,self.body())
            message=result["data"]["silas_messages"][0]
            status,recalled=await request(app,"POST",f"/api/sessions/{DEFAULT_SESSION_ID}/messages/{message['id']}/recall",
                {"expected_version":message["version"]})
            self.assertEqual(status,200,recalled)
            self.assertTrue(recalled["data"]["changed"])
        row=self.c.execute("SELECT content,original_content,recalled_at_ms FROM messages WHERE id=?",(message["id"],)).fetchone()
        self.assertEqual(row[0],"消息已撤回")
        self.assertEqual(row[1],message["content"])
        self.assertIsNotNone(row[2])
        self.assertEqual(DecisionRepository(self.c).audit_recovery_state(),(1,1,1))

    async def test_p2_unknown_use_attempt_is_not_valid_history(self):
        await self.completed()
        self.corrupt("mind_decision_uses",lambda v:v.update(attempt=str(uuid.uuid4())))
        with self.assertRaises(ValueError):DecisionRepository(self.c).audit_recovery_state()

    async def test_p2_wrong_use_fence_is_not_valid_history(self):
        await self.completed()
        self.corrupt("mind_decision_uses",lambda v:v.update(fence=999))
        with self.assertRaises(ValueError):DecisionRepository(self.c).audit_recovery_state()

    async def test_p2_missing_use_fence_is_not_valid_history(self):
        await self.completed()
        self.corrupt("mind_decision_uses",lambda v:v.pop("fence"))
        with self.assertRaises(ValueError):DecisionRepository(self.c).audit_recovery_state()

    async def test_p2_invalid_saved_cause_version_is_not_valid_history(self):
        await self.completed()
        for invalid in (True, "1", 2, -1):
            with self.subTest(version=invalid):
                self.corrupt("mind_subjective_commits",lambda v:v.update(cause_version=invalid))
                with self.assertRaises(ValueError):DecisionRepository(self.c).audit_recovery_state()

    async def test_p1_wrong_recalled_original_is_still_rejected(self):
        result=await self.completed();message=result["data"]["silas_messages"][0]
        MessageRepository(self.c).recall_for_session(DEFAULT_SESSION_ID,message["id"],expected_version=message["version"])
        self.c.execute("UPDATE messages SET original_content='corrupt' WHERE id=?",(message["id"],))
        with self.assertRaises(ValueError):DecisionRepository(self.c).audit_recovery_state()

    async def test_p2_changed_actual_reply_metadata_is_not_valid_history(self):
        await self.completed()
        self.c.execute("UPDATE messages SET metadata_json=? WHERE role='silas'",('{"forged":"different"}',))
        with self.assertRaises(ValueError):DecisionRepository(self.c).audit_recovery_state()

    async def test_p2_commit_cannot_rebind_to_later_attempt_with_old_reservation(self):
        def hook(phase):
            if phase=="subjective_committed":raise RuntimeError("interrupted")
        scene=SceneComposition(enabled=True,phase_hook=hook);app=self.app(scene=scene);body=self.body()
        async with app.router.lifespan_context(app):
            _,result=await self.send(app,body)
            self.assertEqual(result["data"]["turn"]["status"],"failed")
            scene.phase_hook=lambda p:None
            _,result=await request(app,"POST",f"/api/sessions/{DEFAULT_SESSION_ID}/turns/{body['client_turn_id']}/retry",
                {"expected_attempt_no":1})
            self.assertEqual(result["data"]["turn"]["status"],"completed",result)
        state=json.loads(self.c.execute("SELECT data_json FROM mind_scenes").fetchone()[0])
        self.assertEqual(state["fence"],2)
        self.assertEqual(DecisionRepository(self.c).audit_recovery_state(),(1,1,1))
        self.corrupt("mind_subjective_commits",lambda v:v.update(attempt=state["attempt"],fence=state["fence"]))
        with self.assertRaises(ValueError):DecisionRepository(self.c).audit_recovery_state()
