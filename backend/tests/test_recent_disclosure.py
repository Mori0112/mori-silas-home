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
