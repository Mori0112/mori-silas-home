from contextlib import closing
import asyncio
import json
import subprocess
import sys
import unittest

from app.db.connection import connect_existing_database
from app.db.migrator import initialize_database
from app.db.repositories import DEFAULT_SESSION_ID
from app.whole_mind.scene_repository import SceneRepository
from app.whole_mind.formation_repository import FormationRepository
from app.whole_mind.formation_work import source_value
from app.whole_mind.scene import SceneError
from tests import test_formation_runtime as fixture
from tests.asgi import request


class FormationProcessTests(unittest.IsolatedAsyncioTestCase):
    setUp=fixture.FormationRuntimeTests.setUp
    app=fixture.FormationRuntimeTests.app
    body=fixture.FormationRuntimeTests.body
    send=fixture.FormationRuntimeTests.send
    work=fixture.FormationRuntimeTests.work

    def crash(self,kind,phase,payload):
        result=subprocess.run([sys.executable,'-B','-m','tests.formation_process_support',str(self.path),kind,phase,json.dumps(payload)],
                              capture_output=True,timeout=45)
        self.assertEqual(result.returncode,23,result.stderr.decode(errors='replace'))

    async def test_home_real_exit_atomic_group_and_exact_reply_resume(self):
        original=self.path
        for phase in ('claimed','sealed','handed_off','returned','memory_owner_group','formation_result_accepted','subjective_committed','completed'):
            with self.subTest(phase=phase):
                self.path=original.parent/('formation-'+phase+'.sqlite3');initialize_database(self.path)
                body=self.body();self.crash('home',phase,body)
                accepted=phase in ('subjective_committed','completed')
                with closing(connect_existing_database(self.path)) as c:
                    self.assertEqual(c.execute('SELECT COUNT(*) FROM mind_memory_versions').fetchone()[0],int(accepted))
                    self.assertEqual(c.execute('SELECT COUNT(*) FROM mind_formation_results').fetchone()[0],int(accepted))
                    old=c.execute('SELECT id FROM mind_scenes').fetchone()[0]
                    app=self.app()
                    async with app.router.lifespan_context(app):
                        if phase=='completed': status,reply=await self.send(app,body)
                        else: status,reply=await request(app,'POST',f"/api/sessions/{DEFAULT_SESSION_ID}/turns/{body['client_turn_id']}/retry",{'expected_attempt_no':1})
                    if accepted or phase in ('claimed','sealed'):
                        self.assertEqual(reply['data']['turn']['status'],'completed',reply)
                        self.assertEqual(FormationRepository(c).audit_recovery_state(),(1,1))
                    else:
                        self.assertEqual(status,409,reply)
                        self.assertEqual(FormationRepository(c).audit_recovery_state(),(0,0))
                    self.assertEqual(self.adapter.calls,int(phase in ('claimed','sealed')))
                    self.assertEqual(c.execute('SELECT id FROM mind_scenes').fetchone()[0],old)
                    SceneRepository(c).audit_recovery_state()

    async def test_silent_zero_effect_real_exit_does_not_become_result_missing(self):
        original=self.path
        for phase in ('handed_off','recognition_accepted'):
            self.path=original.parent/('review-'+phase+'.sqlite3');initialize_database(self.path)
            self.c=connect_existing_database(self.path);self.addCleanup(self.c.close)
            app=self.app(fixture.PacketResponder('no_proposal'))
            self.formation.work_authority=lambda c,w:True
            self.formation.review_authority=lambda c,o:True
            async with app.router.lifespan_context(app):
                await self.send(app,self.body())
                # Only the newest accepted reply; no accidental old opportunity.
                row=self.c.execute("SELECT turn_id,id,version FROM messages WHERE role='silas' ORDER BY created_at_ms DESC LIMIT 1").fetchone()
                from app.whole_mind.reply_source import ReplyReference
                from app.whole_mind.formation_work import FormationWork
                from app.whole_mind.identity import SubjectIdentityRepository
                work=FormationWork(SubjectIdentityRepository(self.c).resolve_silas().id,(ReplyReference(*row),))
                page=app.state.whole_mind_formation_ingress.process_page(work)
            self.crash('review',phase,page['opportunity'])
            app=self.app(fixture.PacketResponder('no_proposal'))
            self.formation.review_authority=lambda c,o:True
            async with app.router.lifespan_context(app):
                if phase=='recognition_accepted':
                    result=app.state.whole_mind_formation_ingress.run(page['opportunity'])
                    self.assertEqual(result['phase'],'accepted')
                    self.assertEqual(result['result']['operation_status'],'not_proposed')
                else:
                    with self.assertRaises(SceneError): app.state.whole_mind_formation_ingress.run(page['opportunity'])
            self.assertEqual(self.adapter.calls,0)
            SceneRepository(self.c).audit_recovery_state()

    async def test_work_and_page_real_exit_rolls_back_progress(self):
        app=self.app(fixture.PacketResponder('no_proposal'))
        async with app.router.lifespan_context(app): await self.send(app,self.body())
        sources=[source_value(s) for s in self.work().sources]
        for phase in ('formation_work_registered','formation_page_written'):
            self.crash('page',phase,sources)
            self.assertEqual(self.c.execute('SELECT COUNT(*) FROM mind_formation_work').fetchone()[0],0)
            self.assertEqual(self.c.execute('SELECT COUNT(*) FROM mind_formation_pages').fetchone()[0],0)
            self.assertEqual(self.c.execute('SELECT COUNT(*) FROM mind_reply_bindings').fetchone()[0],0)
