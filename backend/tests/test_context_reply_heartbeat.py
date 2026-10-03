"""Actual original 5s renewal, not shortened heartbeat or simulated clock."""
from contextlib import contextmanager
import json
import threading
import time
import unittest
from unittest.mock import patch

from app.whole_mind import scene_runtime
from app.whole_mind.context_runtime import ContextAdapter
from tests import test_recent_disclosure as fixture


class ContextReplyHeartbeatTests(unittest.IsolatedAsyncioTestCase):
    setUp=fixture.RecentDisclosureTests.setUp
    app=fixture.RecentDisclosureTests.app
    body=fixture.RecentDisclosureTests.body
    send=fixture.RecentDisclosureTests.send

    async def test_original_heartbeat_renews_same_scene_before_final_reply(self):
        app=self.app();renewed=threading.Event();segments=[];executions=[]
        tx=scene_runtime.immediate_transaction
        dispatch=ContextAdapter.dispatch
        extend=scene_runtime.SceneExecution.extend_home
        @contextmanager
        def observed_tx(c):
            pulse=threading.current_thread().name=='scene-heartbeat'
            tick=time.perf_counter()
            with tx(c): yield
            if pulse:
                segments.append(dict(seconds=time.perf_counter()-tick,committed=not c.in_transaction))
                renewed.set()  # observation after real original transaction commit
        def extended(e,c,state):
            result=extend(e,c,state)
            if threading.current_thread().name=='scene-heartbeat':
                executions.append(dict(scene=e.permit.scene.encode(),fence=e.permit.fence,deadline=state['deadline']))
            return result
        def wait_for_renew(adapter,request):
            self.assertTrue(renewed.wait(12),'Original heartbeat did not commit once')
            return dispatch(adapter,request)
        self.assertEqual((self.scene.lease_ms,self.scene.heartbeat_ms),(60000,5000))
        start=time.perf_counter()
        with patch.object(scene_runtime,'immediate_transaction',observed_tx), \
                patch.object(scene_runtime.SceneExecution,'extend_home',extended), \
                patch.object(ContextAdapter,'dispatch',wait_for_renew):
            async with app.router.lifespan_context(app): _,result=await self.send(app,self.body('真实正常续租后接受'))
        self.assertEqual(result['data']['turn']['status'],'completed',result)
        rows=list(self.c.execute("SELECT command_json FROM mind_scene_events WHERE json_extract(command_json,'$.action')='renew'"))
        self.assertEqual(len(rows),1)
        state=json.loads(self.c.execute('SELECT data_json FROM mind_scenes').fetchone()[0])
        self.assertEqual(state['status'],'completed')
        self.assertEqual(state['id'],executions[0]['scene'])
        self.assertEqual(state['fence'],executions[0]['fence'])
        self.assertTrue(all(s['committed'] for s in segments))
        self.assertEqual((self.adapter.calls,self.provider.calls),(1,0))
        self.assertEqual(self.c.execute("SELECT count(*) FROM mind_budget_heads WHERE json_extract(data_json,'$.state')='settled'").fetchone()[0],1)
        print('REAL_HEARTBEAT='+json.dumps(dict(seconds=time.perf_counter()-start,renew_count=len(rows),
            segments=segments,identity=executions,home=result['data']['turn']['status'],
            policy=dict(lease_ms=self.scene.lease_ms,heartbeat_ms=self.scene.heartbeat_ms),
            controlled=self.adapter.calls,legacy=self.provider.calls)),flush=True)


if __name__=='__main__': unittest.main()
