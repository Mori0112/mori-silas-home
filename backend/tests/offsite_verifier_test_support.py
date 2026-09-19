"""Controlled NON-PRIVATE instrumented fake. NOT real B2 acceptance."""
from __future__ import annotations

import base64
import hashlib
import json
import os
import sys
import uuid
from dataclasses import asdict, replace
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import patch

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from app.recovery.contracts import RecoveryReceipt, canonical_json_bytes
from app.recovery.offsite_contracts import OffsiteCommitRecord, OffsiteObjectVersion, OFFSITE_SIGNATURE_DOMAIN
from app.recovery.offsite_crypto import TrustedEd25519PublicKey
from app.recovery.offsite_transport import (
    B2Deployment, B2RestoreTransport, DownloadObservation, RetentionObservation,
    VersionCursor, VersionObservation, VersionPage,
)
from app.recovery.offsite_readback import DAY_MS
from app.recovery.offsite_supervisor import RestoreSource

NOW = 1700000000000


def sign_record(record_value, key):
    signature = key.sign(OFFSITE_SIGNATURE_DOMAIN + canonical_json_bytes(record_value))
    return canonical_json_bytes({'envelope_contract_version': 'home-offsite-signed-commit-v1',
                                 'record': record_value, 'signature_b64': base64.b64encode(signature).decode('ascii')})


def fixture():
    key = Ed25519PrivateKey.generate()
    trusted = TrustedEd25519PublicKey.from_raw_bytes(key.public_key().public_bytes_raw())
    config = B2Deployment('account-id', 'bucket-id', 'home-test-bucket', trusted.fingerprint)
    artifact = b'NON-PRIVATE controlled ciphertext fixture'
    receipt = RecoveryReceipt.create(backup_id=str(uuid.uuid4()), created_at_ms=1234,
        repository_revision='1' * 40, encrypted_size_bytes=len(artifact),
        encrypted_sha256=hashlib.sha256(artifact).hexdigest(),
        age_tool_evidence={'artifact_name': 'controlled.zip', 'artifact_sha256': 'a' * 64,
            'contract_version': 'mori-silas-home-age-tool-verification-v1',
            'executable_sha256': 'b' * 64, 'platform': 'windows-amd64',
            'proof_sha256': 'c' * 64, 'tool': 'age', 'version': '1.3.2'})
    raw = receipt.to_bytes()
    prefix = config.prefix + receipt.backup_id + '/'
    record = OffsiteCommitRecord(backup_id=receipt.backup_id, backup_created_at_ms=receipt.created_at_ms,
        repository_revision=receipt.repository_revision, publisher_repository_revision='2' * 40,
        account_id=config.account_id, bucket_id=config.bucket_id, bucket_name=config.bucket_name,
        commit_object_name=prefix + 'commit',
        artifact=OffsiteObjectVersion(prefix + 'artifact', 'artifact-id', len(artifact), hashlib.sha256(artifact).hexdigest()),
        receipt=OffsiteObjectVersion(prefix + 'receipt', 'receipt-id', len(raw), hashlib.sha256(raw).hexdigest()),
        signer_key_fingerprint=trusted.fingerprint)
    signed = sign_record(record.as_value(), key)
    return key, trusted, config, record, artifact, raw, signed


def descriptor(record):
    value = record.as_value()
    value['offsite_contract_version'] = value['contract_version']
    value['contract_version'] = 'home-offsite-local-operation-v1'
    value['envelope_contract_version'] = 'home-offsite-signed-commit-v1'
    value['local_operation_id'] = str(uuid.uuid4())
    for phase in ('artifact', 'receipt'):
        del value[phase]['file_id']
    raw = canonical_json_bytes(value)
    return raw, value['local_operation_id'], hashlib.sha256(b'home-offsite-local-operation-v1\n' + raw).hexdigest()


class InProcessSdkRestore(RestoreSource):
    """Test-only adapter for existing instrumented SDK/socket boundary tests."""
    def __init__(self, client):
        self._config, self.client = client._config, client

    @contextmanager
    def operation(self, budget, revision):
        yield self.client


class MemoryRestore(RestoreSource):
    """Instrument I2's three public restore methods; never authorize real B2."""
    def __init__(self, config, *, page_size=2):
        self._config, self.page_size = config, page_size
        self.rows, self.objects, self.calls = [], {}, []
        self.page_override = None
        self.metadata_change = lambda v: v
        self.body_change = lambda file_id, raw: raw
        self.observation_change = lambda value: value
        self.failure = None

    @contextmanager
    def operation(self, budget, revision):
        yield self

    def add(self, file_id, name, raw, *, action='upload', retention=None, listed_size=None):
        version = VersionObservation(file_id, name, len(raw) if listed_size is None else listed_size,
            action, NOW, retention or RetentionObservation('governance', NOW + 30 * DAY_MS))
        self.rows.append(version)
        self.objects[file_id] = (version, raw)
        return version

    def list_version_page(self, cursor=None):
        self.calls.append(('list', cursor))
        if self.failure:
            raise self.failure
        if self.page_override:
            return self.page_override(cursor)
        start = 0 if cursor is None else next(i for i, v in enumerate(self.rows)
            if (v.object_name, v.file_id) == (cursor.file_name, cursor.file_id))
        end = start + self.page_size
        next_row = self.rows[end] if end < len(self.rows) else None
        return VersionPage(tuple(self.rows[start:end]),
            VersionCursor(next_row.object_name, next_row.file_id) if next_row else None)

    def get_version(self, file_id, *, object_name):
        self.calls.append(('get', file_id, object_name))
        return self.metadata_change(self.objects[file_id][0])

    def download_version(self, file_id, *, object_name, expected_size, sink):
        self.calls.append(('download', file_id, object_name))
        version, raw = self.objects[file_id]
        raw = self.body_change(file_id, raw)
        for start in range(0, len(raw), 17):
            sink.write(raw[start:start + 17])
        return self.observation_change(DownloadObservation(version, len(raw), hashlib.sha256(raw).hexdigest()))


def populated(config, record, artifact, receipt, signed):
    client = MemoryRestore(config)
    client.add('commit-z', record.commit_object_name, signed)
    client.add(record.artifact.file_id, record.artifact.object_name, artifact)
    client.add(record.receipt.file_id, record.receipt.object_name, receipt)
    return client


def write_remote_fixture(path, client, trusted):
    path.write_text(json.dumps({'deployment': asdict(client._config),
        'public_key': trusted.raw_public_key.hex(),
        'versions': [{'version': asdict(v), 'bytes_b64': base64.b64encode(raw).decode('ascii')}
                     for v, raw in client.objects.values()]}), encoding='utf-8')


def worker():
    from app.recovery.offsite_discovery import discover, download_selected
    from app.recovery import offsite_crypto, offsite_producer
    from app.recovery.offsite_transport import B2Uploader
    from app.recovery.contracts import sha256_file_bounded, MAX_ENCRYPTED_ARTIFACT_BYTES
    root, revision, crash = Path(sys.argv[1]), sys.argv[2], sys.argv[3]
    settings = json.loads((root / 'remote-fixture.json').read_text(encoding='utf-8'))
    config = B2Deployment(**settings['deployment'])
    trusted = TrustedEd25519PublicKey.from_raw_bytes(bytes.fromhex(settings['public_key']))
    client = MemoryRestore(config)
    for item in settings['versions']:
        v = item['version']
        client.add(v['file_id'], v['object_name'], base64.b64decode(item['bytes_b64']),
                   retention=RetentionObservation(**v['retention']))
    def observer(stage):
        if stage == crash:
            os._exit(73)
    forbidden = AssertionError('Verifier called producer/uploader/signer')
    with patch.object(B2Uploader, 'upload_file', side_effect=forbidden) as upload, \
         patch.object(offsite_crypto, '_sign_for_checked_producer', side_effect=forbidden) as sign, \
         patch.object(offsite_producer, '_sign_for_checked_producer', side_effect=forbidden) as producer_sign, \
         patch.object(offsite_producer.ProducerOperation, 'create', side_effect=forbidden) as create, \
         patch.object(offsite_producer.ProducerOperation, 'resume', side_effect=forbidden) as resume:
        common = dict(transport=client, deployment=config, trusted_public_key=trusted, requested_revision=revision)
        found = discover(**common)
        candidate = found.candidates[0]
        selected = found.select(backup_id=candidate.backup_id, record_digest=candidate.record_digest)
        result = download_selected(selection=selected, artifact_path=root / 'download.age',
            receipt_path=root / 'download.receipt', _wall_clock_ms=lambda: NOW, _stage_observer=observer, **common)
        for call in (upload, sign, producer_sign, create, resume):
            call.assert_not_called()
        print(json.dumps({'content_status': result.content_status, 'backup_id': result.backup_id,
            'protection': result.protection.status, 'discovery': found.completion_status,
            'artifact_size_sha256': sha256_file_bounded(result.artifact_path, maximum_bytes=MAX_ENCRYPTED_ARTIFACT_BYTES, name='result'),
            'uploader_calls': upload.call_count, 'signer_calls': sign.call_count + producer_sign.call_count,
            'producer_calls': create.call_count + resume.call_count, 'provider_calls': len(client.calls),
            'provider': 'instrumented fake; NOT real B2'}), flush=True)


if __name__ == '__main__':
    worker()
