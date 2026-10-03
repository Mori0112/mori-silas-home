"""Real maximum direct-input shape and cross-page historical owner recovery."""
import json
import uuid
from pathlib import Path
from contextlib import closing
import unittest

from app.db.connection import connect_existing_database, immediate_transaction
from app.whole_mind.context_repository import ContextRepository
from app.whole_mind.context_check_audit import ContextCheckAudit
from app.whole_mind.recent_audit import RecentAudit
from app.whole_mind.recent_disclosure import DisclosureRepository, DisclosureChange
from app.whole_mind.identity import CANONICAL_SILAS_SUBJECT_ID as SUBJECT
from app.whole_mind.scene import canonical, digest, SceneId
from app.whole_mind.scene_recovery import inspect_effects
from app.recovery.service import create_encrypted_backup, restore_encrypted_backup
from tests.recovery_test_support import create_clean_test_checkout, configured_age_tools, generate_pq_identity
from tests import test_recent_disclosure as fixture


class ContextRecoveryLimitTests(unittest.IsolatedAsyncioTestCase):
    setUp=fixture.RecentDisclosureTests.setUp
    app=fixture.RecentDisclosureTests.app
    body=fixture.RecentDisclosureTests.body
    send=fixture.RecentDisclosureTests.send

    async def maximum(self):
        app=self.app();results=[]
        async with app.router.lifespan_context(app):
            for label,count in (('甲',16),('乙',15)):
                body=self.body(label+'0')
                body['mori_messages'] += [dict(client_id=str(uuid.uuid4()),type='text',content=label+str(n),metadata={})
                                         for n in range(1,count)]
                _,result=await self.send(app,body)
                self.assertEqual(result['data']['turn']['status'],'completed',result)
                results.append(result['data'])
        actual=self.adapter.received[-1]['messages']
        expected=results[0]['mori_messages']+results[0]['silas_messages']+results[1]['mori_messages']
        self.assertEqual([v['id'] for v in actual],[v['id'] for v in expected])
        self.assertEqual(len(actual),32)
        self.assertLessEqual(len(canonical(self.adapter.received[-1]).encode())+1000,10000)
        self.assertEqual((self.adapter.calls,self.provider.calls),(2,0))
        return results[-1]

    async def test_maximum_shape_cross_page_restrictions_real_age_readback(self):
        result=await self.maximum();target=result['silas_messages'][0]['id']
        for _ in range(129):
            change=DisclosureChange(str(uuid.uuid4()),SUBJECT.to_database(),target,0)
            DisclosureRepository(self.c,lambda c,v:v==change).restrict(change)
        repo=DisclosureRepository(self.c);pages=0
        while True:
            with immediate_transaction(self.c): count=repo.page()
            if count is None:break
            pages+=1;self.assertLess(pages,140)
        before=RecentAudit(self.c).audit_recovery_state()
        self.assertEqual(before['whole_mind_recent_restrictions'],129)
        self.assertEqual(before['whole_mind_recent_closed'],129)
        self.assertEqual(before['whole_mind_recent_owner_coverage'],2)
        root=Path(self.tmp.name);_,revision=create_clean_test_checkout(root)
        tools=configured_age_tools();self.assertIsNotNone(tools)
        key=root/'fixture-key';recipient=generate_pq_identity(tools.keygen,key)
        artifact=root/'max.age';receipt=root/'max-receipt.json'
        backup=create_encrypted_backup(source_database_path=self.path,encrypted_artifact_path=artifact,
            receipt_path=receipt,repository_revision=revision,age_tool=tools.verified,recipients=(recipient,),created_at_ms=1000)
        restored_path=root/'max-restored.sqlite3'
        restored=restore_encrypted_backup(encrypted_artifact_path=artifact,receipt_path=receipt,identity_path=key,
            target_database_path=restored_path,repository_revision=revision,age_tool=tools.verified)
        self.assertEqual(backup.audit,restored.audit)
        with closing(connect_existing_database(restored_path)) as c:
            self.assertEqual(RecentAudit(c).audit_recovery_state(),before)
            self.assertEqual(ContextCheckAudit(c).audit_recovery_state(),ContextCheckAudit(self.c).audit_recovery_state())
        print('MAX_CONTEXT_RECOVERY='+json.dumps(dict(inputs=32,pages=pages,counts=before)),flush=True)

    async def test_completed_scene_missing_mandatory_coverage_is_not_absence(self):
        result=await self.maximum()
        row=self.c.execute("SELECT scene_id FROM mind_context_uses WHERE json_extract(data_json,'$.turn')=?",
                           (result['turn']['id'],)).fetchone()
        scene=SceneId(uuid.UUID(row[0]))
        self.assertEqual(inspect_effects(self.c,scene).stage,'completed')
        self.c.execute('BEGIN')
        try:
            for trigger in self.c.execute("SELECT name FROM sqlite_schema WHERE type='trigger' AND tbl_name='mind_recent_owner_coverage'").fetchall():
                self.c.execute('DROP TRIGGER "'+trigger[0]+'"')
            self.c.execute('DELETE FROM mind_recent_owner_coverage')
            with self.assertRaises(ValueError):inspect_effects(self.c,scene)
        finally:self.c.rollback()
        self.assertEqual(inspect_effects(self.c,scene).stage,'completed')

    async def test_forged_c1_done_does_not_replace_missing_historical_proof(self):
        result=await self.maximum()
        from app.whole_mind.context_checks import PROFILE
        from app.db.reply_acceptance import read_completion, digest as home_digest
        row=self.c.execute("SELECT scene_id FROM mind_context_uses WHERE json_extract(data_json,'$.turn')=?",
                           (result['turn']['id'],)).fetchone()
        use=ContextRepository(self.c).use(row[0]);acceptance,_=read_completion(self.c,use['turn'])
        state=json.loads(self.c.execute('SELECT data_json FROM mind_scenes WHERE id=?',(row[0],)).fetchone()[0])
        desc=dict(scene=row[0],turn=use['turn'],use=digest(use),acceptance=home_digest(acceptance),kind='context')
        value=dict(contract='c1-recheck-v1',id=str(uuid.uuid4()),sequence=1,subject=state['subject'],
            scene=state['id'],attempt=state['attempt'],fence=state['fence'],
            barrier=dict(profile=PROFILE,home=0,mind=0,runtime=str(uuid.uuid4()),
                         subject=state['subject'],configuration=state['configuration']),
            roots=[desc],root=1,frontier=[],status='done',reason=None)
        self.c.execute('BEGIN')
        try:
            self.c.execute('INSERT INTO mind_context_rechecks VALUES(?,?,?,?,?)',
                (value['id'],1,value['subject'],canonical(value),digest(value)))
            with self.assertRaisesRegex(ValueError,'no exact historical root proof'):
                ContextCheckAudit(self.c).audit_recovery_state()
        finally:self.c.rollback()
        self.assertEqual(self.c.execute('SELECT count(*) FROM mind_context_checks').fetchone()[0],0)
