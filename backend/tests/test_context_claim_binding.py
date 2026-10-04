"""Real pre-dispatch failures must not be mistaken for an unbound old engine."""
import json
import unittest
from unittest.mock import patch

from app.db.repositories import DEFAULT_SESSION_ID
from app.whole_mind.scene_repository import SceneRepository
from app.whole_mind.budget_repository import BudgetRepository
from tests.asgi import request
from tests import test_recent_disclosure as fixture


class ContextClaimBindingTests(unittest.IsolatedAsyncioTestCase):
    setUp=fixture.RecentDisclosureTests.setUp
    app=fixture.RecentDisclosureTests.app
    body=fixture.RecentDisclosureTests.body
    send=fixture.RecentDisclosureTests.send

    async def retry_preparation(self, phase):
        app=self.app();body=self.body('精确原触发：派发前失败后继续')
        def fail(where):
            if where==phase:raise RuntimeError('arranged preparation failure')
        self.scene.phase_hook=fail
        with patch('app.whole_mind.context_checks.CheckRuntime',side_effect=AssertionError('C1 constructed')) as engine, \
             patch('app.whole_mind.context_checks.CheckService',side_effect=AssertionError('C1 executed')) as service:
            async with app.router.lifespan_context(app):
                _,first=await self.send(app,body)
                self.assertEqual(first['data']['turn']['status'],'failed',first)
                old=json.loads(self.c.execute('SELECT data_json FROM mind_scenes').fetchone()[0])
                inputs=[tuple(r) for r in self.c.execute('SELECT * FROM mind_scene_inputs')]
                chains=[r[0] for r in self.c.execute("SELECT id FROM mind_budget_heads WHERE json_extract(data_json,'$.kind')='chain'")]
                self.assertEqual(self.c.execute('SELECT count(*) FROM mind_context_calls').fetchone()[0],0)
                self.assertEqual((self.adapter.calls,self.provider.calls),(0,0))
                self.assertEqual(self.c.execute("SELECT count(*) FROM mind_budget_heads WHERE json_extract(data_json,'$.kind')='reservation'").fetchone()[0],0)
                self.scene.phase_hook=lambda p:None
                code,second=await request(app,'POST',f"/api/sessions/{DEFAULT_SESSION_ID}/turns/{body['client_turn_id']}/retry",{'expected_attempt_no':1})
                print('PRE_DISPATCH_RETRY='+json.dumps(dict(phase=phase,http=code,result=second,old_scene=old,chains=chains),ensure_ascii=False),flush=True)
                self.assertEqual(code,200,second)
                self.assertEqual(second['data']['turn']['status'],'completed',second)
            self.assertEqual((engine.call_count,service.call_count),(0,0))
        current=json.loads(self.c.execute('SELECT data_json FROM mind_scenes').fetchone()[0])
        self.assertEqual((current['id'],current['work'],current['home_turn']),(old['id'],old['work'],old['home_turn']))
        self.assertEqual((current['fence'],current['home_attempt']),(2,2))
        if inputs:self.assertEqual([tuple(r) for r in self.c.execute('SELECT * FROM mind_scene_inputs')],inputs)
        new_chains=[r[0] for r in self.c.execute("SELECT id FROM mind_budget_heads WHERE json_extract(data_json,'$.kind')='chain'")]
        self.assertEqual(new_chains,chains or new_chains);self.assertEqual(len(new_chains),1)
        self.assertEqual((self.adapter.calls,self.provider.calls),(1,0))
        self.assertEqual([m['id'] for m in self.adapter.received[0]['messages']],[m['id'] for m in first['data']['mori_messages']])
        self.assertEqual(self.c.execute("SELECT count(*) FROM messages WHERE role='silas'").fetchone()[0],1)
        self.assertEqual(self.c.execute("SELECT count(*) FROM mind_budget_heads WHERE json_extract(data_json,'$.state')='settled'").fetchone()[0],1)
        SceneRepository(self.c).audit_recovery_state()
        BudgetRepository(self.c).audit_recovery_state()

    async def test_claimed_before_seal_can_retry(self):
        await self.retry_preparation('claimed')

    async def test_sealed_before_bind_can_retry(self):
        await self.retry_preparation('sealed')

    def test_sealed_process_exit_resumes_in_new_process_same_inputs_root(self):
        import os
        from pathlib import Path
        import subprocess
        import sys
        body=self.body('跨真正进程的原触发')
        worker=Path(__file__).with_name('context_claim_worker.py')
        def child(mode):
            value=subprocess.run([sys.executable,'-B',str(worker),str(self.path),mode,json.dumps(body)],
                capture_output=True,text=True,encoding='utf-8',env={**os.environ,'PYTHONIOENCODING':'utf-8'},timeout=30)
            print(value.stdout+value.stderr,flush=True)
            return value
        stopped=child('stop');self.assertEqual(stopped.returncode,73,stopped.stderr)
        before=json.loads(self.c.execute('SELECT data_json FROM mind_scenes').fetchone()[0])
        inputs=[tuple(r) for r in self.c.execute('SELECT * FROM mind_scene_inputs')]
        chain=self.c.execute("SELECT id FROM mind_budget_heads WHERE json_extract(data_json,'$.kind')='chain'").fetchone()[0]
        self.assertEqual(self.c.execute('SELECT count(*) FROM mind_context_calls').fetchone()[0],0)
        self.assertEqual(self.c.execute("SELECT count(*) FROM mind_budget_heads WHERE json_extract(data_json,'$.kind')='reservation'").fetchone()[0],0)
        continued=child('resume');self.assertEqual(continued.returncode,0,continued.stderr)
        start=json.loads(next(v.split('=',1)[1] for v in stopped.stdout.splitlines() if v.startswith('CLAIM_WORKER_EXIT=')))
        end=json.loads(next(v.split('=',1)[1] for v in continued.stdout.splitlines() if v.startswith('CLAIM_WORKER_RESUMED=')))
        self.assertNotEqual(start['pid'],end['pid'])
        after=json.loads(self.c.execute('SELECT data_json FROM mind_scenes').fetchone()[0])
        self.assertEqual((after['id'],after['entry_protocol'],after['sealed']),(before['id'],before['entry_protocol'],before['sealed']))
        self.assertEqual((after['fence'],after['home_attempt']),(2,2))
        self.assertEqual([tuple(r) for r in self.c.execute('SELECT * FROM mind_scene_inputs')],inputs)
        calls=[json.loads(r[0]) for r in self.c.execute('SELECT data_json FROM mind_context_calls')]
        self.assertEqual(len(calls),1);self.assertEqual(calls[0]['chain'],chain)
        self.assertEqual(end['wire'][0]['messages'][0]['id'],json.loads(inputs[0][1])['messages'][0]['id'])
        self.assertEqual(self.c.execute("SELECT count(*) FROM messages WHERE role='silas'").fetchone()[0],1)
        SceneRepository(self.c).audit_recovery_state();BudgetRepository(self.c).audit_recovery_state()

    async def test_first_claim_rollback_leaves_no_protocol_or_partial_scene(self):
        original=SceneRepository._append
        def fail(repo,old,identity,subject,action,args):
            value=original(repo,old,identity,subject,action,args)
            if action=='claim':raise RuntimeError('arranged rollback after event projection')
            return value
        app=self.app();body=self.body('claim原子回滚')
        with patch.object(SceneRepository,'_append',fail):
            async with app.router.lifespan_context(app):
                _,result=await self.send(app,body)
        self.assertEqual(result['data']['turn']['status'],'failed')
        for table in ('mind_scene_events','mind_scenes','mind_scene_inputs','mind_context_calls'):
            self.assertEqual(self.c.execute('SELECT count(*) FROM '+table).fetchone()[0],0,table)
        self.assertEqual((self.adapter.calls,self.provider.calls),(0,0))

    async def test_entry_decoder_exact_fields_and_call_conflict(self):
        import copy
        from app.whole_mind.scene import transition, SceneError, canonical, digest
        from app.whole_mind.context_repository import ContextRepository
        app=self.app()
        async with app.router.lifespan_context(app):_,result=await self.send(app,self.body('闭合协议'))
        self.assertEqual(result['data']['turn']['status'],'completed')
        row=self.c.execute('SELECT * FROM mind_scene_events ORDER BY seq LIMIT 1').fetchone()
        command=json.loads(row['command_json']);state=json.loads(row['state_json'])
        self.assertEqual(transition(command,None),state)
        for case in ('missing','extra','version','subject','scene','work','configuration','profile'):
            value=copy.deepcopy(command);binding=value['args']['entry_protocol']
            if case=='missing':del binding['profile']
            elif case=='extra':binding['allowed']=True
            elif case=='version':binding['contract']='context-entry-v999'
            elif case=='profile':binding['profile']['extra']=True
            else:binding[case]='foreign'
            with self.assertRaises(SceneError,msg=case):transition(value,None)
        # Corrupt-store rollback probe, not a legitimate writer and not a new permission.
        self.c.execute('BEGIN')
        try:
            for trigger in self.c.execute("SELECT name FROM sqlite_schema WHERE type='trigger' AND tbl_name='mind_context_calls'").fetchall():
                self.c.execute('DROP TRIGGER "'+trigger[0]+'"')
            call=self.c.execute('SELECT * FROM mind_context_calls').fetchone()
            value=json.loads(call['data_json']);value['policy']='complete-recent-suffix-v1'
            self.assertEqual(self.c.execute('UPDATE mind_context_calls SET profile_json=NULL,data_json=?,digest=?',
                (canonical(value),digest(value))).rowcount,1)
            with self.assertRaisesRegex(SceneError,'call/entry profile mismatch'):
                ContextRepository(self.c).call(state['id'],'g0')
        finally:self.c.rollback()
        SceneRepository(self.c).audit_recovery_state()

    async def test_same_content_home_replace_advances_barrier_without_c1(self):
        from app.db.reply_acceptance import read_completion
        from app.whole_mind.recent_audit import RecentAudit
        app=self.app()
        with patch('app.whole_mind.context_checks.CheckRuntime',side_effect=AssertionError('C1 constructed')), \
             patch('app.whole_mind.context_checks.CheckService',side_effect=AssertionError('C1 executed')):
            async with app.router.lifespan_context(app):_,result=await self.send(app,self.body('完全相同正文仍是Home变更'))
        self.assertEqual(result['data']['turn']['status'],'completed')
        turn=result['data']['turn']['id'];accepted=read_completion(self.c,turn)[0]
        row=self.c.execute("SELECT * FROM messages WHERE turn_id=? AND role='silas'",(turn,)).fetchone()
        before=self.c.execute('SELECT revision FROM home_history_revision').fetchone()[0]
        self.c.execute('INSERT OR REPLACE INTO messages VALUES('+','.join('?' for _ in row)+')',tuple(row))
        after=self.c.execute('SELECT revision FROM home_history_revision').fetchone()[0]
        self.assertGreater(after,before)
        self.assertEqual(tuple(self.c.execute('SELECT * FROM messages WHERE id=?',(row['id'],)).fetchone()),tuple(row))
        self.assertEqual(read_completion(self.c,turn)[0],accepted)
        RecentAudit(self.c).audit_recovery_state()
        print('HOME_EXACT_REPLACE='+json.dumps(dict(before=before,after=after,message=row['id'],turn=turn)),flush=True)
