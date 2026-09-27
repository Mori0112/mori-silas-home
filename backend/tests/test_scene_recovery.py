from contextlib import closing
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import unittest
import uuid

from app.db.connection import connect_existing_database
from app.db.migrator import MIGRATIONS_DIR, MigrationError, initialize_database, upgrade_database
from app.recovery.audit import audit_database
from app.recovery.contracts import PrivateRecoveryManifest, RecoveryContractError, canonical_json_bytes
from app.recovery.service import create_encrypted_backup, restore_encrypted_backup
from app.whole_mind.budget_repository import BudgetRepository
from app.whole_mind.scene import MAX_SNAPSHOT_BYTES, SceneId, canonical
from app.whole_mind.scene_repository import SceneRepository
from app.whole_mind.scene_runtime import SceneComposition
from tests import test_scene_dispatch as fixture
from tests.recovery_test_support import configured_age_tools, create_clean_test_checkout, generate_pq_identity
from tests.test_budget_dispatch import policy


class SceneRecoveryTests(unittest.IsolatedAsyncioTestCase):
    setUp = fixture.SceneDispatchTests.setUp
    app = fixture.SceneDispatchTests.app
    body = fixture.SceneDispatchTests.body
    send = fixture.SceneDispatchTests.send
    states = fixture.SceneDispatchTests.states

    async def test_maximum_input_real_encrypted_restore_and_closed_inventory(self):
        tools=configured_age_tools()
        self.assertIsNotNone(tools,"Pinned age required for Scene acceptance")
        _,revision=create_clean_test_checkout(Path(self.tmp.name))
        rules=policy(chain_cap=(4,4000000,10000),home_cap=(8,8000000,100000),request_limit=1048576)
        app=self.app(rules=rules,scene=SceneComposition(enabled=True))
        def batch():
            body=self.body()
            body["mori_messages"]=[dict(client_id=str(uuid.uuid4()),type="text",content="x",metadata={}) for _ in range(16)]
            return body
        async with app.router.lifespan_context(app):
            _,small=await self.send(app,batch())
            self.assertEqual(small["data"]["turn"]["status"],"completed",small)
            first=json.loads(self.c.execute("SELECT data_json FROM mind_scene_inputs").fetchone()[0])
            overhead=len(canonical(first["messages"]).encode())-16
            body=batch(); remaining=MAX_SNAPSHOT_BYTES-overhead
            for message in body["mori_messages"]:
                size=min(65536,remaining);message["content"]="x"*size;remaining-=size
            self.assertEqual(remaining,0)
            _,large=await self.send(app,body)
            self.assertEqual(large["data"]["turn"]["status"],"completed",large)
            rows=[json.loads(r[0]) for r in self.c.execute("SELECT data_json FROM mind_scene_inputs")]
            self.assertEqual(max(len(canonical(r["messages"]).encode()) for r in rows),MAX_SNAPSHOT_BYTES)
            # One byte more must not partially seal; no output trimming or retry
            # can hide an unsupported required input.
            too_big=batch()
            for a,b in zip(too_big["mori_messages"],body["mori_messages"]):a["content"]=b["content"]
            too_big["mori_messages"][-1]["content"]+="x"
            _,denied=await self.send(app,too_big)
            self.assertEqual(denied["data"]["turn"]["status"],"failed",denied)
        counts=SceneRepository(self.c).audit_recovery_state()
        self.assertEqual(counts[3],2)
        root=Path(self.tmp.name);identity=root/"fixture-identity.txt"
        recipient=generate_pq_identity(tools.keygen,identity)
        artifact=root/"scene.age";receipt=root/"receipt.json"
        saved=create_encrypted_backup(source_database_path=self.path,encrypted_artifact_path=artifact,
            receipt_path=receipt,repository_revision=revision,age_tool=tools.verified,recipients=(recipient,),created_at_ms=1000)
        restored=root/"restored.sqlite3"
        result=restore_encrypted_backup(encrypted_artifact_path=artifact,receipt_path=receipt,identity_path=identity,
            target_database_path=restored,repository_revision=revision,age_tool=tools.verified)
        self.assertEqual(saved.audit,result.audit)
        self.assertEqual(result.audit.counts["whole_mind_scene_inputs"],2)
        original=self.path;self.path=restored
        app=self.app(rules=rules)
        async with app.router.lifespan_context(app):
            _,blocked=await self.send(app,self.body("cannot spend restored quota"))
            self.assertNotEqual(blocked["data"]["turn"]["status"],"completed",blocked)
        with closing(connect_existing_database(restored)) as c:
            self.assertTrue(BudgetRepository(c).read("control")["quarantined"])
            self.assertEqual(SceneRepository(c).audit_recovery_state(),counts)
        audit_database(restored,repository_revision=revision)
        self.path=original

    async def test_0012_forward_lf_checkout_checksum_and_strict_v6(self):
        root=Path(self.tmp.name); old=root/"old";old.mkdir()
        for source in MIGRATIONS_DIR.glob("*.sql"):
            if int(source.name[:4])<=12:shutil.copy2(source,old/source.name)
        path=root/"upgrade.sqlite3"
        self.assertEqual(initialize_database(path,migrations_dir=old).current_version,12)
        self.assertEqual(upgrade_database(path).applied_versions,(13,))
        self.assertEqual(upgrade_database(path).applied_versions,())
        source=MIGRATIONS_DIR/"0013_scene_runtime.sql";repo=Path(__file__).resolve().parents[2]
        blob=subprocess.run(["git","-C",str(repo),"show","HEAD:backend/app/db/migrations/0013_scene_runtime.sql"],
            check=True,capture_output=True).stdout
        self.assertEqual(source.read_bytes(),blob);self.assertNotIn(b"\r",blob)
        checkout=root/"checkout";checkout.mkdir()
        subprocess.run(["git","-C",str(repo),"-c","core.autocrlf=true","checkout-index","--prefix="+checkout.as_posix()+"/",
            "--","backend/app/db/migrations/0013_scene_runtime.sql"],check=True,capture_output=True)
        self.assertEqual((checkout/"backend/app/db/migrations/0013_scene_runtime.sql").read_bytes(),blob)
        with closing(connect_existing_database(path)) as c:
            self.assertEqual(c.execute("SELECT checksum FROM schema_migrations WHERE version=13").fetchone()[0],hashlib.sha256(blob).hexdigest())
        changed=root/"changed";shutil.copytree(MIGRATIONS_DIR,changed)
        (changed/source.name).write_bytes(blob+b"\n-- checksum negative\n")
        with self.assertRaises(MigrationError):upgrade_database(path,migrations_dir=changed)
        _,revision=create_clean_test_checkout(root)
        audited=audit_database(path,repository_revision=revision)
        manifest=PrivateRecoveryManifest.create(backup_id=str(uuid.uuid4()),created_at_ms=1,repository_revision=revision.revision,
            database_size_bytes=path.stat().st_size,database_sha256="a"*64,migrations=audited.migrations,recovery_counts=audited.counts)
        PrivateRecoveryManifest.parse(manifest.to_bytes())
        old=manifest.as_value();old["contract_version"]="mori-silas-home-private-recovery-manifest-v5"
        with self.assertRaises(RecoveryContractError):PrivateRecoveryManifest.parse(canonical_json_bytes(old))
        missing=manifest.as_value();del missing["recovery_set"]["counts"]["whole_mind_scenes"]
        with self.assertRaises(RecoveryContractError):PrivateRecoveryManifest.parse(canonical_json_bytes(missing))
