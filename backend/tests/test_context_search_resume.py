"""Same accepted search, paid exact reacquisition, no repeated G0 or new chain."""
import unittest
from tests import test_context_search as search_fixture
from tests.asgi import request as http
from app.db.repositories import DEFAULT_SESSION_ID
from app.whole_mind.recall_repository import RecallRepository
from app.whole_mind.context_repository import ContextRepository
from app.whole_mind.budget_repository import BudgetRepository


class ContextSearchResumeTests(unittest.IsolatedAsyncioTestCase):
    setUp=search_fixture.ContextSearchTests.setUp
    body=search_fixture.ContextSearchTests.body
    send=search_fixture.ContextSearchTests.send
    seed=search_fixture.ContextSearchTests.seed
    app=search_fixture.ContextSearchTests.app

    async def test_supplied_body_loss_reacquires_exact_page_paid_then_g1(self):
        await self.seed()
        def hook(phase):
            if phase=='recall_supplied': raise RuntimeError('lost volatile page before G1')
        app=self.app(hook=hook); body=self.body('原查询已供给后恢复')
        async with app.router.lifespan_context(app):
            _,first=await self.send(app,body)
            self.assertEqual(first['data']['turn']['status'],'failed')
            owner=RecallRepository(self.c)
            accepted=owner.read(self.c.execute('SELECT id FROM mind_recall_requests').fetchone()[0])
            original=owner.events(accepted['id'])
            self.assertEqual([v['stage'] for v in original],['started','supplied'])
            self.scene.phase_hook=lambda p:None
            _,second=await http(app,'POST',f"/api/sessions/{DEFAULT_SESSION_ID}/turns/{body['client_turn_id']}/retry",
                               {'expected_attempt_no':1})
        self.assertEqual(second['data']['turn']['status'],'completed',second)
        self.assertEqual([w['kind'] for w in self.adapter.received],['g0','g1'])
        self.assertEqual(self.provider.calls,0)
        events=owner.events(accepted['id'])
        self.assertEqual(events[:2],original)
        self.assertEqual([v['kind'] for v in events],['search','search','resolve','resolve'])
        self.assertEqual(events[-1]['body']['metadata'],original[-1]['body']['metadata'])
        self.assertEqual(events[-1]['body']['wire_digest'],original[-1]['body']['wire_digest'])
        self.assertEqual(ContextRepository(self.c).use(accepted['scene'])['phases'],[['g0',1],['g1',2]])
        reservations=[BudgetRepository(self.c).read(v['body']['reservation']) for v in events if v['stage']=='started']
        reservations += [BudgetRepository(self.c).read(ContextRepository(self.c).call(accepted['scene'],p,n)['reservation'])
                         for p,n in (('g0',1),('g1',2))]
        self.assertEqual(len(reservations),4)
        self.assertEqual({r['binding']['chain'] for r in reservations},{accepted['chain']})
        self.assertTrue(all(r['state']=='settled' for r in reservations))
        owner.audit_recovery_state()
        print('PAID_REACQUIRE: unchanged accepted query, exact slice, four original-chain dispatches, Home completed')
