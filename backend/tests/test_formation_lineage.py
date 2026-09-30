"""G2 uses real Home sources, Material/Dependency/Cause owners and migrated SQLite."""
from dataclasses import replace
import unittest
import uuid

from app.db.repositories import MessageRepository
from app.whole_mind.dependency import (DependencyInput, ReplyExpressionPin, InputManifest,
    FORMATION_DEPENDENCY, DependencyError)
from app.whole_mind.dependency_gate import DependencyGate
from app.whole_mind.dependency_repository import DependencyRepository
from app.whole_mind.formation_material import FormationMaterialOwner
from app.whole_mind.formation_lineage import FORMATION_CAUSE
from app.whole_mind.cause_admission import CauseAdmission, CauseReceiptGate
from app.whole_mind.cause_receipt import CauseRequest, CauseRevocation, RevocationKind, CauseUseRequirement
from app.whole_mind.cause_repository import CauseRepository
from app.whole_mind.raw_evidence import RawEvidenceId
from app.whole_mind.raw_evidence_repository import RawEvidenceRepository
from app.whole_mind.source_lineage import EvidenceVersionPin, EvidenceUsePurpose as Purpose
from app.whole_mind.identity import CANONICAL_SILAS_SUBJECT_ID as SUBJECT
from tests.cause_test_support import ControlledCauseAuthority
from tests import test_reply_source as source
from tests import test_scene_dispatch as scene
from tests import test_memory_core as memory


class FormationLineageTests(unittest.IsolatedAsyncioTestCase):
    setUp = source.ReplySourceTests.setUp
    body = source.ReplySourceTests.body
    send = source.ReplySourceTests.send
    app = source.ReplySourceTests.app
    latest = source.ReplySourceTests.latest
    accepted = source.ReplySourceTests.accepted
    reader = source.ReplySourceTests.reader

    async def inputs(self, *, legacy=False, semantic=True):
        if legacy:
            app = scene.SceneDispatchTests.app(self, mode='off')
            async with app.router.lifespan_context(app):
                _, result = await self.send(app,self.body('legacy accepted expression'))
            self.assertEqual(result['data']['turn']['status'],'completed')
            row = self.latest()
        else:
            row = await self.accepted()
        reader = self.reader(row,'semantic-reuse' if semantic else 'historical-expression')
        identity, = reader.capture(reader.scope)
        pin = ReplyExpressionPin(uuid.UUID(identity),SUBJECT,'semantic-reuse' if semantic else 'expression-occurrence')
        raw = self.c.execute('SELECT id FROM mind_raw_evidence ORDER BY id LIMIT 1').fetchone()
        evidence = EvidenceVersionPin.of(RawEvidenceRepository(self.c).get_by_id(RawEvidenceId.from_database(raw[0]))) if raw else None
        return reader,pin,evidence

    def material(self, reader, inputs, interpretation='semantic-content', *, work=None, configuration='controlled-byte-config-v1'):
        owner = FormationMaterialOwner(self.c,subject=SUBJECT,work=work or str(uuid.uuid4()),configuration=configuration,
            inputs=inputs,interpretation=interpretation,authorize=lambda c,m,w: True,clock=lambda: 1001,
            enabled=True,reply_authority=reader.permits_pin)
        result = owner.gate.capture_and_commit('formation-material',owner.operation)
        return owner,result

    def cause(self, owner, reader, *, profile=FORMATION_CAUSE):
        purpose = Purpose.CAUSAL_HISTORY if owner.manifest.interpretation=='expression-only' else Purpose.SEMANTIC_CONTENT
        req = CauseRequest(uuid.uuid4(),owner.pin,owner.manifest.digest,purpose,uuid.uuid4(),
                           'controlled-byte-config-v1',profile=profile)
        auth = ControlledCauseAuthority(req)
        service = CauseAdmission(self.c,owners={'formation-material':owner},authority=auth,
                                 formation=True,reply_authority=reader.permits_pin)
        result = service.admit(req.operation)
        return result,service,auth

    async def test_a_reply_material_descendant_keeps_one_independent_root(self):
        reader,reply,a = await self.inputs()
        owner,result = self.material(reader,(DependencyInput(a,Purpose.SEMANTIC_CONTENT),DependencyInput(reply,Purpose.SEMANTIC_CONTENT)))
        self.assertTrue(result.allowed,result)
        receipt,_,_ = self.cause(owner,reader)
        self.assertTrue(receipt.admitted,receipt)
        self.assertEqual(receipt.receipt.roots,(a,))
        self.assertEqual(len(receipt.receipt.anchors),1)
        self.assertEqual(CauseRepository(self.c).get(receipt.receipt.id),receipt.receipt)
        child,result = self.material(reader,(DependencyInput(owner.pin,Purpose.SEMANTIC_CONTENT),DependencyInput(a,Purpose.SEMANTIC_CONTENT)))
        self.assertTrue(result.allowed,result)
        inherited,_,_ = self.cause(child,reader)
        self.assertTrue(inherited.admitted,inherited)
        self.assertEqual(inherited.receipt.roots,(a,))
        self.assertEqual(inherited.receipt.anchors,receipt.receipt.anchors)
        DependencyRepository(self.c).audit_recovery_state()
        print('G2_A_TO_REPLY_TO_MATERIAL_TO_DESCENDANT_ONE_ROOT',flush=True)

    async def test_unknown_legacy_expression_has_anchor_not_fake_root_or_commit(self):
        reader,reply,a = await self.inputs(legacy=True,semantic=False)
        self.assertIsNone(a)
        owner,result = self.material(reader,(DependencyInput(reply,Purpose.CAUSAL_HISTORY),),'expression-only')
        self.assertTrue(result.allowed,result)
        receipt,_,_ = self.cause(owner,reader)
        self.assertTrue(receipt.admitted,receipt)
        self.assertEqual(receipt.receipt.roots,())
        self.assertEqual(receipt.receipt.anchors[0]['producer'],'unknown')
        self.assertEqual(CauseRepository(self.c).get(receipt.receipt.id),receipt.receipt)
        self.assertEqual(self.c.execute('SELECT COUNT(*) FROM mind_raw_evidence').fetchone()[0],0)
        self.assertEqual(self.c.execute('SELECT COUNT(*) FROM mind_subjective_commits').fetchone()[0],0)
        semantic_reader = self.reader(self.latest(),'semantic-reuse')
        denied,result = self.material(semantic_reader,(DependencyInput(replace(reply,use='semantic-reuse'),Purpose.SEMANTIC_CONTENT),))
        self.assertFalse(result.allowed)
        self.assertIsNone(denied.repository.read(denied.pin))

    async def test_downstream_relabel_profile_change_or_legacy_gate_cannot_upgrade(self):
        reader,reply,_ = await self.inputs(legacy=True,semantic=False)
        owner,result = self.material(reader,(DependencyInput(reply,Purpose.CAUSAL_HISTORY),),'expression-only')
        self.assertTrue(result.allowed,result)
        _,result = self.material(reader,(DependencyInput(owner.pin,Purpose.SEMANTIC_CONTENT),))
        self.assertFalse(result.allowed)
        with self.assertRaises(DependencyError): DependencyInput(reply,Purpose.EVIDENTIAL_SUPPORT)
        with self.assertRaises(DependencyError): replace(owner.manifest,interpretation='semantic-content')
        with self.assertRaises(DependencyError): replace(owner.manifest,profile='whole-mind-dependency-v1',interpretation=None)
        old = DependencyGate(self.c,owners={'formation-material':owner})
        self.assertFalse(old.check(owner.operation,owner.pin).allowed)
        receipt,_,_ = self.cause(owner,reader,profile='whole-mind-cause-receipt-v1')
        self.assertFalse(receipt.admitted)

    async def test_current_source_change_denies_semantic_but_preserves_occurrence_history(self):
        reader,reply,a = await self.inputs()
        owner,result = self.material(reader,(DependencyInput(reply,Purpose.SEMANTIC_CONTENT),))
        self.assertTrue(result.allowed,result)
        receipt,_,_ = self.cause(owner,reader)
        self.assertTrue(receipt.admitted,receipt)
        self.assertTrue(owner.gate.check(owner.operation,owner.pin).allowed)
        MessageRepository(self.c).soft_delete(a.source_ref.to_database())
        self.assertFalse(owner.gate.check(owner.operation,owner.pin).allowed)
        self.assertEqual(CauseRepository(self.c).get(receipt.receipt.id),receipt.receipt)
        historical = self.reader(self.latest())
        expression,result = self.material(historical,(DependencyInput(replace(reply,use='expression-occurrence'),Purpose.CAUSAL_HISTORY),),'expression-only')
        self.assertTrue(result.allowed,result)
        retained,_,_ = self.cause(expression,historical)
        self.assertTrue(retained.admitted,retained)
        self.assertEqual(retained.receipt.roots,())
        self.assertEqual(len(retained.receipt.anchors[0]['known_roots']),1)

    async def test_current_root_revocation_and_missing_grant_rechecked_not_cached(self):
        reader,reply,a = await self.inputs()
        owner,result = self.material(reader,(DependencyInput(reply,Purpose.SEMANTIC_CONTENT),))
        self.assertTrue(result.allowed,result)
        issued,service,auth = self.cause(owner,reader)
        self.assertTrue(issued.admitted,issued)
        receipt = issued.receipt
        owner.cause_requirement = lambda operation,pin: CauseUseRequirement(receipt.id,1,receipt.request.purpose)
        owner.gate.cause_gate = CauseReceiptGate()
        self.assertTrue(owner.gate.check(owner.operation,owner.pin).allowed)
        request = CauseRevocation(uuid.uuid4(),SUBJECT,RevocationKind.ROOT,uuid.uuid4(),
                                  'controlled-byte-config-v1','review',0,root=a)
        auth.requests[request.operation] = request
        self.assertTrue(service.revoke(request.operation).admitted)
        self.assertFalse(owner.gate.check(owner.operation,owner.pin).allowed)
        self.assertEqual(CauseRepository(self.c).get(receipt.id),receipt)
        reader.guard = lambda c,s: False
        self.assertFalse(owner.gate.check(owner.operation,owner.pin).allowed)

    async def test_config_replay_and_missing_edge_fail_closed(self):
        reader,reply,_ = await self.inputs()
        inputs = (DependencyInput(reply,Purpose.SEMANTIC_CONTENT),)
        owner,result = self.material(reader,inputs,work='same-stable-work')
        self.assertTrue(result.allowed,result)
        replay,result = self.material(reader,inputs,work=owner.work)
        self.assertTrue(result.allowed,result)
        self.assertEqual(replay.pin,owner.pin)
        _,result = self.material(reader,inputs,work=owner.work,configuration='changed-config')
        self.assertFalse(result.allowed)
        self.c.execute('DROP TRIGGER mind_dependency_edges_no_delete')
        self.c.execute('DELETE FROM mind_dependency_edges WHERE manifest_id=?',(str(owner.operation),))
        self.assertFalse(owner.gate.check(owner.operation,owner.pin).allowed)
        with self.assertRaises(DependencyError): owner.repository.read(owner.pin)
