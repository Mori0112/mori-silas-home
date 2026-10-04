from contextlib import closing
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import unittest
import uuid
import traceback
from unittest.mock import patch

from app.db.connection import connect_existing_database
from app.db.migrator import MIGRATIONS_DIR, initialize_database, upgrade_database, MigrationError
from app.recovery.audit import audit_database, RecoveryAuditError
from app.recovery.contracts import PrivateRecoveryManifest, RecoveryContractError, canonical_json_bytes
from app.recovery.service import create_encrypted_backup, restore_encrypted_backup
from app.whole_mind.subjective_commit import DecisionRepository, validate_output
from app.whole_mind.scene import canonical, digest
from app.whole_mind.budget_repository import BudgetRepository
from app.whole_mind.scene_runtime import SceneExecution
from tests import test_subjective_commit as f
from tests.test_budget_dispatch import policy
from tests.recovery_test_support import configured_age_tools, create_clean_test_checkout, generate_pq_identity
from tests.asgi import request
from app.db.repositories import DEFAULT_SESSION_ID


class SubjectiveRecoveryTests(unittest.IsolatedAsyncioTestCase):
    setUp=f.SubjectiveCommitTests.setUp
    app=f.SubjectiveCommitTests.app
    body=f.SubjectiveCommitTests.body
    send=f.SubjectiveCommitTests.send
    counts=f.SubjectiveCommitTests.counts

    async def test_max_supported_output_real_encryption_restore_startup_and_owner_readback(self):
        value=f.output()
        value["effects"][0]["choice"]="x"*4096
        value["effects"][0]["reason"]="r"*4096
        value["reply"][0]["content"]="x"
        value["reply"][0]["content"] += "x"*(65536-len(canonical(value).encode()))
        self.assertEqual(len(canonical(value).encode()),65536)
        validate_output(value)
        too_large=json.loads(json.dumps(value));too_large["reply"][0]["content"]+="x"
        with self.assertRaises(ValueError):validate_output(too_large)
        rules=policy(output_limit=65536,request_limit=100000,chain_cap=(4,100000,300000),home_cap=(8,1000000,1000000))
        app=self.app(data=value,rules=rules)
        failures=[]; original_suspend=SceneExecution.suspend
        def capture_failure(execution, reason):
            failures.append(traceback.format_exc())
            return original_suspend(execution, reason)
        with patch.object(SceneExecution,"suspend",capture_failure):
            async with app.router.lifespan_context(app):
                _,result=await self.send(app,self.body())
                self.assertEqual(result["data"]["turn"]["status"],"completed",failures)
                message=result["data"]["silas_messages"][0]
                status,recalled=await request(app,"POST",f"/api/sessions/{DEFAULT_SESSION_ID}/messages/{message['id']}/recall",
                    {"expected_version":message["version"]})
                self.assertEqual(status,200,recalled)
                self.assertTrue(recalled["data"]["changed"])
        self.assertEqual(DecisionRepository(self.c).audit_recovery_state(),(1,1,1))
        tools=configured_age_tools();self.assertIsNotNone(tools,"Existing pinned age is required")
        root=Path(self.tmp.name);_,revision=create_clean_test_checkout(root)
        identity=root/"test-identity";recipient=generate_pq_identity(tools.keygen,identity)
        artifact=root/"subjective.age";receipt=root/"receipt.json";target=root/"restored.sqlite3"
        backup=create_encrypted_backup(source_database_path=self.path,encrypted_artifact_path=artifact,
            receipt_path=receipt,repository_revision=revision,age_tool=tools.verified,recipients=(recipient,),created_at_ms=1000)
        restored=restore_encrypted_backup(encrypted_artifact_path=artifact,receipt_path=receipt,identity_path=identity,
            target_database_path=target,repository_revision=revision,age_tool=tools.verified)
        self.assertEqual(backup.audit,restored.audit)
        self.assertEqual(restored.audit.counts["whole_mind_subjective_commits"],1)
        with closing(connect_existing_database(target)) as c:
            self.assertEqual(DecisionRepository(c).audit_recovery_state(),(1,1,1))
        self.path=target
        app=self.app(rules=rules)
        async with app.router.lifespan_context(app):
            _,result=await self.send(app,self.body())
            self.assertNotEqual(result["data"]["turn"]["status"],"completed",result)
        self.assertEqual(self.adapter.calls,0)
        with closing(connect_existing_database(target)) as c:
            self.assertTrue(BudgetRepository(c).read("control")["quarantined"])
            self.assertEqual(DecisionRepository(c).audit_recovery_state(),(1,1,1))
        audit_database(target,repository_revision=revision)

    async def test_semantic_corruption_with_valid_schema_and_digest_fails_full_v7_audit(self):
        app=self.app()
        async with app.router.lifespan_context(app):
            _,result=await self.send(app,self.body())
            self.assertEqual(result["data"]["turn"]["status"],"completed",result)
        _,revision=create_clean_test_checkout(Path(self.tmp.name))
        audit_database(self.path,repository_revision=revision)
        for table,mutate in (("mind_decision_uses",lambda v:v.pop("attempt")),
                             ("mind_decision_uses",lambda v:v.update(fence=999)),
                             ("mind_subjective_commits",lambda v:v.update(cause_version=True))):
            with self.subTest(table=table):
                old=self.c.execute(f"SELECT data_json,digest FROM {table}").fetchone()
                guard=self.c.execute("SELECT sql FROM sqlite_master WHERE name=?",(table+"_no_update",)).fetchone()[0]
                value=json.loads(old[0]);mutate(value)
                self.c.execute(f"DROP TRIGGER {table}_no_update")
                self.c.execute(f"UPDATE {table} SET data_json=?,digest=?",(canonical(value),digest(value)))
                self.c.execute(guard)
                try:
                    with self.assertRaises(RecoveryAuditError) as caught:audit_database(self.path,repository_revision=revision)
                    self.assertIn(str(caught.exception.__cause__),
                        ("Corrupt Decision use binding","Invalid recorded Attempt/fence","Unsupported accepted cause version"))
                finally:
                    self.c.execute(f"DROP TRIGGER {table}_no_update")
                    self.c.execute(f"UPDATE {table} SET data_json=?,digest=?",tuple(old))
                    self.c.execute(guard)
        audit_database(self.path,repository_revision=revision)

    async def test_forward_0014_lf_checksum_and_strict_v7_inventory(self):
        root=Path(self.tmp.name);old=root/"old";old.mkdir()
        for path in MIGRATIONS_DIR.glob("*.sql"):
            if int(path.name[:4])<=13:shutil.copy2(path,old/path.name)
        target=root/"upgrade.sqlite3"
        self.assertEqual(initialize_database(target,migrations_dir=old).current_version,13)
        self.assertEqual(upgrade_database(target).applied_versions,tuple(range(14, 29)))
        self.assertEqual(upgrade_database(target).applied_versions,())
        source=MIGRATIONS_DIR/"0014_subjective_commit.sql";repo=Path(__file__).resolve().parents[2]
        blob=subprocess.run(["git","-C",str(repo),"show","HEAD:backend/app/db/migrations/0014_subjective_commit.sql"],
            check=True,capture_output=True).stdout
        self.assertEqual(source.read_bytes(),blob);self.assertNotIn(b"\r",blob)
        checkout=root/"checkout";checkout.mkdir()
        subprocess.run(["git","-C",str(repo),"-c","core.autocrlf=true","checkout-index","--prefix="+checkout.as_posix()+"/",
            "--","backend/app/db/migrations/0014_subjective_commit.sql"],check=True,capture_output=True)
        self.assertEqual((checkout/"backend/app/db/migrations/0014_subjective_commit.sql").read_bytes(),blob)
        changed=root/"changed";shutil.copytree(MIGRATIONS_DIR,changed)
        (changed/source.name).write_bytes(blob+b"\n-- checksum negative\n")
        with self.assertRaises(MigrationError):upgrade_database(target,migrations_dir=changed)
        with closing(connect_existing_database(target)) as c:
            self.assertEqual(c.execute("SELECT checksum FROM schema_migrations WHERE version=14").fetchone()[0],
                             hashlib.sha256(blob).hexdigest())
        _,revision=create_clean_test_checkout(root)
        audited=audit_database(target,repository_revision=revision)
        m=PrivateRecoveryManifest.create(backup_id=str(uuid.uuid4()),created_at_ms=1,repository_revision=revision.revision,
            database_size_bytes=target.stat().st_size,database_sha256="a"*64,migrations=audited.migrations,recovery_counts=audited.counts)
        PrivateRecoveryManifest.parse(m.to_bytes())
        prior=m.as_value();prior["contract_version"]="mori-silas-home-private-recovery-manifest-v6"
        with self.assertRaises(RecoveryContractError):PrivateRecoveryManifest.parse(canonical_json_bytes(prior))
        missing=m.as_value();del missing["recovery_set"]["counts"]["whole_mind_decisions"]
        with self.assertRaises(RecoveryContractError):PrivateRecoveryManifest.parse(canonical_json_bytes(missing))
