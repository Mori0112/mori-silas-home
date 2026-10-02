"""V3 only: actual process boundaries, full Home suffix and measured cost."""
import json
import os
import subprocess
import sys
import unittest

from tests import test_budget_dispatch as fixture


class RecentContinuityTests(unittest.TestCase):
    setUp=fixture.BudgetDispatchTests.setUp

    def worker(self,start,count):
        result=subprocess.run([sys.executable,'-B','-m','tests.recent_v3_worker',str(self.path),str(start),str(count)],
            capture_output=True,text=True,encoding='utf-8',env={**os.environ,'PYTHONIOENCODING':'utf-8'},timeout=480)
        print(result.stdout,flush=True)
        if result.stderr: print(result.stderr,flush=True)
        self.assertEqual(result.returncode,0,'Real process witness failed; retain stdout/stderr')
        rows=[json.loads(line.partition('=')[2]) for line in result.stdout.splitlines() if line.startswith('V3_ROUND=')]
        self.assertEqual(len(rows),count)
        return rows

    def test_24_rounds_then_actual_process_restart(self):
        first=self.worker(0,24)
        second=self.worker(24,2)
        self.assertNotEqual(first[-1]['pid'],second[0]['pid'])
        self.assertTrue(all(r['full_suffix_matches'] for r in first+second))

    def test_96_rounds_multiple_evictions_then_actual_process_restart(self):
        first=self.worker(0,96)
        second=self.worker(96,2)
        self.assertNotEqual(first[-1]['pid'],second[0]['pid'])
        self.assertTrue(all(r['full_suffix_matches'] for r in first+second))
