"""Independent exact history, immutable conflicts and real encrypted restore."""
import asyncio
from contextlib import closing
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import unittest
import uuid

from app.db.connection import connect_existing_database
from app.recovery.audit import audit_database
from app.recovery.contracts import PrivateRecoveryManifest, RecoveryContractError, canonical_json_bytes
from app.recovery.service import create_encrypted_backup, restore_encrypted_backup
from app.whole_mind import recall
from app.whole_mind.recall_repository import RecallRepository
from app.whole_mind.budget_repository import BudgetRepository
from app.whole_mind.scene import canonical, digest
from tests import test_recall_runtime as fixture
from tests.recovery_test_support import configured_age_tools, create_clean_test_checkout, generate_pq_identity


class RecallRecoveryTests(unittest.IsolatedAsyncioTestCase):
    setUp=fixture.RecallRuntimeTests.setUp
    app=fixture.RecallRuntimeTests.app
    body=fixture.RecallRuntimeTests.body
    send=fixture.RecallRuntimeTests.send
    seed=fixture.RecallRuntimeTests.seed
    recall_app=fixture.RecallRuntimeTests.recall_app

    def test_pinned_v10_encrypted_restore_forward_upgrade_preserves_history_and_quarantine(self):
        configured=os.environ.get('HOME_RECALL_V10_CHECKOUT')
        if not configured:
            self.skipTest('Explicit pinned v10 runtime is not configured; not a restore pass')
        old=Path(configured); root=Path(self.tmp.name)
        revision=subprocess.run(['git','-C',str(old),'rev-parse','HEAD'],check=True,capture_output=True,text=True).stdout.strip()
        self.assertEqual(revision,'ebca514149a7b65691b1c597d5bfa5b9155b4d31')
        self.assertEqual(subprocess.run(['git','-C',str(old),'status','--porcelain'],check=True,capture_output=True,text=True).stdout,'')
        env=dict(os.environ)
        env['PYTHONPATH']=os.pathsep.join((str(old/'backend'),str(old/'backend'/'tests'),env.get('PYTHONPATH','')))
        result=subprocess.run([sys.executable,'-B',str(Path(__file__).with_name('recall_v10_support.py')),str(root)],
            cwd=old,env=env,capture_output=True,text=True,encoding='utf-8',timeout=120)
        self.assertEqual(result.returncode,0,result.stderr)
        self.assertNotIn('Traceback',result.stderr)
        evidence=json.loads(result.stdout);self.assertEqual(evidence['memory'],1)
        self.assertEqual(evidence['revision'],revision)
        target=root/'v10-restored.sqlite3'
        with closing(connect_existing_database(target)) as c:
            self.assertEqual(c.execute('SELECT MAX(version) FROM schema_migrations').fetchone()[0],17)
            history={t:[tuple(r) for r in c.execute('SELECT * FROM '+t)] for t in
                ('mind_subjective_commits','mind_memory_versions','mind_formation_results','home_reply_acceptances')}
        from app.db.migrator import initialize_database
        from app.whole_mind.budget_restore import read_restore_boundary
        initialize_database(target)
        self.assertIsNotNone(read_restore_boundary(target))
        with closing(connect_existing_database(target)) as c:
            self.assertEqual(c.execute('SELECT MAX(version) FROM schema_migrations').fetchone()[0], 28)
            for t,rows in history.items():self.assertEqual([tuple(r) for r in c.execute('SELECT * FROM '+t)],rows)
            self.assertEqual(RecallRepository(c).audit_recovery_state(),(0,0))
        _,current=create_clean_test_checkout(root)
        self.assertEqual(audit_database(target,repository_revision=current).counts['whole_mind_memory_versions'],1)
        print('RECALL_PINNED_V10_REAL_AGE_FORWARD_V11='+result.stdout.strip(),flush=True)

    async def accepted(self):
        await self.seed(); received=[]
        def consume(wire,resolve):
            received.append(wire); offset=0
            for _ in range(2):
                result=resolve(dict(page=0,section='context',candidate=None,offset=offset))
                offset=result['next']
                if offset is None: break
            self.assertIsNone(offset)
        app=self.recall_app(recall.RecallQuery(phrase='雨'),consumer=consume)
        async with app.router.lifespan_context(app):
            _,result=await self.send(app,self.body('受控读回'))
        self.assertEqual(result['data']['turn']['status'],'completed',result)
        return received[0]['ref']

    async def test_current_manifest_real_encrypted_pages_restore_keeps_quarantine(self):
        identity=await self.accepted()
        root=Path(self.tmp.name); _,revision=create_clean_test_checkout(root)
        before=audit_database(self.path,repository_revision=revision)
        self.assertEqual(before.counts['whole_mind_recall_requests'],1)
        self.assertEqual(before.counts['whole_mind_recall_events'],6)
        tools=configured_age_tools(); self.assertIsNotNone(tools)
        key=root/'fixture-key'; recipient=generate_pq_identity(tools.keygen,key)
        artifact=root/'recall.age'; receipt=root/'receipt.json'
        backup=create_encrypted_backup(source_database_path=self.path,encrypted_artifact_path=artifact,
            receipt_path=receipt,repository_revision=revision,age_tool=tools.verified,recipients=(recipient,),created_at_ms=1000)
        target=root/'restored.sqlite3'
        restored=restore_encrypted_backup(encrypted_artifact_path=artifact,receipt_path=receipt,identity_path=key,
            target_database_path=target,repository_revision=revision,age_tool=tools.verified)
        self.assertEqual(backup.audit,restored.audit)
        with closing(connect_existing_database(target)) as c:
            self.assertEqual(RecallRepository(c).audit_recovery_state(),(1,6))
            self.assertEqual(RecallRepository(c).read(identity),RecallRepository(self.c).read(identity))
        manifest=PrivateRecoveryManifest.create(backup_id=str(uuid.uuid4()),created_at_ms=1000,repository_revision=revision.revision,
            database_size_bytes=self.path.stat().st_size,database_sha256='a'*64,migrations=before.migrations,recovery_counts=before.counts)
        for change in ('old_version','missing_reader'):
            value=manifest.as_value()
            if change=='old_version': value['contract_version']='mori-silas-home-private-recovery-manifest-v10'
            else: del value['recovery_set']['counts']['whole_mind_recall_events']
            with self.assertRaises(RecoveryContractError): PrivateRecoveryManifest.parse(canonical_json_bytes(value))
        original=self.path; self.path=target
        app=self.recall_app(recall.RecallQuery(phrase='雨'))
        async with app.router.lifespan_context(app):
            _,denied=await self.send(app,self.body('旧备份不得复活许可'))
        self.assertNotEqual(denied['data']['turn']['status'],'completed',denied)
        self.assertEqual(self.adapter.calls,0)
        with closing(connect_existing_database(target)) as c:
            self.assertTrue(BudgetRepository(c).read('control')['quarantined'])
        self.path=original
        print('RECALL_V11_REAL_AGE: request + paid search + two resolver pages read back; restored spend blocked',flush=True)

    async def test_every_immutable_key_and_corrupt_page_not_absence(self):
        identity=await self.accepted(); owner=RecallRepository(self.c)
        self.assertEqual(owner.audit_recovery_state(),(1,6))
        for table in ('mind_recall_requests','mind_recall_events'):
            for sql in (f'UPDATE {table} SET digest=digest',f'DELETE FROM {table}',f'INSERT OR REPLACE INTO {table} SELECT * FROM {table}'):
                with self.assertRaises(sqlite3.IntegrityError): self.c.execute(sql)
            with self.assertRaises(sqlite3.OperationalError): self.c.execute(f'SELECT rowid FROM {table}')
        row=self.c.execute('SELECT * FROM mind_recall_requests').fetchone()
        with self.assertRaisesRegex(sqlite3.IntegrityError,'Immutable Recall acceptance'):
            self.c.execute('INSERT OR REPLACE INTO mind_recall_requests VALUES(?,?,?,?,?)',('b'*64,row['scene_id'],row['subject_id'],row['data_json'],row['digest']))
        event=self.c.execute('SELECT * FROM mind_recall_events LIMIT 1').fetchone()
        for fields in ({'id':str(uuid.uuid4())},{'sequence':90},{'attempt':'other','sequence':90}):
            values=dict(event)|fields
            with self.assertRaises(sqlite3.IntegrityError):
                self.c.execute('INSERT OR REPLACE INTO mind_recall_events VALUES(?,?,?,?,?,?,?)',tuple(values[k] for k in event.keys()))
        # Deliberately damaged TEMP fixture, not weakening runtime constraints.
        for damage in ('pin','range','resolver','half_page','unknown'):
            with self.subTest(damage=damage):
                self.c.execute('BEGIN')
                try:
                    self.c.execute('DROP TRIGGER mind_recall_events_no_update')
                    self.c.execute('DROP TRIGGER mind_recall_events_no_delete')
                    n=4 if damage=='resolver' else 2
                    row=self.c.execute('SELECT * FROM mind_recall_events WHERE sequence=?',(n,)).fetchone()
                    value=json.loads(row['data_json'])
                    if damage=='half_page':
                        self.c.execute('DELETE FROM mind_recall_events WHERE sequence=2')
                    else:
                        if damage=='pin': value['body']['qualified'][0]['cause']='00000000-0000-4000-8000-000000000000'
                        elif damage=='range': value['body']['metadata']['candidates'][0]['body'][0]=[0,0]
                        elif damage=='resolver': value['body']['range'][1]+=1
                        else: value['kind']='unknown-recall-kind'
                        self.c.execute('UPDATE mind_recall_events SET data_json=?,digest=? WHERE sequence=?',(canonical(value),digest(value),n))
                    with self.assertRaises((ValueError,KeyError)): owner.audit_recovery_state()
                finally: self.c.rollback()
        self.assertEqual(owner.audit_recovery_state(),(1,6))
