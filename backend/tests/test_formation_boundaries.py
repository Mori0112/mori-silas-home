import asyncio
from dataclasses import replace
import json
from threading import Event
import unittest
import uuid
from unittest.mock import patch

from app.whole_mind.formation_work import FormationWork,FormationWorkRepository
from app.whole_mind.formation_repository import FormationRepository
from app.whole_mind.formation_input import FormationSourceGrant
from app.whole_mind.identity import SubjectId,SubjectIdentityRepository
from app.whole_mind.scene import SceneError
from app.whole_mind.budget import canonical
from app.whole_mind.budget_dispatch import FrozenRequest
from app.whole_mind.memory_repository import MemoryRepository
from app.whole_mind.memory_input import MemoryContinuation
from app.whole_mind.source_lineage import EvidenceVersionPin
from app.whole_mind.scene_repository import SceneRepository
from tests import test_formation_runtime as fixture
from tests import test_memory_revision as revision
from tests import test_subjective_freshness as freshness


class FormationBoundaryTests(unittest.IsolatedAsyncioTestCase):
    setUp=fixture.FormationRuntimeTests.setUp
    app=fixture.FormationRuntimeTests.app
    body=fixture.FormationRuntimeTests.body
    send=fixture.FormationRuntimeTests.send
    work=fixture.FormationRuntimeTests.work
    evidence=revision.MemoryRevisionTests.evidence
    withdraw_record=revision.MemoryRevisionTests.withdraw
    withdraw=freshness.SubjectiveFreshnessTests.withdraw
    assert_withdrawn=freshness.SubjectiveFreshnessTests.assert_withdrawn

    def counts(self):
        return tuple(self.c.execute('SELECT COUNT(*) FROM '+table).fetchone()[0] for table in (
            'mind_formation_work','mind_formation_materials','mind_formation_results','mind_reply_bindings',
            'mind_subjective_commits','mind_memory_versions','mind_memory_candidates'))

    async def test_off_shadow_blocked_no_new_mind_read_or_processing(self):
        subject=SubjectIdentityRepository(self.c).resolve_silas().id
        for mode,ready in (('off',True),('shadow',True),('active',False)):
            app=self.app(fixture.PacketResponder('no_proposal'),mode=mode,accepted=ready)
            async with app.router.lifespan_context(app):
                before=self.counts()
                # Home may keep its own ordinary final-acceptance witness.
                await self.send(app,self.body())
                with patch.object(SubjectIdentityRepository,'resolve_silas',side_effect=AssertionError('Off owner read')):
                    with self.assertRaises(SceneError):
                        app.state.whole_mind_formation_ingress.process_page(FormationWork(subject,()))
                    with self.assertRaises(SceneError):
                        app.state.whole_mind_formation_ingress.run(str(uuid.uuid4()))
                self.assertEqual(self.counts(),before)
                self.assertEqual(self.adapter.calls,0)

    async def test_empty_unissued_foreign_and_changed_scope_zero_increment(self):
        app=self.app(fixture.PacketResponder('no_proposal'))
        self.formation.work_authority=lambda c,w:True
        async with app.router.lifespan_context(app):
            await self.send(app,self.body())
            ingress=app.state.whole_mind_formation_ingress;work=self.work()
            before=self.counts()
            self.assertEqual(ingress.process_page(FormationWork(work.subject,()))['phase'],'no_admitted_material')
            with self.assertRaises(SceneError): ingress.process_page(replace(work,subject=SubjectId(uuid.uuid4())))
            self.formation.source_authority=lambda c,g:False
            with self.assertRaises(SceneError): ingress.process_page(work)
            self.assertEqual(self.counts(),before)

    async def test_actual_wire_mutation_rejected_before_dispatch(self):
        app=self.app()
        original=self.adapter.prepare
        def mutate(*args):
            wire=original(*args);value=json.loads(wire.wire)
            value['formation_input']['sources'][0]['slice']['content']='changed after read'
            return FrozenRequest(canonical(value).encode())
        self.adapter.prepare=mutate
        async with app.router.lifespan_context(app):
            _,result=await self.send(app,self.body())
        self.assertEqual(result['data']['turn']['status'],'failed')
        self.assertEqual(self.adapter.calls,0)
        self.assertEqual(self.c.execute('SELECT COUNT(*) FROM mind_formation_results').fetchone()[0],0)
        self.assertEqual(self.c.execute("SELECT COUNT(*) FROM mind_budget_heads WHERE json_extract(data_json,'$.kind')='reservation'").fetchone()[0],0)

    async def test_new_occurrence_same_text_and_free_zero_choices(self):
        app=self.app(fixture.PacketResponder('not_now'))
        async with app.router.lifespan_context(app):
            for choice in ('not_now','decline','no_proposal'):
                self.responder.choice=choice
                _,response=await self.send(app,self.body('同样的字，不是同一次经历。'))
                self.assertEqual(response['data']['turn']['status'],'completed',response)
        self.assertEqual(self.c.execute('SELECT COUNT(*) FROM mind_raw_evidence').fetchone()[0],3)
        self.assertEqual(self.c.execute('SELECT COUNT(*) FROM mind_formation_materials').fetchone()[0],3)
        self.assertEqual(self.c.execute('SELECT COUNT(*) FROM mind_subjective_commits').fetchone()[0],0)
        self.assertEqual(FormationRepository(self.c).audit_recovery_state(),(3,3))

    async def test_final_source_refusal_and_post_commit_history_preservation(self):
        app=self.app()
        original=self.adapter.dispatch
        def invalidate(wire):
            value=original(wire);self.withdraw();return value
        self.adapter.dispatch=invalidate
        async with app.router.lifespan_context(app):
            _,result=await self.send(app,self.body())
        self.assert_withdrawn()
        self.assertEqual(result['data']['turn']['status'],'failed')
        self.assertEqual(self.c.execute('SELECT COUNT(*) FROM mind_subjective_commits').fetchone()[0],0)
        states=[json.loads(r[0]) for r in self.c.execute("SELECT data_json FROM mind_budget_heads WHERE json_extract(data_json,'$.kind')='reservation'")]
        self.assertEqual(states[0]['state'],'settled')

    async def test_same_opportunity_competes_with_review_and_chat(self):
        app=self.app(fixture.PacketResponder('no_proposal'))
        self.formation.work_authority=lambda c,w:True;self.formation.review_authority=lambda c,o:True
        entered,release=Event(),Event()
        async with app.router.lifespan_context(app):
            await self.send(app,self.body())
            ingress=app.state.whole_mind_formation_ingress
            page=ingress.process_page(self.work())
            original=self.adapter.dispatch
            def hold(wire):
                entered.set()
                if not release.wait(15):raise AssertionError('Review barrier timeout')
                return original(wire)
            self.adapter.dispatch=hold
            winner=asyncio.create_task(asyncio.to_thread(ingress.run,page['opportunity']))
            try:
                self.assertTrue(await asyncio.to_thread(entered.wait,10))
                with self.assertRaises(SceneError):await asyncio.to_thread(ingress.run,page['opportunity'])
                _,busy=await self.send(app,self.body('competing Home'))
                self.assertNotEqual(busy['data']['turn']['status'],'completed')
            finally:
                release.set();result=await asyncio.wait_for(winner,15)
            self.assertEqual(result['phase'],'accepted')
            self.assertEqual(self.adapter.calls,2)
        SceneRepository(self.c).audit_recovery_state()

    async def test_invalid_formation_candidate_retirement_uses_current_b_not_old_a(self):
        app=self.app(fixture.PacketResponder('defer'))
        self.formation.memory.continuation_authority=lambda c,r:True
        async with app.router.lifespan_context(app):
            _,first=await self.send(app,self.body('A'))
            self.assertEqual(first['data']['turn']['status'],'completed',first)
            candidate=json.loads(self.c.execute('SELECT data_json FROM mind_memory_candidates').fetchone()[0])
            pin=MemoryRepository.pin(candidate)
            self.responder.choice='no_proposal'
            await self.send(app,self.body('B'))
            self.withdraw_record(self.evidence('A'))
            ingress=app.state.whole_mind_formation_ingress;calls=self.adapter.calls
            with self.assertRaises(ValueError): ingress.continue_target(MemoryContinuation(pin.subject,pin,'adopt',(pin,)))
            self.assertEqual(self.adapter.calls,calls)
            result=ingress.continue_target(MemoryContinuation(pin.subject,pin,'retire-deferred',(EvidenceVersionPin.of(self.evidence('B')),)))
            self.assertEqual(result['phase'],'accepted')
        self.assertEqual(MemoryRepository(self.c).audit_recovery_state(),(0,0,1,2,1,2))
        SceneRepository(self.c).audit_recovery_state()

    async def test_same_memory_rebuilt_on_b_is_not_permanently_poisoned(self):
        app=self.app()
        self.formation.memory.continuation_authority=lambda c,r:True
        async with app.router.lifespan_context(app):
            _,first=await self.send(app,self.body('A'))
            self.assertEqual(first['data']['turn']['status'],'completed',first)
            old=json.loads(self.c.execute('SELECT data_json FROM mind_memory_versions').fetchone()[0])
            pin=MemoryRepository.pin(old)
            self.responder.choice='no_proposal'
            await self.send(app,self.body('B'))
            self.withdraw_record(self.evidence('A'))
            result=app.state.whole_mind_formation_ingress.continue_target(
                MemoryContinuation(pin.subject,pin,'revise',(EvidenceVersionPin.of(self.evidence('B')),)))
            self.assertEqual(result['phase'],'accepted')
        self.assertEqual(MemoryRepository(self.c).record(pin),old)
        from app.whole_mind.memory import MemoryId
        head=MemoryRepository(self.c).head(MemoryId(pin.identity))
        self.assertEqual((head['version'],head['content'],head['origin_chain']),(2,'B',old['origin_chain']))
        self.assertEqual(MemoryRepository(self.c).audit_recovery_state(),(2,1,0,0,0,2))
