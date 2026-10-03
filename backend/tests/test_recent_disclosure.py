"""G0 limited candidate: real Home/SQLite, no C1 proof fallback."""
import unittest
import json
import sqlite3
import uuid
from contextlib import closing
from unittest.mock import patch

from app.db.connection import immediate_transaction, connect_existing_database
from app.whole_mind.identity import CANONICAL_SILAS_SUBJECT_ID as SUBJECT
from app.whole_mind.recent_disclosure import DisclosureRepository, DisclosureChange
from app.whole_mind.context_runtime import ContextAdapter, ContextComposition
from app.whole_mind.scene_runtime import SceneComposition
from app.db.repositories import MessageRepository
from tests import test_scene_dispatch as fixture


class RecentDisclosureTests(unittest.IsolatedAsyncioTestCase):
    setUp = fixture.SceneDispatchTests.setUp
    body = fixture.SceneDispatchTests.body
    send = fixture.SceneDispatchTests.send

    def app(self):
        self.adapter = ContextAdapter()
        self.context = ContextComposition(lambda *args: True, enabled=True)
        # Trusted app composition only; not a request/provider field. The initial
        # red witness proves that the old runtime ignores this proposed profile.
        self.context.recent_disclosure = True
        self.scene = SceneComposition(enabled=True, context=self.context)
        return fixture.SceneDispatchTests.app(self, adapter=self.adapter, scene=self.scene)

    async def test_real_home_g0_never_enters_frozen_c1(self):
        app = self.app()
        with patch('app.whole_mind.context_checks.CheckService.prepare',
                   side_effect=AssertionError('Frozen C1 reached')) as frozen:
            async with app.router.lifespan_context(app):
                _, result = await self.send(app, self.body('受控近期阅读，不使用旧C1'))
        self.assertEqual(result['data']['turn']['status'], 'completed', result)
        self.assertEqual(frozen.call_count, 0)
        self.assertEqual(self.adapter.calls, 1)
        self.assertEqual(self.provider.calls, 0)
        self.assertEqual(self.c.execute('SELECT COUNT(*) FROM mind_context_uses').fetchone()[0], 1)

    async def chain(self):
        app = self.app()
        turns = []
        async with app.router.lifespan_context(app):
            for text in ('A：原始独立输入', 'B：接着说', 'C：继续'):
                _, result = await self.send(app, self.body(text))
                self.assertEqual(result['data']['turn']['status'], 'completed', result)
                turns.append(result['data']['turn']['id'])
        root = self.c.execute("SELECT id FROM messages WHERE turn_id=? AND role='mori'", (turns[0],)).fetchone()[0]
        replies = [self.c.execute("SELECT id FROM messages WHERE turn_id=? AND role='silas'", (t,)).fetchone()[0] for t in turns]
        return root, replies

    def restrict(self, root):
        change = DisclosureChange(str(uuid.uuid4()), SUBJECT.to_database(), root, 0)
        return DisclosureRepository(self.c, lambda c, value: value == change).restrict(change)

    async def test_v1_exact_coverage_immutable_edges_no_forged_done(self):
        root, replies = await self.chain()
        repo = DisclosureRepository(self.c)
        key = self.restrict(root)
        with self.assertRaises(sqlite3.IntegrityError):
            self.c.execute('INSERT INTO mind_recent_closed VALUES(?)', (key,))
        for sql, args in (
            ('DELETE FROM mind_recent_edges WHERE target=?', (replies[-1],)),
            ('UPDATE mind_recent_walk SET cursor=? WHERE restriction_id=?', ('zzzz', key)),
            ('DELETE FROM mind_recent_walk WHERE restriction_id=?', (key,)),
            ('INSERT OR REPLACE INTO mind_recent_coverage SELECT * FROM mind_recent_coverage WHERE target=?', (replies[-1],)),
            ('UPDATE mind_recent_coverage SET input_count=1 WHERE target=?', (replies[-1],)),
        ):
            with self.assertRaises(sqlite3.IntegrityError):
                self.c.execute(sql, args)
        pages = 0
        while True:
            with immediate_transaction(self.c):
                count = repo.page()
            if count is None: break
            pages += 1
            self.assertLess(pages, 20)
        reached = {r[0] for r in self.c.execute('SELECT node FROM mind_recent_walk WHERE restriction_id=?', (key,))}
        self.assertTrue({root, *replies} <= reached)
        self.assertIsNotNone(self.c.execute('SELECT 1 FROM mind_recent_closed WHERE restriction_id=?',(key,)).fetchone())
        # Existing fields cannot be relabelled as another event/page.
        with self.assertRaises(sqlite3.IntegrityError):
            self.c.execute('UPDATE mind_recent_walk SET restriction_id=? WHERE restriction_id=?', ('forged',key))
        print('V1_CLOSURE='+json.dumps(dict(pages=pages,reached=len(reached),replies=len(replies))),flush=True)

    async def test_v1_restriction_commits_before_reply_acceptance(self):
        app = self.app()
        roots = []
        def hook(phase):
            if phase == 'context_before_reply':
                # Separate real SQLite connection, not an in-memory guard flag.
                with closing(connect_existing_database(self.path)) as c:
                    root = c.execute("SELECT id FROM messages WHERE role='mori' ORDER BY created_at_ms DESC LIMIT 1").fetchone()[0]
                    change = DisclosureChange(str(uuid.uuid4()),SUBJECT.to_database(),root,0)
                    DisclosureRepository(c,lambda c,value:value==change).restrict(change)
                    roots.append(root)
        self.scene.phase_hook = hook
        async with app.router.lifespan_context(app):
            _, result = await self.send(app,self.body('已交接后禁止新的接受'))
        self.assertEqual(result['data']['turn']['status'],'failed',result)
        self.assertEqual(self.adapter.calls,1)
        self.assertEqual(self.provider.calls,0)
        self.assertEqual(self.c.execute("SELECT COUNT(*) FROM messages WHERE role='silas'").fetchone()[0],0)
        self.assertEqual(self.c.execute('SELECT COUNT(*) FROM mind_recent_restrictions').fetchone()[0],1)
        self.assertEqual(self.c.execute("SELECT COUNT(*) FROM mind_budget_heads WHERE json_extract(data_json,'$.state')='settled'").fetchone()[0],1)

    async def test_v1_source_authority_and_subject_reject_before_write(self):
        root, _ = await self.chain()
        before = self.c.total_changes
        value = DisclosureChange(str(uuid.uuid4()),str(uuid.uuid4()),root,0)
        with self.assertRaises(ValueError):
            DisclosureRepository(self.c,lambda *args:True).restrict(value)
        self.assertEqual(self.c.total_changes,before)
        value = DisclosureChange(str(uuid.uuid4()),SUBJECT.to_database(),root,0)
        with self.assertRaises(ValueError):
            DisclosureRepository(self.c).restrict(value)
        self.assertEqual(self.c.total_changes,before)

    async def test_v1_new_clean_input_has_no_restricted_parents(self):
        root, replies = await self.chain()
        self.restrict(root)
        # New work is accepted by the same real Home/Budget composition; it
        # consumes only its current clean input and truthfully reports the gap.
        import asyncio
        await asyncio.sleep(1.05)
        app = self.app()
        async with app.router.lifespan_context(app):
            _, result = await self.send(app,self.body('独立的新消息'))
        self.assertEqual(result['data']['turn']['status'],'completed',result)
        sent = self.adapter.received[-1]
        self.assertEqual([m['content'] for m in sent['messages']],['独立的新消息'])
        self.assertEqual(sent['omission'],'recent_source_gap')
        self.assertEqual(self.adapter.calls,1)
        self.assertEqual(self.c.execute('SELECT COUNT(*) FROM mind_context_uses').fetchone()[0],4)
        target=result['data']['silas_messages'][0]['id']
        parents={r[0] for r in self.c.execute('SELECT source FROM mind_recent_edges WHERE target=?',(target,))}
        self.assertEqual(parents,{result['data']['mori_messages'][0]['id']})
        self.assertTrue(all(self.c.execute('SELECT 1 FROM messages WHERE id=?',(r,)).fetchone() for r in replies))

    async def test_v1_legacy_provider_ancestry_is_not_an_independent_leaf(self):
        legacy = fixture.SceneDispatchTests.app(self)
        async with legacy.router.lifespan_context(legacy):
            _, result = await self.send(legacy, self.body('旧 provider 的真实来源 A'))
        self.assertEqual(result['data']['turn']['status'],'completed',result)
        root = result['data']['mori_messages'][0]['id']
        old_reply = result['data']['silas_messages'][0]['id']
        app = self.app()
        async with app.router.lifespan_context(app):
            _, result = await self.send(app,self.body('B 实际看过旧回复'))
        self.assertEqual(result['data']['turn']['status'],'completed',result)
        self.assertIn(old_reply,{m['id'] for m in self.adapter.received[-1]['messages']})
        reply = result['data']['silas_messages'][0]['id']
        key=self.restrict(root)
        repo=DisclosureRepository(self.c)
        with immediate_transaction(self.c):
            for _ in range(12):
                if repo.page() is None: break
            else: self.fail('Finite closure did not finish')
        self.assertTrue({root,old_reply,reply} <= {r[0] for r in self.c.execute(
            'SELECT node FROM mind_recent_walk WHERE restriction_id=?',(key,))})

    async def test_v1_nonempty_upgrade_rollback_and_old_home_restriction(self):
        from app.db import migrator
        from pathlib import Path
        import shutil
        old_dir=Path(self.tmp.name)/'old-migrations'; old_dir.mkdir()
        for migration in migrator.MIGRATIONS_DIR.glob('*.sql'):
            if int(migration.name[:4])<=20: shutil.copy2(migration,old_dir/migration.name)
        self.c.close()
        self.path=Path(self.tmp.name)/'old.sqlite3'
        load=migrator.load_migrations
        with patch.object(migrator,'load_migrations',side_effect=lambda directory=migrator.MIGRATIONS_DIR:
                          load(old_dir if directory==migrator.MIGRATIONS_DIR else directory)):
            migrator.initialize_database(self.path)
            self.c=connect_existing_database(self.path); self.addCleanup(self.c.close)
            app=fixture.SceneDispatchTests.app(self)
            async with app.router.lifespan_context(app):
                _, result=await self.send(app,self.body('旧库已有的合法真实接受'))
            self.assertEqual(result['data']['turn']['status'],'completed',result)
            root=result['data']['mori_messages'][0]['id']
            MessageRepository(self.c).soft_delete(root)
        def old_state():
            tables=[r[0] for r in self.c.execute("SELECT name FROM sqlite_schema WHERE type='table' AND name NOT LIKE 'sqlite_%'")]
            return {name:sorted((tuple(r) for r in self.c.execute('SELECT * FROM "'+name+'"')),key=repr) for name in tables}
        before=old_state()
        bad=Path(self.tmp.name)/'bad'; shutil.copytree(migrator.MIGRATIONS_DIR,bad)
        sql=bad/'0021_recent_disclosure.sql'
        sql.write_bytes(sql.read_bytes()+b'\nSELECT deliberate_failure;\n')
        with self.assertRaises(migrator.MigrationError):
            migrator.upgrade_database(self.path,migrations_dir=bad)
        self.assertEqual(old_state(),before)
        self.assertEqual(migrator.upgrade_database(self.path).applied_versions,
                         tuple(m.version for m in migrator.load_migrations() if m.version>20))
        after=old_state()
        for name, rows in before.items():
            self.assertEqual([r for r in after[name] if r[0]<=20] if name=='schema_migrations' else after[name],rows,name)
        self.assertEqual(migrator.upgrade_database(self.path).applied_versions,())
        app=self.app()
        async with app.router.lifespan_context(app):
            _, next_result=await self.send(app,self.body('全新合法输入'))
        self.assertEqual(next_result['data']['turn']['status'],'completed',next_result)
        self.assertEqual([m['content'] for m in self.adapter.received[-1]['messages']],['全新合法输入'])
        old_reply=result['data']['silas_messages'][0]['id']
        self.assertIsNotNone(self.c.execute('SELECT 1 FROM mind_recent_walk WHERE node=?',(old_reply,)).fetchone())
        print('V1_MIGRATION=real nonempty v20; atomic failed upgrade; old restrictions retained; unchanged old rows',flush=True)

    async def indirect_chain(self):
        # Capacity, not a fake catalogue: B genuinely receives A; C's full
        # recent suffix then excludes A's large complete turn but still reads B.
        app=self.app(); results=[]
        async with app.router.lifespan_context(app):
            for text in ('A'*5000, 'B: independent wording', 'C'*2500):
                _, result=await self.send(app,self.body(text))
                self.assertEqual(result['data']['turn']['status'],'completed',result)
                results.append(result['data'])
        a=results[0]['mori_messages'][0]['id']
        b=results[1]['silas_messages'][0]['id']
        c=results[2]['silas_messages'][0]['id']
        # Independent of the new edge table: the adapter's actual frozen wire,
        # plus the original call witness, define the expected complete input.
        wires=self.adapter.received
        self.assertEqual(len(wires),3)
        b_inputs={m['id'] for m in wires[1]['messages']}
        c_inputs={m['id'] for m in wires[2]['messages']}
        self.assertIn(a,b_inputs); self.assertIn(b,c_inputs); self.assertNotIn(a,c_inputs)
        for item,wire in zip(results,wires):
            call=json.loads(self.c.execute("SELECT data_json FROM mind_context_calls WHERE json_extract(data_json,'$.turn')=?",
                                           (item['turn']['id'],)).fetchone()[0])
            self.assertEqual([r['id'] for r in call['refs']],[m['id'] for m in wire['messages']])
            from app.whole_mind.scene import digest
            from app.whole_mind.dependency import pin_value
            from app.whole_mind.source_lineage import EvidenceVersionPin
            from app.whole_mind.raw_evidence import HomeTurnSubmitMoriMessageSourceRef
            from app.whole_mind.raw_evidence_repository import RawEvidenceRepository
            from app.db.reply_acceptance import read_completion, digest as accepted_digest
            for ref,message in zip(call['refs'],wire['messages']):
                for field in ('id','version','role','turn'):
                    self.assertEqual(ref[field],message[field],field)
                self.assertEqual(ref['digest'],digest(message))
                if message['role']=='mori':
                    source=RawEvidenceRepository(self.c).get_by_source(SUBJECT,
                        HomeTurnSubmitMoriMessageSourceRef.from_database(message['id']))
                    self.assertEqual(ref['evidence'],pin_value(EvidenceVersionPin.of(source)))
                else:
                    acceptance,batch=read_completion(self.c,message['turn'])
                    self.assertIn(message['id'],{r['id'] for r in batch})
                    self.assertEqual(ref['acceptance'],accepted_digest(acceptance))
        return a,b,c

    async def no_indirect_disclosure(self, denied):
        app=self.app()
        async with app.router.lifespan_context(app):
            _, result=await self.send(app,self.body('D'*2000))
        supplied={m['id'] for wire in self.adapter.received for m in wire['messages']}
        leaked=sorted(supplied.intersection(denied))
        print('V1_INDIRECT_SINK='+json.dumps(dict(status=result['data']['turn']['status'],
              controlled_calls=self.adapter.calls,legacy_calls=self.provider.calls,leaked_ids=leaked)),flush=True)
        self.assertFalse(leaked,'Restricted ancestors disclosed through real G0 wire')
        self.assertEqual(self.provider.calls,0)
        self.assertEqual(self.adapter.calls,1)
        self.assertEqual(result['data']['turn']['status'],'completed',result)
        self.assertEqual(len(result['data']['silas_messages']),1)

    async def test_v1_forged_home_projection_cannot_shadow_real_event(self):
        a,b,c=await self.indirect_chain()
        self.c.execute('UPDATE messages SET group_id=?,version=version+1 WHERE id=?',('changed',a))
        sequence=self.c.execute('SELECT max(sequence) FROM home_recent_changes').fetchone()[0]
        boundary=self.c.execute('SELECT max(rowid) FROM messages').fetchone()[0]
        try:
            self.c.execute('INSERT INTO mind_recent_restrictions VALUES(?,?,?,?,?,?,?,?)',
                ('home:'+str(sequence),SUBJECT.to_database(),a,'home',str(sequence),10**15,None,boundary))
        except sqlite3.IntegrityError:
            pass  # SQL rejection is sufficient only if the runtime stays safe.
        await self.no_indirect_disclosure({b,c})

    async def test_v1_favorite_cannot_hide_fingerprint_identity_change(self):
        a,b,c=await self.indirect_chain()
        self.c.execute('UPDATE messages SET is_favorite=1,group_id=?,version=version+1 WHERE id=?',('changed',a))
        await self.no_indirect_disclosure({b,c})

    async def old_source(self, *, missing, quarantine=True, version=20, upgrade=True):
        from app.db import migrator
        from pathlib import Path
        import shutil
        from app.whole_mind.raw_evidence import HomeTurnSubmitMoriMessageSourceRef
        from app.whole_mind.raw_evidence_repository import RawEvidenceRepository
        old=Path(self.tmp.name)/'owner-v20'; old.mkdir()
        for migration in migrator.MIGRATIONS_DIR.glob('*.sql'):
            if int(migration.name[:4])<=version: shutil.copy2(migration,old/migration.name)
        self.c.close(); self.path=Path(self.tmp.name)/'old-source.sqlite3'
        load=migrator.load_migrations
        with patch.object(migrator,'load_migrations',side_effect=lambda directory=migrator.MIGRATIONS_DIR:
                          load(old if directory==migrator.MIGRATIONS_DIR else directory)):
            migrator.initialize_database(self.path)
            self.c=connect_existing_database(self.path); self.addCleanup(self.c.close)
            app=fixture.SceneDispatchTests.app(self)
            async with app.router.lifespan_context(app):
                _, result=await self.send(app,self.body('旧 owner 已接受的来源'))
            self.assertEqual(result['data']['turn']['status'],'completed',result)
            root=result['data']['mori_messages'][0]['id']; reply=result['data']['silas_messages'][0]['id']
            if missing:
                # Negative legacy corruption predates the new Home journal.
                self.c.execute('DELETE FROM messages WHERE id=?',(root,))
            elif quarantine:
                self.c.execute('UPDATE messages SET group_id=?,version=version+1 WHERE id=?',('mismatched',root))
                owner=RawEvidenceRepository(self.c)
                record=owner.get_by_source(SUBJECT,HomeTurnSubmitMoriMessageSourceRef.from_database(root))
                record=owner.synchronize_source_validity(record.id,expected_head_version=record.current_head_version)
                self.assertEqual(record.current_use_eligibility.value,'quarantined')
                self.assertEqual(self.c.execute('SELECT status FROM messages WHERE id=?',(root,)).fetchone()[0],'sent')
        if upgrade:
            self.assertEqual(migrator.upgrade_database(self.path).applied_versions,
                             tuple(m.version for m in migrator.load_migrations() if m.version>version))
        return root,reply

    async def test_v1_first_coverage_insert_cannot_skip_owner_rejection(self):
        root,reply=await self.old_source(missing=True)
        repo=DisclosureRepository(self.c)
        with self.assertRaisesRegex(ValueError,'Missing influencing source'):
            with immediate_transaction(self.c):
                repo.cover(reply,SUBJECT.to_database())
        rejected=False
        try:
            # Same canonical inputs, intact triggers, no forged normal results.
            self.c.execute('INSERT INTO mind_recent_coverage '
                'SELECT target,subject_id,scene_id,call_digest,count(*) FROM mind_recent_expected_edges '
                'WHERE target=? GROUP BY target,subject_id,scene_id,call_digest',(reply,))
        except sqlite3.DatabaseError:
            rejected=True
        accepted=self.c.execute('SELECT count(*) FROM mind_recent_coverage WHERE target=?',(reply,)).fetchone()[0]
        pending=self.c.execute('SELECT count(*) FROM mind_recent_pending_coverage WHERE target=?',(reply,)).fetchone()[0]
        print('V1_UNTRUSTED_COVERAGE='+json.dumps(dict(owner_rejected=True,sql_rejected=rejected,
              coverage_rows=accepted,pending_rows=pending,missing_source=root)),flush=True)
        self.assertTrue(rejected,'First insert bypassed owner rejection and removed pending coverage')
        self.assertEqual(accepted,0)
        self.assertEqual(pending,1)

    async def test_v1_prejournal_quarantine_blocks_actual_g0_disclosure(self):
        root,reply=await self.old_source(missing=False)
        app=self.app()
        async with app.router.lifespan_context(app):
            _,result=await self.send(app,self.body('新的合法当前输入'))
        supplied={m['id'] for wire in self.adapter.received for m in wire['messages']}
        leaked=sorted(supplied.intersection({root,reply}))
        print('V1_OLD_QUARANTINE_SINK='+json.dumps(dict(status=result['data']['turn']['status'],
              controlled_calls=self.adapter.calls,legacy_calls=self.provider.calls,leaked_ids=leaked)),flush=True)
        self.assertFalse(leaked,'Ambiguous legacy quarantine was treated as disclosure permission')
        self.assertEqual(result['data']['turn']['status'],'completed',result)
        self.assertEqual((self.adapter.calls,self.provider.calls),(1,0))
        self.assertEqual([m['content'] for m in self.adapter.received[-1]['messages']],['新的合法当前输入'])
