"""BUD-R1: full temporary Home, real SQLite/ASGI and abrupt-process regressions.

Adapted from the external review proposal; its original HTTP 200 expectation
was corrected to Home's actual HTTP 202 recovery response before confirmation.
Original proposal and both red logs remain separate delivery evidence.
"""
import asyncio
import json
import sqlite3
import subprocess
import sys
import unittest
from unittest.mock import patch

from app.db.message_authority import TurnRepository
from app.db.repositories import DEFAULT_SESSION_ID
from app.whole_mind.budget import issued
from app.whole_mind.budget_repository import BudgetRepository
from tests.asgi import request
from tests import test_budget_dispatch as dispatch_fixture
from tests.budget_test_support import Driver
from app.db.connection import connect_existing_database
from app.whole_mind.budget_dispatch import MAX_RETRY_HISTORY


class BudgetRetryGapReviewTests(unittest.IsolatedAsyncioTestCase):
    setUp = dispatch_fixture.BudgetDispatchTests.setUp
    make_app = dispatch_fixture.BudgetDispatchTests.make_app
    audit = dispatch_fixture.BudgetDispatchTests.audit

    async def crash(self, point, *, small=False):
        # The smaller allowance is a fixture policy, not a production increase.
        script = """
import sys, runpy
from unittest.mock import patch
from tests.test_budget_dispatch import policy
rules = policy(chain_cap=(1,100000,10000)) if sys.argv.pop(1) == 'small' else policy()
with patch('tests.test_budget_dispatch.policy', return_value=rules):
    runpy.run_module('tests.budget_test_support', run_name='__main__')
"""
        child=await asyncio.to_thread(subprocess.run,
            [sys.executable,'-B','-c',script,'small' if small else 'normal',str(self.path),
             'dispatch-crash',point,str(self.path)+'.controlled-proof'],
            capture_output=True,timeout=40)
        self.assertEqual(child.returncode,23,child.stderr)
        first=self.c.execute('SELECT * FROM turns').fetchone()
        old=json.loads(self.c.execute("SELECT data_json FROM mind_budget_heads "
            "WHERE json_extract(data_json,'$.kind')='reservation'").fetchone()[0])
        self.expire(first['id'])
        return first,old

    def expire(self, turn_id):
        expiry=self.c.execute('SELECT attempt_expires_at_ms FROM turns WHERE id=?',(turn_id,)).fetchone()[0]
        self.assertEqual(TurnRepository(self.c).recover_all_expired(now_ms=expiry+1),1)

    async def retry(self, app, first, previous):
        return await request(app,'POST',f"/api/sessions/{DEFAULT_SESSION_ID}/turns/{first['client_turn_id']}/retry",
                             {'expected_attempt_no':previous})

    async def blank(self, app, first, previous):
        with patch.object(TurnRepository,'provider_context',side_effect=sqlite3.OperationalError('controlled gap')):
            status,result=await self.retry(app,first,previous)
        self.assertEqual(status,202,result)
        self.assertEqual(result['data']['turn']['attempt_no'],previous+1)
        self.expire(first['id'])

    async def small_gap(self, state):
        first,old=await self.crash('before_handoff' if state=='reserved' else 'before_external',small=True)
        if state=='unknown':
            old=Driver(self.c).do('unknown',reservation=old['id'],expected_version=old['version'],
                                 floor=[0,0,0],reason='unverified',evidence='controlled interruption')
        app=self.make_app(rules=dispatch_fixture.policy(chain_cap=(1,100000,10000)))
        async with app.router.lifespan_context(app):
            await self.blank(app,first,1)
            await self.blank(app,first,2)
            _,result=await self.retry(app,first,3)
            self.assertEqual(result['data']['turn']['status'],'completed' if state=='reserved' else 'failed',result)
        repo=BudgetRepository(self.c)
        self.assertEqual(repo.read(old['id'])['state'],'cancelled_unsent' if state=='reserved' else state)
        self.assertEqual(self.adapter.calls,1 if state=='reserved' else 0)
        self.assertEqual(repo.read('home:1')['held'],[0,0,0] if state=='reserved' else old['debit'])
        self.audit()

    async def test_single_call_allowance_multiple_blank_attempts(self):
        await self.small_gap('reserved')

    async def test_handed_off_gap_does_not_refund(self):
        await self.small_gap('handed_off')

    async def test_unknown_gap_does_not_refund(self):
        await self.small_gap('unknown')

    async def test_multiple_unsent_scoped_replay_and_reopen(self):
        first,old=await self.crash('before_handoff')
        repo=BudgetRepository(self.c); d=Driver(self.c); d.control=repo.read('control')
        chain=repo.read(old['binding']['chain'])
        cap=repo.read('home:1')['cap']
        priors=[old]
        # Advance the real Home owner; seed durable reservations through the real
        # Budget owner to represent several interrupted historical attempts.
        for attempt in (2,3):
            TurnRepository(self.c).retry(DEFAULT_SESSION_ID,first['client_turn_id'],attempt-1)
            priors.append(d.reserve(chain,str(attempt),home_cap=cap))
            self.expire(first['id'])
        other=d.admit('unrelated')
        unrelated=d.reserve(other,'unrelated',home_cap=cap)
        unchanged=repo.read('pool:'+other['id'])
        app=self.make_app()
        async with app.router.lifespan_context(app):
            _,result=await self.retry(app,first,3)
            self.assertEqual(result['data']['turn']['status'],'completed',result)
            _,replay=await self.retry(app,first,3)
            self.assertTrue(replay['data']['replayed'])
        self.assertEqual(self.adapter.calls,1)
        for prior in priors:
            self.assertEqual(repo.read(prior['id'])['state'],'cancelled_unsent')
            self.assertEqual(self.c.execute("SELECT COUNT(*) FROM mind_budget_events WHERE "
                "json_extract(command_json,'$.action')='cancel' AND "
                "json_extract(command_json,'$.args.reservation')=?",(prior['id'],)).fetchone()[0],1)
        self.assertEqual(repo.read(unrelated['id']),unrelated)
        self.assertEqual(repo.read('pool:'+other['id']),unchanged)
        self.assertEqual(repo.read('home:1')['held'],unrelated['debit'])
        counts=self.audit()
        reopened=connect_existing_database(self.path)
        try:
            self.assertEqual(BudgetRepository(reopened).audit_recovery_state(),counts)
        finally:
            reopened.close()

    async def test_lookup_bound_refuses_without_refund_or_new_dispatch(self):
        first,old=await self.crash('before_handoff')
        # Exercise the engineering bound with actual Home-owned retries. Empty
        # attempts never acquire budget; no caller-provided fake turn is used.
        for previous in range(1,MAX_RETRY_HISTORY+1):
            TurnRepository(self.c).retry(DEFAULT_SESSION_ID,first['client_turn_id'],previous)
            self.expire(first['id'])
        app=self.make_app()
        async with app.router.lifespan_context(app):
            before=list(self.c.execute('SELECT * FROM mind_budget_events'))
            _,result=await self.retry(app,first,MAX_RETRY_HISTORY+1)
            self.assertEqual(result['data']['turn']['status'],'failed',result)
            self.assertEqual(list(self.c.execute('SELECT * FROM mind_budget_events')),before)
        self.assertEqual(self.adapter.calls,0)
        self.assertEqual(BudgetRepository(self.c).read(old['id'])['state'],'reserved')
        self.audit()

    async def test_lookup_bound_inclusive_accepts_and_reclaims(self):
        first,old=await self.crash('before_handoff')
        for previous in range(1,MAX_RETRY_HISTORY):
            TurnRepository(self.c).retry(DEFAULT_SESSION_ID,first['client_turn_id'],previous)
            self.expire(first['id'])
        app=self.make_app()
        async with app.router.lifespan_context(app):
            _,result=await self.retry(app,first,MAX_RETRY_HISTORY)
            self.assertEqual(result['data']['turn']['status'],'completed',result)
        self.assertEqual(self.adapter.calls,1)
        self.assertEqual(BudgetRepository(self.c).read(old['id'])['state'],'cancelled_unsent')
        self.assertEqual(BudgetRepository(self.c).read('home:1')['held'],[0,0,0])
        self.audit()

    async def test_handoff_wins_between_read_and_cancel_then_cleanup_resumes(self):
        first,old=await self.crash('before_handoff')
        repo=BudgetRepository(self.c)
        app=self.make_app()
        async with app.router.lifespan_context(app):
            # Construct another historical reservation at the CURRENT fence,
            # through the real owner. An independently authorized owner handoff
            # on another connection wins exactly after the scanner's stale read.
            TurnRepository(self.c).retry(DEFAULT_SESSION_ID,first['client_turn_id'],1)
            d=Driver(self.c); d.control=repo.read('control')
            second=d.reserve(repo.read(old['binding']['chain']),'2',home_cap=repo.read('home:1')['cap'])
            self.expire(first['id'])
            control=repo.read('control')
            read=BudgetRepository.read
            raced=False

            def race(repository, key):
                nonlocal raced
                value=read(repository,key)
                if key==second['id'] and not raced:
                    raced=True
                    # ASGI runs synchronous dispatch on its worker thread;
                    # create the competing connection on that same thread.
                    competitor=connect_existing_database(self.path)
                    try:
                        competing=Driver(competitor); competing.control=control
                        competing.handoff(second)
                    finally:
                        competitor.close()
                return value

            with patch.object(BudgetRepository,'read',race):
                _,result=await self.retry(app,first,2)
            self.assertTrue(raced)
            self.assertEqual(result['data']['turn']['status'],'failed',result)
            self.assertEqual(self.adapter.calls,0)
            self.assertEqual(repo.read(old['id'])['state'],'cancelled_unsent')
            self.assertEqual(repo.read(second['id'])['state'],'handed_off')
            self.assertEqual(repo.read('home:1')['held'],second['debit'])
            self.audit()
            # The first cancellation committed before the losing second CAS.
            # A later legitimate attempt skips it: no double refund or replay.
            _,result=await self.retry(app,first,3)
            self.assertEqual(result['data']['turn']['status'],'completed',result)
        self.assertEqual(self.adapter.calls,1)
        self.assertEqual(repo.read('home:1')['held'],second['debit'])
        self.assertEqual(self.c.execute("SELECT COUNT(*) FROM mind_budget_events WHERE "
            "json_extract(command_json,'$.action')='cancel' AND "
            "json_extract(command_json,'$.args.reservation')=?",(old['id'],)).fetchone()[0],1)
        self.audit()

    async def test_retry_gap_recovers_earlier_proved_unsent_reservation(self):
        # Use the existing accepted crash fixture: actual Home entry, A2/A1,
        # BudgetRepository reservation, then process exit before handoff.
        child = await asyncio.to_thread(
            subprocess.run,
            [sys.executable, '-B', '-m', 'tests.budget_test_support', str(self.path),
             'dispatch-crash', 'before_handoff', str(self.path) + '.unused-proof'],
            capture_output=True, timeout=40,
        )
        self.assertEqual(child.returncode, 23, child.stderr)
        first = self.c.execute(
            'SELECT id, client_turn_id, attempt_expires_at_ms FROM turns'
        ).fetchone()
        original_raw = self.c.execute(
            "SELECT data_json FROM mind_budget_heads "
            "WHERE json_extract(data_json,'$.kind')='reservation'"
        ).fetchone()
        original = json.loads(original_raw[0])
        self.assertEqual(original['binding']['attempt'], '1')
        self.assertEqual(original['state'], 'reserved')
        self.assertEqual(TurnRepository(self.c).recover_all_expired(
            now_ms=first['attempt_expires_at_ms'] + 1), 1)
        endpoint = (f'/api/sessions/{DEFAULT_SESSION_ID}/turns/'
                    f"{first['client_turn_id']}/retry")
        app = self.make_app()
        async with app.router.lifespan_context(app):
            # Attempt 2 exists, but fails while retrieving context, BEFORE
            # MeteredDispatcher.generate can reclaim attempt 1's hold.
            with patch.object(TurnRepository, 'provider_context',
                              side_effect=sqlite3.OperationalError('controlled context failure before budget')):
                status, second = await request(app, 'POST', endpoint, {'expected_attempt_no': 1})
            # Actual Home reports pending recovery as HTTP 202, not 200.
            self.assertEqual(status, 202, second)
            self.assertEqual(second['data']['turn']['attempt_no'], 2, second)
            self.assertEqual(second['data']['turn']['status'], 'pending', second)
            repository = BudgetRepository(self.c)
            self.assertEqual(repository.read(original['id'])['state'], 'reserved')
            self.assertIsNone(repository.read(issued(
                'reservation', [original['binding']['chain'], '2'])))
            self.assertEqual(self.adapter.calls, 0)
            second_row = self.c.execute(
                'SELECT attempt_expires_at_ms FROM turns WHERE id=?', (first['id'],)
            ).fetchone()
            self.assertEqual(TurnRepository(self.c).recover_all_expired(
                now_ms=second_row['attempt_expires_at_ms'] + 1), 1)
            status, third = await request(app, 'POST', endpoint, {'expected_attempt_no': 2})
            self.assertEqual(status, 200, third)
            self.assertEqual(third['data']['turn']['status'], 'completed', third)

        repository = BudgetRepository(self.c)
        actual = repository.read(original['id'])
        home = repository.read('home:1')
        print(json.dumps({'original_reservation_state': actual['state'],
                          'held': home['held'], 'used': home['used'],
                          'adapter_calls': self.adapter.calls}, ensure_ascii=False))
        self.audit()
        self.assertEqual(self.adapter.calls, 1)
        self.assertEqual(self.provider.calls, 0)
        self.assertEqual(actual['state'], 'cancelled_unsent',
                         'Attempt 1 was never handed off; attempt 2 had no reservation, '
                         'but attempt 3 must not permanently strand attempt 1.')
        self.assertEqual(home['held'], [0, 0, 0])


if __name__ == '__main__':
    unittest.main(verbosity=2)
