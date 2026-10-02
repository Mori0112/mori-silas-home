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
from app.whole_mind.source_lineage import EvidenceUse, EvidenceUsePurpose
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
        # Early red deliberately exercises the existing actual lineage path.
        # The named accepting port is the only change needed once installed.
        accept=getattr(writer,'record_basis_correction',writer.record_source_change)
        accept(change)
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
