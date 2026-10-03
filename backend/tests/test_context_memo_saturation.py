"""One same-history round48 comparison, not another long-run cost oracle."""
import asyncio
from contextlib import contextmanager
import json
import sqlite3
import unittest
from unittest.mock import patch

from app.db.connection import connect_existing_database
from app.whole_mind.context_input import model_message
from app.whole_mind.recent_disclosure import DisclosureService
from tests import test_recent_disclosure as fixture
from tests.recent_work_meter import Connection, Work
from tests.test_context_reply_scope import observe_guards


class MemoSaturationTests(unittest.IsolatedAsyncioTestCase):
    setUp=fixture.RecentDisclosureTests.setUp
    app=fixture.RecentDisclosureTests.app
    body=fixture.RecentDisclosureTests.body
    send=fixture.RecentDisclosureTests.send

    async def test_same_round48_history_shared_and_unshared_final_transaction(self):
        connect=sqlite3.connect
        def measured(*args,**kwargs): return connect(*args,**kwargs,factory=Connection)
        original=DisclosureService.reply_reads
        @contextmanager
        def unshared(service): yield
        results=[];prior=[]
        with patch.object(sqlite3,'connect',measured), patch(
                'app.whole_mind.context_checks.CheckService.prepare',side_effect=AssertionError('C1 forbidden')):
            app=self.app()
            async with app.router.lifespan_context(app):
                for n in range(47):
                    if n%3==0: await asyncio.sleep(1.05)
                    _,r=await self.send(app,self.body('合成原话'))
                    self.assertEqual(r['data']['turn']['status'],'completed',r)
                    prior.append(r['data']['turn']['id'])
            expected=[]
            for turn in prior[-15:]:
                expected.extend(model_message(r) for r in self.c.execute(
                    'SELECT * FROM messages WHERE turn_id=? ORDER BY created_at_ms,id',(turn,)))
            self.assertEqual(len(expected),30)
            # Two disposable file DBs from the SAME real accepted 47-turn sink.
            # This is a test clone, not a production old-backup restore admission.
            paths=[self.path.with_name('unshared.sqlite3'),self.path.with_name('shared.sqlite3')]
            for path in paths:
                destination=connect(path)
                try: self.c.backup(destination)
                finally: destination.close()
            self.c.close()
            for shared,path in zip((False,True),paths):
                self.path=path;self.c=connect_existing_database(path);self.addCleanup(self.c.close)
                app=self.app();rows=[]
                async with app.router.lifespan_context(app):
                    await asyncio.sleep(1.05)
                    Work.start()
                    try:
                        with patch.object(DisclosureService,'reply_reads',original if shared else unshared),observe_guards(rows):
                            _,r=await self.send(app,self.body('合成原话'))
                    finally: Work.active=False
                self.assertEqual(r['data']['turn']['status'],'completed',r)
                self.assertEqual(len(rows),2)
                self.assertTrue(all(row['allowed'] and row['peak']<=128 for row in rows))
                self.assertEqual(max(row['peak'] for row in rows),128)
                turn=r['data']['turn']['id']
                wire=self.adapter.received[-1]
                current=model_message(self.c.execute("SELECT * FROM messages WHERE turn_id=? AND role='mori'",(turn,)).fetchone())
                self.assertEqual(wire['messages'],expected+[current])
                self.assertEqual(self.adapter.calls,1);self.assertEqual(self.provider.calls,0)
                self.assertEqual(self.c.execute("SELECT count(*) FROM messages WHERE role='silas' AND turn_id=?",(turn,)).fetchone()[0],1)
                self.assertEqual(self.c.execute('SELECT count(*) FROM mind_context_uses').fetchone()[0],48)
                heads=[json.loads(v[0]) for v in self.c.execute('SELECT data_json FROM mind_budget_heads')]
                chains=[h for h in heads if h.get('kind')=='chain' and h.get('work')=='home-turn:'+turn]
                self.assertEqual(len(chains),1)
                holds=[h for h in heads if h.get('kind')=='reservation' and h.get('binding',{}).get('chain')==chains[0]['id']]
                self.assertEqual(len(holds),1);self.assertEqual(holds[0]['state'],'settled')
                self.assertEqual(holds[0]['usage'][0],1)
                if shared:
                    for unit,field in (('bytes','payload_delta'),('vm','vm_delta')):
                        self.assertEqual(sum(row[field] for row in rows),rows[1]['meter_'+unit])
                result=dict(shared=shared,guards=rows,whole_request=dict(Work.counts),usage=holds[0]['usage'],
                    exact_input=[{k:m[k] for k in ('id','version','turn','role')} for m in wire['messages']],
                    sink=dict(home='completed',context_uses=48,silas=1,dispatches=1,legacy=0))
                results.append(result)
                print('SATURATED_COMPARISON='+json.dumps(result),flush=True)
                if not shared: self.c.close()
        no,yes=results
        self.assertEqual(no['usage'],yes['usage'])
        self.assertEqual(no['guards'][0]['preimages'],yes['guards'][0]['preimages'])
        self.assertGreater(no['guards'][1]['preimages'],0)
        self.assertLess(yes['guards'][1]['preimages'],no['guards'][1]['preimages'])
        self.assertLess(yes['guards'][1]['payload_delta'],no['guards'][1]['payload_delta'])
        self.assertLess(yes['guards'][1]['payload_preflights'],no['guards'][1]['payload_preflights'])


if __name__=='__main__': unittest.main()
