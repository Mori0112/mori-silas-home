"""Processed history is not an ever-growing pending queue; real owners only."""
import json
import unittest
import uuid

from app.whole_mind.identity import CANONICAL_SILAS_SUBJECT_ID as SUBJECT
from app.whole_mind.recent_disclosure import DisclosureRepository, DisclosureChange
from app.whole_mind.raw_evidence_repository import RawEvidenceRepository
from tests import test_recent_semantics as fixture
from source_lineage_test_support import approval, change_for


class RecentHistoryLimitTests(unittest.IsolatedAsyncioTestCase):
    setUp=fixture.RecentSemanticsTests.setUp
    body=fixture.RecentSemanticsTests.body
    send=fixture.RecentSemanticsTests.send
    app=fixture.RecentSemanticsTests.app
    evidence=fixture.RecentSemanticsTests.evidence
    pair=fixture.RecentSemanticsTests.pair

    async def test_129_real_explicit_basis_events_not_pending_forever(self):
        results=await self.pair()
        old_id,new_id=[r['mori_messages'][0]['id'] for r in results]
        for _ in range(129):
            change=change_for(self.evidence(old_id),self.evidence(new_id))
            RawEvidenceRepository(self.c,source_change_authority=fixture.BasisAuthority(approval(change))).record_basis_correction(change)
        self.assertEqual(self.c.execute('SELECT count(*) FROM mind_recent_basis_changes').fetchone()[0],129)
        app=self.app()
        async with app.router.lifespan_context(app):_,r=await self.send(app,self.body('更正已经记录，继续原来的对话'))
        print('V3_BASIS_HISTORY='+json.dumps(dict(status=r['data']['turn']['status'],controlled=self.adapter.calls,
            legacy=self.provider.calls,events=129)),flush=True)
        self.assertEqual(r['data']['turn']['status'],'completed',r)
        self.assertIn(old_id,{m['id'] for m in self.adapter.received[-1]['messages']})
        self.assertEqual(self.provider.calls,0)

    async def test_129_real_restrictions_do_not_permanently_block_clean_input(self):
        results=await self.pair()
        # Restrict a real accepted leaf 129 times, each a separately authorized
        # cause. No forged projection or 129 deep recursive graph fixture.
        leaf=results[-1]['silas_messages'][0]['id']
        for _ in range(129):
            change=DisclosureChange(str(uuid.uuid4()),SUBJECT.to_database(),leaf,0)
            DisclosureRepository(self.c,lambda c,v:v==change).restrict(change)
        app=self.app()
        async with app.router.lifespan_context(app):_,r=await self.send(app,self.body('真正独立的干净新输入'))
        print('V3_RESTRICTED_HISTORY='+json.dumps(dict(status=r['data']['turn']['status'],controlled=self.adapter.calls,
            legacy=self.provider.calls,restrictions=self.c.execute('SELECT count(*) FROM mind_recent_restrictions').fetchone()[0],
            closed=self.c.execute('SELECT count(*) FROM mind_recent_closed').fetchone()[0])),flush=True)
        self.assertEqual(r['data']['turn']['status'],'completed',r)
        self.assertEqual([m['content'] for m in self.adapter.received[-1]['messages']],['真正独立的干净新输入'])
        self.assertEqual(self.adapter.received[-1]['omission'],'recent_source_gap')
        self.assertEqual(self.c.execute('SELECT count(*) FROM mind_recent_restrictions').fetchone()[0],129)

    async def test_more_than_one_pending_lineage_page_commits_progress_before_supply(self):
        results=await self.pair()
        replacement,source=[r['mori_messages'][0]['id'] for r in results]
        reply=results[-1]['silas_messages'][0]['id']
        for _ in range(129):
            change=change_for(self.evidence(source),self.evidence(replacement))
            RawEvidenceRepository(self.c,source_change_authority=fixture.BasisAuthority(approval(change))).record_source_change(change)
        self.assertEqual(self.c.execute('SELECT count(*) FROM mind_recent_restrictions').fetchone()[0],0)
        app=self.app()
        async with app.router.lifespan_context(app):_,r=await self.send(app,self.body('分页接住旧变更，干净输入继续'))
        counts=dict(lineage=self.c.execute("SELECT count(*) FROM mind_recent_restrictions WHERE origin='lineage'").fetchone()[0],
                    closed=self.c.execute('SELECT count(*) FROM mind_recent_closed').fetchone()[0])
        print('V3_PENDING_PAGES='+json.dumps(dict(status=r['data']['turn']['status'],**counts)),flush=True)
        self.assertEqual(r['data']['turn']['status'],'completed',r)
        self.assertEqual(counts,dict(lineage=129,closed=129))
        self.assertFalse({source,reply}&{m['id'] for m in self.adapter.received[-1]['messages']})
        self.assertEqual(self.adapter.received[-1]['omission'],'recent_source_gap')
        self.assertEqual((self.adapter.calls,self.provider.calls),(1,0))
