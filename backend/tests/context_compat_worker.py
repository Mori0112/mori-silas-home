"""Create disposable old-protocol history using a pinned old runtime."""
import asyncio
import json
import sqlite3
import sys

from tests import test_recent_disclosure as fixture


async def run(destination):
    f=fixture.RecentDisclosureTests()
    f.setUp()
    try:
        app=f.app()
        async with app.router.lifespan_context(app):
            _,result=await f.send(app,f.body('旧版真实 Home 接受，不重贴新协议'))
        assert result['data']['turn']['status']=='completed',result
        assert f.adapter.calls==1 and f.provider.calls==0
        assert f.c.execute('SELECT max(version) FROM schema_migrations').fetchone()[0]==23
        with sqlite3.connect(destination) as output:
            f.c.backup(output)
        print('OLD_CONTEXT='+json.dumps(dict(version=23,controlled=f.adapter.calls,
            legacy=f.provider.calls,turn=result['data']['turn']['id'])),flush=True)
    finally:
        f.doCleanups()


if __name__=='__main__': asyncio.run(run(sys.argv[1]))
