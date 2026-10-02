"""Early actual Home witnesses, not an assembled-string capacity substitute."""
import asyncio
import json
import unittest
from unittest.mock import patch

from app.whole_mind.context_runtime import ContextAdapter, ContextComposition
from app.whole_mind import context_runtime
from app.whole_mind.context_repository import ContextRepository
from app.whole_mind.scene_runtime import SceneComposition
from app.whole_mind.budget_repository import BudgetRepository
from tests import test_scene_dispatch as fixture


class ContextEarlyTests(unittest.IsolatedAsyncioTestCase):
    setUp=fixture.SceneDispatchTests.setUp
    body=fixture.SceneDispatchTests.body
    send=fixture.SceneDispatchTests.send

    def app(self):
        self.adapter=ContextAdapter()
        self.context=ContextComposition(lambda c,s,scene,op:True,enabled=True)
        self.scene=SceneComposition(enabled=True,context=self.context)
        return fixture.SceneDispatchTests.app(self,adapter=self.adapter,scene=self.scene)

    async def rounds(self,count):
        app=self.app(); errors=[]; measurements=[]
        original=context_runtime.run_context
        def observe(*args):
            try: return original(*args)
            except Exception as error:
                errors.append(repr(error)); raise
            finally:
                e=args[0]
                measurements.append(dict(round=len(measurements)+1,stats=e.read_stats,denial=e.last_denial,
                    selected=len(e.refs or []),omission=e.omission))
        with patch.object(context_runtime,'run_context',side_effect=observe):
            async with app.router.lifespan_context(app):
                for n in range(count):
                    # Genuine trusted-window passage; original caps unchanged.
                    # No new chain replaces a retry. Each turn is new chat work.
                    if n and n%3==0: await asyncio.sleep(1.05)
                    body=self.body('这一轮我们聊门口的小雨。')
                    _,result=await self.send(app,body)
                    if result['data']['turn']['status']!='completed':
                        print('CONTEXT_EARLY_RED='+json.dumps(dict(round=n+1,errors=errors,
                            measurements=measurements,status=result['data']['turn']['status']),ensure_ascii=False),flush=True)
                    self.assertEqual(result['data']['turn']['status'],'completed',errors)
                    received=self.adapter.received[-1]
                    ids=[m['id'] for m in received['messages']]
                    self.assertEqual(len(ids),len(set(ids)))
                    self.assertEqual(sum(m['content']=='这一轮我们聊门口的小雨。' for m in received['messages']),n+1
                                     if n<4 else sum(m['role']=='mori' for m in received['messages']))
                    self.assertEqual(received['messages'][-1]['role'],'mori')
                    if n:
                        self.assertIn('silas',[m['role'] for m in received['messages']])
                    self.assertEqual(ids, [m['id'] for m in sorted(received['messages'],key=lambda m:(m['at'],m['id']))])
                    self.assertLessEqual(len(json.dumps(received,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode())+1000,10000)
        self.assertEqual(errors,[])
        self.assertEqual(self.provider.calls,0)
        self.assertEqual(self.adapter.calls,count)
        self.assertEqual(self.c.execute('SELECT COUNT(*) FROM mind_context_uses').fetchone()[0],count)
        BudgetRepository(self.c).audit_recovery_state()
        print('CONTEXT_EARLY='+json.dumps(measurements,ensure_ascii=False),flush=True)
        return measurements

    async def test_two_real_rounds_reuse_newly_accepted_reply(self):
        await self.rounds(2)

    async def test_continuous_rounds_until_tail_eviction(self):
        measured=await self.rounds(24)
        self.assertTrue(any(m['omission']=='recent_capacity_boundary' for m in measured),measured)
