"""Supported maximum local rows, actual paid continuation and encrypted readback."""
import asyncio
from contextlib import closing
import json
from pathlib import Path
import unittest

from app.db.connection import connect_existing_database
from app.recovery.service import create_encrypted_backup, restore_encrypted_backup
from app.whole_mind import recall
from app.whole_mind.recall_repository import RecallRepository
from app.whole_mind.memory_repository import MemoryRepository
from tests import test_recall_runtime as fixture
from tests import test_recall_multibatch as quality
from tests.recovery_test_support import configured_age_tools, create_clean_test_checkout, generate_pq_identity


class RecallMaximumTests(unittest.IsolatedAsyncioTestCase):
    setUp=fixture.RecallRuntimeTests.setUp
    app=fixture.RecallRuntimeTests.app
    body=fixture.RecallRuntimeTests.body
    send=fixture.RecallRuntimeTests.send
    recall_app=fixture.RecallRuntimeTests.recall_app
    run_query=quality.RecallMultiBatchTests.run_query

    async def test_maximum_512_rows_live_continuation_and_real_encrypted_restore(self):
        await quality.RecallMultiBatchTests.seed(self,513)
        await asyncio.sleep(1.05); received=[]; trace=[]; failures=[]
        def consume(wire,continuation):
            try:
                received.append(wire)
                received.append(continuation(dict(operation='search_next')))
                trace.append(continuation(dict(page=0,section='trace',candidate=511,offset=0)))
            except Exception as error:
                failures.append(repr(error));raise
        app=self.recall_app(recall.RecallQuery(phrase='不存在的短语'),consumer=consume)
        async with app.router.lifespan_context(app):
            _,result=await self.send(app,self.body('真实多页受控调用'))
        self.assertEqual(failures,[])
        self.assertEqual(result['data']['turn']['status'],'completed',result)
        self.assertEqual([w['scan'][0] for w in received],[512,1])
        self.assertTrue(received[0]['partial']);self.assertTrue(received[1]['partial'])
        self.assertIsNotNone(received[0]['cursor']);self.assertIsNone(received[1]['cursor'])
        self.assertEqual(received[1]['scan'][3],'live-range-continuation')
        self.assertEqual(json.loads(trace[0]['data'])['index'],511)
        identity=received[0]['ref'];owner=RecallRepository(self.c)
        self.assertEqual(owner.audit_recovery_state(),(1,6))
        events=owner.events(identity)
        self.assertEqual(events[1]['body']['work']['rows'],512)
        self.assertEqual(events[3]['body']['work']['rows'],1)
        self.assertTrue(all(e['body']['output_bytes']<=1000 for e in events if e['stage']=='supplied'))
        tools=configured_age_tools();self.assertIsNotNone(tools)
        root=Path(self.tmp.name);_,revision=create_clean_test_checkout(root)
        key=root/'max-key';recipient=generate_pq_identity(tools.keygen,key)
        artifact,receipt,target=root/'max.age',root/'max-receipt.json',root/'max-restored.sqlite3'
        before=create_encrypted_backup(source_database_path=self.path,encrypted_artifact_path=artifact,
            receipt_path=receipt,repository_revision=revision,age_tool=tools.verified,recipients=(recipient,),created_at_ms=1000)
        after=restore_encrypted_backup(encrypted_artifact_path=artifact,receipt_path=receipt,identity_path=key,
            target_database_path=target,repository_revision=revision,age_tool=tools.verified)
        self.assertEqual(before.audit,after.audit)
        with closing(connect_existing_database(target)) as c:
            self.assertEqual(RecallRepository(c).audit_recovery_state(),(1,6))
            self.assertEqual(RecallRepository(c).events(identity),events)
        print('RECALL_MAXIMUM_REAL_AGE: 513 real Home/Memory records; 512+1 paid scans; exact final trace; six events restored',flush=True)

    async def test_64k_owner_source_useful_utf8_hit_actual_home_handoff(self):
        # Reuse the existing max-source creation witness; Recall still uses the
        # ORIGINAL policy, never the separate Memory construction policy.
        await quality.RecallMultiBatchTests.test_maximum_owner_record_matching_slice_ambiguity_and_escaping(self)
        record=MemoryRepository.value(self.c.execute('SELECT * FROM mind_memory_versions ORDER BY length(data_json) DESC LIMIT 1').fetchone())
        await asyncio.sleep(1.05);received=[]
        marker='雨"\\门口'
        app=self.recall_app(recall.RecallQuery(exact=record['id'],exact_version=1,phrase=marker),
                            consumer=lambda w,r:received.append(w))
        async with app.router.lifespan_context(app):
            _,result=await self.send(app,self.body('精确大来源引用'))
        self.assertEqual(result['data']['turn']['status'],'completed',result)
        self.assertEqual(len(received[0]['candidates']),1)
        item=received[0]['candidates'][0];bounds,text,sha,_=item['body']
        self.assertIn(marker,text);self.assertGreater(bounds[0],60000)
        self.assertEqual(record['content'].encode()[bounds[0]:bounds[1]],text.encode())
        self.assertLessEqual(len(recall.canonical(received[0]).encode()),1000)
        RecallRepository(self.c).audit_recovery_state()
