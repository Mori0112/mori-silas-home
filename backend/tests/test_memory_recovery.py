from contextlib import closing
from dataclasses import replace
import asyncio
import hashlib
import json
from pathlib import Path
import sqlite3
import unittest
import uuid

from app.db.connection import connect_existing_database
from app.recovery.audit import audit_database, RecoveryAuditError
from app.recovery.service import create_encrypted_backup, restore_encrypted_backup
from app.recovery.contracts import PrivateRecoveryManifest, RecoveryContractError, canonical_json_bytes
from app.whole_mind.memory_repository import MemoryRepository
from app.whole_mind.memory_input import MemoryContinuation
from app.whole_mind.identity import CANONICAL_SILAS_SUBJECT_ID as SUBJECT
from app.whole_mind.raw_evidence import RawEvidenceId
from app.whole_mind.raw_evidence_repository import RawEvidenceRepository
from app.whole_mind.source_lineage import EvidenceVersionPin
from app.whole_mind import memory
from app.whole_mind.budget import canonical as wire_canonical
from app.whole_mind.scene import canonical
from app.whole_mind.budget_repository import BudgetRepository
from tests import test_memory_core as fixture
from tests.test_budget_dispatch import policy
from tests.recovery_test_support import configured_age_tools, create_clean_test_checkout, generate_pq_identity


class MemoryRecoveryTests(unittest.IsolatedAsyncioTestCase):
    setUp = fixture.MemoryCoreTests.setUp
    app = fixture.MemoryCoreTests.app
    body = fixture.MemoryCoreTests.body
    send = fixture.MemoryCoreTests.send

    async def test_max_record_cross_page_actual_encrypted_restore_and_quarantine(self):
        # Explicit engineering maximum configuration, not a production budget
        # increase or repair of a normal-budget failure (same existing F1 fixture
        # shape). Trusted test runtime advances normal windows between new work.
        rules = policy(output_limit=65536,request_limit=100000,chain_cap=(4,100000,300000),home_cap=(8,1000000,1000000))
        value = fixture.output(); value['effects'][0]['content']='x'
        app = self.app(value,rules=rules)
        tick = [1000]
        self.budget.clock = lambda:tick[0]
        async with app.router.lifespan_context(app):
            _, result = await self.send(app,self.body())
            self.assertEqual(result['data']['turn']['status'],'completed',result)
            row = self.c.execute('SELECT data_json FROM mind_memory_versions').fetchone()[0]
            largest = json.loads(json.dumps(value))
            # UUID lengths, integer timestamps and number of fields are fixed
            # across these two controlled records. Do not clip owner content.
            largest['effects'][0]['content'] += 'x'*(65536-max(len(row.encode()),len(canonical(value).encode())))
            self.adapter.output = wire_canonical(largest).encode()
            tick[0] += 1001
            _, large = await self.send(app,self.body())
            self.assertEqual(large['data']['turn']['status'],'completed',large)
            maximum = self.c.execute('SELECT MAX(length(CAST(data_json AS BLOB))) FROM mind_memory_versions').fetchone()[0]
            self.assertEqual(maximum,65536)
            tick[0] += 1001
            largest['effects'][0]['content'] += 'x'
            self.adapter.output = wire_canonical(largest).encode()
            _, oversized = await self.send(app,self.body())
            self.assertNotEqual(oversized['data']['turn']['status'],'completed',oversized)
            self.assertEqual(self.c.execute('SELECT COUNT(*) FROM mind_memory_versions').fetchone()[0],2)
            # The engineering maximum above does not fit the ordinary existing
            # background pool. Tighten the adapter's output reservation for the
            # following small operations; do not enlarge ANY pool or erase use.
            self.budget.policy = replace(rules,output_limit=1000)
            for n in range(128):
                tick[0] += 1001
                self.adapter.output = wire_canonical(fixture.output('defer','operation')).encode()
                _, deferred = await self.send(app,self.body('deferred-'+str(n)))
                self.assertEqual(deferred['data']['turn']['status'],'completed',deferred)
            page1, cursor = app.state.whole_mind_memory_ingress.list_pending()
            page2, done = app.state.whole_mind_memory_ingress.list_pending(after=cursor)
            self.assertEqual((len(page1),len(page2),done),(64,64,None))
            self.assertEqual(len(set(page1+page2)),128)
            tick[0] += 1001
            _, full = await self.send(app,self.body('capacity overflow; no false success'))
            self.assertNotEqual(full['data']['turn']['status'],'completed',full)
            self.assertEqual(self.c.execute('SELECT COUNT(*) FROM mind_memory_candidates').fetchone()[0],128)
            # Current disposal frees only pending capacity; old payload/history
            # remain. No budget increase, source deletion or dependency bypass.
            evidence = RawEvidenceRepository(self.c).get_by_id(RawEvidenceId.from_database(self.c.execute(
                "SELECT e.id FROM mind_raw_evidence e JOIN messages m ON e.source_message_id=m.id WHERE m.content=?",
                ('capacity overflow; no false success',)).fetchone()[0]))
            request = MemoryContinuation(SUBJECT,page1[0],'retire-deferred',(EvidenceVersionPin.of(evidence),))
            self.memory.continuation_authority = lambda c,r:r==request
            value = fixture.output('retire-deferred','operation')
            value['effects'][0].update(target=str(page1[0].identity),expected=1,content=None)
            self.adapter.output = wire_canonical(value).encode()
            tick[0] += 1001
            retired = await asyncio.to_thread(app.state.whole_mind_memory_ingress.run,request)
            self.assertEqual(retired['phase'],'accepted')
            tick[0] += 1001
            self.adapter.output = wire_canonical(fixture.output('defer','operation')).encode()
            _, again = await self.send(app,self.body('capacity legally available'))
            self.assertEqual(again['data']['turn']['status'],'completed',again)
            self.assertEqual(self.c.execute("SELECT COUNT(*) FROM mind_memory_candidate_heads WHERE status='pending'").fetchone()[0],128)
        expected = MemoryRepository(self.c).audit_recovery_state()
        self.assertEqual(expected,(2,2,129,130,129,132))
        tools = configured_age_tools(); self.assertIsNotNone(tools)
        root = Path(self.tmp.name)
        _, revision = create_clean_test_checkout(root)
        summary = audit_database(self.path,repository_revision=revision)
        manifest = PrivateRecoveryManifest.create(backup_id=str(uuid.uuid4()),created_at_ms=1,
            repository_revision=revision.revision,database_size_bytes=self.path.stat().st_size,database_sha256='a'*64,
            migrations=summary.migrations,recovery_counts=summary.counts)
        for changed in ('old','missing'):
            bad = manifest.as_value()
            if changed=='old': bad['contract_version']='mori-silas-home-private-recovery-manifest-v8'
            else: del bad['recovery_set']['counts']['whole_mind_memory_uses']
            with self.assertRaises(RecoveryContractError):
                PrivateRecoveryManifest.parse(canonical_json_bytes(bad))
        identity = root/'temporary-identity'; recipient = generate_pq_identity(tools.keygen,identity)
        artifact, receipt, target = root/'memory.age',root/'receipt.json',root/'restored.sqlite3'
        backup = create_encrypted_backup(source_database_path=self.path,encrypted_artifact_path=artifact,
            receipt_path=receipt,repository_revision=revision,age_tool=tools.verified,recipients=(recipient,),created_at_ms=1000)
        restored = restore_encrypted_backup(encrypted_artifact_path=artifact,receipt_path=receipt,identity_path=identity,
            target_database_path=target,repository_revision=revision,age_tool=tools.verified)
        self.assertEqual(backup.audit,restored.audit)
        with closing(connect_existing_database(target)) as c:
            self.assertEqual(MemoryRepository(c).audit_recovery_state(),expected)
        self.path = target
        app = self.app(rules=rules)
        async with app.router.lifespan_context(app):
            _, reply = await self.send(app,self.body())
            self.assertNotEqual(reply['data']['turn']['status'],'completed',reply)
        self.assertEqual(self.adapter.calls,0)
        with closing(connect_existing_database(target)) as c:
            self.assertTrue(BudgetRepository(c).read('control')['quarantined'])
            self.assertEqual(MemoryRepository(c).audit_recovery_state(),expected)

    async def test_all_unique_replace_hidden_keys_projection_and_missing_reader_reject(self):
        app = self.app(fixture.output('defer','operation'))
        async with app.router.lifespan_context(app):
            _, response = await self.send(app,self.body())
            self.assertEqual(response['data']['turn']['status'],'completed',response)
        tables = ('mind_memory_candidates','mind_memory_candidate_events','mind_memory_candidate_heads','mind_memory_uses')
        before = MemoryRepository(self.c).audit_recovery_state()
        for table in tables:
            for sql in (f'DELETE FROM {table}', f'INSERT OR REPLACE INTO {table} SELECT * FROM {table}'):
                with self.subTest(sql=sql), self.assertRaises(sqlite3.IntegrityError):
                    self.c.execute(sql)
            with self.assertRaises(sqlite3.OperationalError):
                self.c.execute(f'SELECT rowid FROM {table}').fetchone()
        self.assertEqual(MemoryRepository(self.c).audit_recovery_state(),before)
        # Storage corruption only in this disposable DB; restores the trigger
        # definition so owner readback, not schema attestation, proves rejection.
        guard = self.c.execute("SELECT sql FROM sqlite_master WHERE name='mind_memory_uses_no_delete'").fetchone()[0]
        self.c.execute('DROP TRIGGER mind_memory_uses_no_delete')
        self.c.execute('DELETE FROM mind_memory_uses')
        self.c.execute(guard)
        with self.assertRaises(ValueError):
            MemoryRepository(self.c).audit_recovery_state()
