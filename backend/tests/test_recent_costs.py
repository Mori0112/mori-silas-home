"""Actual first legacy coverage, restriction, closed-state and guard meter costs."""
import json
import sqlite3
import time
import unittest
from unittest.mock import patch
from contextlib import redirect_stdout
from io import StringIO
import subprocess

from app.db.connection import immediate_transaction
from app.whole_mind.recent_disclosure import DisclosureRepository
from app.whole_mind.identity import CANONICAL_SILAS_SUBJECT_ID as SUBJECT
from tests import test_recent_disclosure as fixture
from tests import test_scene_dispatch as legacy
from tests.recent_work_meter import Work, Connection
from tests import test_recent_continuity as continuity


class RecentCostTests(unittest.IsolatedAsyncioTestCase):
    setUp=fixture.RecentDisclosureTests.setUp
    body=fixture.RecentDisclosureTests.body
    send=fixture.RecentDisclosureTests.send
    app=fixture.RecentDisclosureTests.app
    restrict=fixture.RecentDisclosureTests.restrict

    async def test_old_coverage_then_restriction_and_closed_cost(self):
        old=legacy.SceneDispatchTests.app(self)
        async with old.router.lifespan_context(old):_,r=await self.send(old,self.body('旧协议的真实来源'))
        self.assertEqual(r['data']['turn']['status'],'completed')
        root=r['data']['mori_messages'][0]['id']; old_reply=r['data']['silas_messages'][0]['id']
        connect=sqlite3.connect
        def measured(*args,**kwargs):
            return connect(*args,**kwargs,factory=Connection)
        async def step(label):
            with patch.object(sqlite3,'connect',measured):
                app=self.app();tick=time.perf_counter();Work.start()
                try:
                    async with app.router.lifespan_context(app):_,result=await self.send(app,self.body(label))
                finally:Work.active=False
            print('V3_COST='+json.dumps(dict(phase=label,costs=Work.counts,seconds=time.perf_counter()-tick,
                status=result['data']['turn']['status'],controlled=self.adapter.calls,legacy=self.provider.calls)),flush=True)
            self.assertEqual(result['data']['turn']['status'],'completed',result)
            return self.adapter.received[-1],result
        first,_=await step('first_old_coverage')
        self.assertIn(old_reply,{m['id'] for m in first['messages']})
        self.restrict(root)
        second,r=await step('restriction_processing')
        self.assertEqual([m['content'] for m in second['messages']],['restriction_processing'])
        self.assertEqual(second['omission'],'recent_source_gap')
        third,_=await step('after_closure')
        self.assertIn(r['data']['silas_messages'][0]['id'],{m['id'] for m in third['messages']})
        self.assertFalse({root,old_reply}&{m['id'] for m in third['messages']})
        self.assertEqual(self.c.execute('SELECT count(*) FROM mind_recent_closed').fetchone()[0],1)

    async def test_preimage_scope_reuses_only_unchanged_transaction_and_sql_callback_starts_fresh(self):
        app=self.app()
        async with app.router.lifespan_context(app):_,r=await self.send(app,self.body('不可变前像'))
        target=r['data']['silas_messages'][0]['id'];subject=SUBJECT.to_database()
        repo=DisclosureRepository(self.c)
        self.c.execute('CREATE TEMP TABLE marker(value INTEGER)')
        with patch.object(repo,'_read_owner_inputs',wraps=repo._read_owner_inputs) as read:
            with immediate_transaction(self.c),repo.input_reads():
                values=repo._owner_inputs(target,subject)
                repo._owner_inputs(target,subject)
                self.assertEqual(read.call_count,1)
                self.c.execute('INSERT INTO marker VALUES(1)')
                repo._owner_inputs(target,subject)
                self.assertEqual(read.call_count,2)
                row=self.c.execute('SELECT * FROM mind_recent_owner_coverage WHERE target=?',(target,)).fetchone()
                self.assertEqual(repo._verify_insert(*tuple(row)[:5]),1)
                self.assertEqual(read.call_count,3)
            with immediate_transaction(self.c),repo.input_reads():repo._owner_inputs(target,subject)
            self.assertEqual(read.call_count,4)

    def test_meter_preserves_existing_interrupt_and_counts_rows(self):
        c=Connection(':memory:');c.row_factory=sqlite3.Row
        try:
            Work.start()
            rows=c.execute('SELECT 1 AS a,? AS b',('中文',)).fetchall()
            self.assertEqual((rows[0]['a'],Work.counts['rows'],Work.counts['value_bytes']),(1,1,14))
            called=[]
            c.set_progress_handler(lambda:called.append(True) or 1,100)
            with self.assertRaises(sqlite3.OperationalError):
                c.execute('WITH RECURSIVE n(x) AS (VALUES(1) UNION ALL SELECT x+1 FROM n WHERE x<10000) SELECT sum(x) FROM n').fetchone()
            self.assertTrue(called)
            self.assertGreater(Work.counts['sql_vm_sampled'],0)
        finally:Work.active=False;c.close()

    def test_timeout_retains_partial_child_evidence(self):
        output=StringIO()
        error=subprocess.TimeoutExpired('controlled child',480,output=b'partial-progress',stderr=b'partial-error')
        with redirect_stdout(output),patch('subprocess.run',side_effect=error),self.assertRaises(subprocess.TimeoutExpired):
            continuity.RecentContinuityTests.worker(self,0,24)
        self.assertIn('partial-progress',output.getvalue())
        self.assertIn('partial-error',output.getvalue())
