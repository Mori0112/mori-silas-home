from __future__ import annotations

import copy
import hashlib
import subprocess
import sys
import tempfile
import unittest
import uuid
from dataclasses import asdict
from pathlib import Path
from unittest.mock import patch

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from app.recovery.contracts import canonical_json_bytes
from app.recovery.offsite_crypto import verify_signed_commit
from app.recovery.offsite_journal import ProducerConflict
from app.recovery.offsite_producer import ProducerOperation, initialize_operational_root
from app.recovery.offsite_reconciliation import EVIDENCE_VERSION, ReconciliationScope
from app.recovery.offsite_transport import DispatchEvidence, UploadAcknowledgement, UploadFailure
from offsite_producer_test_support import InstrumentedUploader, configuration, pair
from recovery_test_support import REPOSITORY_REVISION


class PhaseUploader(InstrumentedUploader):
    def __init__(self, config, unknown_phase=None):
        super().__init__(config)
        self.unknown_phase = unknown_phase

    def upload_file(self, path, *, object_name, size_bytes, sha256):
        phase = object_name.rsplit('/', 1)[1]
        raw = path.read_bytes()
        self.calls.append((object_name, raw, sha256))
        if phase == self.unknown_phase:
            self.unknown_phase = None
            raise UploadFailure(DispatchEvidence.RESULT_UNKNOWN)
        return UploadAcknowledgement('ack-' + phase, object_name, size_bytes, 'upload')


class CheckedHandoffTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.key = Ed25519PrivateKey.generate()
        self.config, self.trusted = configuration(self.key)
        self.artifact, self.receipt_path, self.receipt = pair(self.root)
        self.operations = self.root / 'operations'
        initialize_operational_root(self.operations, requested_revision=REPOSITORY_REVISION)
        self.operation = ProducerOperation.create(
            operational_root=self.operations, artifact_path=self.artifact,
            receipt_path=self.receipt_path, deployment=self.config,
            trusted_public_key=self.trusted, requested_revision=REPOSITORY_REVISION)
        self.addCleanup(self.operation.close)

    def evidence(self, *, artifact_id='verified-artifact', receipt_id='verified-receipt', operation=None):
        scope = (operation or self.operation).reconciliation_scope()
        value = {
            'contract_version': EVIDENCE_VERSION,
            'offsite_contract_version': scope.record.contract_version,
            'backup_id': scope.record.backup_id,
            'local_operation_id': scope.local_operation_id,
            'local_operation_digest': scope.local_operation_digest,
            'provider': scope.record.provider,
            'realm': scope.record.realm,
            'account_id': scope.record.account_id,
            'bucket_id': scope.record.bucket_id,
            'bucket_name': scope.record.bucket_name,
            'prefix': scope.record.prefix,
            'completion_status': 'complete',
            'result': 'verified_selected_pair',
        }
        for phase, file_id in (('artifact', artifact_id), ('receipt', receipt_id)):
            expected = getattr(scope.record, phase)
            value[phase] = {
                'expected_object_name': expected.object_name,
                'expected_size_bytes': expected.size_bytes,
                'expected_sha256': expected.sha256,
                'selected_version': {
                    'file_id': file_id, 'bucket_id': scope.record.bucket_id,
                    'object_name': expected.object_name, 'action': 'upload',
                    'actual_size_bytes': expected.size_bytes,
                    'actual_sha256': expected.sha256,
                },
            }
        return value

    def write_evidence(self, value=None):
        path = self.root / ('evidence-' + str(uuid.uuid4()) + '.json')
        path.write_bytes(canonical_json_bytes(value or self.evidence()))
        return path

    def test_artifact_unknown_checked_adoption_continues_receipt_and_commit(self):
        first = PhaseUploader(self.config, 'artifact')
        self.assertEqual(self.operation.publish(uploader=first, signing_key=self.key), 'RESULT_UNKNOWN')
        evidence = self.write_evidence()
        self.assertEqual(self.operation.adopt_reconciliation_evidence(evidence), 'VERSION_ACKNOWLEDGED')
        resumed = PhaseUploader(self.config)
        self.assertEqual(self.operation.publish(uploader=resumed, signing_key=self.key),
                         'RECONCILIATION_REQUIRED')
        self.assertEqual([c[0].rsplit('/', 1)[1] for c in resumed.calls], ['receipt'])
        # Artifact evidence cannot vouch for the subsequently ACKed receipt ID.
        self.operation.adopt_reconciliation_evidence(self.write_evidence(
            self.evidence(receipt_id='ack-receipt')))
        self.assertEqual(self.operation.publish(uploader=resumed, signing_key=self.key),
                         'COMMIT_PUBLICATION_ACKNOWLEDGED')
        self.assertEqual([c[0].rsplit('/', 1)[1] for c in resumed.calls], ['receipt', 'commit'])
        record = verify_signed_commit(resumed.calls[-1][1], trusted_public_key=self.trusted).commit.record
        self.assertEqual(record.artifact.file_id, 'verified-artifact')
        self.assertEqual(record.receipt.file_id, 'ack-receipt')

    def test_non_secret_scope_export_is_canonical_atomic_and_roundtrips(self):
        target = self.root / 'scope.json'
        expected = self.operation.reconciliation_scope()
        self.operation.export_reconciliation_scope(target)
        parsed = ReconciliationScope.read_file(
            target, deployment=self.config, trusted_public_key=self.trusted)
        self.assertEqual(parsed, expected)
        self.assertNotIn(self.key.private_bytes_raw(), target.read_bytes())
        with self.assertRaises(FileExistsError):
            self.operation.export_reconciliation_scope(target)

    def test_receipt_unknown_adopts_only_checked_receipt_id(self):
        first = PhaseUploader(self.config, 'receipt')
        self.assertEqual(self.operation.publish(uploader=first, signing_key=self.key), 'RESULT_UNKNOWN')
        self.assertEqual(self.operation.adopt_reconciliation_evidence(self.write_evidence(
            self.evidence(artifact_id='ack-artifact'))), 'VERSION_ACKNOWLEDGED')
        resumed = PhaseUploader(self.config)
        self.assertEqual(self.operation.publish(uploader=resumed, signing_key=self.key),
                         'COMMIT_PUBLICATION_ACKNOWLEDGED')
        record = verify_signed_commit(resumed.calls[-1][1], trusted_public_key=self.trusted).commit.record
        self.assertEqual((record.artifact.file_id, record.receipt.file_id),
                         ('ack-artifact', 'verified-receipt'))

    def test_wrong_identity_deployment_expected_observed_and_incomplete_rejected(self):
        self.operation.publish(uploader=PhaseUploader(self.config, 'artifact'), signing_key=self.key)
        base = self.evidence()
        mutations = (
            lambda v: v.update(backup_id=str(uuid.uuid4())),
            lambda v: v.update(local_operation_id=str(uuid.uuid4())),
            lambda v: v.update(local_operation_digest='0' * 64),
            lambda v: v.update(bucket_name='foreign-bucket'),
            lambda v: v['artifact'].update(expected_object_name=v['receipt']['expected_object_name']),
            lambda v: v['artifact'].update(expected_size_bytes=0),
            lambda v: v['artifact'].update(expected_sha256='0' * 64),
            lambda v: v['artifact']['selected_version'].update(bucket_id='foreign-bucket'),
            lambda v: v['artifact']['selected_version'].update(object_name=v['receipt']['expected_object_name']),
            lambda v: v['artifact']['selected_version'].update(action='hide'),
            lambda v: v['artifact']['selected_version'].update(actual_size_bytes=0),
            lambda v: v['artifact']['selected_version'].update(actual_sha256='0' * 64),
            lambda v: v.update(completion_status='incomplete', result='incomplete'),
            lambda v: v.update(result='conflict'),
            lambda v: v['artifact'].update(selected_version=None),
        )
        for mutate in mutations:
            value = copy.deepcopy(base)
            mutate(value)
            with self.subTest(value=value), self.assertRaises(ProducerConflict):
                self.operation.adopt_reconciliation_evidence(self.write_evidence(value))

    def test_frozen_id_pair_claim_and_descriptor_are_rechecked(self):
        self.operation.publish(uploader=PhaseUploader(self.config, 'receipt'), signing_key=self.key)
        wrong = self.evidence(artifact_id='replacement-artifact')
        with self.assertRaises(ProducerConflict):
            self.operation.adopt_reconciliation_evidence(self.write_evidence(wrong))
        valid_path = self.write_evidence(self.evidence(artifact_id='ack-artifact'))
        for target in (self.operation._path / 'artifact',
                       self.operations / (self.receipt.backup_id + '.claim'),
                       self.operation._path / 'descriptor.json'):
            with self.subTest(target=target):
                original = target.read_bytes()
                target.unlink()
                try:
                    with self.assertRaises(Exception):
                        self.operation.adopt_reconciliation_evidence(valid_path)
                finally:
                    target.write_bytes(original)

    def test_toc_tou_source_change_cannot_change_adopted_bytes(self):
        self.operation.publish(uploader=PhaseUploader(self.config, 'artifact'), signing_key=self.key)
        path = self.write_evidence()
        original = path.read_bytes()
        def observer(stage):
            if stage == 'artifact_evidence_pending_created':
                path.write_bytes(b'foreign replacement after checked read')
        self.operation._observer = observer
        self.operation.adopt_reconciliation_evidence(path)
        digest = hashlib.sha256(original).hexdigest()
        self.assertEqual((self.operation._path / f'reconciliation-{digest}.json').read_bytes(), original)

    def test_signed_commit_unknown_replays_identical_bytes_without_signing(self):
        first = PhaseUploader(self.config, 'commit')
        self.assertEqual(self.operation.publish(uploader=first, signing_key=self.key), 'RESULT_UNKNOWN')
        frozen = (self.operation._path / 'commit').read_bytes()
        with self.assertRaises(ProducerConflict):
            self.operation.adopt_reconciliation_evidence(self.write_evidence(
                self.evidence(artifact_id='ack-artifact', receipt_id='ack-receipt')))
        replay = PhaseUploader(self.config)
        with patch('app.recovery.offsite_producer._sign_for_checked_producer',
                   side_effect=AssertionError('must not sign')) as signer:
            self.assertEqual(self.operation.replay_frozen_commit(uploader=replay),
                             'COMMIT_PUBLICATION_ACKNOWLEDGED')
        signer.assert_not_called()
        self.assertEqual(replay.calls, [(self.operation._descriptor['commit_object_name'],
                                         frozen, hashlib.sha256(frozen).hexdigest())])
        self.operation.close()
        resumed = ProducerOperation.resume(
            operational_root=self.operations, backup_id=self.receipt.backup_id,
            deployment=self.config, trusted_public_key=self.trusted,
            requested_revision=REPOSITORY_REVISION)
        self.addCleanup(resumed.close)
        self.assertEqual((resumed._path / 'commit').read_bytes(), frozen)

    def test_arbitrary_json_and_naked_ids_have_no_signing_entry(self):
        self.assertFalse(hasattr(self.operation, 'sign'))
        self.assertFalse(hasattr(self.operation, 'adopt_provider_ids'))
        self.operation.publish(uploader=PhaseUploader(self.config, 'artifact'), signing_key=self.key)
        for raw in (b'{}', b'{"file_id":"naked"}', b'not-json', b'x' * 16_385):
            path = self.root / ('bad-' + str(uuid.uuid4()))
            path.write_bytes(raw)
            with self.assertRaises(Exception):
                self.operation.adopt_reconciliation_evidence(path)

    def test_real_process_death_before_after_evidence_and_adoption_boundaries(self):
        stages = {
            'artifact_evidence_pending_synced': 'blocked',
            'artifact_evidence_published': 'retry',
            'artifact_evidence_checked': 'retry',
            'artifact_reconciled_witness_published': 'blocked',
            'artifact_reconciled_journal_published': 'adopted',
        }
        self.operation.close()
        for stage, expected in stages.items():
            with self.subTest(stage=stage):
                root = self.root / stage
                root.mkdir()
                (root / 'remote').mkdir()
                artifact, receipt_path, receipt = pair(root)
                operations = root / 'operations'
                initialize_operational_root(operations, requested_revision=REPOSITORY_REVISION)
                operation = ProducerOperation.create(
                    operational_root=operations, artifact_path=artifact,
                    receipt_path=receipt_path, deployment=self.config,
                    trusted_public_key=self.trusted,
                    requested_revision=REPOSITORY_REVISION)
                operation.publish(uploader=PhaseUploader(self.config, 'artifact'),
                                  signing_key=self.key)
                value = self.evidence(operation=operation)
                operation.close()
                (root / 'evidence.json').write_bytes(canonical_json_bytes(value))
                (root / 'ephemeral-test-key').write_bytes(self.key.private_bytes_raw())
                worker = Path(__file__).with_name('offsite_producer_test_support.py')
                process = subprocess.run(
                    [sys.executable, str(worker), str(root), REPOSITORY_REVISION,
                     stage, 'adopt'], capture_output=True, timeout=45)
                self.assertEqual(process.returncode, 73,
                                 process.stderr.decode(errors='replace'))
                common = dict(operational_root=operations, deployment=self.config,
                              trusted_public_key=self.trusted,
                              requested_revision=REPOSITORY_REVISION)
                if expected == 'blocked':
                    with self.assertRaises(ProducerConflict):
                        ProducerOperation.resume(backup_id=receipt.backup_id, **common)
                    continue
                with ProducerOperation.resume(backup_id=receipt.backup_id, **common) as resumed:
                    if expected == 'retry':
                        self.assertEqual(resumed.status, 'RECONCILIATION_REQUIRED')
                        self.assertEqual(resumed.adopt_reconciliation_evidence(root / 'evidence.json'),
                                         'VERSION_ACKNOWLEDGED')
                    else:
                        self.assertEqual(resumed.status, 'VERSION_ACKNOWLEDGED')


if __name__ == '__main__':
    unittest.main()
