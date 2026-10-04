"""Named pre-entry-binding recent protocol, executed only against c7b2a70."""
import asyncio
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
                state=json.loads(f.c.execute("SELECT data_json FROM mind_scenes WHERE json_extract(data_json,'$.capability')='controlled-context-v1'").fetchone()[0])
                assert 'entry_protocol' not in state
                assert f.adapter.calls==1 and f.provider.calls==0
                print('OLD_RECENT_QUERY='+json.dumps(dict(body=body,state=state,pid=os.getpid())),flush=True)
                os._exit(73)
        app=f.app(hook=stop)
        async with app.router.lifespan_context(app):await f.send(app,body)
        raise AssertionError('Old query acceptance not reached')
    finally:f.c.close()


if __name__=='__main__':asyncio.run(run(sys.argv[1]))
