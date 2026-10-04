"""Early actual Home witnesses, not an assembled-string capacity substitute."""
import asyncio
import json
import unittest
import uuid
from unittest.mock import patch

from app.whole_mind.context_runtime import ContextAdapter, ContextComposition
from app.whole_mind import context_runtime
from app.whole_mind.context_repository import ContextRepository
from app.whole_mind.scene_runtime import SceneComposition
from app.whole_mind.budget_repository import BudgetRepository
from app.whole_mind.budget import issued
from app.whole_mind.identity import CANONICAL_SILAS_SUBJECT_ID as SUBJECT
from tests import test_scene_dispatch as fixture


class ContextEarlyTests(unittest.IsolatedAsyncioTestCase):
    setUp=fixture.SceneDispatchTests.setUp
    body=fixture.SceneDispatchTests.body
    send=fixture.SceneDispatchTests.send

    def app(self):
        self.adapter=ContextAdapter()
        self.context=ContextComposition(lambda c,s,scene,op:True,enabled=True)
        self.context.recent_disclosure=True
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
                        turn=result['data']['turn']['id']
                        chain=issued('chain',[SUBJECT.to_database(),'home-turn-v1','home-turn:'+turn])
                        reservation=BudgetRepository(self.c).read(issued('reservation',[chain,'context:g0:1']))
                        sink=dict(adapter_calls=self.adapter.calls,legacy_calls=self.provider.calls,
                            accepted_context_replies=self.c.execute('SELECT COUNT(*) FROM mind_context_uses').fetchone()[0],
                            failed_turn_replies=self.c.execute("SELECT COUNT(*) FROM messages WHERE turn_id=? AND role='silas'",(turn,)).fetchone()[0],
                            failed_turn_reservation=reservation,
                            chain=BudgetRepository(self.c).read(chain))
                        self.assertEqual(sink['adapter_calls'],n)
                        self.assertEqual(sink['legacy_calls'],0)
                        self.assertEqual(sink['accepted_context_replies'],n)
                        self.assertEqual(sink['failed_turn_replies'],0)
                        self.assertIsNone(reservation)
                        print('CONTEXT_EARLY_RED='+json.dumps(dict(round=n+1,errors=errors,
                            measurements=measurements,status=result['data']['turn']['status'],sink=sink),ensure_ascii=False),flush=True)
                    self.assertEqual(result['data']['turn']['status'],'completed',errors)
                    received=self.adapter.received[-1]
                    ids=[m['id'] for m in received['messages']]
                    self.assertEqual(len(ids),len(set(ids)))
                    self.assertEqual(received['messages'][-1]['role'],'mori')
                    # Independent Home sink oracle: exact full-turn suffix,
                    # including the immediately previous accepted reply. Equal
                    # texts never stand in for identity/version/order checks.
                    from app.whole_mind.context_input import model_message
                    current=result['data']['turn']['id']
                    available=[model_message(r) for r in self.c.execute(
                        "SELECT * FROM messages WHERE session_id=? ORDER BY created_at_ms,id",
                        (result['data']['turn']['session_id'],))
                        if not (r['turn_id']==current and r['role']=='silas')]
                    expected=available[-len(received['messages']):]
                    self.assertEqual(received['messages'],expected)
                    selected_ids=set(ids)
                    for turn in {m['turn'] for m in expected}:
                        self.assertEqual({m['id'] for m in available if m['turn']==turn},
                                         {m['id'] for m in expected if m['turn']==turn})
                    if n:
                        previous=[m for m in available if m['turn']!=current][-1]['turn']
                        self.assertTrue({m['id'] for m in available if m['turn']==previous}<=selected_ids)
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

    async def test_current_sixteen_messages_not_lost_to_recent_tail(self):
        app=self.app()
        async with app.router.lifespan_context(app):
            _,first=await self.send(app,self.body('此前的简短问题'))
            self.assertEqual(first['data']['turn']['status'],'completed')
            body=self.body('当前第0条')
            body['mori_messages'] += [dict(client_id=str(uuid.uuid4()),type='text',content=f'当前第{n}条',metadata={})
                                     for n in range(1,16)]
            _,result=await self.send(app,body)
        self.assertEqual(result['data']['turn']['status'],'completed',result)
        messages=self.adapter.received[-1]['messages']
        self.assertEqual(len(messages),18)
        self.assertEqual({m['content'] for m in messages if m['content'].startswith('当前')},
                         {f'当前第{n}条' for n in range(16)})
        self.assertEqual(len({m['id'] for m in messages}),18)
