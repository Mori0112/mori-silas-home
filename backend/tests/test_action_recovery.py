from contextlib import closing
from dataclasses import replace
import hashlib
import json
from pathlib import Path
import shutil
import sqlite3
import subprocess
import unittest
import uuid

from app.db.connection import connect_existing_database, immediate_transaction
from app.db.migrator import MIGRATIONS_DIR, initialize_database, upgrade_database, MigrationError
from app.recovery.audit import audit_database
from app.recovery.contracts import PrivateRecoveryManifest, RecoveryContractError, canonical_json_bytes
from app.recovery.service import create_encrypted_backup,restore_encrypted_backup
from app.whole_mind.action import ActionId
from app.whole_mind.action_recovery import audit,history_page,CLASSES
from app.whole_mind.budget_repository import BudgetRepository
from app.whole_mind.scene import canonical,digest
from tests import test_action_runtime as fixture
from tests.action_test_support import output
from tests.recovery_test_support import configured_age_tools,create_clean_test_checkout,generate_pq_identity
from tests.test_budget_dispatch import policy


class ActionRecoveryTests(unittest.IsolatedAsyncioTestCase):
    setUp=fixture.ActionRuntimeTests.setUp;body=fixture.ActionRuntimeTests.body;send=fixture.ActionRuntimeTests.send;app=fixture.ActionRuntimeTests.app
    action_id=fixture.ActionRuntimeTests.action_id;runtime=fixture.ActionRuntimeTests.runtime

    async def test_max_supported_record_cross_page_real_encrypted_restore_and_quarantine(self):
        rules=policy(output_limit=65536,request_limit=100000,chain_cap=(8,1000000,1000000),home_cap=(32,10000000,10000000))
        app=self.app(rules=rules)
        value=output();value["effects"][0]["content"]="\0"*4096;value["effects"][0]["reason"]="\0"*4096
        self.adapter.output=canonical(value).encode()
        async with app.router.lifespan_context(app):
            _,result=await self.send(app,self.body())
            self.assertEqual(result["data"]["turn"]["status"],"completed",result)
            aid=self.action_id();runtime=self.runtime();action=runtime.repo.read(aid)
            for _ in range(70):
                permit=runtime.claim(aid,"query")
                with immediate_transaction(self.c):runtime.check(action,permit);runtime.repo.append(aid,"release",{},self.action.clock())
        page=history_page(self.c,aid);self.assertIsNotNone(page["next_cursor"])
        expected=audit(self.c);self.assertGreater(expected["whole_mind_outbox_events"],128)
        tools=configured_age_tools();self.assertIsNotNone(tools)
        root=Path(self.tmp.name);_,revision=create_clean_test_checkout(root)
        identity=root/"test-identity";recipient=generate_pq_identity(tools.keygen,identity)
        artifact=root/"action.age";receipt=root/"receipt.json";target=root/"restored.sqlite3"
        backup=create_encrypted_backup(source_database_path=self.path,encrypted_artifact_path=artifact,receipt_path=receipt,
            repository_revision=revision,age_tool=tools.verified,recipients=(recipient,),created_at_ms=1000)
        restored=restore_encrypted_backup(encrypted_artifact_path=artifact,receipt_path=receipt,identity_path=identity,
            target_database_path=target,repository_revision=revision,age_tool=tools.verified)
        self.assertEqual(backup.audit,restored.audit)
        with closing(connect_existing_database(target)) as c:self.assertEqual(audit(c),expected)
        self.path=target;calls=self.external.calls;app=self.app(rules=rules)
        async with app.router.lifespan_context(app):
            with self.assertRaises(ValueError):app.state.whole_mind_action_ingress.reconcile_action(aid)
        self.assertEqual(self.external.calls,calls)
        with closing(connect_existing_database(target)) as c:self.assertTrue(BudgetRepository(c).read("control")["quarantined"])
        audit_database(target,repository_revision=revision)

    async def test_0015_upgrade_lf_new_checkout_checksum_and_strict_v8(self):
        root=Path(self.tmp.name);old=root/"old";old.mkdir()
        for path in MIGRATIONS_DIR.glob("*.sql"):
            if int(path.name[:4])<=14:shutil.copy2(path,old/path.name)
        db=root/"upgrade.sqlite3";self.assertEqual(initialize_database(db,migrations_dir=old).current_version,14)
        self.assertEqual(upgrade_database(db).applied_versions,tuple(range(15, 29)));self.assertEqual(upgrade_database(db).applied_versions,())
        source=MIGRATIONS_DIR/"0015_action_runtime.sql";repo=Path(__file__).resolve().parents[2]
        blob=subprocess.run(["git","-C",str(repo),"show","HEAD:backend/app/db/migrations/0015_action_runtime.sql"],capture_output=True,check=True).stdout
        self.assertEqual(source.read_bytes(),blob);self.assertNotIn(b"\r",blob)
        for file in old.glob("*.sql"):
            original=subprocess.run(["git","-C",str(repo),"show","2e96e4242a8bb31e6ae823b728e46c5226dc425d:backend/app/db/migrations/"+file.name],capture_output=True,check=True).stdout
            self.assertEqual(file.read_bytes().replace(b"\r\n",b"\n"),original.replace(b"\r\n",b"\n"))
        checkout=root/"checkout";checkout.mkdir()
        subprocess.run(["git","-C",str(repo),"-c","core.autocrlf=true","checkout-index","--prefix="+checkout.as_posix()+"/","--","backend/app/db/migrations/0015_action_runtime.sql"],check=True,capture_output=True)
        self.assertEqual((checkout/"backend/app/db/migrations/0015_action_runtime.sql").read_bytes(),blob)
        changed=root/"changed";shutil.copytree(MIGRATIONS_DIR,changed);(changed/source.name).write_bytes(blob+b"\n-- checksum negative\n")
        with self.assertRaises(MigrationError):upgrade_database(db,migrations_dir=changed)
        _,revision=create_clean_test_checkout(root);audited=audit_database(db,repository_revision=revision)
        manifest=PrivateRecoveryManifest.create(backup_id=str(uuid.uuid4()),created_at_ms=1,repository_revision=revision.revision,
            database_size_bytes=db.stat().st_size,database_sha256="a"*64,migrations=audited.migrations,recovery_counts=audited.counts)
        self.assertEqual(PrivateRecoveryManifest.parse(manifest.to_bytes()),manifest)
        self.assertEqual(manifest.as_value()["contract_version"],"mori-silas-home-private-recovery-manifest-v13")
        old=manifest.as_value();old["contract_version"]="mori-silas-home-private-recovery-manifest-v7"
        with self.assertRaises(RecoveryContractError):PrivateRecoveryManifest.parse(canonical_json_bytes(old))
        for name in CLASSES:
            broken=manifest.as_value();del broken["recovery_set"]["counts"][name]
            with self.assertRaises(RecoveryContractError):PrivateRecoveryManifest.parse(canonical_json_bytes(broken))

    async def test_history_update_delete_replace_unique_collision_and_hidden_key_guards(self):
        app=self.app(operation="announce_scope_restriction")
        async with app.router.lifespan_context(app):await self.send(app,self.body())
        for table in ("mind_intents","mind_actions","mind_outbox_events","mind_action_outcomes","mind_capability_scope_events",
                      "mind_pending_scope_effects","mind_provisional_constraints","mind_constraint_resolutions"):
            with self.subTest(table=table):
                before=[tuple(r) for r in self.c.execute(f"SELECT * FROM {table}")]
                self.assertTrue(before)
                for query in (f"UPDATE {table} SET digest=digest",f"DELETE FROM {table}",
                              f"INSERT OR REPLACE INTO {table} SELECT * FROM {table} LIMIT 1",f"UPDATE {table} SET rowid=1"):
                    with self.assertRaises(sqlite3.DatabaseError):self.c.execute(query)
                columns=[r[1] for r in self.c.execute(f"PRAGMA table_info({table})")]
                if "id" in columns:
                    values=list(before[0]);values[columns.index("id")]=str(uuid.uuid4())
                    with self.assertRaises(sqlite3.DatabaseError):self.c.execute(f"INSERT OR REPLACE INTO {table} VALUES({','.join('?' for _ in columns)})",values)
                self.assertEqual([tuple(r) for r in self.c.execute(f"SELECT * FROM {table}")],before)
        row=self.c.execute("SELECT * FROM mind_outbox_events WHERE json_extract(command_json,'$.kind')='handoff'").fetchone()
        values=list(row);values[1]=self.c.execute("SELECT MAX(version)+1 FROM mind_outbox_events").fetchone()[0];values[2]=str(uuid.uuid4())
        with self.assertRaises(sqlite3.DatabaseError):self.c.execute("INSERT OR REPLACE INTO mind_outbox_events VALUES(?,?,?,?,?,?)",values)
        audit(self.c)

    async def test_unknown_versions_and_semantic_rehash_corruption_fail_owner_readback(self):
        app=self.app()
        async with app.router.lifespan_context(app):await self.send(app,self.body())
        for table,mutate in (("mind_actions",lambda v:v.update(contract="future-v99")),
                             ("mind_intents",lambda v:v.update(decision_version=2)),
                             ("mind_action_outcomes",lambda v:v["evidence"].update(delivered=False))):
            with self.subTest(table=table):
                self.c.execute("SAVEPOINT corruption")
                try:
                    self.c.execute(f"DROP TRIGGER {table}_no_update")
                    value=json.loads(self.c.execute(f"SELECT data_json FROM {table}").fetchone()[0]);mutate(value)
                    self.c.execute(f"UPDATE {table} SET data_json=?,digest=?",(canonical(value),digest(value)))
                    with self.assertRaises(ValueError):audit(self.c)
                finally:self.c.execute("ROLLBACK TO corruption");self.c.execute("RELEASE corruption")
        audit(self.c)
