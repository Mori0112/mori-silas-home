"""Real migrated owners, maximum finite work, strict v10 and local age restore."""
from contextlib import closing
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import uuid
import unittest

from app.db.connection import connect_existing_database
from app.recovery.audit import audit_database, RecoveryAuditError
from app.recovery.contracts import PrivateRecoveryManifest, RecoveryContractError, canonical_json_bytes
from app.recovery.service import create_encrypted_backup,restore_encrypted_backup
from app.whole_mind.formation_work import FormationWork,FormationWorkRepository
from app.whole_mind.formation_repository import FormationRepository
from app.whole_mind.budget_repository import BudgetRepository
from app.whole_mind.raw_evidence import RawEvidenceId
from app.whole_mind.raw_evidence_repository import RawEvidenceRepository
from app.whole_mind.source_lineage import EvidenceVersionPin
from app.whole_mind.reply_source import ReplyReference
from app.whole_mind.identity import SubjectIdentityRepository
from tests import test_formation_runtime as fixture
from tests.recovery_test_support import configured_age_tools,create_clean_test_checkout,generate_pq_identity


def verified_v9_checkout(path):
    """Test-only pinned runtime; never repair or mutate an old checkout."""
    path=Path(path)
    def git(*args):
        return subprocess.run(['git','-C',str(path),*args],check=True,
                              capture_output=True,text=True).stdout.strip()
    revision=git('rev-parse','HEAD')
    if revision!='191cc67998d89fc93c64d4d5ad13de1b621ec798':
        raise ValueError('Pinned v9 revision mismatch')
    tree=git('rev-parse','HEAD^{tree}')
    if tree!='7044755f3c951edd4b5d54b9b7ca7d887386581f':
        raise ValueError('Pinned v9 tree mismatch')
    if git('status','--porcelain'):
        raise ValueError('Pinned v9 checkout must be clean')
    return path,revision,tree


class PinnedV9SelectionTests(unittest.TestCase):
    def test_wrong_revision_tree_or_dirty_checkout_is_not_pinned(self):
        from unittest.mock import patch
        revision='191cc67998d89fc93c64d4d5ad13de1b621ec798'
        tree='7044755f3c951edd4b5d54b9b7ca7d887386581f'
        for outputs,reason in ((['0'*40],'revision'),
                               ([revision,'0'*40],'tree'),
                               ([revision,tree,' M backend/app/recovery/contracts.py'],'clean')):
            with self.subTest(reason=reason),patch.object(subprocess,'run',side_effect=[
                subprocess.CompletedProcess([],0,stdout=value,stderr='') for value in outputs]):
                with self.assertRaisesRegex(ValueError,reason):verified_v9_checkout('synthetic-pinned-path')

    def test_missing_explicit_checkout_is_an_error_not_absence(self):
        from unittest.mock import patch
        with patch.object(subprocess,'run',side_effect=subprocess.CalledProcessError(128,['git'])):
            with self.assertRaises(subprocess.CalledProcessError):verified_v9_checkout('missing-explicit-path')


class FormationRecoveryTests(unittest.IsolatedAsyncioTestCase):
    setUp=fixture.FormationRuntimeTests.setUp
    app=fixture.FormationRuntimeTests.app
    body=fixture.FormationRuntimeTests.body
    send=fixture.FormationRuntimeTests.send
    work=fixture.FormationRuntimeTests.work

    async def test_pinned_v9_encrypted_restore_then_explicit_forward_migration(self):
        configured=os.environ.get('HOME_FORMATION_V9_CHECKOUT')
        old=Path(configured) if configured else Path(__file__).resolve().parents[2].parent/'f2-1-memory-core'
        if not configured and not old.is_dir():self.skipTest('Pinned v9 checkout is not installed in this environment')
        old,pinned_revision,pinned_tree=verified_v9_checkout(old)
        root=Path(self.tmp.name)
        environment=dict(os.environ)
        environment['PYTHONPATH']=os.pathsep.join((str(old/'backend'),str(old/'backend'/'tests'),environment.get('PYTHONPATH','')))
        result=subprocess.run([sys.executable,'-B',str(Path(__file__).with_name('formation_v9_support.py')),str(root)],
            cwd=old,env=environment,capture_output=True,text=True,encoding='utf-8',timeout=120)
        self.assertEqual(result.returncode,0,result.stderr)
        self.assertNotIn('Traceback',result.stderr)
        evidence=json.loads(result.stdout)
        self.assertEqual(evidence['contract'],'mori-silas-home-private-recovery-manifest-v9')
        self.assertEqual(evidence['pinned_revision'],pinned_revision)
        self.assertEqual(evidence['memory_count'],1)
        print('PINNED_V9_RESTORE='+json.dumps(dict(**evidence,tree=pinned_tree,checkout=str(old))),flush=True)
        target=root/'old-restored.sqlite3'
        with closing(connect_existing_database(target)) as c:
            before={t:[tuple(r) for r in c.execute('SELECT * FROM '+t)] for t in
                    ('mind_subjective_commits','mind_memory_versions','mind_memory_heads')}
            self.assertEqual(c.execute('SELECT MAX(version) FROM schema_migrations').fetchone()[0],16)
        from app.db.migrator import initialize_database
        from app.whole_mind.budget_restore import read_restore_boundary
        marker=read_restore_boundary(target)
        self.assertIsNotNone(marker)
        initialize_database(target)
        self.assertEqual(read_restore_boundary(target),marker)
        with closing(connect_existing_database(target)) as c:
            for table,rows in before.items():
                self.assertEqual([tuple(r) for r in c.execute('SELECT * FROM '+table)],rows)
            self.assertEqual(c.execute('SELECT MAX(version) FROM schema_migrations').fetchone()[0], 28)
        _,revision=create_clean_test_checkout(root)
        self.assertEqual(audit_database(target,repository_revision=revision).counts['whole_mind_memory_versions'],1)
        # Migration preserves the restore marker; the real admitted startup
        # consumes it into the Budget control projection, not the migrator.
        self.path=target
        app=self.app(fixture.PacketResponder('no_proposal'))
        async with app.router.lifespan_context(app):
            _,response=await self.send(app,self.body('v9 restore cannot issue fresh spend authority'))
            self.assertNotEqual(response['data']['turn']['status'],'completed')
        self.assertEqual(self.adapter.calls,0)
        with closing(connect_existing_database(target)) as c:
            self.assertTrue(BudgetRepository(c).read('control')['quarantined'])
            for table,rows in before.items():
                self.assertEqual([tuple(r) for r in c.execute('SELECT * FROM '+table)],rows)
        self.assertEqual(audit_database(target,repository_revision=revision).counts['whole_mind_memory_versions'],1)
        self.assertEqual(verified_v9_checkout(old),(old,pinned_revision,pinned_tree))

    async def test_maximum_finite_work_real_encrypted_restore_and_strict_readback(self):
        app=self.app(fixture.PacketResponder('no_proposal'))
        self.formation.work_authority=lambda c,w:True
        self.formation.review_authority=lambda c,o:True
        tick=[1000];self.budget.clock=lambda:tick[0]
        async with app.router.lifespan_context(app):
            # Existing trusted window rotation, not a raised cap or reset ledger.
            for n in range(64):
                tick[0]+=1001
                _,response=await self.send(app,self.body('合成普通片段 '+str(n)))
                self.assertEqual(response['data']['turn']['status'],'completed',response)
            subject=SubjectIdentityRepository(self.c).resolve_silas().id
            sources=[]
            for row in self.c.execute('SELECT id FROM mind_raw_evidence ORDER BY source_time_ms,id'):
                record=RawEvidenceRepository(self.c).get_by_id(RawEvidenceId.from_database(row[0]))
                sources.append(EvidenceVersionPin.of(record))
                reply=self.c.execute("SELECT turn_id,id,version FROM messages WHERE turn_id=? AND role='silas'",
                                     (record.source_turn_id,)).fetchone()
                sources.append(ReplyReference(*reply))
            work=FormationWork(subject,tuple(sources));self.assertEqual(len(work.sources),128)
            ingress=app.state.whole_mind_formation_ingress
            small=ingress.process_page(FormationWork(subject,(sources[0],sources[1])))
            self.responder.choice='decline';tick[0]+=1001
            result=ingress.run(small['opportunity'])
            self.assertEqual(result['result']['output']['recognition']['choice'],'decline')
            cursor=0;opportunities=[]
            while cursor is not None:
                page=ingress.process_page(work,cursor=cursor)
                opportunities.append(page['opportunity']);cursor=page['continuation']
            self.assertEqual(len(set(opportunities)),8)
            self.assertEqual(self.adapter.calls,65,'Neutral processing must not invoke responder')
            # Maximum engineering page may exceed the existing spend request
            # bound. Rejection is legal and must not strip sources to fit.
            self.responder.choice='decline'
            tick[0]+=1001
            from app.whole_mind.budget import BudgetError
            with self.assertRaisesRegex(BudgetError,'Aggregate request limit'):
                ingress.run(opportunities[0])
            self.assertEqual(self.adapter.calls,65)
            subset=ingress.process_page(FormationWork(subject,(sources[1],)))
            self.assertIsNone(subset['opportunity'],'Window regrouping cannot issue new independent review')
        counts=FormationWorkRepository(self.c).audit_recovery_state()
        self.assertEqual(counts,(3,10,9))
        tools=configured_age_tools();self.assertIsNotNone(tools)
        root=Path(self.tmp.name);_,revision=create_clean_test_checkout(root)
        summary=audit_database(self.path,repository_revision=revision)
        self.assertEqual(summary.counts['home_reply_acceptances'],64)
        self.assertEqual(summary.counts['whole_mind_reply_bindings'],64)
        manifest=PrivateRecoveryManifest.create(backup_id=str(uuid.uuid4()),created_at_ms=1,
            repository_revision=revision.revision,database_size_bytes=self.path.stat().st_size,database_sha256='a'*64,
            migrations=summary.migrations,recovery_counts=summary.counts)
        for mode in ('old-v9','missing-class','unknown-class'):
            bad=manifest.as_value()
            if mode=='old-v9': bad['contract_version']='mori-silas-home-private-recovery-manifest-v9'
            elif mode=='missing-class': del bad['recovery_set']['counts']['whole_mind_formation_pages']
            else: bad['recovery_set']['counts']['unknown_authority']=0
            with self.assertRaises(RecoveryContractError): PrivateRecoveryManifest.parse(canonical_json_bytes(bad))
        identity=root/'temporary-age-identity';recipient=generate_pq_identity(tools.keygen,identity)
        artifact,receipt,target=root/'formation.age',root/'receipt.json',root/'restored.sqlite3'
        backup=create_encrypted_backup(source_database_path=self.path,encrypted_artifact_path=artifact,
            receipt_path=receipt,repository_revision=revision,age_tool=tools.verified,recipients=(recipient,),created_at_ms=1000)
        restored=restore_encrypted_backup(encrypted_artifact_path=artifact,receipt_path=receipt,identity_path=identity,
            target_database_path=target,repository_revision=revision,age_tool=tools.verified)
        self.assertEqual(backup.audit,restored.audit)
        with closing(connect_existing_database(target)) as c:
            self.assertEqual(FormationWorkRepository(c).audit_recovery_state(),counts)
            FormationRepository(c).audit_recovery_state()
        self.path=target;app=self.app(fixture.PacketResponder('no_proposal'))
        async with app.router.lifespan_context(app):
            _,response=await self.send(app,self.body('restore does not issue spend authority'))
            self.assertNotEqual(response['data']['turn']['status'],'completed')
        self.assertEqual(self.adapter.calls,0)
        with closing(connect_existing_database(target)) as c:
            self.assertTrue(BudgetRepository(c).read('control')['quarantined'])

    async def test_immutable_conflicts_and_missing_source_reader_fail_closed(self):
        app=self.app(fixture.PacketResponder('no_proposal'))
        self.formation.work_authority=lambda c,w:True
        self.formation.review_authority=lambda c,o:True
        async with app.router.lifespan_context(app):
            await self.send(app,self.body())
            page=app.state.whole_mind_formation_ingress.process_page(self.work())
            app.state.whole_mind_formation_ingress.run(page['opportunity'])
        tables=('home_reply_acceptances','mind_reply_bindings','mind_formation_materials','mind_formation_work',
                'mind_formation_pages','mind_formation_opportunities','mind_formation_results','mind_formation_uses','mind_formation_coverage')
        for table in tables:
            for statement in (f'DELETE FROM {table}',f'INSERT OR REPLACE INTO {table} SELECT * FROM {table}',
                              f'UPDATE {table} SET data_json=data_json'):
                with self.subTest(table=table,statement=statement),self.assertRaises(sqlite3.IntegrityError):
                    self.c.execute(statement)
            with self.assertRaises(sqlite3.OperationalError):self.c.execute(f'SELECT rowid FROM {table}')
        _,revision=create_clean_test_checkout(Path(self.tmp.name))
        audit_database(self.path,repository_revision=revision)
        sql=self.c.execute("SELECT sql FROM sqlite_master WHERE name='mind_reply_bindings_no_delete'").fetchone()[0]
        self.c.execute('DROP TRIGGER mind_reply_bindings_no_delete')
        self.c.execute('DELETE FROM mind_reply_bindings')
        self.c.execute(sql)
        with self.assertRaises(RecoveryAuditError):audit_database(self.path,repository_revision=revision)
