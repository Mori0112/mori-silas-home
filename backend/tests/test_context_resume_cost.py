"""Real Home, fixed recent window versus unrelated accepted/processed history.

Measurements are returned values/VM samples, not disk reads or provider tokens.
No quota, lease or clock replacement. Old protocol histories are not fabricated.
"""
import asyncio
import json
import sqlite3
import time
import unittest
from unittest.mock import patch

from app.db.repositories import DEFAULT_SESSION_ID
from tests.asgi import request
from tests import test_recent_disclosure as fixture
from tests import test_scene_dispatch as legacy
from tests.recent_work_meter import Work, Connection


class ContextResumeCostTests(unittest.IsolatedAsyncioTestCase):
    setUp=fixture.RecentDisclosureTests.setUp
    app=fixture.RecentDisclosureTests.app
    body=fixture.RecentDisclosureTests.body

    async def test_same_window_unrelated_processed_history(self):
        connect=sqlite3.connect
        def measured(*args,**kwargs):
            return connect(*args,**kwargs,factory=Connection)
        number=0
        observations=[]
        from app.whole_mind.context_runtime import run_context
        def observed_context(e,*args):
            try:return run_context(e,*args)
            except Exception as error:
                import traceback
                traceback.print_exc()
                print('RESUME_FAILURE='+json.dumps(dict(round=number,error=repr(error),
                    denial=e.last_denial,stats=e.read_stats,selected=len(e.refs or []),
                    service_stats=e.reader.check_service.stats if e.reader else None,
                    pulse_lost=e.pulse.lost.is_set(),
                    context_accepted=e.connection.execute('SELECT count(*) FROM mind_context_uses').fetchone()[0])),flush=True)
                raise
        async def turn(app,session,label,observe=False):
            nonlocal number
            if number%3==0: await asyncio.sleep(1.05)
            number+=1
            Work.start() if observe else None
            tick=time.perf_counter()
            try:
                _,result=await request(app,'POST',f'/api/sessions/{session}/turns',self.body('合成原话'))
            finally: Work.active=False
            self.assertEqual(result['data']['turn']['status'],'completed',result)
            if observe:
                wire=self.adapter.received[-1]
                refs=self.c.execute("SELECT data_json FROM mind_context_calls WHERE scene_id=("
                    "SELECT id FROM mind_scenes WHERE json_extract(data_json,'$.home_turn')=?)",
                    (result['data']['turn']['id'],)).fetchone()
                pins=json.loads(refs[0])['refs']
                self.assertTrue(all(r['session']==DEFAULT_SESSION_ID for r in pins))
                observation=dict(label=label,history=number,sources=len(wire['messages']),
                    seconds=time.perf_counter()-tick,costs=dict(Work.counts),
                    producing_reads={q:v for q,v in Work.reads.items() if q.startswith((
                        'SELECT * FROM mind_context_calls WHERE',
                        'SELECT * FROM mind_recent_expected_edges WHERE'))},
                    first_ids=[m['id'] for m in wire['messages'][:2]])
                observations.append(observation)
                print('RESUME_COST='+json.dumps(observation),flush=True)
                print('RESUME_READS='+json.dumps(dict(label=label,queries=sorted(
                    Work.reads.items(),key=lambda item:item[1][1],reverse=True))),flush=True)
            return result
        with patch.object(sqlite3,'connect',measured),patch(
                'app.whole_mind.context_runtime.run_context',side_effect=observed_context):
            app=self.app()
            async with app.router.lifespan_context(app):
                # Coverage verifies a selected reply plus its direct parent's
                # complete input. Three windows make those preimages equally
                # full; 32 rounds still compares short startup calls to full
                # calls, as the retained query-level diagnostic demonstrates.
                for _ in range(48): await turn(app,DEFAULT_SESSION_ID,'warmup')
                await turn(app,DEFAULT_SESSION_ID,'before',True)
            # Public Home intentionally supports only its default session.
            # Separate legacy calls consume their own current batch (no recent
            # ancestor). Their intervening history makes the first Context
            # chain unrelated to the next chain without rewriting any owner.
            from app.whole_mind.budget_dispatch import ControlledFixedAdapter
            old=legacy.SceneDispatchTests.app(self,adapter=ControlledFixedAdapter())
            async with old.router.lifespan_context(old):
                for _ in range(48): await turn(old,DEFAULT_SESSION_ID,'independent-history')
            app=self.app()
            async with app.router.lifespan_context(app):
                for _ in range(48): await turn(app,DEFAULT_SESSION_ID,'warmup-after')
                await turn(app,DEFAULT_SESSION_ID,'after',True)
        self.assertEqual([r['sources'] for r in observations],[31,31])
        # Exact owner-preimage rows cannot scale with unrelated histories.
        # The existing, separately bounded <=64 lifecycle recovery page can
        # contain different amounts of work; do not call that graph traversal.
        before,after=(r['producing_reads'] for r in observations)
        self.assertEqual(set(before),set(after))
        for query in before:
            self.assertEqual(before[query][0],after[query][0],query)
            self.assertLessEqual(abs(before[query][1]-after[query][1]),4096,query)
        self.assertEqual(self.provider.calls,0)
        for sql in ('SELECT * FROM mind_recent_expected_edges WHERE target=?',
                    'SELECT 1 FROM mind_recent_owner_pending LIMIT 1'):
            params=(self.adapter.received[-1]['messages'][-2]['id'],) if '?' in sql else ()
            print('RESUME_PLAN='+json.dumps(dict(sql=sql,plan=[tuple(r) for r in
                self.c.execute('EXPLAIN QUERY PLAN '+sql,params)])),flush=True)


if __name__=='__main__': unittest.main()
