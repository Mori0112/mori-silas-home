import json
import sqlite3
import uuid
import unittest
from contextlib import closing

from app.whole_mind.action import ActionId, ActionGateSnapshot, PERMISSIONS
from app.whole_mind.action_runtime import ActionComposition, ControlledActionAdapter
from app.whole_mind.action_repository import ActionRepository
from app.whole_mind.budget_repository import BudgetRepository
from app.whole_mind.scene_runtime import SceneComposition
from app.whole_mind.subjective_commit import DecisionRepository
from tests import test_scene_dispatch as fixture
from tests.action_test_support import LocalInboxProvider, output


class ActionRuntimeTests(unittest.IsolatedAsyncioTestCase):
    setUp = fixture.SceneDispatchTests.setUp
    body = fixture.SceneDispatchTests.body
    send = fixture.SceneDispatchTests.send
    states = fixture.SceneDispatchTests.states

    def app(self, *, operation="publish_note", hook=None, **kw):
        self.external = getattr(self,"external",None) or LocalInboxProvider(self.path.parent/"inbox.sqlite3")
        self.action = ActionComposition(self.external, lambda s,a,op:True, enabled=True, phase_hook=hook,
            gate=ActionGateSnapshot(PERMISSIONS,frozenset(("test-inbox","other-inbox")),"controlled-action-test-v1"))
        self.adapter = ControlledActionAdapter(output(operation))
        scene = SceneComposition(enabled=True, action=self.action)
        return fixture.SceneDispatchTests.app(self,adapter=self.adapter,scene=scene,**kw)

    def action_id(self):
        return ActionId(uuid.UUID(self.c.execute("SELECT id FROM mind_actions ORDER BY id LIMIT 1").fetchone()[0]))

    def runtime(self):
        return self.action.bind(self.c,self.budget,lambda c:True)

    def provider_counts(self):
        with closing(sqlite3.connect(self.external.path)) as c:
            return tuple(c.execute("SELECT COUNT(*) FROM "+t).fetchone()[0] for t in ("operations","effects","deliveries","calls"))

    async def test_real_home_to_t1_t3_independent_sink(self):
        app=self.app(); body=self.body()
        async with app.router.lifespan_context(app):
            _, result=await self.send(app,body)
            self.assertEqual(result["data"]["turn"]["status"],"completed",result)
            await self.send(app,body)
        self.assertEqual(self.provider_counts(),(1,1,1,1))
        self.assertEqual((self.adapter.calls,self.provider.calls),(1,0))
        self.assertEqual(ActionRepository(self.c).state(self.action_id())["delivery"],"delivered")
        self.assertEqual(DecisionRepository(self.c).audit_recovery_state(),(1,1,1))
        BudgetRepository(self.c).audit_recovery_state()

    async def test_pending_constraint_exists_before_external_and_transforms(self):
        def hook(phase):
            if phase=="t3_inside":
                with closing(sqlite3.connect(self.path)) as c:
                    self.assertEqual(c.execute("SELECT COUNT(*) FROM mind_provisional_constraints").fetchone()[0],1)
                    self.assertEqual(c.execute("SELECT COUNT(*) FROM mind_constraint_resolutions").fetchone()[0],0)
        app=self.app(operation="announce_scope_restriction",hook=hook)
        async with app.router.lifespan_context(app):
            _, result=await self.send(app,self.body())
        self.assertEqual(result["data"]["turn"]["status"],"completed",result)
        self.assertEqual(self.provider_counts(),(1,1,1,1))
        self.assertEqual(self.c.execute("SELECT COUNT(*) FROM mind_constraint_resolutions").fetchone()[0],1)

    async def test_owner_failure_rolls_back_entire_t1(self):
        def hook(phase):
            if phase=="t1_owner_group": raise RuntimeError("injected owner failure")
        app=self.app(hook=hook)
        async with app.router.lifespan_context(app):
            _, result=await self.send(app,self.body())
        self.assertEqual(result["data"]["turn"]["status"],"failed",result)
        for t in ("mind_subjective_commits","mind_decisions","mind_intents","mind_actions","mind_outbox_events"):
            self.assertEqual(self.c.execute("SELECT COUNT(*) FROM "+t).fetchone()[0],0,t)
        self.assertEqual(self.external.calls,0)

    async def test_off_shadow_blocked_no_new_owner_writes(self):
        for mode,accepted in (("off",True),("shadow",True),("active",False)):
            app=self.app(mode=mode,accepted=accepted)
            async with app.router.lifespan_context(app): await self.send(app,self.body())
        self.assertEqual(self.c.execute("SELECT COUNT(*) FROM mind_actions").fetchone()[0],0)
        self.assertEqual(self.external.calls,0)
