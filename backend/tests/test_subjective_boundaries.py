from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from dataclasses import replace
import json
import sqlite3
from threading import Barrier
import unittest
from unittest.mock import patch
import uuid

from app.db.connection import connect_existing_database
from app.whole_mind.decision_scope import DecisionScopeRepository, ScopeCommand
from app.whole_mind.subjective_commit import SubjectiveCoordinator, DecisionRepository
from app.whole_mind.scene_runtime import SceneComposition, SceneExecution
from app.whole_mind.scene_repository import SceneRepository
from app.whole_mind.scene import SceneError, SceneId
from app.whole_mind.identity import SubjectId
from tests import test_subjective_commit as f


class SubjectiveBoundaryTests(unittest.IsolatedAsyncioTestCase):
    setUp=f.SubjectiveCommitTests.setUp
    app=f.SubjectiveCommitTests.app
    body=f.SubjectiveCommitTests.body
    send=f.SubjectiveCommitTests.send
    counts=f.SubjectiveCommitTests.counts
    states=f.SubjectiveCommitTests.states
    change_scope=f.SubjectiveCommitTests.change_scope

    async def test_competing_real_connections_converge_same_logical_commit(self):
        original=SubjectiveCoordinator.accept
        def racing(coordinator, output):
            e=coordinator.execution; barrier=Barrier(2)
            def worker():
                with closing(connect_existing_database(self.path)) as c:
                    clone=SceneExecution(c,e.composition,e.dispatcher,e.access,home=e.home)
                    clone.permit=e.permit; clone.subjective_pins=dict(e.subjective_pins)
                    barrier.wait(timeout=10)
                    return original(SubjectiveCoordinator(clone),output)
            with ThreadPoolExecutor(2) as pool:
                futures=[pool.submit(worker) for _ in range(2)]
                results=[v.result(timeout=20) for v in futures]
            self.assertEqual(results[0],results[1])
            # Changed payload cannot buy a second logical acceptance.
            changed=json.loads(json.dumps(output));changed["effects"][0]["choice"]="changed"
            with self.assertRaises(SceneError): original(coordinator,changed)
            return results[0]
        app=self.app(scene=SceneComposition(enabled=True))
        with patch.object(SubjectiveCoordinator,"accept",racing):
            async with app.router.lifespan_context(app):
                _,result=await self.send(app,self.body())
        self.assertEqual(result["data"]["turn"]["status"],"completed",result)
        self.assertEqual(self.counts(),(1,1,1))

    async def test_optional_group_sql_failure_rolls_back_all_owners_not_reply(self):
        self.c.execute("CREATE TRIGGER test_refuse_commit BEFORE INSERT ON mind_subjective_commits BEGIN SELECT RAISE(ABORT,'injected'); END")
        app=self.app(data=f.output(basis="independent"))
        async with app.router.lifespan_context(app):
            _,result=await self.send(app,self.body())
        self.assertEqual(result["data"]["turn"]["status"],"completed",result)
        self.assertEqual(self.counts(),(0,0,0))
        self.assertEqual(self.c.execute("SELECT COUNT(*) FROM mind_dependency_manifests WHERE target_owner='decision'").fetchone()[0],0)
        self.assertEqual(self.c.execute("SELECT COUNT(*) FROM mind_cause_receipts").fetchone()[0],0)

    async def test_required_group_failure_cannot_remove_reply_reference(self):
        self.c.execute("CREATE TRIGGER test_refuse_commit BEFORE INSERT ON mind_subjective_commits BEGIN SELECT RAISE(ABORT,'injected'); END")
        app=self.app()
        async with app.router.lifespan_context(app): _,result=await self.send(app,self.body())
        self.assertEqual(result["data"]["turn"]["status"],"failed",result)
        self.assertEqual(result["data"]["silas_messages"],[])
        self.assertEqual(self.counts(),(0,0,0))

    async def test_scope_race_before_commit_and_current_generation_in_payload(self):
        from app.whole_mind.subjective_runtime import ControlledSubjectiveAdapter
        original=ControlledSubjectiveAdapter.dispatch
        seen=[]
        def dispatch(adapter,request):
            seen.append(json.loads(request.wire)["scene"]["scope_pins"])
            self.change_scope()
            return original(adapter,request)
        app=self.app()
        with patch.object(ControlledSubjectiveAdapter,"dispatch",dispatch):
            async with app.router.lifespan_context(app): _,result=await self.send(app,self.body())
        self.assertEqual(seen[0]["home-reply"],1)
        self.assertEqual(result["data"]["turn"]["status"],"failed",result)
        self.assertEqual(self.counts(),(0,0,0))
        self.assertEqual(DecisionScopeRepository(self.c).read(f.SUBJECT,"home-reply")["generation"],2)

    async def test_foreign_scope_request_denied_before_any_write_and_replay_conflict(self):
        repo=DecisionScopeRepository(self.c)
        event=uuid.uuid4()
        command=ScopeCommand(SubjectId(uuid.uuid4()),event,"home-reply",0,True,"foreign")
        with self.assertRaises(ValueError): repo.execute(event,f.ScopeAuthority(command))
        self.assertEqual(repo.audit_recovery_state(),0)
        command=replace(command,subject=f.SUBJECT)
        self.assertEqual(repo.execute(event,f.ScopeAuthority(command)),repo.execute(event,f.ScopeAuthority(command)))
        with self.assertRaises(ValueError): repo.execute(event,f.ScopeAuthority(replace(command,blocked=False)))
        self.assertEqual(repo.audit_recovery_state(),1)

    async def test_all_history_conflict_paths_preserve_exact_rows(self):
        app=self.app()
        async with app.router.lifespan_context(app): await self.send(app,self.body())
        for table in ("mind_subjective_commits","mind_decisions","mind_decision_scope_events","mind_decision_uses"):
            before=[tuple(r) for r in self.c.execute("SELECT * FROM "+table)]
            for command in (f"DELETE FROM {table}",f"UPDATE {table} SET digest=digest",f"INSERT OR REPLACE INTO {table} SELECT * FROM {table}"):
                with self.assertRaises(sqlite3.DatabaseError): self.c.execute(command)
                self.assertEqual([tuple(r) for r in self.c.execute("SELECT * FROM "+table)],before)
            with self.assertRaises(sqlite3.DatabaseError): self.c.execute(f"SELECT rowid FROM {table}")
        DecisionRepository(self.c).audit_recovery_state()

    async def test_stale_fence_cannot_accept_new_effect(self):
        original=SubjectiveCoordinator.accept
        def stale(coordinator,output):
            e=coordinator.execution
            old=e.permit
            e.permit=replace(old,fence=old.fence+1)
            try:
                self.assertIsNone(original(coordinator,output))
            finally:
                e.permit=old
            return original(coordinator,output)
        app=self.app()
        with patch.object(SubjectiveCoordinator,"accept",stale):
            async with app.router.lifespan_context(app): _,result=await self.send(app,self.body())
        self.assertEqual(result["data"]["turn"]["status"],"completed",result)
        self.assertEqual(self.counts(),(1,1,1))
