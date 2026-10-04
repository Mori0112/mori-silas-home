"""Create disposable old-protocol history using a pinned old runtime."""
import asyncio
import json
from pathlib import Path
import sys

from app.db.connection import connect_existing_database
from app.db.migrator import initialize_database
from tests import test_recent_disclosure as fixture
from tests.test_whole_mind_accepted_occurrence import RecordingProvider


async def run(destination):
    f=fixture.RecentDisclosureTests()
    # The parent owns this disposable file and removes it after this process
    # exits. No second TemporaryDirectory/finalizer races a live SQLite handle.
    f.path=Path(destination)
    initialize_database(f.path)
    f.c=connect_existing_database(f.path)
    f.provider=RecordingProvider()
    try:
        app=f.app()
        async with app.router.lifespan_context(app):
            _,result=await f.send(app,f.body('旧版真实 Home 接受，不重贴新协议'))
        assert result['data']['turn']['status']=='completed',result
        assert f.adapter.calls==1 and f.provider.calls==0
        assert f.c.execute('SELECT max(version) FROM schema_migrations').fetchone()[0]==23
        print('OLD_CONTEXT='+json.dumps(dict(version=23,controlled=f.adapter.calls,
            legacy=f.provider.calls,turn=result['data']['turn']['id'])),flush=True)
    finally:
        f.c.close()


if __name__=='__main__': asyncio.run(run(sys.argv[1]))
