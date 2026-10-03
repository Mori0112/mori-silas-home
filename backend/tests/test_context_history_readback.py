"""Readback of real accepted Context; corrupt-store tests are not SQL authority."""
import json
import unittest

from app.whole_mind.context_check_audit import ContextCheckAudit
from app.whole_mind.scene import canonical,digest
from tests import test_recent_disclosure as fixture


class ContextHistoryReadbackTests(unittest.IsolatedAsyncioTestCase):
    setUp=fixture.RecentDisclosureTests.setUp
    app=fixture.RecentDisclosureTests.app
    body=fixture.RecentDisclosureTests.body
    send=fixture.RecentDisclosureTests.send

    async def accepted(self):
        app=self.app()
        async with app.router.lifespan_context(app):
            _,result=await self.send(app,self.body('精确的历史实际输入'))
        self.assertEqual(result['data']['turn']['status'],'completed',result)
        return result['data']

    async def test_self_consistent_call_hash_cannot_replace_paid_actual_wire(self):
        await self.accepted()
        before=ContextCheckAudit(self.c).audit_recovery_state()
        self.c.execute('BEGIN')
        try:
            self.c.execute('DROP TRIGGER mind_context_calls_no_update')
            value=json.loads(self.c.execute('SELECT data_json FROM mind_context_calls').fetchone()[0])
            value['refs'][0]['digest']='a'*64
            self.c.execute('UPDATE mind_context_calls SET data_json=?,digest=?',(canonical(value),digest(value)))
            with self.assertRaises(ValueError):
                ContextCheckAudit(self.c).audit_recovery_state()
        finally:
            self.c.rollback()
        self.assertEqual(ContextCheckAudit(self.c).audit_recovery_state(),before)

    async def test_historical_audit_does_not_require_present_disclosure(self):
        value=await self.accepted()
        before=ContextCheckAudit(self.c).audit_recovery_state()
        from app.db.repositories import MessageRepository
        MessageRepository(self.c).soft_delete(value['mori_messages'][0]['id'])
        self.assertEqual(ContextCheckAudit(self.c).audit_recovery_state(),before)
