"""Disposable synthetic history, imported only against exact ff0165ed/0020."""
import asyncio
import json
from pathlib import Path
import sys
import os

from app.db.migrator import initialize_database
from app.db.connection import connect_existing_database
from app.whole_mind import context_checks
from tests import test_context_early as fixture
from tests.test_whole_mind_accepted_occurrence import RecordingProvider


async def run(path, pending=False):
    f=fixture.ContextEarlyTests();f.path=Path(path);f.provider=RecordingProvider()
    initialize_database(f.path);f.c=connect_existing_database(f.path)
    try:
        assert f.c.execute('SELECT MAX(version) FROM schema_migrations').fetchone()[0]==20
        app=f.app();turns=[]
        async with app.router.lifespan_context(app):
            for n in range(10):
                if n and n%3==0:await asyncio.sleep(1.05)
                _,result=await f.send(app,f.body('固定旧程序的合成历史 '+str(n)))
                assert result['data']['turn']['status']=='completed',result
                turns.append(result['data']['turn']['id'])
        assert (f.adapter.calls,f.provider.calls)==(10,0)
        counts={t:f.c.execute('SELECT count(*) FROM '+t).fetchone()[0] for t in (
            'mind_context_calls','mind_context_uses','mind_context_checks',
            'mind_context_check_edges','mind_context_rechecks')}
        states=dict(f.c.execute("SELECT json_extract(data_json,'$.status'),count(*) FROM mind_context_rechecks GROUP BY 1"))
        assert counts['mind_context_checks']>0 and counts['mind_context_check_edges']>64
        assert states.get('pending',0)>0 and states.get('done',0)>0
        print('PINNED_C1_HISTORY='+json.dumps(dict(writer=context_checks.__file__,
            version=20,controlled=f.adapter.calls,legacy=f.provider.calls,turns=turns,
            counts=counts,progress=states)),flush=True)
        if pending:
            body=f.body('旧未完成执行不得换档案重新派发')
            def stop(phase):
                if phase==('sealed' if pending=='sealed' else 'context_before_reply'):
                    print('PINNED_C1_PENDING='+json.dumps(body),flush=True)
                    os._exit(0)  # either sealed unsent, or paid + missing reply
            app=f.app();f.scene.phase_hook=stop
            async with app.router.lifespan_context(app):await f.send(app,body)
            raise AssertionError('Old controlled exit was not reached')
    finally:f.c.close()


if __name__=='__main__':asyncio.run(run(sys.argv[1],sys.argv[2] if len(sys.argv)>2 else False))
