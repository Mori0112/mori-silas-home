"""Mandatory historical safety, separate from any C1 runtime promise."""
import unittest

from app.whole_mind.context_check_audit import ContextCheckAudit
from tests.context_pinned_c1_support import install_history
from tests import test_recent_disclosure as fixture


class ContextPinnedHistoryTests(unittest.IsolatedAsyncioTestCase):
    setUp=fixture.RecentDisclosureTests.setUp

    def test_real_pinned_nonempty_history_upgrades_and_strictly_reads(self):
        before=install_history(self)
        counts=ContextCheckAudit(self.c).audit_recovery_state()
        self.assertEqual(counts,tuple(len(before[t]) for t in before))
        self.assertEqual(list(self.c.execute('PRAGMA foreign_key_check')),[])
        print('PINNED_C1_CURRENT_READBACK='+repr(counts),flush=True)
