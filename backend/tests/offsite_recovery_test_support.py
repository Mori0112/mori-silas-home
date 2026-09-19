"""F01/F02 controlled fake remote; never real B2 acceptance."""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from unittest.mock import patch

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from app.recovery.contracts import RecoveryReceipt
from app.recovery.offsite_crypto import TrustedEd25519PublicKey
from app.recovery.offsite_producer import ProducerOperation
from app.recovery.offsite_transport import B2Deployment, DispatchEvidence, UploadFailure
from offsite_producer_test_support import InstrumentedUploader
from offsite_verifier_test_support import MemoryRestore


class AcceptedUploader(InstrumentedUploader):
    def __init__(self, config, remote, *, unknown=None, observer=None):
        super().__init__(config, remote=remote, observer=observer)
        self.unknown = unknown

    def upload_file(self, path, **kwargs):
        ack = super().upload_file(path, **kwargs)
        if kwargs['object_name'].endswith('/' + str(self.unknown)):
            self.unknown = None
            raise UploadFailure(DispatchEvidence.RESULT_UNKNOWN)
        return ack


def remote_reader(config, root, backup_id):
    reader = MemoryRestore(config)
    for phase in ('artifact', 'receipt', 'commit'):
        path = root / 'remote' / (phase + '.accepted')
        if path.exists():
            reader.add('exact-' + phase, config.prefix + backup_id + '/' + phase, path.read_bytes())
    return reader


def worker():
    root, revision, stage, mode = Path(sys.argv[1]), sys.argv[2], sys.argv[3], sys.argv[4]
    config = B2Deployment(**json.loads((root / 'deployment.json').read_text()))
    trusted = TrustedEd25519PublicKey.from_raw_bytes((root / 'public-key').read_bytes())
    receipt = RecoveryReceipt.parse((root / 'source.receipt').read_bytes())
    def observer(event):
        if event == stage:
            if mode == 'hold':
                print('LOCK_HELD', flush=True)
                sys.stdin.read(1)
            else:
                print('CRASH ' + event, flush=True)
                os._exit(73)
    common = dict(operational_root=root / 'operations', deployment=config,
        trusted_public_key=trusted, requested_revision=revision, _stage_observer=observer)
    if mode in ('create', 'hold'):
        operation = ProducerOperation.create(artifact_path=root / 'source.age',
            receipt_path=root / 'source.receipt', **common)
    else:
        operation = ProducerOperation.resume(backup_id=receipt.backup_id, **common)
    uploader = AcceptedUploader(config, root / 'remote', observer=observer)
    with operation:
        if mode in ('recover-adopt', 'recover-replay', 'recover-only'):
            operation.recover_interrupted_intent()
        if mode == 'recover-only':
            print(operation.status, flush=True)
            return
        if mode in ('recover-adopt', 'adopt-pair', 'adopt-only'):
            operation.adopt_reconciliation_evidence(root / 'evidence.json')
        if mode == 'adopt-only':
            print(operation.status, flush=True)
            return
        if mode == 'recover-replay':
            with patch('app.recovery.offsite_producer._sign_for_checked_producer',
                       side_effect=AssertionError('replay must not sign')) as signer:
                status = operation.replay_frozen_commit(uploader=uploader)
            print(json.dumps(dict(status=status, signer_calls=signer.call_count)), flush=True)
        else:
            key = Ed25519PrivateKey.from_private_bytes((root / 'ephemeral-test-key').read_bytes())
            from app.recovery.offsite_crypto import _sign_for_checked_producer
            with patch('app.recovery.offsite_producer._sign_for_checked_producer',
                       wraps=_sign_for_checked_producer) as signer:
                status = operation.publish(uploader=uploader, signing_key=key)
            print(json.dumps(dict(status=status, signer_calls=signer.call_count)), flush=True)


if __name__ == '__main__':
    worker()
