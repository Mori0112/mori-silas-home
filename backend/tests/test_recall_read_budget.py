"""Limited R6 follow-up: real nested owners, byte exhaustion is not corruption."""
import json
import unittest
from unittest.mock import patch

from app.db.connection import immediate_transaction
from app.db.repositories import MessageRepository
from app.whole_mind import recall
from app.whole_mind.identity import CANONICAL_SILAS_SUBJECT_ID as SUBJECT
from app.whole_mind.recall_scan import SearchWork, SearchReadConnection, SearchByteLimit
from app.whole_mind.recall_sources import MemoryReadView, memory_candidate
from app.whole_mind.recall_chat_sources import ChatReadView
from app.whole_mind.memory_repository import MemoryRepository
from app.whole_mind.cause_repository import CauseRepository
from app.whole_mind.cause_receipt import CauseReceiptId
from app.whole_mind.raw_evidence_repository import RawEvidenceRepository
from app.whole_mind.dependency_gate import _Traversal
from app.whole_mind.reply_source import ReplyReadScope, ReplyReference, ReplySourceReader
from tests import test_recall_runtime as fixture


class RecallDeepReadBudgetTests(unittest.IsolatedAsyncioTestCase):
    setUp=fixture.RecallRuntimeTests.setUp
    app=fixture.RecallRuntimeTests.app
    body=fixture.RecallRuntimeTests.body
    send=fixture.RecallRuntimeTests.send
    seed=fixture.RecallRuntimeTests.seed

    def memory_pin(self):
        return MemoryRepository.pin(json.loads(self.c.execute('SELECT data_json FROM mind_memory_versions').fetchone()[0]))

    def exhaust_on(self,work,predicate):
        """A deterministic engineering exhaustion boundary, not fake owner data."""
        original=SearchReadConnection.execute;hit=[]
        def execute(reader,sql,parameters=()):
            if reader.work is work and predicate(sql):
                hit.append(sql);work.bytes=work.limits.bytes
            return original(reader,sql,parameters)
        return patch.object(SearchReadConnection,'execute',execute),hit

    async def test_cause_roots_and_nested_manifest_are_metered_and_exhaustion_not_corruption(self):
        await self.seed()
        row=self.c.execute('SELECT * FROM mind_cause_receipts LIMIT 1').fetchone()
        work=SearchWork(self.c);owner=CauseRepository(SearchReadConnection(work))
        with immediate_transaction(self.c),work.sql():
            owner.bound(CauseReceiptId.parse(row['id']))
        minimum=len(row['request_json'].encode())+len(row['roots_json'].encode())
        minimum+=self.c.execute('SELECT length(CAST(manifest_json AS BLOB)) FROM mind_dependency_manifests WHERE operation_id=?',
                               (row['manifest_id'],)).fetchone()[0]
        self.assertGreaterEqual(work.bytes,minimum)
        work=SearchWork(self.c);owner=CauseRepository(SearchReadConnection(work))
        hook,hit=self.exhaust_on(work,lambda sql:'SELECT * FROM mind_dependency_manifests' in sql)
        with immediate_transaction(self.c),work.sql(),hook:
            with self.assertRaises(SearchByteLimit):owner.bound(CauseReceiptId.parse(row['id']))
        self.assertTrue(hit)
        self.assertEqual(self.c.execute('SELECT COUNT(*) FROM mind_dependency_obligations').fetchone()[0],0)

    async def test_current_mori_sync_and_memory_gate_sync_do_not_bypass_meter(self):
        await self.seed()
        evidence=self.c.execute('SELECT id,source_session_id FROM mind_raw_evidence LIMIT 1').fetchone()
        for mode in ('mori','memory'):
            with self.subTest(mode=mode):
                work=SearchWork(self.c);active=[False]
                original=RawEvidenceRepository.check_current_use
                def check(owner,*args,**kwargs):
                    active[0]=True
                    try:return original(owner,*args,**kwargs)
                    finally:active[0]=False
                hook,hit=self.exhaust_on(work,lambda sql:active[0] and 'FROM messages' in sql)
                with immediate_transaction(self.c),hook,patch.object(RawEvidenceRepository,'check_current_use',check):
                    if mode=='mori':
                        view=ChatReadView(self.c,SUBJECT,evidence['source_session_id'],
                            recall.RecallQuery(source='mori_evidence',reason='evidence_check',exact=evidence['id']),lambda:True,work)
                        with work.sql():result,reason=view.read(evidence['id'],current=True)
                    else:
                        view=MemoryReadView(self.c,SUBJECT,lambda p,u:True,enabled=True,work=work)
                        result,reason=view.read(self.memory_pin(),'current_use')
                self.assertTrue(hit,'real source synchronization bypassed the byte meter')
                self.assertIsNone(result);self.assertIn('byte',reason)
                self.assertEqual(self.c.execute('SELECT COUNT(*) FROM mind_dependency_obligations').fetchone()[0],0)

    async def test_existing_reply_capture_exhaustion_is_not_version_unavailable(self):
        await self.seed();row=self.c.execute("SELECT * FROM messages WHERE role='silas' LIMIT 1").fetchone()
        home=MessageRepository(self.c)
        home.set_favorite_for_session(row['session_id'],row['id'],is_favorite=True,expected_version=1)
        scope=ReplyReadScope(SUBJECT,'existing-capture-byte-witness','controlled-byte-config-v1','historical-expression',
            (ReplyReference(row['turn_id'],row['id'],2),),0,300000)
        ReplySourceReader(self.c,scope,guard=lambda c,s:True,clock=lambda:1000,enabled=True).capture(scope)
        home.set_favorite_for_session(row['session_id'],row['id'],is_favorite=False,expected_version=2)
        work=SearchWork(self.c)
        view=ChatReadView(self.c,SUBJECT,row['session_id'],recall.RecallQuery(source='accepted_silas_reply',
            reason='original_words',purpose='historical_only',exact=row['id'],exact_version=2),lambda:True,work)
        hook,hit=self.exhaust_on(work,lambda sql:'SELECT * FROM mind_reply_bindings' in sql)
        with immediate_transaction(self.c),work.sql(),hook:result,reason=view.read(row['id'],current=True)
        self.assertTrue(hit);self.assertIsNone(result);self.assertIn('byte',reason)
        self.assertEqual(self.c.execute('SELECT COUNT(*) FROM mind_dependency_obligations').fetchone()[0],0)

    async def test_final_manifest_reread_uses_remaining_allowance_without_restriction(self):
        await self.seed();pin=self.memory_pin();work=SearchWork(self.c)
        view=MemoryReadView(self.c,SUBJECT,lambda p,u:True,enabled=True,work=work)
        with immediate_transaction(self.c):
            accepted,_=view.read(pin,'current_use')
            self.assertIsNotNone(accepted)
            # The candidate performs its second genuine owner read first. Only
            # then exhaust the finite allowance before final manifest/Cause.
            original=view.read;finished=[False]
            def reread(*args):
                value=original(*args);finished[0]=True;return value
            hook,hit=self.exhaust_on(work,lambda sql:finished[0] and 'SELECT * FROM mind_dependency_manifests' in sql)
            with patch.object(view,'read',reread),hook:
                candidate=memory_candidate(view,accepted,recall.RecallQuery(phrase='雨'),'a'*64)
            self.assertTrue(hit);self.assertIsNone(candidate)
        self.assertEqual(self.c.execute('SELECT COUNT(*) FROM mind_dependency_obligations').fetchone()[0],0)
