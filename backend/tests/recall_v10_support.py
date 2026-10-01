"""Executed only under an explicitly installed, clean v10 runtime PYTHONPATH."""
import asyncio
import json
from pathlib import Path
import sys

from app.recovery.contracts import PRIVATE_MANIFEST_CONTRACT_VERSION
from app.recovery.service import create_encrypted_backup, restore_encrypted_backup
from tests import test_formation_runtime as fixture
from tests.recovery_test_support import configured_age_tools, create_clean_test_checkout, generate_pq_identity


async def main(root):
    assert PRIVATE_MANIFEST_CONTRACT_VERSION=='mori-silas-home-private-recovery-manifest-v10'
    case=fixture.FormationRuntimeTests('test_actual_same_call_packet_selection_and_memory_commit')
    case.setUp()
    try:
        app=case.app()
        async with app.router.lifespan_context(app):
            _,result=await case.send(app,case.body('synthetic pinned v10 accepted formation'))
            assert result['data']['turn']['status']=='completed',result
        tools=configured_age_tools(); assert tools is not None
        _,revision=create_clean_test_checkout(root)
        key=root/'ephemeral-key'; recipient=generate_pq_identity(tools.keygen,key)
        artifact,receipt,target=root/'v10.age',root/'v10-receipt.json',root/'v10-restored.sqlite3'
        before=create_encrypted_backup(source_database_path=case.path,encrypted_artifact_path=artifact,
            receipt_path=receipt,repository_revision=revision,age_tool=tools.verified,recipients=(recipient,),created_at_ms=1000)
        after=restore_encrypted_backup(encrypted_artifact_path=artifact,receipt_path=receipt,identity_path=key,
            target_database_path=target,repository_revision=revision,age_tool=tools.verified)
        assert before.audit==after.audit
        print(json.dumps(dict(revision=revision.revision,contract=PRIVATE_MANIFEST_CONTRACT_VERSION,
                              memory=after.audit.counts['whole_mind_memory_versions'])))
    finally:
        case.c.close(); case.tmp.cleanup()


if __name__=='__main__': asyncio.run(main(Path(sys.argv[1])))
