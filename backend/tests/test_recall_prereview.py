"""Six full-scope prereview findings: real owners and independently failing oracles."""
import asyncio
import hashlib
import json
import unittest
import uuid

from app.db.connection import immediate_transaction
from app.db.message_authority import TurnRepository, ProviderMessage
from app.db.repositories import MessageRepository, DEFAULT_SESSION_ID
from app.whole_mind import recall
from app.whole_mind.identity import CANONICAL_SILAS_SUBJECT_ID as SUBJECT
from app.whole_mind.recall_repository import RecallRepository
from app.whole_mind.recall_sources import MemoryReadView
from app.whole_mind.recall_scan import SearchWork, SearchLimits
from app.whole_mind.memory_repository import MemoryRepository
from app.whole_mind.reply_source import ReplyReadScope, ReplyReference, ReplySourceReader
from tests import test_recall_runtime as fixture
from tests import test_memory_core as memory_fixture


class RecallPrereviewTests(unittest.IsolatedAsyncioTestCase):
    setUp=fixture.RecallRuntimeTests.setUp
    app=fixture.RecallRuntimeTests.app
    body=fixture.RecallRuntimeTests.body
    send=fixture.RecallRuntimeTests.send
    seed=fixture.RecallRuntimeTests.seed
    recall_app=fixture.RecallRuntimeTests.recall_app

    async def search(self,query,consumer=None):
        await asyncio.sleep(1.05);received=[]
        def handoff(wire,resolve):
            received.append(wire)
            if consumer:consumer(wire,resolve)
        app=self.recall_app(query,sources=(query.source,),consumer=handoff)
        async with app.router.lifespan_context(app):
            _,result=await self.send(app,self.body('独立当前搜索输入'))
        return result,received

    async def test_p2_uncaptured_reply_version_not_inferred_from_numeric_range(self):
        await self.seed()
        for captured in (False,True):
            row=self.c.execute("SELECT * FROM messages WHERE role='silas' AND version=1 AND deleted_at_ms IS NULL ORDER BY created_at_ms DESC LIMIT 1").fetchone()
            owner=MessageRepository(self.c)
            owner.set_favorite_for_session(row['session_id'],row['id'],is_favorite=True,expected_version=1)
            if captured:
                scope=ReplyReadScope(SUBJECT,'controlled-existing-capture','controlled-byte-config-v1','historical-expression',
                    (ReplyReference(row['turn_id'],row['id'],2),),0,300000)
                ReplySourceReader(self.c,scope,guard=lambda c,s:True,clock=lambda:1000,enabled=True).capture(scope)
            owner.set_favorite_for_session(row['session_id'],row['id'],is_favorite=False,expected_version=2)
            result,received=await self.search(recall.RecallQuery(source='accepted_silas_reply',reason='original_words',
                purpose='historical_only',exact=row['id'],exact_version=2))
            self.assertEqual(result['data']['turn']['status'],'completed',result)
            with self.subTest(captured=captured):
                self.assertEqual(len(received[0]['candidates']),1 if captured else 0,received)
            RecallRepository(self.c).audit_recovery_state()

    async def test_p2_recovery_rejects_rehashed_unknown_wire_protocol_and_method(self):
        await self.seed();result,received=await self.search(recall.RecallQuery(phrase='雨'))
        self.assertEqual(result['data']['turn']['status'],'completed',result)
        owner=RecallRepository(self.c);identity=received[0]['ref']
        for field in ('v','method'):
            with self.subTest(field=field):
                self.c.execute('BEGIN')
                try:
                    trigger=self.c.execute("SELECT sql FROM sqlite_master WHERE name='mind_recall_events_no_update'").fetchone()[0]
                    self.c.execute('DROP TRIGGER mind_recall_events_no_update')
                    row=self.c.execute("SELECT * FROM mind_recall_events WHERE stage='supplied'").fetchone()
                    value=json.loads(row['data_json']);body=value['body']
                    body['metadata'][field]=body['metadata'][field][:-1]+'2'
                    wire=recall.canonical(owner.historical_wire(body['metadata'],SUBJECT)).encode()
                    self.assertEqual(len(wire),body['output_bytes'])
                    body['wire_digest']=hashlib.sha256(wire).hexdigest()
                    self.c.execute('UPDATE mind_recall_events SET data_json=?,digest=? WHERE id=?',
                        (recall.canonical(value),recall.digest(value),row['id']))
                    self.c.execute(trigger)  # NOT rejected only because a trigger is missing
                    with self.assertRaises(ValueError):owner.audit_request(identity)
                finally:self.c.rollback()

    async def test_p2_chat_unknown_event_time_is_not_complete_empty_result(self):
        await self.seed()
        for source,phrase in (('mori_evidence','input'),('accepted_silas_reply','受控接受结果')):
            result,known=await self.search(recall.RecallQuery(source=source,reason='original_words',phrase=phrase))
            self.assertEqual(result['data']['turn']['status'],'completed',result)
            self.assertEqual(len(known[0]['candidates']),1)
            result,unknown=await self.search(recall.RecallQuery(source=source,reason='finer_time_context',phrase=phrase,
                                                               time_field='occurred_at_ms',start=1,end=2))
            self.assertEqual(result['data']['turn']['status'],'completed',result)
            with self.subTest(source=source):
                self.assertTrue(unknown[0]['partial'],unknown)
                self.assertIn('source_time_unknown',unknown[0]['failures'])

    async def test_p2_legal_65536_character_home_reply_can_be_searched(self):
        await self.seed();old=self.c.execute("SELECT * FROM messages WHERE role='silas' LIMIT 1").fetchone()
        owner=TurnRepository(self.c)
        turn=owner.begin(session_id=DEFAULT_SESSION_ID,client_turn_id=str(uuid.uuid4()),kind='regenerate',
            request_hash=recall.digest('large accepted source'),mori_messages=(),regenerate_from_message_id=old['id'],
            expected_message_version=old['version']).snapshot.turn
        content='雨'*65536
        from app.turn_service import _normalize_provider_output
        normalized=_normalize_provider_output([dict(role='silas',type='text',content=content,metadata={})])
        self.assertTrue(owner.complete(turn.id,1,normalized).applied)
        row=self.c.execute("SELECT * FROM messages WHERE turn_id=? AND role='silas'",(turn.id,)).fetchone()
        result,received=await self.search(recall.RecallQuery(source='accepted_silas_reply',reason='original_words',
            exact=row['id'],exact_version=1,phrase='雨雨'))
        self.assertEqual(result['data']['turn']['status'],'completed',result)
        self.assertEqual(len(received[0]['candidates']),1)
        self.assertLessEqual(len(recall.canonical(received[0]).encode()),1000)
        RecallRepository(self.c).audit_recovery_state()

    async def test_p2_escaped_single_candidate_still_has_useful_exact_slice(self):
        value=memory_fixture.output();value['effects'][0]['content']='雨'+'\x01'*70
        app=self.app(value)
        async with app.router.lifespan_context(app):
            _,accepted=await self.send(app,self.body())
        self.assertEqual(accepted['data']['turn']['status'],'completed',accepted)
        result,received=await self.search(recall.RecallQuery(phrase='雨'))
        self.assertEqual(result['data']['turn']['status'],'completed',result)
        self.assertEqual(len(received[0]['candidates']),1,received)
        self.assertIn('雨',received[0]['candidates'][0]['body'][1])
        self.assertLessEqual(len(recall.canonical(received[0]).encode()),1000)
        RecallRepository(self.c).audit_recovery_state()

    async def test_p2_resolver_final_record_and_commit_reads_have_nonzero_byte_cost(self):
        await self.seed();parts=[]
        def consume(wire,resolve):parts.append(resolve(dict(page=0,section='candidate',candidate=0,offset=0)))
        result,received=await self.search(recall.RecallQuery(phrase='雨'),consume)
        self.assertEqual(result['data']['turn']['status'],'completed',result)
        events=RecallRepository(self.c).events(received[0]['ref'])
        actual=next(e['body']['work']['bytes'] for e in events if e['stage']=='supplied' and e['kind']=='resolve')
        minimum=sum(self.c.execute('SELECT length(CAST(data_json AS BLOB)) FROM '+table).fetchone()[0]
                    for table in ('mind_memory_versions','mind_subjective_commits'))
        self.assertGreaterEqual(actual,minimum)

    async def test_p2_final_read_cannot_spend_beyond_remaining_scan_byte_allowance(self):
        await self.seed();row=self.c.execute('SELECT * FROM mind_memory_versions').fetchone()
        pin=MemoryRepository.pin(MemoryRepository.value(row));work=SearchWork(self.c,SearchLimits(bytes=65536))
        work.bytes=work.limits.bytes-1
        view=MemoryReadView(self.c,SUBJECT,lambda p,u:True,enabled=True,work=work)
        with immediate_transaction(self.c):
            result,reason=view.read(pin,'current_use')
        self.assertIsNone(result)
        self.assertIn('byte',reason)
        self.assertLessEqual(work.bytes,work.limits.bytes)
        self.assertEqual(self.c.execute('SELECT COUNT(*) FROM mind_dependency_obligations').fetchone()[0],0)
