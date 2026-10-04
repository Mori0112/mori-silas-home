"""Current disclosure strict owner readback, closed v13 and real local age."""
import json
from pathlib import Path
from contextlib import closing
import unittest

from app.db.connection import connect_existing_database
from app.whole_mind.recent_audit import RecentAudit
from app.whole_mind.context_check_audit import ContextCheckAudit
from app.whole_mind.recent_disclosure import DisclosureRepository,DisclosureChange
from app.whole_mind.identity import CANONICAL_SILAS_SUBJECT_ID
from app.recovery.audit import audit_database,RecoveryAuditError
from app.recovery.service import create_encrypted_backup,restore_encrypted_backup
from app.recovery.contracts import PrivateRecoveryManifest,RecoveryContractError,canonical_json_bytes
from tests.recovery_test_support import create_clean_test_checkout,configured_age_tools,generate_pq_identity
from tests import test_context_search as fixture


class ContextFinalRecoveryTests(unittest.IsolatedAsyncioTestCase):
    setUp=fixture.ContextSearchTests.setUp
    body=fixture.ContextSearchTests.body
    send=fixture.ContextSearchTests.send
    seed=fixture.ContextSearchTests.seed
    app=fixture.ContextSearchTests.app
    execute=fixture.ContextSearchTests.execute

    async def test_real_pending_owner_accepted_but_orphan_fails_all_readers(self):
        from tests import test_scene_dispatch as legacy
        app=legacy.SceneDispatchTests.app(self)
        async with app.router.lifespan_context(app):
            _,result=await self.send(app,self.body('真实待核验旧producer'))
        self.assertEqual(result['data']['turn']['status'],'completed',result)
        target=result['data']['silas_messages'][0]['id']
        self.assertEqual([r[0] for r in self.c.execute('SELECT target FROM mind_recent_pending_coverage')],[target])
        _,revision=create_clean_test_checkout(Path(self.tmp.name))
        before=RecentAudit(self.c).audit_recovery_state()
        audit_database(self.path,repository_revision=revision)
        import uuid
        self.c.execute('INSERT INTO mind_recent_pending_coverage VALUES(?)',(str(uuid.uuid4()),))
        for name,error,read in (
            ('owner',ValueError,lambda:RecentAudit(self.c).audit_recovery_state()),
            ('full',RecoveryAuditError,lambda:audit_database(self.path,repository_revision=revision))):
            with self.subTest(reader=name):
                with self.assertRaises(error):read()
        self.assertEqual(before['whole_mind_recent_pending_coverage'],1)
        self.assertEqual(self.c.execute('SELECT count(*) FROM mind_recent_pending_coverage').fetchone()[0],2)

    async def history(self):
        await self.seed()
        _,result=await self.execute(self.app(),'读回真实G0/S0/G1')
        self.assertEqual(result['data']['turn']['status'],'completed',result)
        return result['data']

    async def test_independent_recent_owner_readback_and_corruption(self):
        value=await self.history()
        before=RecentAudit(self.c).audit_recovery_state()
        self.assertEqual(before['whole_mind_recent_owner_coverage'],1)
        root=value['mori_messages'][0]['id']
        import uuid
        change=DisclosureChange(str(uuid.uuid4()),CANONICAL_SILAS_SUBJECT_ID.to_database(),root,0)
        DisclosureRepository(self.c,lambda c,r:r==change).restrict(change)
        # Pending propagation is legitimate, never an audit-generated grant.
        counts=RecentAudit(self.c).audit_recovery_state()
        self.assertEqual(counts['whole_mind_recent_restrictions'],1)
        self.assertEqual(counts['whole_mind_recent_closed'],0)
        ContextCheckAudit(self.c).audit_recovery_state()
        self.c.execute('BEGIN')
        try:
            self.c.execute('DROP TRIGGER recent_edges_no_delete')
            self.c.execute('DELETE FROM mind_recent_edges WHERE ordinal=0')
            with self.assertRaises(ValueError):RecentAudit(self.c).audit_recovery_state()
        finally:self.c.rollback()
        self.assertEqual(RecentAudit(self.c).audit_recovery_state(),counts)

    async def test_real_encrypted_g1_restore_strict_v13_quarantine(self):
        await self.history()
        root=Path(self.tmp.name);_,revision=create_clean_test_checkout(root)
        audited=audit_database(self.path,repository_revision=revision)
        tools=configured_age_tools();self.assertIsNotNone(tools)
        key=root/'fixture-key';recipient=generate_pq_identity(tools.keygen,key)
        artifact=root/'context.age';receipt=root/'receipt.json'
        backup=create_encrypted_backup(source_database_path=self.path,encrypted_artifact_path=artifact,
            receipt_path=receipt,repository_revision=revision,age_tool=tools.verified,recipients=(recipient,),created_at_ms=1000)
        restored_path=root/'restored.sqlite3'
        restored=restore_encrypted_backup(encrypted_artifact_path=artifact,receipt_path=receipt,identity_path=key,
            target_database_path=restored_path,repository_revision=revision,age_tool=tools.verified)
        self.assertEqual(backup.audit,restored.audit)
        with closing(connect_existing_database(restored_path)) as c:
            self.assertEqual(RecentAudit(c).audit_recovery_state(),RecentAudit(self.c).audit_recovery_state())
            self.assertEqual(ContextCheckAudit(c).audit_recovery_state(),ContextCheckAudit(self.c).audit_recovery_state())
        import uuid
        manifest=PrivateRecoveryManifest.create(backup_id=str(uuid.uuid4()),created_at_ms=1000,
            repository_revision=revision.revision,database_size_bytes=self.path.stat().st_size,database_sha256='a'*64,
            migrations=audited.migrations,recovery_counts=audited.counts)
        for invalid in ('old-v12','missing-reader'):
            obj=manifest.as_value()
            if invalid=='old-v12':obj['contract_version']='mori-silas-home-private-recovery-manifest-v12'
            else:del obj['recovery_set']['counts']['whole_mind_recent_walk']
            with self.assertRaises(RecoveryContractError):PrivateRecoveryManifest.parse(canonical_json_bytes(obj))
        self.path=restored_path
        _,result=await self.execute(self.app(),'旧备份不得复活派发')
        self.assertNotEqual(result['data']['turn']['status'],'completed')
        self.assertEqual(self.adapter.calls,0)
        print('V13_REAL_AGE='+json.dumps(audited.counts),flush=True)
