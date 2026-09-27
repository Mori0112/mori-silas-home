from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import subprocess
import sys
import time
import unittest

from app.db.connection import connect_existing_database
from app.db.repositories import DEFAULT_SESSION_ID
from app.whole_mind.budget_repository import BudgetRepository
from app.whole_mind.scene_repository import SceneRepository
from app.whole_mind.scene_runtime import SceneComposition
from tests import test_scene_dispatch as fixture
from tests.asgi import request


class SceneProcessTests(unittest.IsolatedAsyncioTestCase):
    setUp = fixture.SceneDispatchTests.setUp
    app = fixture.SceneDispatchTests.app
    body = fixture.SceneDispatchTests.body
    send = fixture.SceneDispatchTests.send
    states = fixture.SceneDispatchTests.states

    def child(self, phase, body):
        return subprocess.run([sys.executable,"-B","-m","tests.scene_test_support",str(self.path),phase,
            json.dumps(body)],capture_output=True,timeout=40)

    async def test_crash_boundaries_keep_delegation_snapshot_budget_and_effects(self):
        original=self.path
        for phase in ("home_accepted","admitted","claimed","sealed","reserved","handed_off","returned","before_reply","completed"):
            with self.subTest(phase=phase):
                from app.db.migrator import initialize_database
                self.path=original.parent/(phase+".sqlite3")
                initialize_database(self.path)
                body=self.body()
                result=self.child(phase,body)
                self.assertEqual(result.returncode,23,result.stderr.decode(errors="replace"))
                c=connect_existing_database(self.path)
                try:
                    before=list(c.execute("SELECT data_json FROM mind_scene_inputs"))
                    self.assertEqual(c.execute("SELECT execution_protocol FROM turns").fetchone()[0],"scene-v1")
                    self.assertEqual(self.path.with_suffix(".proof").exists(),phase in ("returned","before_reply","completed"))
                    # New budget epoch is real. The advanced trusted fixture clock
                    # also expires pre-claim Home grace without waiting minutes.
                    scene=SceneComposition(enabled=True,clock=lambda:int(time.time()*1000)+600000)
                    app=self.app(scene=scene)
                    async with app.router.lifespan_context(app):
                        if phase=="completed":
                            _,reply=await self.send(app,body)
                        else:
                            status,reply=await request(app,"POST",f"/api/sessions/{DEFAULT_SESSION_ID}/turns/{body['client_turn_id']}/retry",
                                {"expected_attempt_no":1})
                            self.assertEqual(status,200,reply)
                        self.assertEqual(reply["data"]["turn"]["status"],"completed",reply)
                    if before:
                        self.assertEqual([r[0] for r in before],[r[0] for r in c.execute("SELECT data_json FROM mind_scene_inputs")])
                    self.assertEqual(c.execute("SELECT COUNT(*) FROM mind_raw_evidence").fetchone()[0],1)
                    self.assertEqual(c.execute("SELECT COUNT(*) FROM mind_scenes").fetchone()[0],1)
                    self.assertEqual(c.execute("SELECT COUNT(*) FROM mind_budget_heads WHERE json_extract(data_json,'$.kind')='chain'").fetchone()[0],1)
                    if phase in ("handed_off","returned"):
                        held=sum(json.loads(r[0])["held"][0] for r in c.execute(
                            "SELECT data_json FROM mind_budget_heads WHERE id LIKE 'home:%'"))
                        self.assertEqual(held,1)
                    SceneRepository(c).audit_recovery_state()
                    BudgetRepository(c).audit_recovery_state()
                finally:
                    c.close()

    async def test_real_process_same_subject_claim_competition(self):
        app=self.app()
        async with app.router.lifespan_context(app):
            def claim(n):
                return subprocess.run([sys.executable,"-B","-m","tests.scene_test_support",str(self.path),"claim",str(n)],
                    capture_output=True,timeout=40)
            with ThreadPoolExecutor(max_workers=4) as pool:
                results=list(pool.map(claim,range(4)))
            self.assertEqual(sorted(r.returncode for r in results),[23,24,24,24],[(r.returncode,r.stderr) for r in results])
        self.assertEqual(SceneRepository(self.c).audit_recovery_state(),(1,1,1,0))
