"""Two real accepted calls from exact c128/0019; no current writer fallback."""
import asyncio
import json
from pathlib import Path
import sys

from app.db.migrator import initialize_database
from app.db.connection import connect_existing_database
from app.whole_mind import context_repository
from tests import test_context_early as fixture
from tests.test_whole_mind_accepted_occurrence import RecordingProvider


async def run(path):
    f=fixture.ContextEarlyTests();f.path=Path(path);f.provider=RecordingProvider()
    initialize_database(f.path);f.c=connect_existing_database(f.path)
    try:
        assert f.c.execute('SELECT MAX(version) FROM schema_migrations').fetchone()[0]==19
        assert len(list(f.c.execute('PRAGMA table_info(mind_context_calls)')))==6
        app=f.app();turns=[]
        async with app.router.lifespan_context(app):
            for n in range(2):
                _,result=await f.send(app,f.body('旧0019真实接受 '+str(n)))
                assert result['data']['turn']['status']=='completed',result
                turns.append(result['data']['turn']['id'])
        assert (f.adapter.calls,f.provider.calls)==(2,0)
        print('PINNED_0019_ACCEPTED='+json.dumps(dict(writer=context_repository.__file__,
            version=19,calls=f.adapter.calls,legacy=f.provider.calls,turns=turns)),flush=True)
    finally:f.c.close()


if __name__=='__main__':asyncio.run(run(sys.argv[1]))
