"""Actual process boundary; only disposable synthetic Home data."""
import asyncio
import json
import os
from pathlib import Path
import sys
from unittest.mock import patch

from app.db.connection import connect_existing_database
from app.db.repositories import DEFAULT_SESSION_ID
from app.whole_mind.scene_repository import SceneRepository
from tests import test_recent_disclosure as fixture
from tests.test_whole_mind_accepted_occurrence import RecordingProvider
from tests.asgi import request


async def run(path, mode, body):
    f=fixture.RecentDisclosureTests();f.path=Path(path);f.provider=RecordingProvider()
    f.c=connect_existing_database(f.path)
    try:
        with patch('app.whole_mind.context_checks.CheckRuntime',side_effect=AssertionError('C1 constructed')), \
             patch('app.whole_mind.context_checks.CheckService',side_effect=AssertionError('C1 selected')):
            app=f.app()
            def stop(phase):
                if phase=='sealed':
                    assert f.adapter.calls==0 and f.provider.calls==0
                    print('CLAIM_WORKER_EXIT='+json.dumps(dict(pid=os.getpid(),phase=phase)),flush=True)
                    os._exit(73)
            if mode=='stop':f.scene.phase_hook=stop
            async with app.router.lifespan_context(app):
                if mode=='stop':await f.send(app,body)
                else:
                    code,result=await request(app,'POST',f"/api/sessions/{DEFAULT_SESSION_ID}/turns/{body['client_turn_id']}/retry",{'expected_attempt_no':1})
                    assert code==200 and result['data']['turn']['status']=='completed',result
                    assert (f.adapter.calls,f.provider.calls)==(1,0)
                    SceneRepository(f.c).audit_recovery_state()
                    print('CLAIM_WORKER_RESUMED='+json.dumps(dict(pid=os.getpid(),result=result,
                        wire=f.adapter.received,controlled=f.adapter.calls,legacy=f.provider.calls)),flush=True)
    finally:f.c.close()


if __name__=='__main__':asyncio.run(run(sys.argv[1],sys.argv[2],json.loads(sys.argv[3])))
