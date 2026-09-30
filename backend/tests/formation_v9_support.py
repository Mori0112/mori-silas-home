"""Run under explicitly pinned old PYTHONPATH; never installs/changes its checkout."""
import asyncio
import json
from pathlib import Path
import sys

from app.recovery.contracts import PRIVATE_MANIFEST_CONTRACT_VERSION
from app.recovery.service import create_encrypted_backup,restore_encrypted_backup
from tests import test_memory_core as fixture
from tests.recovery_test_support import configured_age_tools,create_clean_test_checkout,generate_pq_identity


async def main(destination):
    assert PRIVATE_MANIFEST_CONTRACT_VERSION=='mori-silas-home-private-recovery-manifest-v9'
    case=fixture.MemoryCoreTests('test_real_home_memory_without_fake_decision_and_replay')
    case.setUp()
    try:
        app=case.app()
        async with app.router.lifespan_context(app):
            _,result=await case.send(app,case.body('synthetic pinned v9 Memory history'))
            assert result['data']['turn']['status']=='completed',result
        tools=configured_age_tools();assert tools is not None
        _,revision=create_clean_test_checkout(destination)
        identity=destination/'old-ephemeral-identity'
        recipient=generate_pq_identity(tools.keygen,identity)
        artifact,receipt,target=destination/'old-v9.age',destination/'old-v9.receipt.json',destination/'old-restored.sqlite3'
        backup=create_encrypted_backup(source_database_path=case.path,encrypted_artifact_path=artifact,receipt_path=receipt,
            repository_revision=revision,age_tool=tools.verified,recipients=(recipient,),created_at_ms=1000)
        restored=restore_encrypted_backup(encrypted_artifact_path=artifact,receipt_path=receipt,identity_path=identity,
            target_database_path=target,repository_revision=revision,age_tool=tools.verified)
        assert backup.audit==restored.audit
        print(json.dumps(dict(pinned_revision=revision.revision,contract=PRIVATE_MANIFEST_CONTRACT_VERSION,
                              memory_count=restored.audit.counts['whole_mind_memory_versions'])))
    finally:
        # This helper owns asyncio.run, not IsolatedAsyncioTestCase's runner.
        # Calling doCleanups outside that runner can swallow cleanup failures.
        case.c.close()
        case.tmp.cleanup()


if __name__=='__main__':asyncio.run(main(Path(sys.argv[1])))
