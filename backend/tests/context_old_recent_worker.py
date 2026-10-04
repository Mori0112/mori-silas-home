"""Named pre-entry-binding recent protocol, executed only against c7b2a70."""
import asyncio
from contextlib import closing
import json
import os
from pathlib import Path
import sys

from app.db.connection import connect_existing_database
from app.db.migrator import initialize_database
from tests import test_context_search as fixture
from tests.test_whole_mind_accepted_occurrence import RecordingProvider


async def run(path):
    f=fixture.ContextSearchTests();f.path=Path(path);f.provider=RecordingProvider()
    initialize_database(f.path);f.c=connect_existing_database(f.path)
    try:
        await f.seed()
        body=f.body('旧近期协议接受的原查询')
        def stop(phase):
            if phase=='context_query_accepted':
                print('OLD_RECENT_ACCEPTANCE_HOOK_REACHED',flush=True)
                # This hook executes on the real synchronous request thread.
                # The observer owns/closes its own read-only connection there.
                with closing(connect_existing_database(f.path,read_only=True)) as observed:
                    state=json.loads(observed.execute("SELECT data_json FROM mind_scenes WHERE json_extract(data_json,'$.capability')='controlled-context-v1'").fetchone()[0])
                assert 'entry_protocol' not in state
                assert f.adapter.calls==1 and f.provider.calls==0
                print('OLD_RECENT_QUERY='+json.dumps(dict(body=body,state=state,pid=os.getpid())),flush=True)
                os._exit(73)
        app=f.app(hook=stop)
        async with app.router.lifespan_context(app):code,result=await f.send(app,body)
        print('OLD_RECENT_UNEXPECTED_RETURN='+json.dumps(dict(http=code,result=result)),flush=True)
        raise AssertionError('Old query acceptance not reached')
    finally:f.c.close()


if __name__=='__main__':asyncio.run(run(sys.argv[1]))
