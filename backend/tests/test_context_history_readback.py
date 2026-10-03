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

    async def test_c1_progress_cannot_change_immutable_job_between_pages(self):
        await self.accepted()
        # Corrupt-store reader fixture, not an execution authority or claim that
        # these deliberately divergent pages were issued by a lawful runtime.
        import uuid
        from app.whole_mind.context_checks import PROFILE
        state=json.loads(self.c.execute('SELECT data_json FROM mind_scenes').fetchone()[0])
        base=dict(contract='c1-recheck-v1',id=str(uuid.uuid4()),sequence=1,subject=state['subject'],
            scene=state['id'],attempt=state['attempt'],fence=state['fence'],
            barrier=dict(profile=PROFILE,home=0,mind=0,runtime=str(uuid.uuid4()),
                         subject=state['subject'],configuration=state['configuration']),
            roots=[],root=0,frontier=[],status='pending',reason=None)
        self.c.execute('BEGIN')
        try:
            for sequence in (1,2):
                value=json.loads(canonical(base));value['sequence']=sequence
                if sequence==2:
                    value['barrier']['home']=1;value['status']='done'
                self.c.execute('INSERT INTO mind_context_rechecks VALUES(?,?,?,?,?)',
                    (value['id'],sequence,value['subject'],canonical(value),digest(value)))
            with self.assertRaises(ValueError): ContextCheckAudit(self.c).audit_recovery_state()
        finally: self.c.rollback()

    async def test_old_read_meter_preserves_cursor_contract(self):
        from app.whole_mind.context_checks import Meter
        self.c.execute('BEGIN')
        try:
            meter=Meter(self.c)
            cursor=meter.execute('CREATE TEMP TABLE cursor_probe(value INTEGER)')
            cursor=meter.execute('INSERT INTO cursor_probe VALUES(1)')
            self.assertEqual(cursor.rowcount,1)
            self.assertIsNotNone(meter.execute('SELECT value FROM cursor_probe').description)
        finally:self.c.rollback()

    async def test_exact_internal_pin_not_just_wire_body_is_audited(self):
        await self.accepted()
        self.c.execute('BEGIN')
        try:
            self.c.execute('DROP TRIGGER mind_context_calls_no_update')
            value=json.loads(self.c.execute('SELECT data_json FROM mind_context_calls').fetchone()[0])
            value['refs'][0]['evidence']['lineage']+=1
            self.c.execute('UPDATE mind_context_calls SET data_json=?,digest=?',(canonical(value),digest(value)))
            with self.assertRaises(ValueError):ContextCheckAudit(self.c).audit_recovery_state()
        finally:self.c.rollback()
