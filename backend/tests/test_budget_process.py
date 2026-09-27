from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import json
import subprocess
import sys
import tempfile
import unittest

from app.db.connection import connect_existing_database
from app.db.migrator import initialize_database
from app.whole_mind.budget import BudgetError, issued
from app.whole_mind.budget_repository import BudgetRepository
from tests.budget_test_support import Driver


class BudgetProcessTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.path=Path(self.tmp.name)/"home.sqlite3"; initialize_database(self.path)
        self.c=connect_existing_database(self.path); self.addCleanup(self.c.close)
        self.d=Driver(self.c); self.d.start(); self.chain=self.d.admit()

    def child(self, commands):
        return subprocess.run([sys.executable,"-B","-m","tests.budget_test_support",str(self.path),json.dumps(commands)],
                              capture_output=True,timeout=40)

    def test_real_process_reservation_crash_recovery_can_cancel_proven_unsent(self):
        result=self.child([dict(action="reserve",**self.d.reserve_args(self.chain))])
        self.assertEqual(result.returncode,23,result.stderr)
        r=BudgetRepository(self.c).read(issued("reservation",[self.chain["id"],"attempt-1"]))
        self.d.start()
        with self.assertRaises(BudgetError): self.d.handoff(r)
        self.d.do("cancel",reservation=r["id"],expected_version=r["version"],reason="recovered-unhanded-reservation")
        self.assertEqual(BudgetRepository(self.c).read("home:1")["held"],[0,0,0])
        BudgetRepository(self.c).audit_recovery_state()

    def test_processes_compete_for_last_shared_capacity(self):
        commands=[[dict(action="reserve",**self.d.reserve_args(self.chain,str(i),home_cap=[1,1000,1000]))] for i in range(4)]
        with ThreadPoolExecutor(max_workers=4) as pool:
            results=list(pool.map(self.child,commands))
        self.assertEqual(sum(r.returncode==23 for r in results),1)
        self.assertEqual(BudgetRepository(self.c).read("home:1")["held"],[1,100,100])
        BudgetRepository(self.c).audit_recovery_state()

    def test_handoff_before_external_and_after_return_crashes_keep_debit(self):
        for point in ("before_external","after_external"):
            with self.subTest(point=point):
                path=Path(self.tmp.name)/(point+".sqlite3"); initialize_database(path)
                proof=Path(self.tmp.name)/(point+".proof")
                result=subprocess.run([sys.executable,"-B","-m","tests.budget_test_support",str(path),
                                       "dispatch-crash",point,str(proof)],capture_output=True,timeout=40)
                self.assertEqual(result.returncode,23,result.stderr)
                self.assertEqual(proof.exists(),point=="after_external")
                c=connect_existing_database(path)
                try:
                    repo=BudgetRepository(c)
                    r=json.loads(c.execute("SELECT data_json FROM mind_budget_heads WHERE json_extract(data_json,'$.kind')='reservation'").fetchone()[0])
                    d=Driver(c); d.start(configuration="controlled-byte-config-v1")
                    with self.assertRaises(BudgetError): d.handoff(r)
                    self.assertEqual(repo.read("home:1")["held"][0],1)
                    self.assertEqual(repo.read(r["id"])["state"],"handed_off")
                    repo.audit_recovery_state()
                finally: c.close()
