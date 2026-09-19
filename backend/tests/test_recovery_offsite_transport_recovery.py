from __future__ import annotations

import copy
import json
import os
import subprocess
import sys
import tempfile
import unittest
import uuid
from dataclasses import asdict
from pathlib import Path
from unittest.mock import patch

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from app.recovery.contracts import RecoveryContractError, canonical_json_bytes
from app.recovery.offsite_crypto import _sign_for_checked_producer, verify_signed_commit
from app.recovery.offsite_journal import ProducerConflict
from app.recovery.offsite_producer import ProducerOperation, initialize_operational_root
from app.recovery.offsite_reconciliation import reconcile
from offsite_producer_test_support import configuration, pair
from offsite_recovery_test_support import AcceptedUploader, remote_reader
from recovery_test_support import REPOSITORY_REVISION


class TransportRecoveryTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.key = Ed25519PrivateKey.generate()
        self.config, self.trusted = configuration(self.key)
        self.prepare(self.root)

    def prepare(self, root):
        root.mkdir(exist_ok=True)
        (root / 'remote').mkdir()
        artifact, receipt_path, receipt = pair(root)
        (root / 'deployment.json').write_bytes(canonical_json_bytes(asdict(self.config)))
        (root / 'public-key').write_bytes(self.trusted.raw_public_key)
        (root / 'ephemeral-test-key').write_bytes(self.key.private_bytes_raw())
        initialize_operational_root(root / 'operations', requested_revision=REPOSITORY_REVISION)
        return artifact, receipt_path, receipt

    def common(self, root=None):
        return dict(operational_root=(root or self.root) / 'operations', deployment=self.config,
                    trusted_public_key=self.trusted, requested_revision=REPOSITORY_REVISION)

    def receipt(self, root=None):
        from app.recovery.contracts import RecoveryReceipt
        return RecoveryReceipt.parse(((root or self.root) / 'source.receipt').read_bytes())

    def create(self):
        op = ProducerOperation.create(artifact_path=self.root / 'source.age',
            receipt_path=self.root / 'source.receipt', **self.common())
        self.addCleanup(op.close)
        return op

    def resume(self, root=None):
        op = ProducerOperation.resume(backup_id=self.receipt(root).backup_id, **self.common(root))
        self.addCleanup(op.close)
        return op

    def evidence(self, op, root=None):
        root = root or self.root
        reader = remote_reader(self.config, root, self.receipt(root).backup_id)
        result = reconcile(scope=op.reconciliation_scope(), transport=reader,
            deployment=self.config, trusted_public_key=self.trusted,
            requested_revision=REPOSITORY_REVISION)
        path = root / ('evidence-' + str(uuid.uuid4()) + '.json')
        result.evidence.write_file(path)
        return path, result.evidence, reader

    def worker(self, root, stage, mode):
        result = subprocess.run([sys.executable, str(Path(__file__).with_name(
            'offsite_recovery_test_support.py')), str(root), REPOSITORY_REVISION,
            stage, mode], capture_output=True, timeout=60)
        print('F02 worker', stage, mode, 'exit=', result.returncode,
              result.stdout.decode(errors='replace').strip(), flush=True)
        self.assertEqual(result.returncode, 73 if stage != 'none' else 0,
                         result.stderr.decode(errors='replace'))
        return result

    def test_artifact_response_lost_single_member_then_pair_signer_handoff(self):
        op = self.create()
        identity = op.reconciliation_scope()
        uploader = AcceptedUploader(self.config, self.root / 'remote', unknown='artifact')
        with patch('app.recovery.offsite_producer._sign_for_checked_producer',
                   wraps=_sign_for_checked_producer) as signer:
            self.assertEqual(op.publish(uploader=uploader, signing_key=self.key), 'RESULT_UNKNOWN')
            self.assertEqual([p.name for p in (self.root / 'remote').iterdir()], ['artifact.accepted'])
            path, evidence, reader = self.evidence(op)
            value = evidence.as_value()
            self.assertEqual((value['completion_status'], value['result']), ('complete', 'no_match'))
            self.assertIsNotNone(value['artifact']['selected_version'])
            self.assertIsNone(value['receipt']['selected_version'])
            self.assertIn(('download', 'exact-artifact', identity.record.artifact.object_name), reader.calls)
            self.assertEqual(op.adopt_reconciliation_evidence(path), 'VERSION_ACKNOWLEDGED')
            self.assertEqual(op.publish(uploader=uploader, signing_key=self.key), 'RECONCILIATION_REQUIRED')
            signer.assert_not_called()
            with self.assertRaises(ProducerConflict):
                op.adopt_reconciliation_evidence(path)
            self.assertFalse((op._path / 'commit').exists())
            op.close()
            op = self.resume()
            self.assertEqual(op.status, 'RECONCILIATION_REQUIRED')
            final_path, final, _ = self.evidence(op)
            self.assertEqual(final.as_value()['result'], 'verified_selected_pair')
            op.adopt_reconciliation_evidence(final_path)
            self.assertEqual(op.publish(uploader=uploader, signing_key=self.key), 'COMMIT_PUBLICATION_ACKNOWLEDGED')
            self.assertEqual(signer.call_count, 1)
        current = op.reconciliation_scope()
        self.assertEqual((identity.local_operation_id, identity.local_operation_digest, identity.record.backup_id),
                         (current.local_operation_id, current.local_operation_digest, current.record.backup_id))
        self.assertEqual([name.rsplit('/', 1)[1] for name, _, _ in uploader.calls], ['artifact', 'receipt', 'commit'])
        record = verify_signed_commit((op._path / 'commit').read_bytes(), trusted_public_key=self.trusted).commit.record
        self.assertEqual((record.artifact.file_id, record.receipt.file_id), ('exact-artifact', 'exact-receipt'))
        print('F01 real composition: artifact-only -> transport adoption -> receipt -> pair handoff -> sign once -> commit; fake B2', flush=True)

    def test_receipt_unknown_after_artifact_transport_recovery(self):
        op = self.create()
        uploader = AcceptedUploader(self.config, self.root / 'remote', unknown='artifact')
        op.publish(uploader=uploader, signing_key=self.key)
        op.adopt_reconciliation_evidence(self.evidence(op)[0])
        uploader.unknown = 'receipt'
        with patch('app.recovery.offsite_producer._sign_for_checked_producer', wraps=_sign_for_checked_producer) as signer:
            self.assertEqual(op.publish(uploader=uploader, signing_key=self.key), 'RESULT_UNKNOWN')
            signer.assert_not_called()
            op.adopt_reconciliation_evidence(self.evidence(op)[0])
            self.assertEqual(op.publish(uploader=uploader, signing_key=self.key), 'COMMIT_PUBLICATION_ACKNOWLEDGED')
            self.assertEqual(signer.call_count, 1)
        self.assertEqual(len(uploader.calls), 3)

    def test_partial_wrong_identity_binding_and_unfinished_scan_fail_closed(self):
        op = self.create()
        uploader = AcceptedUploader(self.config, self.root / 'remote', unknown='artifact')
        op.publish(uploader=uploader, signing_key=self.key)
        _, evidence, _ = self.evidence(op)
        original = evidence.as_value()
        mutations = (
            lambda v: v.update(local_operation_id=str(uuid.uuid4())),
            lambda v: v.update(local_operation_digest='0' * 64),
            lambda v: v.update(bucket_name='foreign'),
            lambda v: v['artifact']['selected_version'].update(actual_sha256='0' * 64),
            lambda v: v.update(completion_status='incomplete', result='incomplete'),
            lambda v: v.update(result='conflict'),
            lambda v: v['artifact'].update(selected_version=None),
        )
        before = list(op._path.glob('journal-*'))
        for mutate in mutations:
            value = copy.deepcopy(original)
            mutate(value)
            path = self.root / ('bad-' + str(uuid.uuid4()))
            path.write_bytes(canonical_json_bytes(value))
            with self.assertRaises(ProducerConflict):
                op.adopt_reconciliation_evidence(path)
        self.assertEqual(list(op._path.glob('journal-*')), before)

    def test_complete_receipt_intent_process_death_explicit_recovery_and_adoption(self):
        self.worker(self.root, 'receipt_remote_accepted', 'create')
        op = self.resume()
        intent = sorted(op._path.glob('journal-*'))[-1]
        original = intent.read_bytes()
        self.assertEqual(json.loads(original)['event'], 'INTENT')
        path, evidence, _ = self.evidence(op)
        self.assertEqual(evidence.as_value()['result'], 'verified_selected_pair')
        uploader = AcceptedUploader(self.config, self.root / 'remote')
        self.assertEqual(op.publish(uploader=uploader, signing_key=self.key), 'RECONCILIATION_REQUIRED')
        self.assertFalse(uploader.calls)
        with self.assertRaises(ProducerConflict):
            op.adopt_reconciliation_evidence(path)
        op.close()
        (self.root / 'evidence.json').write_bytes(path.read_bytes())
        output = self.worker(self.root, 'none', 'recover-adopt')
        self.assertIn(b'"signer_calls": 1', output.stdout)
        self.assertEqual(intent.read_bytes(), original)
        op = self.resume()
        self.assertEqual(op.status, 'COMMIT_PUBLICATION_ACKNOWLEDGED')
        self.assertIn('CRASH_UNKNOWN', [json.loads(p.read_bytes())['event'] for p in op._path.glob('journal-*')])

    def test_commit_intent_death_explicit_byte_identical_replay_without_signer(self):
        self.worker(self.root, 'commit_intent', 'create')
        op = self.resume()
        frozen = (op._path / 'commit').read_bytes()
        journals = {p: p.read_bytes() for p in op._path.glob('journal-*')}
        uploader = AcceptedUploader(self.config, self.root / 'remote')
        self.assertEqual(op.replay_frozen_commit(uploader=uploader), 'RECONCILIATION_REQUIRED')
        self.assertFalse(uploader.calls)
        op.close()
        (self.root / 'ephemeral-test-key').unlink()  # Recovery process has no signer input.
        output = self.worker(self.root, 'none', 'recover-replay')
        self.assertIn(b'"signer_calls": 0', output.stdout)
        self.assertEqual((self.root / 'remote/commit.accepted').read_bytes(), frozen)
        self.assertTrue(all(p.read_bytes() == raw for p, raw in journals.items()))
        op = self.resume()
        self.assertEqual(op.status, 'COMMIT_PUBLICATION_ACKNOWLEDGED')
        self.assertEqual(sum(json.loads(p.read_bytes())['event'] == 'SIGNED' for p in op._path.glob('journal-*')), 1)

    def test_crash_unknown_durable_boundaries_and_no_automatic_data_retransmit(self):
        stages = {'receipt_crash_unknown_witness_published': False,
                  'receipt_crash_unknown_journal_pending_synced': False,
                  'receipt_crash_unknown_journal_published': True}
        for stage, recoverable in stages.items():
            with self.subTest(stage=stage):
                root = self.root / stage
                self.prepare(root)
                self.worker(root, 'receipt_remote_accepted', 'create')
                self.worker(root, stage, 'recover-only')
                if not recoverable:
                    with self.assertRaises(ProducerConflict):
                        self.resume(root)
                    continue
                op = self.resume(root)
                uploader = AcceptedUploader(self.config, root / 'remote')
                self.assertEqual(op.status, 'RECONCILIATION_REQUIRED')
                self.assertEqual(op.publish(uploader=uploader, signing_key=self.key), 'RECONCILIATION_REQUIRED')
                self.assertFalse(uploader.calls)
                with self.assertRaises(ProducerConflict):
                    op.recover_interrupted_intent()
                op.adopt_reconciliation_evidence(self.evidence(op, root)[0])
                self.assertEqual(op.publish(uploader=uploader, signing_key=self.key), 'COMMIT_PUBLICATION_ACKNOWLEDGED')
                op.close()

    def test_crash_recovery_rechecks_claim_pair_descriptor_and_witness(self):
        self.worker(self.root, 'receipt_remote_accepted', 'create')
        op = self.resume()
        targets = [op._path / 'artifact', op._path / 'receipt', op._path / 'descriptor.json',
                   op._path.parent / (self.receipt().backup_id + '.claim'),
                   sorted(op._path.glob('witness-*'))[-1], sorted(op._path.glob('journal-*'))[-1]]
        for path in targets:
            with self.subTest(path=path.name):
                raw = path.read_bytes()
                path.write_bytes(raw[:-1])
                try:
                    with self.assertRaises(Exception):
                        op.recover_interrupted_intent()
                finally:
                    path.write_bytes(raw)
        self.assertEqual(json.loads(sorted(op._path.glob('journal-*'))[-1].read_bytes())['event'], 'INTENT')
        op.recover_interrupted_intent()
        self.assertEqual(op.status, 'RECONCILIATION_REQUIRED')

    def test_live_process_lock_prevents_crash_recovery(self):
        worker = Path(__file__).with_name('offsite_recovery_test_support.py')
        process = subprocess.Popen([sys.executable, str(worker), str(self.root), REPOSITORY_REVISION,
            'receipt_intent', 'hold'], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        try:
            self.assertEqual(process.stdout.readline().strip(), b'LOCK_HELD')
            operation_path = self.root / 'operations' / self.receipt().backup_id
            before = {p: p.read_bytes() for p in operation_path.iterdir() if p.name != 'lock'}
            # Windows can reject reading the locked byte before lock acquisition;
            # POSIX reaches the explicit busy-lock ProducerConflict instead.
            with self.assertRaises((ProducerConflict, RecoveryContractError)):
                self.resume()
            self.assertEqual({p: p.read_bytes() for p in operation_path.iterdir() if p.name != 'lock'}, before)
            self.assertFalse((self.root / 'remote/receipt.accepted').exists())
        finally:
            process.kill()
            _, error = process.communicate(timeout=30)
        self.assertFalse(error, error.decode(errors='replace'))
        op = self.resume()
        op.recover_interrupted_intent()
        self.assertEqual(op.status, 'RECONCILIATION_REQUIRED')

    def test_transport_and_final_pair_adoption_process_death_boundaries(self):
        stages = {
            'artifact_transport_reconciled_witness_published': ('transport', 'blocked'),
            'artifact_transport_reconciled_journal_published': ('transport', 'adopted'),
            'commit_pair_verified_witness_published': ('pair', 'blocked'),
            'commit_pair_verified_journal_published': ('pair', 'verified'),
            'commit_signed_journal_published': ('pair', 'signed'),
        }
        for stage, (kind, expected) in stages.items():
            with self.subTest(stage=stage):
                root = self.root / stage
                artifact, receipt_path, receipt = self.prepare(root)
                op = ProducerOperation.create(artifact_path=artifact, receipt_path=receipt_path, **self.common(root))
                uploader = AcceptedUploader(self.config, root / 'remote', unknown='artifact')
                self.assertEqual(op.publish(uploader=uploader, signing_key=self.key), 'RESULT_UNKNOWN')
                path, _, _ = self.evidence(op, root)
                if kind == 'pair':
                    op.adopt_reconciliation_evidence(path)
                    self.assertEqual(op.publish(uploader=uploader, signing_key=self.key), 'RECONCILIATION_REQUIRED')
                    path, _, _ = self.evidence(op, root)
                (root / 'evidence.json').write_bytes(path.read_bytes())
                op.close()
                self.worker(root, stage, 'adopt-only' if kind == 'transport' else 'adopt-pair')
                if expected == 'blocked':
                    with self.assertRaises(ProducerConflict):
                        self.resume(root)
                    continue
                op = self.resume(root)
                uploader = AcceptedUploader(self.config, root / 'remote')
                with patch('app.recovery.offsite_producer._sign_for_checked_producer', wraps=_sign_for_checked_producer) as signer:
                    if expected == 'adopted':
                        self.assertEqual(op.publish(uploader=uploader, signing_key=self.key), 'RECONCILIATION_REQUIRED')
                        signer.assert_not_called()
                        self.assertEqual([c[0].rsplit('/', 1)[1] for c in uploader.calls], ['receipt'])
                    else:
                        frozen = op._load()['signed']
                        self.assertEqual(op.publish(uploader=uploader, signing_key=self.key), 'COMMIT_PUBLICATION_ACKNOWLEDGED')
                        self.assertEqual(signer.call_count, 0 if expected == 'signed' else 1)
                        if frozen is not None:
                            self.assertEqual((root / 'remote/commit.accepted').read_bytes(), frozen)
                op.close()

    def test_cli_explicit_recover_intent_needs_no_b2_or_signer_secret(self):
        from cryptography.hazmat.primitives import serialization
        self.worker(self.root, 'receipt_remote_accepted', 'create')
        public = self.root / 'public.pem'
        public.write_bytes(self.key.public_key().public_bytes(
            serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo))
        command = [sys.executable, '-m', 'app.recovery.cli', 'offsite-recover-intent',
            '--operational-root', str(self.root / 'operations'), '--backup-id', self.receipt().backup_id,
            '--deployment', str(self.root / 'deployment.json'), '--trusted-public-key', str(public),
            '--repository-revision', REPOSITORY_REVISION]
        env = {k: v for k, v in os.environ.items() if not k.upper().startswith((
            'HOME_RECOVERY_B2_', 'HOME_RECOVERY_SIGNING_', 'HOME_RECOVERY_SIGNER_'))}
        # Role hygiene applies before the new command can touch the operation.
        mixed = dict(env, HOME_RECOVERY_B2_RESTORE_APPLICATION_KEY='CONTROLLED-RESTORE-SECRET')
        rejected = subprocess.run(command, env=mixed, capture_output=True, timeout=60)
        self.assertEqual(rejected.returncode, 2)
        self.assertEqual(json.loads(rejected.stderr)['error_type'], 'RoleEnvironmentError')
        self.assertNotIn(b'CONTROLLED-RESTORE-SECRET', rejected.stdout + rejected.stderr)
        result = subprocess.run(command, env=env, capture_output=True, timeout=60)
        self.assertEqual(result.returncode, 12, result.stderr.decode(errors='replace'))
        self.assertEqual(json.loads(result.stdout)['operation'], 'crash_unknown_recorded')
        self.assertEqual(json.loads(result.stdout)['status'], 'RECONCILIATION_REQUIRED')
        self.assertFalse((self.root / 'remote/commit.accepted').exists())
        with self.resume() as op:
            self.assertEqual(op._load()['event'], 'CRASH_UNKNOWN')
        print('F02 production CLI: no credentials, explicit CRASH_UNKNOWN, exit 12; mixed restore env rejected', flush=True)

    def test_existing_handle_cannot_relabel_its_own_active_intent(self):
        op = self.create()
        op._append('INTENT', 'artifact', 1)
        with self.assertRaises(ProducerConflict):
            op.recover_interrupted_intent()


if __name__ == '__main__':
    unittest.main()
