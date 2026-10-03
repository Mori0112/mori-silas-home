"""Run only under exact clean pre-v13 runtime; all files disposable."""
import asyncio
import json
from pathlib import Path
import sys
from app.db.migrator import initialize_database
from app.db.connection import connect_existing_database
from app.recovery.service import create_encrypted_backup,restore_encrypted_backup
from app.recovery.revision import verify_runtime_repository_checkout
from tests.recovery_test_support import configured_age_tools,generate_pq_identity
from tests.test_whole_mind_accepted_occurrence import RecordingProvider
from app.whole_mind.budget_dispatch import ControlledFixedAdapter


async def run(root,revision,version='12'):
    if version=='11':
        from tests.test_scene_dispatch import SceneDispatchTests
        case=SceneDispatchTests()
        case.adapter=ControlledFixedAdapter()
    else:
        from tests.test_recent_disclosure import RecentDisclosureTests
        case=RecentDisclosureTests()
    root=Path(root)
    case.path=root/('v'+version+'.sqlite3');initialize_database(case.path)
    case.c=connect_existing_database(case.path);case.provider=RecordingProvider()
    try:
        app=case.app()
        async with app.router.lifespan_context(app):
            _,value=await case.send(app,case.body('旧格式的真实近期阅读接受'))
        assert value['data']['turn']['status']=='completed',value
        assert case.adapter.calls==1 and case.provider.calls==0
        verified=verify_runtime_repository_checkout(requested_revision=revision)
        tools=configured_age_tools();assert tools is not None
        key=root/'old-fixture-key';recipient=generate_pq_identity(tools.keygen,key)
        artifact=root/'old.age';receipt=root/'old-receipt.json'
        before=create_encrypted_backup(source_database_path=case.path,encrypted_artifact_path=artifact,receipt_path=receipt,
            repository_revision=verified,age_tool=tools.verified,recipients=(recipient,),created_at_ms=1000)
        restored=restore_encrypted_backup(encrypted_artifact_path=artifact,receipt_path=receipt,identity_path=key,
            target_database_path=root/'old-restored.sqlite3',repository_revision=verified,age_tool=tools.verified)
        assert before.audit==restored.audit
        print(json.dumps(dict(revision=revision,format_version=version,counts=restored.audit.counts,
                              controlled=case.adapter.calls)),flush=True)
    finally:case.c.close()


if __name__=='__main__':asyncio.run(run(*sys.argv[1:]))
