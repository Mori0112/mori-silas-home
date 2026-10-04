"""RD-V1-1/2 limited acceptance regression. No V2/V3 scale or C1 fallback."""
import json
import sqlite3
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from app.db.connection import connect_existing_database, immediate_transaction
from app.db import migrator
from app.whole_mind.recent_disclosure import DisclosureRepository
from app.whole_mind.identity import CANONICAL_SILAS_SUBJECT_ID as SUBJECT
from tests import test_recent_disclosure as disclosure_fixture


class OwnerCoverageTests(unittest.IsolatedAsyncioTestCase):
    setUp=disclosure_fixture.RecentDisclosureTests.setUp
    body=disclosure_fixture.RecentDisclosureTests.body
    send=disclosure_fixture.RecentDisclosureTests.send
    app=disclosure_fixture.RecentDisclosureTests.app
    old_source=disclosure_fixture.RecentDisclosureTests.old_source
    chain=disclosure_fixture.RecentDisclosureTests.chain
    indirect_chain=disclosure_fixture.RecentDisclosureTests.indirect_chain
    no_indirect_disclosure=disclosure_fixture.RecentDisclosureTests.no_indirect_disclosure
    restrict=disclosure_fixture.RecentDisclosureTests.restrict

    def values(self,reply):
        return tuple(self.c.execute('SELECT target,subject_id,scene_id,call_digest,count(*) '
            'FROM mind_recent_expected_edges WHERE target=? GROUP BY target,subject_id,scene_id,call_digest',(reply,)).fetchone())

    def insert_strict(self,c,values):
        c.execute('INSERT INTO mind_recent_owner_coverage(target,subject_id,scene_id,call_digest,input_count) VALUES(?,?,?,?,?)',values)

    def counts(self,reply):
        return tuple(self.c.execute('SELECT count(*) FROM '+table+' WHERE target=?',(reply,)).fetchone()[0]
                     for table in ('mind_recent_owner_coverage','mind_recent_coverage','mind_recent_edges','mind_recent_owner_pending'))

    async def test_callback_missing_exception_false_and_normal_owner(self):
        _,reply=await self.old_source(missing=False,quarantine=False)
        values=self.values(reply)
        before=self.counts(reply)
        self.assertEqual(before,(0,0,0,1))
        with closing(connect_existing_database(self.path)) as other:
            for function in (None, lambda *args: (_ for _ in ()).throw(ValueError('reader unavailable')),lambda *args:0):
                other.create_function('recent_owner_verify',5,function)
                with self.assertRaises(sqlite3.DatabaseError):
                    with immediate_transaction(other): self.insert_strict(other,values)
                self.assertEqual(self.counts(reply),before)
        # No supplied permission bool: the installed callback independently
        # reads exact Home/Scene/Budget/Input owners even for direct SQL INSERT.
        DisclosureRepository(self.c)
        with immediate_transaction(self.c): self.insert_strict(self.c,values)
        self.assertEqual(self.counts(reply),(1,1,1,0))
        with self.assertRaises(sqlite3.DatabaseError):
            with immediate_transaction(self.c): self.insert_strict(self.c,values)

    async def test_failed_transaction_leaves_no_partial_coverage_or_edges(self):
        _,reply=await self.old_source(missing=False,quarantine=False)
        repo=DisclosureRepository(self.c);before=self.counts(reply)
        with self.assertRaises(sqlite3.DatabaseError):
            with immediate_transaction(self.c):
                repo.cover(reply,SUBJECT.to_database())
                self.assertEqual(self.counts(reply),(1,1,1,0))
                self.c.execute('SELECT no_such_function()')
        self.assertEqual(self.counts(reply),before)
        # Wrong count/version binding never clears pending, even on a trusted connection.
        wrong=list(self.values(reply)); wrong[-1]+=1
        with self.assertRaises(sqlite3.DatabaseError):
            with immediate_transaction(self.c): self.insert_strict(self.c,wrong)
        self.assertEqual(self.counts(reply),before)
        with immediate_transaction(self.c): repo.cover(reply,SUBJECT.to_database())
        self.assertEqual(self.counts(reply),(1,1,1,0))

    async def test_missing_verifier_fails_actual_entry_without_fallback(self):
        _,reply=await self.old_source(missing=False,quarantine=False)
        for missing in (True,False):
            def install(c,repo):
                if not missing:
                    c.create_function('recent_owner_verify',5,lambda *args: (_ for _ in ()).throw(ValueError('reader failed')))
            app=self.app()
            with patch('app.whole_mind.recent_disclosure.install_owner_verifier',side_effect=install):
                async with app.router.lifespan_context(app):
                    _,result=await self.send(app,self.body('不得经过缺失的 reader'))
            self.assertEqual(result['data']['turn']['status'],'failed',result)
            self.assertEqual((self.adapter.calls,self.provider.calls),(0,0))
            self.assertEqual(result['data']['silas_messages'],[])
            self.assertEqual(self.counts(reply),(0,0,0,1))
        app=self.app()
        async with app.router.lifespan_context(app):
            _,result=await self.send(app,self.body('合法连接可以继续'))
        self.assertEqual(result['data']['turn']['status'],'completed',result)
        self.assertEqual((self.adapter.calls,self.provider.calls),(1,0))

    async def test_actual_indirect_quarantine_keeps_clean_new_input(self):
        from app.whole_mind.raw_evidence import HomeTurnSubmitMoriMessageSourceRef
        from app.whole_mind.raw_evidence_repository import RawEvidenceRepository
        a,b,c=await self.indirect_chain()
        # Home journal is real too. A1 independently records the mismatch; its
        # accepted event must not be rolled back when later reading is refused.
        self.c.execute('UPDATE messages SET group_id=?,version=version+1 WHERE id=?',('changed',a))
        owner=RawEvidenceRepository(self.c)
        record=owner.get_by_source(SUBJECT,HomeTurnSubmitMoriMessageSourceRef.from_database(a))
        updated=owner.synchronize_source_validity(record.id,expected_head_version=record.current_head_version)
        self.assertEqual(updated.current_use_eligibility.value,'quarantined')
        await self.no_indirect_disclosure({a,b,c})
        self.assertEqual(owner.get_by_id(record.id),updated)
        self.assertIsNotNone(self.c.execute("SELECT id FROM mind_recent_restrictions WHERE origin_key LIKE 'a1-validity:%'").fetchone())
        self.assertEqual([m['content'] for m in self.adapter.received[-1]['messages']],['D'*2000])

    async def test_nonempty_weak_21_forward_rollback_and_no_implicit_trust(self):
        import shutil
        _,reply=await self.old_source(missing=False,quarantine=False,version=21,upgrade=False)
        # Genuine accepted legacy owner history; only its old weak projection
        # is inserted by the exact 0021 SQL protocol. No domain result is forged.
        self.c.execute('INSERT INTO mind_recent_coverage VALUES(?,?,?,?,?)',self.values(reply))
        def snapshot():
            names=[r[0] for r in self.c.execute("SELECT name FROM sqlite_schema WHERE type='table' AND name NOT LIKE 'sqlite_%'")]
            return {n:sorted((tuple(r) for r in self.c.execute('SELECT * FROM "'+n+'"')),key=repr) for n in names}
        before=snapshot()
        bad=Path(self.tmp.name)/'broken-22';shutil.copytree(migrator.MIGRATIONS_DIR,bad)
        file=bad/'0022_recent_owner_coverage.sql';file.write_bytes(file.read_bytes()+b'\nSELECT deliberate_failure;\n')
        with self.assertRaises(migrator.MigrationError):migrator.upgrade_database(self.path,migrations_dir=bad)
        self.assertEqual(snapshot(),before)
        self.assertEqual(migrator.upgrade_database(self.path).applied_versions,
                         tuple(m.version for m in migrator.load_migrations() if m.version>21))
        after=snapshot()
        for name,rows in before.items():
            if name=='mind_recent_pending_coverage':
                # 0026 repairs this old weak, already-cleared projection from
                # independently accepted targets. No accepted history changes.
                self.assertEqual(after[name],[(reply,)])
                with self.assertRaises(sqlite3.IntegrityError):
                    self.c.execute('DELETE FROM mind_recent_pending_coverage WHERE target=?',(reply,))
                continue
            self.assertEqual([r for r in after[name] if r[0]<=21] if name=='schema_migrations' else after[name],rows,name)
        self.assertEqual(self.counts(reply),(0,1,1,1))
        self.assertEqual(migrator.upgrade_database(self.path).applied_versions,())
        app=self.app()
        async with app.router.lifespan_context(app):_,result=await self.send(app,self.body('合法旧来源正对照'))
        self.assertEqual(result['data']['turn']['status'],'completed',result)
        self.assertIn(reply,{m['id'] for m in self.adapter.received[-1]['messages']})
        self.assertEqual(self.counts(reply),(1,1,1,0))
        print('RD_V1_22_UPGRADE=nonempty weak21 preserved; failed migration rolled back; strict not auto-filled; legitimate readback accepted',flush=True)

    async def test_weak_missing_owner_never_authorizes_actual_home(self):
        _,reply=await self.old_source(missing=True,version=21,upgrade=False)
        # Preserve the actual weak-v21 defect as an installed preimage. The old
        # SQL accepts it although the real source owner cannot read its input.
        self.c.execute('INSERT INTO mind_recent_coverage VALUES(?,?,?,?,?)',self.values(reply))
        migrator.upgrade_database(self.path)
        before=self.counts(reply)
        self.assertEqual(before,(0,1,1,1))
        repo=DisclosureRepository(self.c)
        with self.assertRaises(sqlite3.DatabaseError):
            with immediate_transaction(self.c):self.insert_strict(self.c,self.values(reply))
        self.assertEqual(self.counts(reply),before)
        app=self.app()
        async with app.router.lifespan_context(app):_,result=await self.send(app,self.body('弱覆盖不能授权'))
        self.assertEqual(result['data']['turn']['status'],'failed',result)
        self.assertEqual((self.adapter.calls,self.provider.calls),(0,0))
        self.assertEqual(result['data']['silas_messages'],[])
        self.assertEqual(self.counts(reply),before)

    async def test_parent_before_child_and_no_recursive_ancestor_rescan(self):
        _,replies=await self.chain()
        repo=DisclosureRepository(self.c)
        before=[self.counts(r) for r in replies]
        # Deliberate fixture corruption in a rolled-back transaction: remove
        # ONLY the new verified projection, keep genuine call/use/Home owners
        # and weak edges. It must not become a trusted induction base.
        trigger=self.c.execute("SELECT sql FROM sqlite_schema WHERE name='recent_owner_no_delete'").fetchone()[0]
        self.c.execute('BEGIN IMMEDIATE')
        try:
            self.c.execute('DROP TRIGGER recent_owner_no_delete')
            self.c.execute('DELETE FROM mind_recent_owner_coverage')
            self.c.execute(trigger)
            for child in replies[1:]:
                with self.assertRaises(sqlite3.DatabaseError):self.insert_strict(self.c,self.values(child))
                self.assertEqual(self.counts(child)[0],0)
            for target in replies:
                with patch.object(repo,'_owner_inputs',wraps=repo._owner_inputs) as reads:
                    repo.cover(target,SUBJECT.to_database())
                actual_parents={r[0] for r in self.c.execute("SELECT e.source FROM mind_recent_expected_edges e JOIN messages m ON m.id=e.source WHERE e.target=? AND m.role='silas'",(target,))}
                # Each of cover preflight + SQL callback visits just this
                # owner's direct inputs and direct producing parents once.
                self.assertEqual(len(reads.call_args_list),2*(1+len(actual_parents)))
                self.assertEqual({c.args[0] for c in reads.call_args_list},{target,*actual_parents})
                self.assertEqual(self.counts(target)[0],1)
        finally:self.c.rollback()
        self.assertEqual([self.counts(r) for r in replies],before)

    async def test_filtered_input_cannot_disappear_from_pending_or_acceptance(self):
        _,reply=await self.old_source(missing=False,quarantine=False)
        values=self.values(reply);before=self.counts(reply)
        DisclosureRepository(self.c)
        self.c.execute('BEGIN IMMEDIATE')
        try:
            # Corrupt the derived view, not the real owner inputs. This models
            # the filtered-input gap; strict acceptance cannot trust the view.
            self.c.execute('DROP VIEW mind_recent_expected_edges')
            self.c.execute('CREATE VIEW mind_recent_expected_edges AS SELECT subject_id,target,source,source_version,scene_id,call_digest,ordinal,reference_json FROM (SELECT NULL AS subject_id,NULL AS target,NULL AS source,NULL AS source_version,NULL AS scene_id,NULL AS call_digest,NULL AS ordinal,NULL AS reference_json) WHERE 0')
            self.assertEqual(self.counts(reply),before)
            with self.assertRaises(sqlite3.DatabaseError):self.insert_strict(self.c,values)
            self.assertEqual(self.counts(reply),before)
        finally:self.c.rollback()

    async def test_a1_only_indirect_projection_without_home_journal_help(self):
        from app.whole_mind.raw_evidence import HomeTurnSubmitMoriMessageSourceRef
        from app.whole_mind.raw_evidence_repository import RawEvidenceRepository
        a,b,c=await self.indirect_chain()
        # Controlled absence-of-journal witness, complementary to the genuine
        # v20 -> v22 upgrade test (not itself claimed to be an old-runtime run).
        # Real Home inputs and real A1 mismatch transition; no fake owner result.
        trigger=self.c.execute("SELECT sql FROM sqlite_schema WHERE name='home_recent_update'").fetchone()[0]
        with immediate_transaction(self.c):
            self.c.execute('DROP TRIGGER home_recent_update')
            self.c.execute('UPDATE messages SET group_id=?,version=version+1 WHERE id=?',('old-unobserved-change',a))
            self.c.execute(trigger)
        self.assertEqual(self.c.execute("SELECT count(*) FROM home_recent_changes WHERE kind='restriction'").fetchone()[0],0)
        owner=RawEvidenceRepository(self.c)
        record=owner.get_by_source(SUBJECT,HomeTurnSubmitMoriMessageSourceRef.from_database(a))
        updated=owner.synchronize_source_validity(record.id,expected_head_version=record.current_head_version)
        self.assertEqual(updated.current_use_eligibility.value,'quarantined')
        await self.no_indirect_disclosure({a,b,c})
        origins=[tuple(r) for r in self.c.execute('SELECT origin,origin_key FROM mind_recent_restrictions')]
        self.assertEqual(len(origins),1)
        self.assertEqual(origins[0][0],'controlled');self.assertTrue(origins[0][1].startswith('a1-validity:'))
        self.assertEqual(owner.get_by_id(record.id),updated)

    async def test_same_transaction_owner_preimage_corruption_rejects_first_insert(self):
        _,replies=await self.chain();target=replies[-1]
        values=self.values(target);repo=DisclosureRepository(self.c)
        before=self.counts(target)
        scene=values[2]
        call=json.loads(self.c.execute('SELECT data_json FROM mind_context_calls WHERE scene_id=?',(scene,)).fetchone()[0])
        # Isolated corruption fixtures. Restore all guards before asking the
        # real SQL callback; each savepoint rollback restores the original DB.
        cases=(('mind_scenes','id',scene),('mind_budget_heads','id',call['reservation']),
               ('mind_context_calls','scene_id',scene),('mind_context_uses','scene_id',scene))
        for table,key,value in cases:
            with self.subTest(owner=table):
                self.c.execute('SAVEPOINT preimage')
                try:
                    guard=self.c.execute("SELECT sql FROM sqlite_schema WHERE name='recent_owner_no_delete'").fetchone()[0]
                    self.c.execute('DROP TRIGGER recent_owner_no_delete')
                    self.c.execute('DELETE FROM mind_recent_owner_coverage WHERE target=?',(target,))
                    self.c.execute(guard)
                    triggers=[tuple(r) for r in self.c.execute("SELECT name,sql FROM sqlite_schema WHERE type='trigger' AND tbl_name=?",(table,))]
                    for name,_ in triggers:self.c.execute('DROP TRIGGER "'+name+'"')
                    if table.startswith('mind_context_'):
                        # Keep the SQL closed header shape, corrupt its owner
                        # digest; do not disable CHECK constraints for a test.
                        self.c.execute('UPDATE '+table+' SET digest=? WHERE '+key+'=?',('0'*64,value))
                    else:
                        self.c.execute('UPDATE '+table+' SET data_json=? WHERE '+key+'=?',('{}',value))
                    for _,sql in triggers:self.c.execute(sql)
                    with self.assertRaises(sqlite3.DatabaseError):self.insert_strict(self.c,values)
                    self.assertEqual(self.counts(target)[0],0)
                finally:self.c.execute('ROLLBACK TO preimage');self.c.execute('RELEASE preimage')
                self.assertEqual(self.counts(target),before)

    def test_new_migration_lf_registry_and_checksum(self):
        import hashlib
        import shutil
        raw=(migrator.MIGRATIONS_DIR/'0022_recent_owner_coverage.sql').read_bytes()
        self.assertNotIn(b'\r',raw)
        self.assertEqual(self.c.execute('SELECT checksum FROM schema_migrations WHERE version=22').fetchone()[0],hashlib.sha256(raw).hexdigest())
        changed=Path(self.tmp.name)/'changed-checksum';shutil.copytree(migrator.MIGRATIONS_DIR,changed)
        (changed/'0022_recent_owner_coverage.sql').write_bytes(raw+b'\n-- checksum mismatch\n')
        with self.assertRaises(migrator.MigrationError):migrator.upgrade_database(self.path,migrations_dir=changed)
