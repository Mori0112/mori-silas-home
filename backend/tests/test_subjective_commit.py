import json
import uuid
from dataclasses import replace
import unittest
from contextlib import closing

from app.db.connection import connect_existing_database
from app.db.repositories import DEFAULT_SESSION_ID
from app.whole_mind.subjective_runtime import ControlledSubjectiveAdapter
from app.whole_mind.subjective_commit import DecisionRepository, OUTPUT
from app.whole_mind.decision_scope import DecisionScopeRepository, ScopeCommand
from app.whole_mind.identity import CANONICAL_SILAS_SUBJECT_ID as SUBJECT
from app.whole_mind.scene import SceneId
from app.whole_mind.scene_runtime import SceneComposition
from app.whole_mind.scene_recovery import inspect_effects
from tests import test_scene_dispatch as fixture
from tests.asgi import request


def output(*, effect=True, basis="decision"):
    return dict(contract=OUTPUT, reply=[dict(role="silas", type="text", content="受控普通回复", metadata={})],
        effects=[dict(type="decision-v1", choice="controlled-choice", reason="explicit controlled candidate")] if effect else [],
        reply_basis=basis, speech="ordinary")


class ScopeAuthority:
    enabled = True
    def __init__(self, command):
        self.command = command
    def resolve(self, operation):
        return self.command if self.enabled and operation == self.command.event else None


class SubjectiveCommitTests(unittest.IsolatedAsyncioTestCase):
    setUp = fixture.SceneDispatchTests.setUp
    body = fixture.SceneDispatchTests.body
    send = fixture.SceneDispatchTests.send
    states = fixture.SceneDispatchTests.states

    def app(self, *, data=None, scene=None, **kw):
        self.adapter = ControlledSubjectiveAdapter(output() if data is None else data)
        return fixture.SceneDispatchTests.app(self, adapter=self.adapter, scene=scene, **kw)

    def counts(self):
        return tuple(self.c.execute("SELECT COUNT(*) FROM " + t).fetchone()[0] for t in
            ("mind_subjective_commits", "mind_decisions", "mind_decision_uses"))

    def change_scope(self, scope="home-reply", blocked=True):
        with closing(connect_existing_database(self.path)) as connection:
            repo = DecisionScopeRepository(connection)
            prior = repo.read(SUBJECT, scope)
            command = ScopeCommand(SUBJECT, uuid.uuid4(), scope, prior["generation"] if prior else 0, blocked, "controlled-authorized-event")
            return repo.execute(command.event, ScopeAuthority(command))

    async def test_real_create_and_replay_one_owner_effect_and_use(self):
        app = self.app(); body = self.body()
        async with app.router.lifespan_context(app):
            _, result = await self.send(app, body)
            self.assertEqual(result["data"]["turn"]["status"], "completed", result)
            await self.send(app, body)
        self.assertEqual(self.counts(), (1,1,1))
        self.assertEqual(self.adapter.calls, 1)
        self.assertEqual(self.provider.calls, 0)
        self.assertEqual(DecisionRepository(self.c).audit_recovery_state(), (1,1,1))
        self.assertEqual(DecisionScopeRepository(self.c).audit_recovery_state(), 2)

    async def test_no_effect_does_not_mint_decision_from_reply_text(self):
        value = output(effect=False, basis="independent")
        value["reply"][0]["content"] = "我决定，I decide — not an explicit candidate"
        app = self.app(data=value)
        async with app.router.lifespan_context(app):
            _, result = await self.send(app, self.body())
            self.assertEqual(result["data"]["turn"]["status"], "completed", result)
        self.assertEqual(self.counts(), (0,0,0))

    async def test_scope_change_after_acceptance_blocks_only_dependent_reply(self):
        def hook(phase):
            if phase == "subjective_committed": self.change_scope()
        app = self.app(scene=SceneComposition(enabled=True, phase_hook=hook))
        async with app.router.lifespan_context(app):
            _, result = await self.send(app, self.body())
            self.assertEqual(result["data"]["turn"]["status"], "failed", result)
        self.assertEqual(self.counts(), (1,1,0))
        self.assertEqual(DecisionScopeRepository(self.c).read(SUBJECT,"home-reply")["generation"],2)
        self.assertEqual(DecisionRepository(self.c).audit_recovery_state(), (1,1,0))

    async def test_unrelated_scope_does_not_block(self):
        def hook(phase):
            if phase == "subjective_committed": self.change_scope("home-reply:"+str(uuid.uuid4()))
        app = self.app(scene=SceneComposition(enabled=True, phase_hook=hook))
        async with app.router.lifespan_context(app):
            _, result = await self.send(app, self.body())
            self.assertEqual(result["data"]["turn"]["status"], "completed", result)
        self.assertEqual(self.counts(), (1,1,1))

    async def test_committed_reply_failure_continues_same_scene_without_generate(self):
        def hook(phase):
            if phase == "subjective_committed": raise RuntimeError("controlled interruption")
        scene = SceneComposition(enabled=True, phase_hook=hook)
        app = self.app(scene=scene); body = self.body()
        async with app.router.lifespan_context(app):
            _, first = await self.send(app, body)
            self.assertEqual(first["data"]["turn"]["status"], "failed", first)
            scene.phase_hook = lambda phase: None
            _, second = await request(app, "POST", f"/api/sessions/{DEFAULT_SESSION_ID}/turns/{body['client_turn_id']}/retry",
                                      {"expected_attempt_no":1})
            self.assertEqual(second["data"]["turn"]["status"], "completed", second)
        self.assertEqual(self.adapter.calls, 1)
        self.assertEqual(self.counts(), (1,1,1))
        self.assertEqual(self.states()[0]["fence"], 2)
        DecisionRepository(self.c).audit_recovery_state()

    async def test_lifting_restriction_does_not_revive_old_decision(self):
        def hook(phase):
            if phase == "subjective_committed":
                self.change_scope(); self.change_scope(blocked=False)
        scene = SceneComposition(enabled=True, phase_hook=hook)
        app = self.app(scene=scene); body = self.body()
        async with app.router.lifespan_context(app):
            await self.send(app, body); scene.phase_hook = lambda p: None
            _, retry = await request(app, "POST", f"/api/sessions/{DEFAULT_SESSION_ID}/turns/{body['client_turn_id']}/retry",
                                     {"expected_attempt_no":1})
            self.assertEqual(retry["data"]["turn"]["status"], "failed", retry)
            _, fresh = await self.send(app, self.body())
            self.assertEqual(fresh["data"]["turn"]["status"], "completed", fresh)
        self.assertEqual(self.adapter.calls, 2)
        self.assertEqual(self.counts(), (2,2,1))

    async def test_high_authority_unknown_owner_and_missing_effect_fail_closed(self):
        for mutation in (lambda v:v.update(speech="promise"), lambda v:v["effects"][0].update(type="emotion-v1"),
                         lambda v:v.update(effects=[]), lambda v:v.update(authorized=True)):
            value=output(); mutation(value)
            app=self.app(data=value)
            async with app.router.lifespan_context(app):
                _, result=await self.send(app,self.body())
                self.assertNotEqual(result["data"]["turn"]["status"], "completed", result)
        self.assertEqual(self.counts(), (0,0,0))

    async def test_off_shadow_blocked_cannot_install_writer(self):
        for mode, accepted in (("off",True),("shadow",True),("active",False)):
            app=self.app(mode=mode,accepted=accepted)
            async with app.router.lifespan_context(app):
                await self.send(app,self.body())
        self.assertEqual(self.counts(), (0,0,0))
        self.assertEqual(self.c.execute("SELECT COUNT(*) FROM mind_decision_scope_events").fetchone()[0], 0)

    async def test_reader_observes_committed_not_absence(self):
        def hook(p):
            if p=="subjective_committed": raise RuntimeError("stop")
        app=self.app(scene=SceneComposition(enabled=True,phase_hook=hook))
        async with app.router.lifespan_context(app): await self.send(app,self.body())
        identity=SceneId(uuid.UUID(self.states()[0]["id"]))
        report=inspect_effects(self.c,identity)
        self.assertEqual(report.stage,"committed")
        self.assertFalse(report.blockers)
        self.assertIn("decision",[v.owner for v in report.observations if v.state=="present"])
        self.assertTrue(inspect_effects(self.c,identity,required_readers=("future_missing",)).blockers)
