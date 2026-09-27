from contextlib import closing
import json
import unittest
import uuid
from unittest.mock import patch

from app.db.connection import connect_existing_database
from app.whole_mind.raw_evidence import RawEvidenceId
from app.whole_mind.raw_evidence_repository import RawEvidenceRepository
from app.whole_mind.source_lineage import SourceChangeKind
from app.whole_mind.subjective_commit import SubjectiveCoordinator, DecisionRepository
from app.whole_mind.scene_runtime import SceneComposition
from app.whole_mind.cause_admission import CauseAdmission
from app.whole_mind.cause_repository import CauseRepository
from app.whole_mind.cause_receipt import CauseReceiptId, CauseRevocation, RevocationKind
from app.db.repositories import DEFAULT_SESSION_ID
from tests import test_subjective_commit as f
from tests.asgi import request
from tests.cause_test_support import ControlledCauseAuthority
from tests.source_lineage_test_support import change_for, approval, ControlledSourceChangeAuthority


class SubjectiveFreshnessTests(unittest.IsolatedAsyncioTestCase):
    setUp=f.SubjectiveCommitTests.setUp
    app=f.SubjectiveCommitTests.app
    body=f.SubjectiveCommitTests.body
    send=f.SubjectiveCommitTests.send
    counts=f.SubjectiveCommitTests.counts

    def withdraw(self):
        with closing(connect_existing_database(self.path)) as c:
            identity=RawEvidenceId.from_database(c.execute("SELECT id FROM mind_raw_evidence").fetchone()[0])
            record=RawEvidenceRepository(c).get_by_id(identity)
            change=change_for(record,kind=SourceChangeKind.WITHDRAWAL)
            RawEvidenceRepository(c,source_change_authority=ControlledSourceChangeAuthority(approval(change))).record_source_change(change)
        self.withdrawn=(identity,record.source_lineage_version+1)

    def assert_withdrawn(self):
        # Outside the worker hook: Scene's exception handler must not turn an
        # injection failure into an apparently successful refusal witness.
        self.assertIsNotNone(getattr(self,"withdrawn",None),"Withdrawal hook did not return normally")
        identity,version=self.withdrawn
        history=RawEvidenceRepository(self.c).get_by_id(identity)
        self.assertEqual(history.source_lineage_version,version)
        self.assertEqual(len(history.lineage_restrictions),1)

    async def test_source_change_between_generation_and_acceptance_refuses_entire_group(self):
        original=SubjectiveCoordinator.accept
        def invalidate(coordinator, output):
            self.withdraw()
            return original(coordinator,output)
        app=self.app()
        with patch.object(SubjectiveCoordinator,"accept",invalidate):
            async with app.router.lifespan_context(app): _,result=await self.send(app,self.body())
        self.assert_withdrawn()
        self.assertEqual(result["data"]["turn"]["status"],"failed",result)
        self.assertEqual(self.counts(),(0,0,0))
        self.assertEqual(self.c.execute("SELECT COUNT(*) FROM mind_cause_receipts").fetchone()[0],0)
        self.assertGreater(self.c.execute("SELECT COUNT(*) FROM mind_dependency_obligations").fetchone()[0],0)

    async def test_source_change_after_commit_blocks_final_reply_without_erasing_history(self):
        def hook(phase):
            if phase=="subjective_committed":self.withdraw()
        app=self.app(scene=SceneComposition(enabled=True,phase_hook=hook))
        async with app.router.lifespan_context(app): _,result=await self.send(app,self.body())
        self.assert_withdrawn()
        self.assertEqual(result["data"]["turn"]["status"],"failed",result)
        self.assertEqual(self.counts(),(1,1,0))
        self.assertEqual(DecisionRepository(self.c).audit_recovery_state(),(1,1,0))

    async def test_root_revocation_after_commit_blocks_actual_consumer(self):
        def hook(phase):
            if phase!="subjective_committed":return
            with closing(connect_existing_database(self.path)) as c:
                identity=CauseReceiptId.parse(c.execute("SELECT id FROM mind_cause_receipts").fetchone()[0])
                receipt=CauseRepository(c).get(identity)
                self.assertEqual(len(receipt.roots),1)
                event=CauseRevocation(uuid.uuid4(),receipt.request.target.subject,RevocationKind.ROOT,
                    uuid.uuid4(),"controlled-active","explicit-test-revocation",0,None,receipt.roots[0],None)
                self.assertTrue(CauseAdmission(c,authority=ControlledCauseAuthority(event)).revoke(event.operation).admitted)
        app=self.app(scene=SceneComposition(enabled=True,phase_hook=hook))
        async with app.router.lifespan_context(app): _,result=await self.send(app,self.body())
        self.assertEqual(result["data"]["turn"]["status"],"failed",result)
        self.assertEqual(self.counts(),(1,1,0))
        self.assertEqual(CauseRepository(self.c).audit_recovery_state(),(1,1))
        self.assertEqual(DecisionRepository(self.c).audit_recovery_state(),(1,1,0))

    async def test_corrupt_accepted_material_blocks_retry_without_generate(self):
        def hook(phase):
            if phase=="subjective_committed":raise RuntimeError("accepted before reply")
        scene=SceneComposition(enabled=True,phase_hook=hook)
        app=self.app(scene=scene);body=self.body()
        async with app.router.lifespan_context(app):
            _,first=await self.send(app,body)
            self.assertEqual(first["data"]["turn"]["status"],"failed")
            # Deliberately corrupt ONLY this disposable DB, bypassing immutability
            # to model incomplete storage. Neither a missing reader nor corruption
            # is proof of absence; no new generation is allowed.
            self.c.execute("DROP TRIGGER mind_subjective_commits_no_update")
            row=self.c.execute("SELECT data_json FROM mind_subjective_commits").fetchone()
            value=json.loads(row[0]);value["output"]["reply"]=[]
            self.c.execute("UPDATE mind_subjective_commits SET data_json=?",(json.dumps(value),))
            scene.phase_hook=lambda phase:None
            status,result=await request(app,"POST",f"/api/sessions/{DEFAULT_SESSION_ID}/turns/{body['client_turn_id']}/retry",
                {"expected_attempt_no":1})
            self.assertEqual(status,409,result)
        self.assertEqual(self.adapter.calls,1)
        self.assertEqual(self.counts(),(1,1,0))
        with self.assertRaises(ValueError):DecisionRepository(self.c).audit_recovery_state()
