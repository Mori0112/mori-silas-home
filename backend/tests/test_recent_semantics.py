"""V2 real Home lifecycle witnesses; not V3 scale or semantic-model tests."""
import asyncio
import json
import sqlite3
import time
import unittest
import uuid
from dataclasses import replace
from contextlib import closing

from app.db.connection import connect_existing_database, immediate_transaction
from app.whole_mind.raw_evidence import HomeTurnSubmitMoriMessageSourceRef
from app.whole_mind.raw_evidence_repository import RawEvidenceRepository
from app.whole_mind.source_lineage import EvidenceUse, EvidenceUsePurpose, SourceChangeRejected
from app.whole_mind.recent_disclosure import DisclosureRepository, DisclosureChange
from app.whole_mind.identity import CANONICAL_SILAS_SUBJECT_ID as SUBJECT
from tests import test_recent_disclosure as fixture
from source_lineage_test_support import ControlledSourceChangeAuthority, approval, change_for


class BasisAuthority(ControlledSourceChangeAuthority):
    def resolve_basis_disclosure(self, operation):
        return self.resolve(operation)


class RecentSemanticsTests(unittest.IsolatedAsyncioTestCase):
    setUp=fixture.RecentDisclosureTests.setUp
    body=fixture.RecentDisclosureTests.body
    send=fixture.RecentDisclosureTests.send
    app=fixture.RecentDisclosureTests.app
    indirect_chain=fixture.RecentDisclosureTests.indirect_chain
    no_indirect_disclosure=fixture.RecentDisclosureTests.no_indirect_disclosure

    def evidence(self,message):
        return RawEvidenceRepository(self.c).get_by_source(SUBJECT,
            HomeTurnSubmitMoriMessageSourceRef.from_database(message))

    async def pair(self):
        app=self.app(); results=[]
        async with app.router.lifespan_context(app):
            for text in ('原来说周三，保留当时表达。','更正为周四，只更正依据。'):
                _,r=await self.send(app,self.body(text));self.assertEqual(r['data']['turn']['status'],'completed',r)
                results.append(r['data'])
        return results

    async def test_explicit_basis_correction_preserves_conversation_not_fact_permission(self):
        results=await self.pair()
        old,new=[self.evidence(r['mori_messages'][0]['id']) for r in results]
        change=change_for(old,new)
        writer=RawEvidenceRepository(self.c,source_change_authority=BasisAuthority(approval(change)))
        writer.record_basis_correction(change)
        owner=RawEvidenceRepository(self.c)
        for purpose in (EvidenceUsePurpose.EVIDENTIAL_SUPPORT,EvidenceUsePurpose.DECISION_REASON,
                        EvidenceUsePurpose.AUTHORIZATION_PREREQUISITE,EvidenceUsePurpose.SEMANTIC_CONTENT):
            self.assertFalse(owner.check_current_use(old.id,EvidenceUse(purpose,time.time_ns()//1000000)).allowed)
        app=self.app()
        async with app.router.lifespan_context(app):_,r=await self.send(app,self.body('继续刚才的更正经过'))
        self.assertEqual(r['data']['turn']['status'],'completed',r)
        expected={m['id'] for result in results for key in ('mori_messages','silas_messages') for m in result[key]}
        actual={m['id'] for m in self.adapter.received[-1]['messages']}
        print('V2_BASIS='+json.dumps(dict(expected=sorted(expected),actual=sorted(actual),controlled=self.adapter.calls,legacy=self.provider.calls)),flush=True)
        self.assertTrue(expected<=actual,'Explicit source-owner basis correction lost accepted conversation')
        self.assertEqual((self.adapter.calls,self.provider.calls),(1,0))

    async def test_basis_requires_separate_authority_replay_and_old_ambiguity_not_relabelled(self):
        results=await self.pair()
        old,new=[self.evidence(r['mori_messages'][0]['id']) for r in results]
        change=change_for(old,new);accepted=approval(change)
        writer=RawEvidenceRepository(self.c,source_change_authority=ControlledSourceChangeAuthority(accepted))
        with self.assertRaises(SourceChangeRejected):writer.record_basis_correction(change)
        self.assertEqual(self.c.execute('SELECT count(*) FROM mind_evidence_source_lineage').fetchone()[0],0)
        writer.record_source_change(change)
        writer=RawEvidenceRepository(self.c,source_change_authority=BasisAuthority(accepted))
        with self.assertRaises(SourceChangeRejected):writer.record_basis_correction(change)
        self.assertEqual(self.c.execute('SELECT count(*) FROM mind_recent_basis_changes').fetchone()[0],0)
        row=self.c.execute('SELECT * FROM mind_evidence_source_lineage').fetchone()
        with self.assertRaises(sqlite3.DatabaseError):
            self.c.execute('INSERT INTO mind_recent_basis_changes VALUES(?,?,?,?,?,?)',
                (row['operation_id'],row['subject_id'],row['request_sha256'],row['source_event_id'],row['configuration_generation'],'basis-correction-disclosure-v1'))
        app=self.app()
        async with app.router.lifespan_context(app):_,r=await self.send(app,self.body('旧更正不自动获披露许可'))
        self.assertEqual(r['data']['turn']['status'],'completed',r)
        self.assertEqual([m['content'] for m in self.adapter.received[-1]['messages']],['旧更正不自动获披露许可'])

    async def test_basis_atomic_rollback_immutable_and_exact_replay(self):
        from unittest.mock import patch
        results=await self.pair()
        old,new=[self.evidence(r['mori_messages'][0]['id']) for r in results]
        change=change_for(old,new)
        writer=RawEvidenceRepository(self.c,source_change_authority=BasisAuthority(approval(change)))
        with patch('app.whole_mind.recent_source_change.accept_basis',side_effect=RuntimeError('before classification')):
            with self.assertRaises(RuntimeError):writer.record_basis_correction(change)
        self.assertEqual(self.c.execute('SELECT count(*) FROM mind_evidence_source_lineage').fetchone()[0],0)
        self.assertEqual(self.evidence(results[0]['mori_messages'][0]['id']),old)
        first=writer.record_basis_correction(change)
        self.assertEqual(writer.record_basis_correction(change),first)
        for sql in ('DELETE FROM mind_recent_basis_changes','UPDATE mind_recent_basis_changes SET protocol=protocol',
                    'INSERT OR REPLACE INTO mind_recent_basis_changes SELECT * FROM mind_recent_basis_changes'):
            with self.assertRaises(sqlite3.DatabaseError):self.c.execute(sql)
        self.assertEqual(self.c.execute('SELECT count(*) FROM mind_recent_basis_changes').fetchone()[0],1)

    async def test_timed_multiple_restrictions_preserve_indirect_roots_and_end_independently(self):
        a,b,c=await self.indirect_chain()
        origin=time.time_ns()//1000000
        for lo,hi in ((100,200),(150,300)):
            change=DisclosureChange(str(uuid.uuid4()),SUBJECT.to_database(),a,origin+lo,origin+hi)
            DisclosureRepository(self.c,lambda c,v:v==change).restrict(change)
        for offset,blocked in ((99,False),(100,True),(200,True),(300,False)):
            await asyncio.sleep(1.05)
            app=self.app();self.scene.clock=lambda:origin+offset
            async with app.router.lifespan_context(app):_,r=await self.send(app,self.body('继续'))
            self.assertEqual(r['data']['turn']['status'],'completed',r)
            ids={m['id'] for m in self.adapter.received[-1]['messages']}
            if blocked:self.assertFalse(ids.intersection({a,b,c}))
            else:self.assertIn(c,ids)
            self.assertEqual((self.adapter.calls,self.provider.calls),(1,0))
        self.assertEqual(self.c.execute('SELECT count(*) FROM mind_recent_restrictions').fetchone()[0],2)

    async def test_home_changes_off_shadow_before_a1_sync_and_new_clean_work(self):
        from app.db.repositories import MessageRepository
        from tests import test_scene_dispatch
        a,b,c=await self.indirect_chain()
        head=self.evidence(a).current_head_version
        for mode in ('off','shadow'):
            app=test_scene_dispatch.SceneDispatchTests.app(self,mode=mode)
            async with app.router.lifespan_context(app):
                # Home's own operation, no new Mind write while stopped.
                before=self.c.execute('SELECT count(*) FROM mind_recent_restrictions').fetchone()[0]
                if mode=='off':MessageRepository(self.c).soft_delete(a)
                self.assertEqual(self.evidence(a).current_head_version,head)
                self.assertEqual(self.c.execute('SELECT count(*) FROM mind_recent_restrictions').fetchone()[0],before)
        await self.no_indirect_disclosure({a,b,c})

    async def test_future_event_effective_at_final_acceptance_refuses_reply_not_consumption(self):
        app=self.app();now=[time.time_ns()//1000000];self.scene.clock=lambda:now[0]
        def hook(phase):
            if phase=='context_before_reply':
                root=self.adapter.received[-1]['messages'][-1]['id']
                change=DisclosureChange(str(uuid.uuid4()),SUBJECT.to_database(),root,now[0]+1)
                with closing(connect_existing_database(self.path)) as c:
                    DisclosureRepository(c,lambda c,v:v==change).restrict(change)
                now[0]+=1
        self.scene.phase_hook=hook
        async with app.router.lifespan_context(app):_,r=await self.send(app,self.body('限制先成立不能接受回复'))
        self.assertEqual(r['data']['turn']['status'],'failed',r)
        self.assertEqual((self.adapter.calls,self.provider.calls),(1,0))
        self.assertEqual(r['data']['silas_messages'],[])
        self.assertEqual(self.c.execute("SELECT count(*) FROM mind_budget_heads WHERE json_extract(data_json,'$.state')='settled'").fetchone()[0],1)

    async def test_nonempty_v22_forward_migration_preserves_histories_and_rolls_back(self):
        import shutil
        from pathlib import Path
        from app.db import migrator
        from tests import test_recent_owner_coverage
        old_source=test_recent_owner_coverage.OwnerCoverageTests.old_source
        await old_source(self,missing=False,quarantine=False,version=22,upgrade=False)
        def snapshot():
            return {r[0]:[tuple(v) for v in self.c.execute('SELECT * FROM "'+r[0]+'" ORDER BY 1')]
                    for r in self.c.execute("SELECT name FROM sqlite_schema WHERE type='table' AND name NOT LIKE 'sqlite_%'")}
        before=snapshot()
        bad=Path(self.tmp.name)/'bad23';shutil.copytree(migrator.MIGRATIONS_DIR,bad)
        sql=bad/'0023_recent_basis.sql';sql.write_bytes(sql.read_bytes()+b'\nSELECT deliberate_failure;\n')
        with self.assertRaises(migrator.MigrationError):migrator.upgrade_database(self.path,migrations_dir=bad)
        self.assertEqual(snapshot(),before)
        self.assertEqual(migrator.upgrade_database(self.path).applied_versions,
                         tuple(m.version for m in migrator.load_migrations() if m.version>22))
        after=snapshot()
        for table,rows in before.items():
            self.assertEqual([r for r in after[table] if r[0]<=22] if table=='schema_migrations' else after[table],rows,table)
        self.assertEqual(after['mind_recent_basis_changes'],[])
        self.assertEqual(migrator.upgrade_database(self.path).applied_versions,())
