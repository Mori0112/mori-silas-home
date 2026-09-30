"""Narrow actual-owner witnesses for the independent prereview findings."""
import json
from pathlib import Path
import uuid
import unittest
from contextlib import closing

from app.db.connection import connect_existing_database
from app.db.repositories import MessageRepository, DEFAULT_SESSION_ID
from app.db.message_authority import TurnRepository, ProviderMessage
from app.db.reply_acceptance import digest
from app.whole_mind.budget import canonical
from app.whole_mind.formation_repository import FormationRepository
from app.whole_mind.formation_work import FormationWorkRepository
from app.whole_mind.scene_repository import SceneRepository
from app.recovery.audit import audit_database
from app.recovery.service import create_encrypted_backup, restore_encrypted_backup
from tests import test_formation_runtime as fixture
from tests.recovery_test_support import configured_age_tools, create_clean_test_checkout, generate_pq_identity


class FormationPrereviewTests(unittest.IsolatedAsyncioTestCase):
    setUp=fixture.FormationRuntimeTests.setUp
    app=fixture.FormationRuntimeTests.app
    body=fixture.FormationRuntimeTests.body
    send=fixture.FormationRuntimeTests.send
    work=fixture.FormationRuntimeTests.work

    async def test_optional_reply_metadata_actual_acceptance_and_encrypted_readback(self):
        class OmittedMetadata(fixture.PacketResponder):
            def respond(inner,wire,limit):
                value=json.loads(super().respond(wire,limit))
                for reply in value['reply']: del reply['metadata']
                return canonical(value).encode()
        app=self.app(OmittedMetadata('no_proposal'))
        async with app.router.lifespan_context(app):
            _,reply=await self.send(app,self.body('合成省略可选 metadata 的回复'))
            self.assertEqual(reply['data']['turn']['status'],'completed',reply)
        original=self.c.execute('SELECT data_json,digest FROM mind_formation_results').fetchone()
        self.assertNotIn('metadata',json.loads(original[0])['output']['reply'][0])
        self.assertEqual(FormationRepository(self.c).audit_recovery_state(),(1,1))
        root=Path(self.tmp.name);_,revision=create_clean_test_checkout(root)
        tools=configured_age_tools();self.assertIsNotNone(tools)
        identity=root/'ephemeral-identity';recipient=generate_pq_identity(tools.keygen,identity)
        artifact,receipt,target=root/'prereview.age',root/'receipt.json',root/'restored.sqlite3'
        backup=create_encrypted_backup(source_database_path=self.path,encrypted_artifact_path=artifact,
            receipt_path=receipt,repository_revision=revision,age_tool=tools.verified,recipients=(recipient,),created_at_ms=1000)
        restored=restore_encrypted_backup(encrypted_artifact_path=artifact,receipt_path=receipt,identity_path=identity,
            target_database_path=target,repository_revision=revision,age_tool=tools.verified)
        self.assertEqual(backup.audit,restored.audit)
        with closing(connect_existing_database(target)) as c:
            self.assertEqual(tuple(c.execute('SELECT data_json,digest FROM mind_formation_results').fetchone()),tuple(original))
            self.assertEqual(FormationRepository(c).audit_recovery_state(),(1,1))

    async def _lifecycle_before_recognition(self,mode):
        app=self.app(fixture.PacketResponder('no_proposal'))
        self.formation.work_authority=lambda c,w:True
        self.formation.review_authority=lambda c,o:True
        async with app.router.lifespan_context(app):
            await self.send(app,self.body('已经形成的双方聊天材料'))
            ingress=app.state.whole_mind_formation_ingress
            work=self.work();page=ingress.process_page(work)
            old=self.c.execute("SELECT * FROM messages WHERE role='silas'").fetchone()
            if mode=='favorite':
                MessageRepository(self.c).set_favorite_for_session(old['session_id'],old['id'],is_favorite=True,expected_version=old['version'])
            else:
                turns=TurnRepository(self.c)
                turn=turns.begin(session_id=DEFAULT_SESSION_ID,client_turn_id=str(uuid.uuid4()),kind='regenerate',
                    request_hash=digest('prereview-regenerate'),mori_messages=(),regenerate_from_message_id=old['id'],
                    expected_message_version=old['version']).snapshot.turn
                self.assertTrue(turns.complete(turn.id,1,(ProviderMessage('text','新的独立正式回复',{}),)).applied)
            self.responder.choice='create';self.responder.select=1;self.responder.interpretation='expression-only'
            result=ingress.run(page['opportunity'])
            self.assertEqual(result['phase'],'accepted')
            self.assertTrue(ingress.run(page['opportunity'])['replayed'])
            self.assertEqual(self.adapter.calls,2)
            self.assertEqual(ingress.process_page(work),page)
        packet=self.responder.requests[-1]['formation_input']
        self.assertEqual(packet['sources'][1]['slice']['id'],old['id'])
        self.assertEqual(packet['material'],page['material'])
        self.assertEqual(FormationWorkRepository(self.c).audit_recovery_state(),(1,1,1))
        SceneRepository(self.c).audit_recovery_state()
        _,revision=create_clean_test_checkout(Path(self.tmp.name))
        audit_database(self.path,repository_revision=revision)

    async def test_favorite_after_material_does_not_strand_original_opportunity(self):
        await self._lifecycle_before_recognition('favorite')

    async def test_regenerate_after_material_preserves_historical_expression_opportunity(self):
        await self._lifecycle_before_recognition('regenerate')

    async def test_captured_occurrence_does_not_authorize_forged_version_or_recalled_content(self):
        from app.whole_mind.reply_source import ReplyReference
        from app.whole_mind.formation_work import FormationWork
        app=self.app(fixture.PacketResponder('no_proposal'))
        self.formation.work_authority=lambda c,w:True
        self.formation.review_authority=lambda c,o:True
        async with app.router.lifespan_context(app):
            await self.send(app,self.body())
            ingress=app.state.whole_mind_formation_ingress
            work=self.work();page=ingress.process_page(work)
            ref=work.sources[-1]
            before=self.c.execute('SELECT COUNT(*) FROM mind_formation_work').fetchone()[0]
            with self.assertRaisesRegex(ValueError,'reply version'):
                ingress.process_page(FormationWork(work.subject,(ReplyReference(ref.turn,ref.message,999),)))
            self.assertEqual(self.c.execute('SELECT COUNT(*) FROM mind_formation_work').fetchone()[0],before)
            MessageRepository(self.c).recall_for_session(DEFAULT_SESSION_ID,ref.message,expected_version=ref.version)
            self.responder.choice='create'
            with self.assertRaisesRegex(ValueError,'Recalled reply'):
                ingress.run(page['opportunity'])
            self.assertEqual(self.adapter.calls,1)
            self.assertEqual(self.c.execute('SELECT COUNT(*) FROM mind_memory_versions').fetchone()[0],0)

    async def test_later_work_captured_intermediate_version_remains_exact_after_another_change(self):
        from app.whole_mind.reply_source import ReplyReference
        from app.whole_mind.formation_work import FormationWork
        app=self.app(fixture.PacketResponder('no_proposal'))
        self.formation.work_authority=lambda c,w:True
        self.formation.review_authority=lambda c,o:True
        async with app.router.lifespan_context(app):
            await self.send(app,self.body('第一段普通经历'))
            ingress=app.state.whole_mind_formation_ingress
            original=self.work();ingress.process_page(original)
            ref=original.sources[-1]
            MessageRepository(self.c).set_favorite_for_session(DEFAULT_SESSION_ID,ref.message,is_favorite=True,expected_version=1)
            await self.send(app,self.body('第二段新发生的经历'))
            new=self.c.execute("SELECT turn_id,id,version FROM messages WHERE role='silas' AND id<>?",(ref.message,)).fetchone()
            middle=ReplyReference(ref.turn,ref.message,2)
            later=FormationWork(original.subject,(middle,ReplyReference(*new)))
            page=ingress.process_page(later)
            self.assertIsNotNone(page['opportunity'])
            MessageRepository(self.c).set_favorite_for_session(DEFAULT_SESSION_ID,ref.message,is_favorite=False,expected_version=2)
            self.responder.choice='create';self.responder.select=0;self.responder.interpretation='expression-only'
            self.assertEqual(ingress.run(page['opportunity'])['phase'],'accepted')
            self.assertEqual(ingress.process_page(later),page)
            self.assertTrue(ingress.run(page['opportunity'])['replayed'])
            self.assertEqual(self.adapter.calls,3)
            # Another work has no witness for this no-longer-current version.
            before=self.c.execute('SELECT COUNT(*) FROM mind_formation_work').fetchone()[0]
            with self.assertRaisesRegex(ValueError,'reply version'):
                ingress.process_page(FormationWork(original.subject,(middle,)))
            self.assertEqual(self.c.execute('SELECT COUNT(*) FROM mind_formation_work').fetchone()[0],before)
        self.assertEqual(FormationWorkRepository(self.c).audit_recovery_state(),(2,2,2))
        SceneRepository(self.c).audit_recovery_state()
