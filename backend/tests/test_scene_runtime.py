"""Real migrated file SQLite; independent Scene owner readback."""
from dataclasses import replace
from pathlib import Path
import tempfile
import unittest
import uuid

from app.db.connection import connect_existing_database
from app.db.migrator import initialize_database
from app.db.message_authority import TurnRepository, MoriMessageInput, ProviderMessage, TurnStateNotActionableError
from app.db.repositories import DEFAULT_SESSION_ID
from app.whole_mind.identity import CANONICAL_SILAS_SUBJECT_ID as SUBJECT, SubjectId
from app.whole_mind.scene import SceneError, scene_id
from app.whole_mind.scene_repository import SceneAccess, SceneRepository
from app.whole_mind.budget_dispatch import BudgetComposition, ControlledFixedAdapter
from tests.test_budget_dispatch import policy


class SceneRuntimeTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name)/"home.sqlite3"
        initialize_database(self.path)
        self.c = connect_existing_database(self.path); self.addCleanup(self.c.close)
        self.budget = BudgetComposition(policy(), ControlledFixedAdapter(), lambda p: True, enabled=True)
        self.budget.startup(self.c)
        self.now = 1000
        self.repo = SceneRepository(self.c, clock=lambda: self.now, lease_ms=100)
        self.access = SceneAccess(SUBJECT, "controlled_nonchat", "work-a", "nonchat:work-a", "config-v1",
            "controlled-provider-v1", self.budget.epoch, "holder-a", lambda c: True, enabled=True)

    def test_claim_unique_resume_fence_and_history(self):
        a = self.repo.claim(self.access)
        with self.assertRaises(SceneError):
            self.repo.claim(replace(self.access,key="other",work="other"))
        self.now = 1101
        b = self.repo.claim(replace(self.access,holder="b"),assessment="prepare")
        self.assertEqual(a.scene,b.scene); self.assertNotEqual(a.attempt,b.attempt)
        for action,args in (("renew",dict(lease_ms=100)),("suspend",dict(reason="late"))):
            with self.assertRaises(SceneError):
                self.repo.advance(self.access,a,action,args)
        self.repo.check(replace(self.access,holder="b"),b)
        self.assertEqual(self.repo.audit_recovery_state(),(2,1,2,0))

    def test_disabled_and_foreign_subject_before_mutation(self):
        for access in (replace(self.access,enabled=False),replace(self.access,subject=SubjectId(uuid.uuid4()))):
            with self.assertRaises(SceneError): self.repo.claim(access)
        self.assertEqual(self.c.execute("SELECT COUNT(*) FROM mind_scene_events").fetchone()[0],0)

    def test_preparing_failure_releases_slot_without_deleting_history(self):
        permit=self.repo.claim(self.access)
        self.repo.advance(self.access,permit,"suspend",dict(reason="prepare_failed"))
        other=replace(self.access,key="next",work="next")
        self.repo.claim(other)
        self.assertEqual(self.repo.read(permit.scene)["status"],"suspended")
        self.assertEqual(self.repo.audit_recovery_state(),(3,2,2,0))

    def test_clock_rollback_and_budget_restart_revoke_old_author(self):
        p=self.repo.claim(self.access)
        self.now=999
        with self.assertRaises(SceneError): self.repo.check(self.access,p)
        self.now=1001
        BudgetComposition(policy(),ControlledFixedAdapter(),lambda p:True,enabled=True).startup(self.c)
        with self.assertRaises(SceneError): self.repo.check(self.access,p)

    def test_heartbeat_history_more_than_one_page(self):
        p=self.repo.claim(self.access)
        for _ in range(140):
            self.now+=5
            self.repo.advance(self.access,p,"renew",dict(lease_ms=100))
        self.assertEqual(self.repo.audit_recovery_state(),(141,1,1,0))
        for table in ("mind_scenes","mind_scene_events"):
            with self.assertRaises(Exception): self.c.execute("DELETE FROM "+table)
            with self.assertRaises(Exception): self.c.execute("UPDATE "+table+" SET "+("id=id" if table=="mind_scenes" else "seq=seq"))
            with self.assertRaises(Exception): self.c.execute("INSERT OR REPLACE INTO "+table+" SELECT * FROM "+table)

    def test_s1_atomic_delegation_blocks_all_legacy_paths(self):
        home=TurnRepository(self.c)
        begin=home.begin(session_id=DEFAULT_SESSION_ID,client_turn_id=str(uuid.uuid4()),kind="submit",request_hash="a"*64,
            mori_messages=(MoriMessageInput(str(uuid.uuid4()),"text","input",None,None,{}),),
            regenerate_from_message_id=None,expected_message_version=None,now_ms=1000,execution_protocol="scene-v1")
        turn=begin.snapshot.turn
        self.assertTrue(home.is_scene_managed(turn.id))
        self.assertEqual(home.recover_all_expired(now_ms=100000),0)
        self.assertEqual(home.get_and_recover(turn.session_id,turn.client_turn_id,now_ms=100000).turn.status,"pending")
        self.assertFalse(home.complete(turn.id,1,(ProviderMessage("text","stale",{}),)).applied)
        self.assertFalse(home.fail(turn.id,1,"stale").applied)
        with self.assertRaises(TurnStateNotActionableError): home.retry(turn.session_id,turn.client_turn_id,1)
        with self.assertRaises(TurnStateNotActionableError): home.cancel(turn.session_id,turn.client_turn_id,1)
        with self.assertRaises(Exception): self.c.execute("UPDATE turns SET execution_protocol='home-v1'")
        with self.assertRaises(Exception): self.c.execute("INSERT OR REPLACE INTO turns SELECT * FROM turns")
        self.assertEqual(len(home.snapshot(turn.session_id,turn.client_turn_id).mori_messages),1)

    def test_longest_accepted_attempt_history_is_readable_and_overflow_is_local(self):
        from app.whole_mind.scene import MAX_ATTEMPTS
        p=self.repo.claim(self.access)
        for n in range(2,MAX_ATTEMPTS+1):
            self.now+=101
            p=self.repo.claim(self.access,assessment="prepare")
        self.assertEqual(p.fence,MAX_ATTEMPTS)
        self.assertEqual(self.repo.audit_recovery_state(),(MAX_ATTEMPTS,1,MAX_ATTEMPTS,0))
        self.now+=101
        with self.assertRaises(SceneError): self.repo.claim(self.access,assessment="prepare")
        self.assertEqual(self.repo.read(p.scene)["status"],"preparing")
        self.repo.claim(replace(self.access,key="unrelated",work="unrelated"))

    def test_checkpoint_is_bounded_index_and_unknown_capability_rejected(self):
        p=self.repo.claim(self.access)
        self.repo.advance(self.access,p,"checkpoint",dict(next_step="reconcile",refs=[]))
        from app.whole_mind.scene_recovery import inspect_effects
        self.assertEqual(inspect_effects(self.c,p.scene).stage,"prepare")
        with self.assertRaises(SceneError):
            self.repo.advance(self.access,p,"checkpoint",dict(next_step="i_feel",refs=[]))
        with self.assertRaises(SceneError):
            self.repo.claim(replace(self.access,key="foreign",capability="action-v1"))
