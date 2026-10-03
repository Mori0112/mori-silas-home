"""Limited final-reply history reuse. Real Home/owners, unchanged policies."""
import asyncio
from contextlib import contextmanager, nullcontext
from dataclasses import replace
import json
import sqlite3
import threading
import time
import unittest
import uuid
from unittest.mock import patch

from app.db.connection import immediate_transaction
from app.whole_mind import context_runtime as runtime
from app.whole_mind.recent_disclosure import DisclosureRepository, DisclosureService, DisclosureChange
from app.whole_mind.context_work import OwnerReadConnection
from app.whole_mind.identity import CANONICAL_SILAS_SUBJECT_ID as SUBJECT
from tests import test_recent_disclosure as fixture


@contextmanager
def observe_guards(rows, between=None):
    """Only counts actual operations; never supplies a permission/result."""
    original=runtime.ContextExecution.accepting
    reading=DisclosureRepository._read_once
    owner=DisclosureRepository._read_owner_inputs
    local=threading.local()
    init=DisclosureRepository.__init__
    execute=OwnerReadConnection.execute
    class ObservedMemo(dict):
        def __setitem__(self,key,value):
            super().__setitem__(key,value)
            row=getattr(local,'row',None)
            if row is not None: row['peak']=max(row['peak'],len(self))
        def __delitem__(self,key):
            super().__delitem__(key)
            row=getattr(local,'row',None)
            if row is not None: row['evictions']+=1
    def initialize(repo,*args,**kwargs):
        init(repo,*args,**kwargs);repo._reads=ObservedMemo()
    def executing(c,sql,parameters=()):
        result=execute(c,sql,parameters)
        row=getattr(local,'row',None)
        if row is not None and any(d[0] in c.PAYLOADS for d in result.description or ()):
            row['payload_preflights']+=1
        return result
    def read(repo,key,callback):
        row=getattr(local,'row',None)
        if row is not None:
            hit=bool(repo._read_depth and repo._read_changes==repo.c.total_changes and key in repo._reads)
            row['hits' if hit else 'misses']+=1
            if repo._read_depth and repo._read_changes!=repo.c.total_changes: row['write_invalidations']+=1
            row['peak']=max(row['peak'],len(repo._reads))
        return reading(repo,key,callback)
    def preimage(repo,*args):
        row=getattr(local,'row',None)
        if row is not None: row['preimages']+=1
        return owner(repo,*args)
    def accept(e,action):
        if action!='reply': return original(e,action)
        row=dict(turn=e.home.id,hits=0,misses=0,evictions=0,write_invalidations=0,preimages=0,peak=0,payload_preflights=0)
        rows.append(row);local.row=row
        service=e.reader.check_service
        before=dict(service.stats);tick=time.perf_counter()
        try:
            result=original(e,action)
            row.update(allowed=result,denial=e.last_denial,
                payload_delta=service.stats.get('owner_payload_bytes',0)-before.get('owner_payload_bytes',0),
                vm_delta=(service.stats['sql_vm'] or 0)-(before['sql_vm'] or 0))
            if service._reply_reads is not None:
                meter=service._reply_reads[0]
                row.update(meter_bytes=meter.bytes,meter_vm=meter.vm,
                           reported_bytes=e.read_stats['owner_payload_bytes'],reported_vm=e.read_stats['sql_vm'])
            if between is not None and result and sum(r['turn']==e.home.id for r in rows)==1:
                between(e)
            return result
        finally:
            row['seconds']=time.perf_counter()-tick
            local.row=None
    with patch.object(runtime.ContextExecution,'accepting',accept), \
            patch.object(DisclosureRepository,'_read_once',read), \
            patch.object(DisclosureRepository,'__init__',initialize), \
            patch.object(OwnerReadConnection,'execute',executing), \
            patch.object(DisclosureRepository,'_read_owner_inputs',preimage):
        yield


class ContextReplyScopeTests(unittest.IsolatedAsyncioTestCase):
    setUp=fixture.RecentDisclosureTests.setUp
    body=fixture.RecentDisclosureTests.body
    send=fixture.RecentDisclosureTests.send
    app=fixture.RecentDisclosureTests.app

    async def seed(self,app):
        for text in ('前像A','前像B','前像C'):
            _,r=await self.send(app,self.body(text))
            self.assertEqual(r['data']['turn']['status'],'completed',r)
        await asyncio.sleep(1.05)

    async def pair(self,*,between=None,baseline=False):
        app=self.app();rows=[];scopes=[]
        original=DisclosureService.reply_reads
        @contextmanager
        def scope(service):
            if baseline:
                yield
                return
            with original(service):
                saved=service._reply_reads
                scopes.append((service,saved))
                yield
        with patch.object(DisclosureService,'reply_reads',scope):
            async with app.router.lifespan_context(app):
                await self.seed(app)
                with observe_guards(rows,between):
                    _,r=await self.send(app,self.body('同事务双检查'))
        for service,(_,repo,_) in scopes:
            self.assertIsNone(service._reply_reads)
            self.assertIsNone(service.read_connection)
            self.assertEqual(repo._reads,{})
            self.assertEqual(repo._read_depth,0)
        print('REPLY_SCOPE='+json.dumps(dict(baseline=baseline,rows=rows,status=r['data']['turn']['status'])),flush=True)
        return r,rows

    async def test_real_two_guards_reuse_history_not_current_checks(self):
        r,rows=await self.pair()
        self.assertEqual(r['data']['turn']['status'],'completed',r)
        self.assertEqual(len(rows),2)
        self.assertTrue(all(row['allowed'] for row in rows))
        self.assertGreater(rows[0]['preimages'],0)
        self.assertEqual(rows[1]['preimages'],0)
        self.assertGreater(rows[1]['hits'],0)
        self.assertGreater(rows[1]['payload_delta'],0)  # current reads still metered
        self.assertLess(rows[1]['payload_delta'],rows[0]['payload_delta'])
        for name in ('bytes','vm'):
            field='payload_delta' if name=='bytes' else 'vm_delta'
            self.assertEqual(sum(r[field] for r in rows),rows[1]['meter_'+name])
            self.assertTrue(all(r['reported_'+name]==r[field] for r in rows))
        self.assertEqual(self.provider.calls,0)

    async def test_same_small_shape_without_shared_scope_rebuilds_twice(self):
        r,rows=await self.pair(baseline=True)
        self.assertEqual(r['data']['turn']['status'],'completed',r)
        self.assertEqual(len(rows),2)
        self.assertGreater(rows[0]['preimages'],0)
        self.assertEqual(rows[0]['preimages'],rows[1]['preimages'])

    async def test_same_connection_write_invalidates_preimage_before_home_guard(self):
        def write(e):
            repo=e.reader.check_service._reply_reads[1]
            e.connection.execute('CREATE TEMP TABLE scope_marker(value INTEGER)')
            e.connection.execute('INSERT INTO scope_marker VALUES(1)')
            self.assertNotEqual(repo._read_changes,e.connection.total_changes)
        r,rows=await self.pair(between=write)
        self.assertEqual(r['data']['turn']['status'],'completed',r)
        self.assertEqual(rows[1]['write_invalidations'],1)
        self.assertEqual(rows[1]['preimages'],rows[0]['preimages'])

    def assert_denied_paid(self,r):
        turn=r['data']['turn']['id']
        self.assertNotEqual(r['data']['turn']['status'],'completed',r)
        self.assertEqual(self.c.execute("SELECT count(*) FROM messages WHERE role='silas' AND turn_id=?",(turn,)).fetchone()[0],0)
        self.assertEqual(self.c.execute('SELECT count(*) FROM mind_context_uses').fetchone()[0],3)
        self.assertEqual(self.c.execute("SELECT count(*) FROM mind_budget_heads WHERE json_extract(data_json,'$.state')='settled'").fetchone()[0],4)
        self.assertEqual(self.provider.calls,0)

    async def test_restriction_between_guards_survives_refusal_no_reply_or_refund(self):
        def restrict(e):
            value=DisclosureChange(str(uuid.uuid4()),SUBJECT.to_database(),e.refs[0]['id'],0)
            DisclosureRepository(e.connection,lambda c,v:v==value).restrict(value)
        r,rows=await self.pair(between=restrict)
        self.assertEqual([v['allowed'] for v in rows],[True,False])
        self.assert_denied_paid(r)
        self.assertEqual(self.c.execute('SELECT count(*) FROM mind_recent_restrictions').fetchone()[0],1)

    async def test_no_write_clock_crossing_still_refuses_second_guard(self):
        app=self.app();now=[time.time_ns()//1000000];self.scene.clock=lambda:now[0]
        rows=[]
        async with app.router.lifespan_context(app):
            await self.seed(app)
            root=self.c.execute("SELECT id FROM messages WHERE role='mori' ORDER BY created_at_ms,id LIMIT 1").fetchone()[0]
            change=DisclosureChange(str(uuid.uuid4()),SUBJECT.to_database(),root,now[0]+100)
            DisclosureRepository(self.c,lambda c,v:v==change).restrict(change)
            def cross(e):
                before=e.connection.total_changes
                now[0]+=101
                self.assertEqual(e.connection.total_changes,before)
            with observe_guards(rows,cross): _,r=await self.send(app,self.body('时间边界'))
        self.assertEqual([v['allowed'] for v in rows],[True,False])
        self.assert_denied_paid(r)
        print('CLOCK_NO_WRITE='+json.dumps(rows),flush=True)

    async def test_current_permission_revocation_not_cached(self):
        r,rows=await self.pair(between=lambda e:setattr(e.composition.context,'authorize',lambda *a:False))
        self.assertEqual([v['allowed'] for v in rows],[True,False]);self.assert_denied_paid(r)

    async def test_pending_cancel_between_guards_remains_cancelled(self):
        from app.db.message_authority import TurnRepository
        def cancel(e):
            TurnRepository(e.connection).cancel(e.home.session_id,e.home.client_turn_id,e.home.attempt_no,
                                                _scene_guard=lambda *a:True)
        r,rows=await self.pair(between=cancel)
        self.assertEqual([v['allowed'] for v in rows],[True,False]);self.assert_denied_paid(r)
        self.assertEqual(r['data']['turn']['status'],'canceled')

    async def test_old_fence_cannot_finish_after_first_guard(self):
        r,rows=await self.pair(between=lambda e:setattr(e,'permit',replace(e.permit,fence=e.permit.fence+1)))
        self.assertEqual([v['allowed'] for v in rows],[True,False]);self.assert_denied_paid(r)

    async def test_rollback_and_new_transaction_does_not_reuse_scope(self):
        def rollback(e):
            e.connection.rollback()
            e.connection.execute('BEGIN IMMEDIATE')
        r,rows=await self.pair(between=rollback)
        self.assert_denied_paid(r)
        self.assertEqual(rows[0]['allowed'],True)
        self.assertNotIn('allowed',rows[-1])  # savepoint fence fails before reads

    async def test_commit_and_new_transaction_does_not_reuse_scope(self):
        def commit(e):
            e.connection.commit()
            e.connection.execute('BEGIN IMMEDIATE')
        r,rows=await self.pair(between=commit)
        self.assert_denied_paid(r)
        self.assertNotIn('allowed',rows[-1])

    async def test_rollback_to_earlier_savepoint_refuses_before_cached_read(self):
        original=DisclosureService.reply_reads
        @contextmanager
        def earlier(service):
            service.e.connection.execute('SAVEPOINT before_history_scope')
            with original(service): yield
        def rollback(e): e.connection.execute('ROLLBACK TO before_history_scope')
        with patch.object(DisclosureService,'reply_reads',earlier):
            r,rows=await self.pair(between=rollback)
        self.assert_denied_paid(r)
        self.assertNotIn('allowed',rows[-1])
        self.assertEqual(rows[-1]['preimages'],0)

    async def test_changed_material_is_not_authorized_by_cached_history(self):
        def change(e): e.material['messages'][0]['content']='not the accepted exact wire'
        r,rows=await self.pair(between=change)
        self.assertEqual([v['allowed'] for v in rows],[True,False]);self.assert_denied_paid(r)

    async def test_second_current_reads_still_consume_same_bounded_meter(self):
        def bound(e):
            meter=e.reader.check_service._reply_reads[0]
            # Lower only this test's allowance after the first real guard.
            # No application/default/policy limit is raised or changed.
            meter.limits=replace(meter.limits,bytes=meter.bytes+1)
        r,rows=await self.pair(between=bound)
        self.assertEqual([v['allowed'] for v in rows],[True,False]);self.assert_denied_paid(r)

    async def test_exception_clears_scope_and_next_request_reads_fresh(self):
        def fail(e): raise sqlite3.OperationalError('controlled final-transaction failure')
        r,rows=await self.pair(between=fail)
        self.assert_denied_paid(r)
        await asyncio.sleep(1.05)
        rows=[];app=self.app()
        async with app.router.lifespan_context(app):
            with observe_guards(rows): _,result=await self.send(app,self.body('新的合法工作'))
        self.assertEqual(result['data']['turn']['status'],'completed',result)
        self.assertGreater(rows[0]['preimages'],0)

    def test_scope_limit_and_write_rollback_exception_do_not_persist(self):
        # Existing 128-entry mechanics, real SQLite; not permission evidence.
        c=self.c;repo=DisclosureRepository(c);reads=[]
        def read(n): reads.append(n);return n
        with immediate_transaction(c),repo.input_reads():
            for n in range(129): self.assertEqual(repo._read_once(n,lambda n=n:read(n)),n)
            self.assertEqual(len(repo._reads),128)
            repo._read_once(0,lambda:read(0));self.assertEqual(len(reads),130)
        self.assertEqual(repo._reads,{})
        with self.assertRaises(RuntimeError):
            with immediate_transaction(c),repo.input_reads():
                repo._read_once('exception',lambda:read('exception'))
                raise RuntimeError('expected')
        self.assertEqual(repo._reads,{})


if __name__=='__main__': unittest.main()
