"""Paid reference expansion and current/historical source lifecycle witnesses."""
import asyncio
from contextlib import closing
import json
import unittest
import uuid

from app.db.connection import connect_existing_database
from app.db.message_authority import TurnRepository, ProviderMessage
from app.db.repositories import MessageRepository, DEFAULT_SESSION_ID
from app.whole_mind import recall
from app.whole_mind.recall_repository import RecallRepository
from tests import test_recall_runtime as fixture


class RecallResolverLifecycleTests(unittest.IsolatedAsyncioTestCase):
    setUp=fixture.RecallRuntimeTests.setUp
    app=fixture.RecallRuntimeTests.app
    body=fixture.RecallRuntimeTests.body
    send=fixture.RecallRuntimeTests.send
    seed=fixture.RecallRuntimeTests.seed
    recall_app=fixture.RecallRuntimeTests.recall_app

    async def test_paid_trace_and_revoked_source_resolver_preserve_restriction(self):
        await self.seed(); traces=[]; answers=[]; failures=[]
        source=self.c.execute("SELECT * FROM messages WHERE role='mori' ORDER BY created_at_ms LIMIT 1").fetchone()
        def consume(wire,resolve):
            try:
                part=resolve(dict(page=0,section='trace',candidate=0,offset=0))
                self.assertIsNone(part['next']); traces.append(json.loads(part['data']))
                with closing(connect_existing_database(self.path)) as other:
                    MessageRepository(other).recall_for_session(source['session_id'],source['id'],expected_version=source['version'])
                answers.append(resolve(dict(page=0,section='candidate',candidate=0,offset=0)))
            except Exception as error:
                failures.append(repr(error)); raise
        app=self.recall_app(recall.RecallQuery(phrase='雨'),consumer=consume)
        async with app.router.lifespan_context(app):
            _,result=await self.send(app,self.body('独立新输入'))
        self.assertEqual(failures,[])
        self.assertEqual(result['data']['turn']['status'],'completed',result)
        self.assertEqual(traces[0]['total'],1)
        self.assertEqual(traces[0]['meaning'],'historical-read-not-current-content-authority')
        self.assertEqual(answers[0]['denied'],'owner_denied')
        self.assertNotIn('data',answers[0])
        self.assertGreater(self.c.execute('SELECT COUNT(*) FROM mind_dependency_obligations').fetchone()[0],0)
        self.assertEqual(RecallRepository(self.c).audit_recovery_state(),(1,6))

    async def test_finished_scene_cannot_reuse_resolver_or_old_allowed_reference(self):
        await self.seed(); resolvers=[]
        app=self.recall_app(recall.RecallQuery(phrase='雨'),consumer=lambda w,r:resolvers.append(r))
        async with app.router.lifespan_context(app):
            _,result=await self.send(app,self.body())
            self.assertEqual(result['data']['turn']['status'],'completed',result)
            before=self.c.execute('SELECT COUNT(*) FROM mind_budget_events').fetchone()[0]
            # Callback lifetime is deliberately Scene-local; no cache token can
            # turn it into a new current reader after the Scene has finished.
            with self.assertRaises(Exception):
                resolvers[0](dict(page=0,section='context',candidate=None,offset=0))
            self.assertEqual(self.c.execute('SELECT COUNT(*) FROM mind_budget_events').fetchone()[0],before)

    async def test_regenerated_reply_exact_history_current_denial_and_user_recall(self):
        await self.seed()
        old=self.c.execute("SELECT * FROM messages WHERE role='silas' ORDER BY created_at_ms LIMIT 1").fetchone()
        home=TurnRepository(self.c)
        turn=home.begin(session_id=DEFAULT_SESSION_ID,client_turn_id=str(uuid.uuid4()),kind='regenerate',
            request_hash=recall.digest('synthetic regeneration'),mori_messages=(),regenerate_from_message_id=old['id'],
            expected_message_version=old['version']).snapshot.turn
        self.assertTrue(home.complete(turn.id,1,(ProviderMessage('text','distinct replacement',{}),)).applied)
        for purpose,found in (('historical_only',1),('current_use',0)):
            received=[]
            query=recall.RecallQuery(source='accepted_silas_reply',reason='original_words',purpose=purpose,
                                    exact=old['id'],exact_version=old['version'])
            app=self.recall_app(query,sources=('accepted_silas_reply',),consumer=lambda w,r:received.append(w))
            async with app.router.lifespan_context(app):
                _,result=await self.send(app,self.body('精确旧表达而非新事实'))
            self.assertEqual(result['data']['turn']['status'],'completed',result)
            self.assertEqual(len(received[0]['candidates']),found,received)
            if found:
                self.assertEqual(received[0]['candidates'][0]['source'][1:],[old['id'],old['version']])
                self.assertEqual(received[0]['candidates'][0]['lineage'][0],'expression-occurrence-only')
            await asyncio.sleep(1.05)
        # User privacy/lifecycle removal is distinct from regeneration history.
        deleted=self.c.execute("SELECT * FROM messages WHERE role='silas' AND deleted_at_ms IS NULL ORDER BY created_at_ms DESC LIMIT 1").fetchone()
        MessageRepository(self.c).soft_delete(deleted['id'])
        received=[]
        app=self.recall_app(query.__class__(source='accepted_silas_reply',reason='original_words',
            purpose='historical_only',exact=deleted['id'],exact_version=deleted['version']),sources=('accepted_silas_reply',),
            consumer=lambda w,r:received.append(w))
        async with app.router.lifespan_context(app):
            _,result=await self.send(app,self.body('删除不授予新披露'))
        self.assertEqual(result['data']['turn']['status'],'completed',result)
        self.assertEqual(received[0]['candidates'],[],received)
        RecallRepository(self.c).audit_recovery_state()
