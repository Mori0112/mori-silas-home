import asyncio
from contextlib import closing
from dataclasses import replace
import json
from threading import Event
import unittest
import uuid
from unittest.mock import patch

from app.db.connection import connect_existing_database
from app.whole_mind import memory
from app.whole_mind.memory_runtime import MemoryCoordinator, ControlledMemoryAdapter
from app.whole_mind.memory_repository import MemoryRepository
from app.whole_mind.memory_input import MemoryContinuation, MemoryInputReader
from app.whole_mind.identity import CANONICAL_SILAS_SUBJECT_ID as SUBJECT, SubjectId
from app.whole_mind.budget import canonical as wire_canonical
from app.whole_mind.budget_dispatch import FrozenRequest
from app.whole_mind.scene import SceneError
from app.whole_mind.scene_repository import SceneRepository
from app.whole_mind.cause_admission import CauseAdmission
from app.whole_mind.cause_repository import CauseRepository
from app.whole_mind.cause_receipt import CauseReceiptId, CauseRevocation, RevocationKind
from app.whole_mind.raw_evidence import RawEvidenceId
from app.whole_mind.raw_evidence_repository import RawEvidenceRepository
from app.whole_mind.source_lineage import EvidenceVersionPin
from tests import test_memory_core as fixture
from tests import test_subjective_freshness as freshness
from tests.cause_test_support import ControlledCauseAuthority


class MemoryBoundaryTests(unittest.IsolatedAsyncioTestCase):
    setUp = fixture.MemoryCoreTests.setUp
    app = fixture.MemoryCoreTests.app
    body = fixture.MemoryCoreTests.body
    send = fixture.MemoryCoreTests.send
    withdraw = freshness.SubjectiveFreshnessTests.withdraw
    assert_withdrawn = freshness.SubjectiveFreshnessTests.assert_withdrawn

    async def deferred(self, app):
        _, response = await self.send(app,self.body())
        self.assertEqual(response['data']['turn']['status'],'completed',response)
        repo = MemoryRepository(self.c)
        cid = memory.CandidateId(uuid.UUID(self.c.execute('SELECT id FROM mind_memory_candidates').fetchone()[0]))
        pin = repo.pin(repo.candidate(cid,SUBJECT))
        proposal = MemoryContinuation(SUBJECT,pin,'adopt',(pin,))
        self.memory.continuation_authority = lambda c,r:r==proposal
        value = fixture.output('adopt')
        value['effects'][0].update(target=cid.encode(),expected=1)
        self.adapter.output = wire_canonical(value).encode()
        return proposal

    def counts(self):
        return tuple(self.c.execute('SELECT COUNT(*) FROM '+t).fetchone()[0] for t in (
            'mind_scene_events','mind_budget_events','mind_subjective_commits','mind_memory_versions','mind_memory_candidate_events'))

    async def test_cross_subject_unissued_and_missing_reader_rejected_without_new_effect(self):
        app = self.app(fixture.output('defer','operation'))
        async with app.router.lifespan_context(app):
            proposal = await self.deferred(app)
            before = self.counts()
            self.memory.continuation_authority = lambda c,r:False
            with self.assertRaises(SceneError):
                await asyncio.to_thread(app.state.whole_mind_memory_ingress.run,proposal)
            self.assertEqual(self.counts(),before)
            foreign = SubjectId(uuid.uuid4())
            forged = replace(proposal,subject=foreign,target=replace(proposal.target,subject=foreign),
                             sources=(replace(proposal.target,subject=foreign),))
            self.memory.continuation_authority = lambda c,r:True
            with self.assertRaises(SceneError):
                await asyncio.to_thread(app.state.whole_mind_memory_ingress.run,forged)
            self.assertEqual(self.counts(),before)
            # It is a required real reader, not an optional empty lookup.
            with patch.object(MemoryInputReader,'read',side_effect=SceneError('required reader unavailable')):
                with self.assertRaises(SceneError):
                    await asyncio.to_thread(app.state.whole_mind_memory_ingress.run,proposal)
            self.assertEqual(self.adapter.calls,1)
            self.assertEqual(self.c.execute('SELECT COUNT(*) FROM mind_memory_versions').fetchone()[0],0)

    async def test_same_candidate_competition_and_real_chat_nonchat_claim(self):
        entered, release = Event(), Event()
        app = self.app(fixture.output('defer','operation'))
        async with app.router.lifespan_context(app):
            proposal = await self.deferred(app)
            original = self.adapter.dispatch
            def hold(request):
                entered.set()
                if not release.wait(15):
                    raise AssertionError('controlled barrier timeout')
                return original(request)
            self.adapter.dispatch = hold
            winner = asyncio.create_task(asyncio.to_thread(app.state.whole_mind_memory_ingress.run,proposal))
            try:
                self.assertTrue(await asyncio.to_thread(entered.wait,10))
                with self.assertRaises(SceneError):
                    await asyncio.to_thread(app.state.whole_mind_memory_ingress.run,proposal)
                _, chat = await self.send(app,self.body('competing chat'))
                self.assertNotEqual(chat['data']['turn']['status'],'completed')
            finally:
                release.set()
                result = await asyncio.wait_for(winner,15)
            self.assertEqual(result['phase'],'accepted')
        self.assertEqual(self.adapter.calls,2)
        self.assertEqual(self.c.execute('SELECT COUNT(*) FROM mind_memory_versions').fetchone()[0],1)
        self.assertEqual(self.c.execute("SELECT COUNT(*) FROM mind_memory_candidate_events WHERE status='adopted'").fetchone()[0],1)

    async def test_input_payload_mutation_denies_before_reserve_and_dispatch(self):
        app = self.app(fixture.output('defer','operation'))
        async with app.router.lifespan_context(app):
            proposal = await self.deferred(app)
            original = self.adapter.prepare
            def mutate(*args):
                frozen = original(*args)
                body = json.loads(frozen.wire)
                body['memory_input']['owner_inputs'][0]['record']['content']='changed after authorized read'
                return FrozenRequest(wire_canonical(body).encode())
            self.adapter.prepare = mutate
            before = self.c.execute("SELECT COUNT(*) FROM mind_budget_heads WHERE json_extract(data_json,'$.kind')='reservation'").fetchone()[0]
            with self.assertRaises(ValueError):
                await asyncio.to_thread(app.state.whole_mind_memory_ingress.run,proposal)
            after = self.c.execute("SELECT COUNT(*) FROM mind_budget_heads WHERE json_extract(data_json,'$.kind')='reservation'").fetchone()[0]
            self.assertEqual(before,after)
            self.assertEqual(self.adapter.calls,1)

    async def test_source_change_at_final_acceptance_refuses_and_keeps_consumption(self):
        original = MemoryCoordinator.accept
        def invalidate(coordinator, output):
            self.withdraw()
            return original(coordinator,output)
        app = self.app()
        with patch.object(MemoryCoordinator,'accept',invalidate):
            async with app.router.lifespan_context(app):
                _, response = await self.send(app,self.body())
        self.assert_withdrawn()
        self.assertEqual(response['data']['turn']['status'],'failed',response)
        self.assertEqual(MemoryRepository(self.c).audit_recovery_state(),(0,0,0,0,0,0))
        states = [json.loads(r[0]) for r in self.c.execute("SELECT data_json FROM mind_budget_heads WHERE json_extract(data_json,'$.kind')='reservation'")]
        self.assertEqual(states[0]['state'],'settled')
        self.assertGreater(self.c.execute('SELECT COUNT(*) FROM mind_dependency_obligations').fetchone()[0],0)

    async def test_source_change_after_memory_commit_blocks_reply_keeps_history(self):
        def hook(phase):
            if phase=='subjective_committed': self.withdraw()
        app = self.app(hook=hook)
        async with app.router.lifespan_context(app):
            _, response = await self.send(app,self.body())
        self.assert_withdrawn()
        self.assertEqual(response['data']['turn']['status'],'failed',response)
        self.assertEqual(MemoryRepository(self.c).audit_recovery_state(),(1,1,0,0,0,0))

    async def test_receipt_revocation_of_candidate_refuses_actual_adoption(self):
        app = self.app(fixture.output('defer','operation'))
        async with app.router.lifespan_context(app):
            proposal = await self.deferred(app)
            with closing(connect_existing_database(self.path)) as c:
                rid = CauseReceiptId.parse(c.execute('SELECT id FROM mind_cause_receipts').fetchone()[0])
                receipt = CauseRepository(c).get(rid)
                command = CauseRevocation(uuid.uuid4(),SUBJECT,RevocationKind.RECEIPT,uuid.uuid4(),
                    'controlled-active','explicit-current-receipt-refusal',0,rid,None,None)
                self.assertTrue(CauseAdmission(c,authority=ControlledCauseAuthority(command)).revoke(command.operation).admitted)
            with self.assertRaises(ValueError):
                await asyncio.to_thread(app.state.whole_mind_memory_ingress.run,proposal)
        self.assertEqual(self.adapter.calls,1)
        self.assertEqual(MemoryRepository(self.c).audit_recovery_state(),(0,0,1,1,1,1))

    async def test_independent_reply_survives_known_atomic_denial_but_confirmation_does_not(self):
        for operation,basis in (('create','independent'),('create','memory'),('defer','operation')):
            with self.subTest(operation=operation,basis=basis):
                app = self.app(fixture.output(operation,basis))
                with patch.object(MemoryCoordinator,'write',side_effect=SceneError('known rolled-back group refusal')):
                    async with app.router.lifespan_context(app):
                        _, result = await self.send(app,self.body())
                self.assertEqual(result['data']['turn']['status'],'completed' if basis=='independent' else 'failed',result)
        self.assertEqual(MemoryRepository(self.c).audit_recovery_state(),(0,0,0,0,0,0))

    async def test_off_shadow_blocked_do_not_grant_memory_or_continuation(self):
        for mode,ready in (('off',True),('shadow',True),('active',False)):
            app = self.app(mode=mode,accepted=ready)
            async with app.router.lifespan_context(app):
                await self.send(app,self.body())
                with self.assertRaises(ValueError): app.state.whole_mind_memory_ingress.list_pending()
        self.assertEqual(self.c.execute('SELECT COUNT(*) FROM mind_memory_versions').fetchone()[0],0)
        self.assertEqual(self.c.execute('SELECT COUNT(*) FROM mind_memory_candidates').fetchone()[0],0)

    async def test_unissued_slot_and_changed_history_replay_are_not_read_authority(self):
        app = self.app(fixture.output('defer','operation'))
        async with app.router.lifespan_context(app):
            proposal = await self.deferred(app)
            read = MemoryInputReader.read
            def forged(reader,grant,slots,**kwargs):
                for permission,items,operation in (
                    (replace(grant,fence=True),slots,'exact_memory_input_read'),
                    (grant,(replace(slots[0],material='changed'),),'exact_memory_input_read'),
                    (grant,slots,'recall')):
                    with self.assertRaises(SceneError): read(reader,permission,items,operation=operation)
                return read(reader,grant,slots,**kwargs)
            with patch.object(MemoryInputReader,'read',forged):
                result = await asyncio.to_thread(app.state.whole_mind_memory_ingress.run,proposal)
            self.assertEqual(result['phase'],'accepted')
            evidence = RawEvidenceRepository(self.c).get_by_id(RawEvidenceId.from_database(
                self.c.execute('SELECT id FROM mind_raw_evidence').fetchone()[0]))
            changed = replace(proposal,sources=proposal.sources+(EvidenceVersionPin.of(evidence),))
            self.memory.continuation_authority = lambda c,r:True
            before = self.counts()
            with self.assertRaises(SceneError):
                await asyncio.to_thread(app.state.whole_mind_memory_ingress.run,changed)
            self.assertEqual(before,self.counts())

    async def test_aggregate_owner_material_exceeds_original_budget_without_dispatch(self):
        value = fixture.output('defer','operation')
        value['effects'][0]['content'] = '雨🙂\\"'*6
        app = self.app(value)
        tick = [1000]; self.budget.clock = lambda:tick[0]
        async with app.router.lifespan_context(app):
            for n in range(16):
                tick[0] += 1001
                _, response = await self.send(app,self.body('独立来源🙂'+str(n)))
                self.assertEqual(response['data']['turn']['status'],'completed',response)
            pins, cursor = app.state.whole_mind_memory_ingress.list_pending()
            self.assertIsNone(cursor)
            proposal = MemoryContinuation(SUBJECT,pins[0],'adopt',pins)
            self.memory.continuation_authority = lambda c,r:r==proposal
            value = fixture.output('adopt'); value['effects'][0].update(target=str(pins[0].identity),expected=1)
            self.adapter.output = wire_canonical(value).encode()
            calls = self.adapter.calls
            reservations = self.c.execute("SELECT COUNT(*) FROM mind_budget_heads WHERE json_extract(data_json,'$.kind')='reservation'").fetchone()[0]
            with self.assertRaisesRegex(ValueError,'Aggregate request limit|Budget exhausted'):
                await asyncio.to_thread(app.state.whole_mind_memory_ingress.run,proposal)
            self.assertEqual(self.adapter.calls,calls)
            self.assertEqual(self.c.execute("SELECT COUNT(*) FROM mind_budget_heads WHERE json_extract(data_json,'$.kind')='reservation'").fetchone()[0],reservations)
            self.assertEqual(self.c.execute('SELECT COUNT(*) FROM mind_memory_versions').fetchone()[0],0)

    async def test_failed_retire_preserves_candidate_and_cannot_confirm_disposal(self):
        app = self.app(fixture.output('defer','operation'))
        async with app.router.lifespan_context(app):
            proposal = await self.deferred(app)
            evidence = RawEvidenceRepository(self.c).get_by_id(RawEvidenceId.from_database(
                self.c.execute('SELECT id FROM mind_raw_evidence').fetchone()[0]))
            proposal = replace(proposal,operation='retire-deferred',sources=(EvidenceVersionPin.of(evidence),))
            self.memory.continuation_authority = lambda c,r:r==proposal
            value = fixture.output('retire-deferred','operation')
            value['effects'][0].update(target=str(proposal.target.identity),expected=1,content=None)
            self.adapter.output = wire_canonical(value).encode()
            with patch.object(MemoryCoordinator,'write',side_effect=SceneError('controlled disposal rejection')):
                with self.assertRaises(SceneError):
                    await asyncio.to_thread(app.state.whole_mind_memory_ingress.run,proposal)
        repo = MemoryRepository(self.c)
        self.assertEqual(repo.lifecycle(memory.CandidateId(proposal.target.identity),SUBJECT)['status'],'pending')
        self.assertEqual(repo.audit_recovery_state(),(0,0,1,1,1,1))
