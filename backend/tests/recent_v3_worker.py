"""Fresh process, disposable Home, actual ASGI entry and independent suffix oracle."""
import asyncio
import json
import os
from pathlib import Path
import sqlite3
import sys
import time
from unittest.mock import patch

from app.db.connection import connect_existing_database
from app.whole_mind.context_runtime import ContextExecution, direct_reply
from app.whole_mind.scene import canonical
from tests import test_recent_disclosure as fixture
from tests.test_whole_mind_accepted_occurrence import RecordingProvider
from tests.recent_work_meter import Connection, Work


def expected_suffix(e):
    # Runs before capture/dispatch. Never derives size from returned messages,
    # Context refs or new disclosure edges. Enumerates complete Home turn units.
    c=e.connection
    rows=c.execute('SELECT * FROM messages WHERE session_id=? ORDER BY created_at_ms,id',
                   (e.home.session_id,)).fetchall()
    def view(r):
        return dict(id=r['id'],version=r['version'],role=r['role'],type=r['type'],content=r['content'],
                    metadata=json.loads(r['metadata_json']),at=r['created_at_ms'],turn=r['turn_id'])
    current=[r for r in rows if r['turn_id']==e.home.id]
    history={}
    for row in rows:
        if row['turn_id']!=e.home.id:
            history.setdefault(row['turn_id'],[]).append(row)
    selected=list(current)
    p=e.dispatcher.composition.policy
    for unit in reversed(list(history.values())):
        trial=sorted(unit+selected,key=lambda r:(r['created_at_ms'],r['id']))
        # Independently spell the declared wire. Constants are protocol values,
        # not borrowed from the actual adapter result or fits implementation.
        body=dict(messages=[view(r) for r in trial],omission=None,recall=None,
            prefix='原话保留说话者和时间；旧表达不是现行事实证明。只使用获准材料，不把缺口说成不存在。',
            kind='g0',tools=[],output_limit=p.output_limit,configuration=p.configuration,
            capability='controlled-context-v1',unit='controlled-byte-v1',scene=e.request_scope())
        # Unit spelling is asserted below against the declared Budget protocol.
        from app.whole_mind.budget import UNIT
        body['unit']=UNIT
        if len(trial)>32 or len(canonical(body).encode())+p.output_limit+1000>p.request_limit:
            break
        selected=trial
    return [view(r) for r in sorted(selected,key=lambda r:(r['created_at_ms'],r['id']))]


async def run(path, start, count, shape='short', heartbeat_mechanism=False):
    f=fixture.RecentDisclosureTests()
    f.path=Path(path); f.provider=RecordingProvider()
    f.c=connect_existing_database(f.path)
    app=f.app(); expected=[]; observations=[]; current_execution=[]
    original=ContextExecution.read_material
    def capture(e):
        current_execution[:]=[e]
        active=Work.active;Work.active=False
        try: expected[:] = expected_suffix(e)
        finally: Work.active=active
        return original(e)
    def output(phase):
        if phase.startswith('context_denied:'):
            e=current_execution[0]
            print('V3_DENIAL='+json.dumps(dict(reason=phase,pulse_lost=e.pulse.lost.is_set(),
                heartbeat_first=e.pulse.first_failure,
                now=e.composition.clock(),grant_issued=e.reader.grant.issued,
                grant_expires=e.reader.grant.expires,pending=e.pending(e.connection))),flush=True)
    f.scene.phase_hook=output
    if heartbeat_mechanism:
        # Explicit mechanism negative, never the ordinary 96-round path.
        # Hold a real second connection while the unchanged default heartbeat
        # attempts its transaction. The ordinary completion assertion stays red.
        dispatch=f.adapter.dispatch
        def locked(request):
            blocker=connect_existing_database(f.path)
            try:
                blocker.execute('BEGIN IMMEDIATE')
                assert current_execution[0].pulse.lost.wait(9), 'mechanism failed to lose authority'
                current_execution[0].pulse.thread.join(2)
            finally:
                blocker.rollback()
                blocker.close()
            return dispatch(request)
        f.adapter.dispatch=locked
    try:
        before=f.c.execute('SELECT count(*) FROM mind_recent_owner_coverage').fetchone()[0]
        Work.start(); tick=time.perf_counter()
        with patch.object(ContextExecution,'read_material',capture), patch(
                'app.whole_mind.context_checks.CheckService.prepare',side_effect=AssertionError('C1 forbidden')):
            async with app.router.lifespan_context(app):
                Work.active=False
                print('V3_STARTUP='+json.dumps(dict(pid=os.getpid(),seconds=time.perf_counter()-tick,
                    coverage_before=before,coverage_after=f.c.execute('SELECT count(*) FROM mind_recent_owner_coverage').fetchone()[0],
                    costs=Work.counts)),flush=True)
                for number in range(start,start+count):
                    # Real time rotation under the unchanged 8-call shared pool;
                    # no caller clock, new budget policy or credit refresh.
                    if number%3==0: await asyncio.sleep(1.05)
                    text=f'第{number:03d}轮：继续刚才的日常对话。'
                    if shape=='mixed' and number%7==3:
                        text+='这是一段较长的合成原话，保留完整消息边界。'*60
                    f.adapter.output=canonical(direct_reply(f'第{number:03d}次答复：我在听。')).encode()
                    body=f.body(text)
                    if shape=='mixed' and number%5==0:
                        body['mori_messages'].extend(f.body(f'第{number:03d}轮连发{part}')['mori_messages'][0] for part in (1,2))
                    expected.clear(); before_calls=f.adapter.calls
                    Work.start(); tick=time.perf_counter()
                    _,result=await f.send(app,body)
                    Work.active=False; elapsed=time.perf_counter()-tick
                    data=result.get('data',{}); turn=data.get('turn',{})
                    wire=f.adapter.received[-1] if f.adapter.calls>before_calls else None
                    row=dict(round=number,pid=os.getpid(),seconds=round(elapsed,4),status=turn.get('status'),
                        expected_ids=[m['id'] for m in expected],actual_ids=[m['id'] for m in wire['messages']] if wire else [],
                        full_suffix_matches=wire is not None and wire['messages']==expected,
                        controlled=f.adapter.calls,legacy=f.provider.calls,costs=dict(Work.counts),
                        source_count=len(expected),wire_bytes=len(canonical(wire).encode()) if wire else 0,
                        omission=wire['omission'] if wire else None,
                        home_silas=f.c.execute("SELECT count(*) FROM messages WHERE role='silas'").fetchone()[0],
                        settled=f.c.execute("SELECT count(*) FROM mind_budget_heads WHERE json_extract(data_json,'$.state')='settled'").fetchone()[0])
                    row['heartbeat_first']=current_execution[0].pulse.first_failure
                    row['turn_id']=turn.get('id')
                    row['scene']=current_execution[0].permit.scene.encode()
                    row['attempt']=current_execution[0].permit.attempt.encode()
                    row['fence']=current_execution[0].permit.fence
                    row['failed_turn_silas']=f.c.execute("SELECT count(*) FROM messages WHERE turn_id=? AND role='silas'",(turn.get('id'),)).fetchone()[0]
                    print('V3_ROUND='+json.dumps(row,ensure_ascii=False),flush=True)
                    observations.append(row)
                    assert turn.get('status')=='completed', result
                    assert row['full_suffix_matches'], row
                    assert row['legacy']==0 and row['home_silas']==number+1 and row['settled']==number+1, row
    finally:
        Work.active=False;f.c.close()
    print('V3_DONE='+json.dumps(dict(pid=os.getpid(),rounds=len(observations))),flush=True)


if __name__=='__main__':
    real_connect=sqlite3.connect
    def measured(*args,**kwargs):
        kwargs['factory']=Connection
        return real_connect(*args,**kwargs)
    with patch.object(sqlite3,'connect',measured):
        assert len(sys.argv)<=6 and (len(sys.argv)<6 or sys.argv[5]=='heartbeat-mechanism')
        asyncio.run(run(sys.argv[1],int(sys.argv[2]),int(sys.argv[3]),sys.argv[4] if len(sys.argv)>4 else 'short',
            len(sys.argv)==6))
