"""R1 real Home witnesses; original three reproduced on 194a9fe externally.

The original file/hash/red log is retained outside Git. Added witnesses cover
later consumers, legitimate revision/disposal and actual encrypted readback.
Controlled responder output proves protocol boundaries, not model behavior.
"""
import json
import unittest
from contextlib import closing
from pathlib import Path
import uuid

from app.whole_mind.memory import CandidateId, MemoryId
from app.whole_mind.memory_input import MemoryContinuation
from app.whole_mind.memory_repository import MemoryRepository
from app.whole_mind.scene_repository import SceneRepository
from app.whole_mind.dependency_repository import DependencyRepository
from app.whole_mind.source_lineage import EvidenceVersionPin
from app.whole_mind.cause_repository import CauseRepository
from app.whole_mind.cause_receipt import CauseReceiptId
from app.whole_mind.scene import SceneId
from tests import test_formation_runtime as fixture
from tests import test_memory_revision as revision


class ActualFormationInputR1Tests(unittest.IsolatedAsyncioTestCase):
    # Bind fixture methods, rather than importing a TestCase class into global
    # scope and accidentally collecting its complete suite a second time.
    setUp = fixture.FormationRuntimeTests.setUp
    app = fixture.FormationRuntimeTests.app
    body = fixture.FormationRuntimeTests.body
    send = fixture.FormationRuntimeTests.send
    work = fixture.FormationRuntimeTests.work
    evidence = revision.MemoryRevisionTests.evidence
    withdraw_record = revision.MemoryRevisionTests.withdraw

    async def _defer_two_current_sources(self, app):
        body = self.body('R1-A: a small ordinary scene')
        body['mori_messages'].extend(self.body('R1-B: further context read in that same call')['mori_messages'])
        _, result = await self.send(app, body)
        self.assertEqual(result['data']['turn']['status'], 'completed', result)
        supplied = self.responder.requests[-1]['formation_input']['sources']
        self.assertEqual([s['slice']['content'] for s in supplied],
                         ['R1-A: a small ordinary scene', 'R1-B: further context read in that same call'])
        record = json.loads(self.c.execute('SELECT data_json FROM mind_memory_candidates').fetchone()[0])
        # Choosing one fragment for the saved text remains legal; the question
        # is whether the other *actually provided* input retains its gate.
        self.assertEqual(record['content'], supplied[0]['slice']['content'])
        self.assertEqual(self.c.execute('SELECT COUNT(*) FROM mind_memory_versions').fetchone()[0], 0)
        pin = MemoryRepository.pin(record)
        return record, pin

    async def test_r1_control_partial_content_can_be_deferred_and_adopted_while_inputs_valid(self):
        app = self.app(fixture.PacketResponder('defer', select=0))
        self.formation.memory.continuation_authority = lambda c, r: True
        async with app.router.lifespan_context(app):
            old, pin = await self._defer_two_current_sources(app)
            calls = self.adapter.calls
            result = app.state.whole_mind_formation_ingress.continue_target(
                MemoryContinuation(pin.subject, pin, 'adopt', (pin,)))
            self.assertEqual(result['phase'], 'accepted', result)
            self.assertEqual(self.adapter.calls, calls + 1)
            self.assertEqual(MemoryRepository(self.c).lifecycle(CandidateId(pin.identity), pin.subject)['status'], 'adopted')
        self.assertEqual(MemoryRepository(self.c).record(pin), old)
        self.assertEqual(self.c.execute('SELECT COUNT(*) FROM mind_memory_versions').fetchone()[0], 1)
        SceneRepository(self.c).audit_recovery_state()

    async def test_r1_later_adoption_must_check_delivered_b_even_when_not_selected_as_memory_text(self):
        app = self.app(fixture.PacketResponder('defer', select=0))
        self.formation.memory.continuation_authority = lambda c, r: True
        async with app.router.lifespan_context(app):
            old, pin = await self._defer_two_current_sources(app)
            # This is AFTER the original formation Scene/reply completed. An
            # earlier invalidation would be caught by its full Scene gate and
            # would miss the separate later-consumer problem under review.
            self.withdraw_record(self.evidence('R1-B: further context read in that same call'))
            calls = self.adapter.calls
            with self.assertRaises(ValueError):
                app.state.whole_mind_formation_ingress.continue_target(
                    MemoryContinuation(pin.subject, pin, 'adopt', (pin,)))
            self.assertEqual(self.adapter.calls, calls, 'Unqualified candidate should not reach provider dispatch')
            repo = MemoryRepository(self.c)
            self.assertEqual(repo.lifecycle(CandidateId(pin.identity), pin.subject)['status'], 'pending')
            self.assertEqual(repo.record(pin), old, 'Restriction must not erase accepted history')
            self.assertEqual(self.c.execute('SELECT COUNT(*) FROM mind_memory_versions').fetchone()[0], 0)

    async def test_r1_occurrence_only_packet_cannot_be_upgraded_by_excluding_reply_from_selected_premises(self):
        app = self.app(fixture.PacketResponder('no_proposal'))
        self.formation.work_authority = lambda c, w: True
        self.formation.review_authority = lambda c, o: True
        async with app.router.lifespan_context(app):
            _, home = await self.send(app, self.body('R1-A: source for a genuinely accepted reply'))
            self.assertEqual(home['data']['turn']['status'], 'completed', home)
            ingress = app.state.whole_mind_formation_ingress
            page = ingress.process_page(self.work(include_reply=True))
            self.assertIsNotNone(page['opportunity'])
            self.responder.choice = 'create'
            self.responder.select = 0
            self.responder.interpretation = 'semantic-content'
            calls = self.adapter.calls
            # A legitimate subject may choose only A for content. But this
            # responder cannot self-authorize a semantic interpretation for a
            # request that also exposed occurrence-only R, just by excluding R.
            with self.assertRaises(ValueError):
                ingress.run(page['opportunity'])
            self.assertEqual(self.adapter.calls, calls + 1, 'The actual response should be rejected at acceptance')
            supplied = self.responder.requests[-1]['formation_input']['sources']
            self.assertEqual([s['slice']['role'] for s in supplied], ['mori', 'silas'])
            self.assertEqual(supplied[1]['source']['kind'], 'accepted_expression')
            self.assertEqual(supplied[1]['source']['use'], 'expression-occurrence')
            self.assertEqual(self.c.execute('SELECT COUNT(*) FROM mind_memory_versions').fetchone()[0], 0)
            self.assertEqual(self.c.execute('SELECT COUNT(*) FROM mind_subjective_commits').fetchone()[0], 0)


class CompleteFormationInputTests(unittest.IsolatedAsyncioTestCase):
    setUp = fixture.FormationRuntimeTests.setUp
    app = fixture.FormationRuntimeTests.app
    body = fixture.FormationRuntimeTests.body
    send = fixture.FormationRuntimeTests.send
    work = fixture.FormationRuntimeTests.work
    evidence = revision.MemoryRevisionTests.evidence
    withdraw_record = revision.MemoryRevisionTests.withdraw

    async def seed(self, app, *contents):
        body=self.body(contents[0])
        for content in contents[1:]:
            body['mori_messages'].extend(self.body(content)['mori_messages'])
        _,reply=await self.send(app,body)
        self.assertEqual(reply['data']['turn']['status'],'completed',reply)

    def saved(self, table='mind_memory_versions'):
        record=json.loads(self.c.execute(f'SELECT data_json FROM {table} ORDER BY id LIMIT 1').fetchone()[0])
        return record,MemoryRepository.pin(record)

    def manifest(self, pin):
        return DependencyRepository(self.c).get(pin)

    def assert_full_capture(self, record, pin, expected):
        manifest=self.manifest(pin)
        self.assertEqual(tuple(i.pin for i in manifest.inputs),expected)
        commit=MemoryRepository(self.c).commit_for_scene(SceneId(uuid.UUID(record['scene'])))
        receipt=CauseRepository(self.c).get(CauseReceiptId.parse(commit['cause']))
        self.assertEqual(set(receipt.roots),set(expected))
        return commit

    async def test_partial_create_restriction_and_new_version_excluding_old_inputs(self):
        class Rebuild(fixture.PacketResponder):
            def respond(inner,wire,limit):
                value=json.loads(super().respond(wire,limit))
                if json.loads(wire)['kind']=='memory_continuation':
                    value['effects'][0]['excluded']=[0,1]
                raw=fixture.canonical(value).encode()
                if len(raw)>min(limit,inner.max_output_bytes): raise ValueError('Test responder bound')
                return raw
        app=self.app(Rebuild())
        self.formation.memory.continuation_authority=lambda c,r:True
        async with app.router.lifespan_context(app):
            await self.seed(app,'selected A','unselected B')
            old,pin=self.saved()
            a,b=(EvidenceVersionPin.of(self.evidence(s)) for s in ('selected A','unselected B'))
            commit=self.assert_full_capture(old,pin,(a,b))
            self.assertEqual(old['content'],'selected A')
            self.assertEqual(commit['output']['effects'][0]['excluded'],[1])
            self.assertFalse(self.manifest(pin).excluded)
            self.responder.choice='no_proposal'
            await self.seed(app,'new C')
            self.withdraw_record(self.evidence('unselected B'))
            self.assertTrue(DependencyRepository(self.c).restrictions(pin))
            ingress=app.state.whole_mind_formation_ingress;calls=self.adapter.calls
            with self.assertRaises(ValueError):
                ingress.continue_target(MemoryContinuation(pin.subject,pin,'revise',(pin,)))
            self.assertEqual(self.adapter.calls,calls)
            c=EvidenceVersionPin.of(self.evidence('new C'))
            result=ingress.continue_target(MemoryContinuation(pin.subject,pin,'revise',(c,)))
            self.assertEqual(result['phase'],'accepted',result)
        repo=MemoryRepository(self.c);new=repo.head(MemoryId(pin.identity));new_pin=repo.pin(new)
        self.assertEqual((new['id'],new['version'],new['content']),(old['id'],2,'new C'))
        self.assertEqual(repo.record(pin),old)
        manifest=self.manifest(new_pin)
        self.assertEqual(manifest.previous,pin)
        self.assertEqual(tuple(i.pin for i in manifest.inputs),(c,))
        self.assertEqual(tuple(i.pin for i in manifest.excluded),(a,b))
        SceneRepository(self.c).audit_recovery_state()

    async def test_continuation_cannot_drop_its_own_unselected_current_input(self):
        app=self.app()
        self.formation.memory.continuation_authority=lambda c,r:True
        async with app.router.lifespan_context(app):
            await self.seed(app,'old A');old,pin=self.saved()
            self.responder.choice='no_proposal'
            await self.seed(app,'new B','additional C')
            b,c=(EvidenceVersionPin.of(self.evidence(s)) for s in ('new B','additional C'))
            ingress=app.state.whole_mind_formation_ingress
            result=ingress.continue_target(MemoryContinuation(pin.subject,pin,'revise',(b,c)))
            self.assertEqual(result['phase'],'accepted',result)
            new=MemoryRepository(self.c).head(MemoryId(pin.identity));new_pin=MemoryRepository.pin(new)
            self.assert_full_capture(new,new_pin,(b,c))
            self.assertEqual(new['content'],'new B')
            self.withdraw_record(self.evidence('additional C'))
            calls=self.adapter.calls
            with self.assertRaises(ValueError):
                ingress.continue_target(MemoryContinuation(pin.subject,new_pin,'revise',(new_pin,)))
            self.assertEqual(self.adapter.calls,calls)
            self.assertEqual(MemoryRepository(self.c).record(pin),old)
        SceneRepository(self.c).audit_recovery_state()

    async def test_expression_owner_in_continuation_cannot_upgrade_when_unselected(self):
        app=self.app(fixture.PacketResponder('no_proposal'))
        tick=[1000];self.budget.clock=lambda:tick[0]
        self.formation.work_authority=lambda c,w:True
        self.formation.review_authority=lambda c,o:True
        self.formation.memory.continuation_authority=lambda c,r:True
        async with app.router.lifespan_context(app):
            await self.seed(app,'fact A')
            ingress=app.state.whole_mind_formation_ingress
            page=ingress.process_page(self.work())
            self.responder.choice='create';self.responder.select=1;self.responder.interpretation='expression-only'
            self.assertEqual(ingress.run(page['opportunity'])['phase'],'accepted')
            old,pin=self.saved()
            self.responder.interpretation='semantic-content'
            # Two background calls cannot reserve two output maxima in one
            # existing window. Advance trusted test time, retaining the same
            # root and all consumption; no cap increase or input trimming.
            tick[0]+=1001
            a=EvidenceVersionPin.of(self.evidence('fact A'));calls=self.adapter.calls
            with self.assertRaisesRegex(ValueError,'input scope cannot upgrade'):
                ingress.continue_target(MemoryContinuation(pin.subject,pin,'revise',(a,pin)))
            self.assertEqual(self.adapter.calls,calls+1)
            self.assertEqual(self.c.execute('SELECT COUNT(*) FROM mind_memory_versions').fetchone()[0],1)
            self.assertEqual(MemoryRepository(self.c).record(pin),old)
        SceneRepository(self.c).audit_recovery_state()

    async def test_unselected_input_restricted_candidate_can_retire_and_restore_history(self):
        app=self.app(fixture.PacketResponder('defer'))
        self.formation.memory.continuation_authority=lambda c,r:True
        async with app.router.lifespan_context(app):
            await self.seed(app,'selected A','unselected B')
            old,pin=self.saved('mind_memory_candidates')
            a,b=(EvidenceVersionPin.of(self.evidence(s)) for s in ('selected A','unselected B'))
            self.assert_full_capture(old,pin,(a,b))
            self.responder.choice='no_proposal';await self.seed(app,'disposal C')
            self.withdraw_record(self.evidence('unselected B'))
            c=EvidenceVersionPin.of(self.evidence('disposal C'))
            result=app.state.whole_mind_formation_ingress.continue_target(
                MemoryContinuation(pin.subject,pin,'retire-deferred',(c,)))
            self.assertEqual(result['phase'],'accepted',result)
            self.assertEqual(MemoryRepository(self.c).lifecycle(CandidateId(pin.identity),pin.subject)['status'],'retired')
            self.assertEqual(MemoryRepository(self.c).record(pin),old)
        from app.db.connection import connect_existing_database
        from app.recovery.service import create_encrypted_backup,restore_encrypted_backup
        from tests.recovery_test_support import configured_age_tools,create_clean_test_checkout,generate_pq_identity
        root=Path(self.tmp.name);_,revision=create_clean_test_checkout(root)
        tools=configured_age_tools();self.assertIsNotNone(tools)
        identity=root/'temporary-identity';recipient=generate_pq_identity(tools.keygen,identity)
        artifact,receipt,target=root/'r1.age',root/'receipt.json',root/'restored.sqlite3'
        backup=create_encrypted_backup(source_database_path=self.path,encrypted_artifact_path=artifact,
            receipt_path=receipt,repository_revision=revision,age_tool=tools.verified,recipients=(recipient,),created_at_ms=1000)
        restored=restore_encrypted_backup(encrypted_artifact_path=artifact,receipt_path=receipt,identity_path=identity,
            target_database_path=target,repository_revision=revision,age_tool=tools.verified)
        self.assertEqual(backup.audit,restored.audit)
        with closing(connect_existing_database(target)) as connection:
            self.assertEqual(MemoryRepository(connection).record(pin),old)
            self.assertEqual(tuple(i.pin for i in DependencyRepository(connection).get(pin).inputs),(a,b))
            self.assertTrue(DependencyRepository(connection).restrictions(pin))
            SceneRepository(connection).audit_recovery_state()


if __name__ == '__main__':
    unittest.main(verbosity=2)
