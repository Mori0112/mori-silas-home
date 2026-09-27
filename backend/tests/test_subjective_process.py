from contextlib import closing
import json
import subprocess
import sys
import unittest

from app.db.connection import connect_existing_database
from app.db.migrator import initialize_database
from app.db.repositories import DEFAULT_SESSION_ID
from app.whole_mind.scene_repository import SceneRepository
from app.whole_mind.budget_repository import BudgetRepository
from app.whole_mind.subjective_commit import DecisionRepository
from tests import test_subjective_commit as fixture
from tests.asgi import request


class SubjectiveProcessTests(unittest.IsolatedAsyncioTestCase):
    setUp=fixture.SubjectiveCommitTests.setUp
    app=fixture.SubjectiveCommitTests.app
    body=fixture.SubjectiveCommitTests.body
    send=fixture.SubjectiveCommitTests.send

    async def test_real_exit_atomicity_same_scene_continuation_and_unknown_no_retry(self):
        original=self.path
        for phase in ("handed_off","returned","accepting_before_write","accepting_after_write",
                      "subjective_committed","before_reply","completed"):
            with self.subTest(phase=phase):
                self.path=original.parent/(phase+".sqlite3");initialize_database(self.path)
                body=self.body()
                result=subprocess.run([sys.executable,"-B","-m","tests.subjective_process_support",str(self.path),phase,
                    json.dumps(body)],capture_output=True,timeout=40)
                self.assertEqual(result.returncode,23,result.stderr.decode(errors="replace"))
                accepted=phase in ("subjective_committed","before_reply","completed")
                with closing(connect_existing_database(self.path)) as c:
                    self.assertEqual(c.execute("SELECT COUNT(*) FROM mind_subjective_commits").fetchone()[0],int(accepted))
                    self.assertEqual(c.execute("SELECT COUNT(*) FROM mind_decisions").fetchone()[0],int(accepted))
                    scene=c.execute("SELECT id FROM mind_scenes").fetchone()[0]
                    chain=c.execute("SELECT id FROM mind_budget_heads WHERE json_extract(data_json,'$.kind')='chain'").fetchone()[0]
                    app=self.app()
                    async with app.router.lifespan_context(app):
                        if phase=="completed": status,response=await self.send(app,body)
                        else:
                            status,response=await request(app,"POST",f"/api/sessions/{DEFAULT_SESSION_ID}/turns/{body['client_turn_id']}/retry",
                                {"expected_attempt_no":1})
                    if accepted:
                        self.assertEqual(response["data"]["turn"]["status"],"completed",response)
                        self.assertEqual(DecisionRepository(c).audit_recovery_state(),(1,1,1))
                    else:
                        self.assertEqual(status,409,response)
                        self.assertEqual(DecisionRepository(c).audit_recovery_state(),(0,0,0))
                    self.assertEqual(self.adapter.calls,0)
                    self.assertEqual(c.execute("SELECT id FROM mind_scenes").fetchone()[0],scene)
                    self.assertEqual(c.execute("SELECT id FROM mind_budget_heads WHERE json_extract(data_json,'$.kind')='chain'").fetchone()[0],chain)
                    if phase in ("handed_off","returned"):
                        reservations=[json.loads(r[0]) for r in c.execute("SELECT data_json FROM mind_budget_heads WHERE json_extract(data_json,'$.kind')='reservation'")]
                        self.assertEqual(len(reservations),1)
                        self.assertIn(reservations[0]["state"],("handed_off","unknown"))
                    SceneRepository(c).audit_recovery_state();BudgetRepository(c).audit_recovery_state()
