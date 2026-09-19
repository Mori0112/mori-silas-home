from __future__ import annotations

import copy
import hashlib
import json
import tempfile
import unittest
import uuid
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

from app.recovery.contracts import canonical_json_bytes
from app.recovery.offsite_crypto import verify_signed_commit
from app.recovery.offsite_discovery import discover
from app.recovery.offsite_http import TransportBoundaryError
from app.recovery.offsite_readback import ReadbackError, ScanLimits
from app.recovery.offsite_reconciliation import ReconciliationScope, ReconciliationEvidence, reconcile
from app.recovery.offsite_transport import VersionCursor, VersionPage
from offsite_verifier_test_support import fixture, populated, MemoryRestore, descriptor, sign_record
from recovery_test_support import REPOSITORY_REVISION


class ReconciliationTests(unittest.TestCase):
    def setUp(self):
        self.key, self.trusted, self.config, self.record, self.artifact, self.receipt, self.signed = fixture()
        self.client = populated(self.config, self.record, self.artifact, self.receipt, self.signed)
        self.raw, self.operation_id, self.operation_digest = descriptor(self.record)
        self.scope = self.make_scope()
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)

    def make_scope(self, **kwargs):
        common = dict(local_operation_id=self.operation_id, local_operation_digest=self.operation_digest,
                      deployment=self.config, trusted_public_key=self.trusted)
        common.update(kwargs)
        return ReconciliationScope.from_descriptor(self.raw, **common)

    def reconcile(self, **kwargs):
        return reconcile(**(dict(scope=self.scope, transport=self.client, deployment=self.config,
            trusted_public_key=self.trusted, requested_revision=REPOSITORY_REVISION) | kwargs))

    def test_complete_requires_both_independent_exact_downloads_and_pair(self):
        result = self.reconcile()
        evidence = result.evidence.as_value()
        self.assertEqual((evidence['completion_status'], evidence['result']), ('complete', 'verified_selected_pair'))
        self.assertEqual(result.frozen_commit_status, 'not_requested')
        self.assertEqual([c[1] for c in self.client.calls if c[0] == 'download'], ['artifact-id', 'receipt-id'])
        for phase in ('artifact', 'receipt'):
            selected = evidence[phase]['selected_version']
            expected = getattr(self.record, phase)
            self.assertEqual(selected['actual_sha256'], expected.sha256)
            self.assertEqual(selected['actual_size_bytes'], expected.size_bytes)
            self.assertEqual(selected['bucket_id'], self.config.bucket_id)
        self.assertEqual(result.evidence.validate_scope(self.scope), result.evidence)

    def test_lexical_equal_versions_chosen_before_signing_independent_of_list_order(self):
        self.client.add('a-artifact', self.record.artifact.object_name, self.artifact)
        self.client.add('z-artifact', self.record.artifact.object_name, self.artifact)
        self.client.add('a-receipt', self.record.receipt.object_name, self.receipt)
        first = self.reconcile().evidence
        self.client.rows.reverse()
        second = self.reconcile().evidence
        self.assertEqual(first, second)
        self.assertEqual(first.as_value()['artifact']['selected_version']['file_id'], 'a-artifact')
        self.assertEqual(first.as_value()['receipt']['selected_version']['file_id'], 'a-receipt')

    def test_frozen_ack_id_cannot_be_reselected_even_if_lexically_later(self):
        self.client.add('a-artifact', self.record.artifact.object_name, self.artifact)
        scope = self.make_scope(frozen_artifact_id='artifact-id')
        result = self.reconcile(scope=scope).evidence.as_value()
        self.assertEqual(result['artifact']['selected_version']['file_id'], 'artifact-id')
        missing = self.make_scope(frozen_artifact_id='missing-id')
        result = self.reconcile(scope=missing).evidence.as_value()
        self.assertEqual(result['result'], 'conflict')
        self.assertIsNone(result['artifact']['selected_version'])

    def test_existing_frozen_signature_preserves_data_ids_and_matches_exact_commit_bytes(self):
        scope = self.make_scope(frozen_signed_bytes=self.signed)
        self.client.add('a-artifact', self.record.artifact.object_name, self.artifact)
        self.client.add('commit-a', self.record.commit_object_name, self.signed)
        result = self.reconcile(scope=scope)
        self.assertEqual(result.frozen_commit_status, 'frozen_bytes_found')
        self.assertEqual(result.frozen_commit_file_id, 'commit-a')
        self.assertEqual(result.evidence.as_value()['artifact']['selected_version']['file_id'], 'artifact-id')
        with self.assertRaises(ReadbackError):
            self.make_scope(frozen_signed_bytes=self.signed, frozen_artifact_id='a-artifact')

    def test_commit_unknown_invalid_bytes_not_promoted_or_resigned(self):
        scope = self.make_scope(frozen_signed_bytes=self.signed)
        self.client.body_change = lambda file_id, raw: b'x' * len(raw) if file_id == 'commit-z' else raw
        with patch('app.recovery.offsite_crypto._sign_for_checked_producer', side_effect=AssertionError('signer reached')) as sign:
            result = self.reconcile(scope=scope)
        sign.assert_not_called()
        self.assertEqual(result.frozen_commit_status, 'not_observed')
        self.assertIsNone(result.frozen_commit_file_id)
        self.assertEqual(result.evidence.as_value()['result'], 'verified_selected_pair')

    def add_trusted_conflict(self, artifact_id='artifact-aa'):
        value = self.record.as_value()
        value['artifact']['file_id'] = artifact_id
        signed = sign_record(value, self.key)
        frozen = verify_signed_commit(self.signed, trusted_public_key=self.trusted)
        other = verify_signed_commit(signed, trusted_public_key=self.trusted)
        self.assertEqual(other.commit.record.backup_id, frozen.commit.record.backup_id)
        self.assertNotEqual(other.record_digest, frozen.record_digest)
        self.client.add(artifact_id, self.record.artifact.object_name, self.artifact)
        self.client.add('conflicting-commit', self.record.commit_object_name, signed)
        return signed

    def assert_trusted_conflict(self, artifact_id):
        signed = self.add_trusted_conflict(artifact_id)
        self.assertLessEqual(len(signed), 16_384)
        self.assertEqual(len(signed) == len(self.signed), artifact_id == 'artifact-aa')
        scope = self.make_scope(frozen_signed_bytes=self.signed)
        for reverse in (False, True):
            if reverse:
                self.client.rows.reverse()
            self.client.calls.clear()
            found = discover(transport=self.client, deployment=self.config,
                trusted_public_key=self.trusted, requested_revision=REPOSITORY_REVISION)
            self.assertEqual(found.conflicts, (self.record.backup_id,))
            from app.recovery.offsite_producer import ProducerOperation
            from app.recovery.offsite_transport import B2Uploader
            with patch.object(ProducerOperation, 'create', side_effect=AssertionError('producer')) as create, \
                 patch.object(ProducerOperation, 'resume', side_effect=AssertionError('journal')) as resume, \
                 patch.object(B2Uploader, 'upload_file', side_effect=AssertionError('uploader')) as upload, \
                 patch('app.recovery.offsite_crypto._sign_for_checked_producer', side_effect=AssertionError('signer')) as sign:
                result = self.reconcile(scope=scope)
            for call in (create, resume, upload, sign):
                call.assert_not_called()
            evidence = result.evidence.as_value()
            self.assertEqual((evidence['completion_status'], evidence['result']), ('complete', 'conflict'))
            self.assertEqual(result.frozen_commit_status, 'conflict')
            self.assertEqual(result.frozen_commit_file_id, 'commit-z')
            self.assertEqual(result.rejected_candidates, 0)
            self.assertIsNone(evidence['artifact']['selected_version'])
            self.assertIsNone(evidence['receipt']['selected_version'])
            self.assertEqual(scope.frozen_signed_bytes, self.signed)
            self.assertEqual((scope.frozen_artifact_id, scope.frozen_receipt_id), ('artifact-id', 'receipt-id'))
            print('I4-H01 TRUSTED CONFLICT:', len(self.signed), len(signed),
                  'reversed=' + str(reverse), evidence['completion_status'], evidence['result'],
                  result.frozen_commit_status, 'producer/uploader/signer calls=0', flush=True)

    def test_frozen_signature_equal_length_trusted_conflict(self):
        self.assert_trusted_conflict('artifact-aa')

    def test_frozen_signature_different_length_trusted_conflict(self):
        self.assert_trusted_conflict('artifact-longer-conflicting-id')

    def test_frozen_signature_conflict_without_original_remote_commit(self):
        self.add_trusted_conflict()
        self.client.rows = [v for v in self.client.rows if v.file_id != 'commit-z']
        result = self.reconcile(scope=self.make_scope(frozen_signed_bytes=self.signed))
        self.assertEqual(result.evidence.as_value()['result'], 'conflict')
        self.assertEqual(result.frozen_commit_status, 'conflict')
        self.assertIsNone(result.frozen_commit_file_id)

    def test_frozen_signature_replica_bad_signature_and_foreign_domain_are_not_conflicts(self):
        scope = self.make_scope(frozen_signed_bytes=self.signed)
        other_key = fixture()[0]
        wrong_signature = sign_record(self.record.as_value(), other_key)
        foreign = sign_record(self.record.as_value() | {'bucket_id': 'foreign-bucket'}, self.key)
        verify_signed_commit(foreign, trusted_public_key=self.trusted)
        another_backup = self.record.as_value()
        backup = str(uuid.uuid4())
        another_backup['backup_id'] = backup
        for phase in ('artifact', 'receipt'):
            another_backup[phase]['object_name'] = self.config.prefix + backup + '/' + phase
        another_backup['commit_object_name'] = self.config.prefix + backup + '/commit'
        different_uuid = sign_record(another_backup, self.key)
        verify_signed_commit(different_uuid, trusted_public_key=self.trusted)
        cases = [('replica-a', self.signed, 0), ('bad-signature', wrong_signature, 1),
                 ('unsigned-garbage', b'x' * len(self.signed), 1),
                 ('foreign-domain', foreign, 1), ('misnamed-uuid', different_uuid, 1)]
        for name, raw, rejected in cases:
            with self.subTest(name=name):
                client = populated(self.config, self.record, self.artifact, self.receipt, self.signed)
                client.add(name, self.record.commit_object_name, raw)
                result = self.reconcile(scope=scope, transport=client)
                evidence = result.evidence.as_value()
                self.assertEqual((evidence['completion_status'], evidence['result']), ('complete', 'verified_selected_pair'))
                self.assertEqual(result.frozen_commit_status, 'frozen_bytes_found')
                self.assertEqual(result.rejected_candidates, rejected)
                self.assertEqual(evidence['artifact']['selected_version']['file_id'], 'artifact-id')
                self.assertEqual(evidence['receipt']['selected_version']['file_id'], 'receipt-id')

    def test_trusted_conflict_followed_by_incomplete_scan_never_becomes_success(self):
        self.add_trusted_conflict()
        self.client.rows.reverse()  # Conflict first; original remains later.
        scope = self.make_scope(frozen_signed_bytes=self.signed)
        for limits in (ScanLimits(max_pages=1), ScanLimits(max_versions=1)):
            with self.subTest(limits=limits):
                result = self.reconcile(scope=scope, limits=limits)
                evidence = result.evidence.as_value()
                self.assertEqual((evidence['completion_status'], evidence['result']), ('incomplete', 'incomplete'))
                self.assertEqual(result.frozen_commit_status, 'conflict')
                self.assertIsNone(evidence['artifact']['selected_version'])
        page = VersionPage((self.client.rows[0],), VersionCursor(self.record.commit_object_name, 'next'))
        def interrupted(cursor):
            if cursor is not None:
                raise TransportBoundaryError('interrupted after observed conflict')
            return page
        self.client.page_override = interrupted
        result = self.reconcile(scope=scope)
        self.assertEqual(result.evidence.as_value()['completion_status'], 'incomplete')
        self.assertEqual(result.frozen_commit_status, 'conflict')

    def test_frozen_commit_scan_size_download_and_partial_read_limits(self):
        signed = self.add_trusted_conflict('artifact-longer-conflicting-id')
        scope = self.make_scope(frozen_signed_bytes=self.signed)
        for limits in (ScanLimits(max_commit_bytes=len(self.signed)), ScanLimits(max_download_bytes=len(self.signed))):
            with self.subTest(limits=limits):
                result = self.reconcile(scope=scope, limits=limits)
                self.assertEqual(result.evidence.as_value()['result'], 'incomplete')
        self.client.body_change = lambda file_id, raw: raw[:-1] if file_id == 'conflicting-commit' else raw
        result = self.reconcile(scope=scope)
        self.assertEqual(result.evidence.as_value()['result'], 'incomplete')
        client = populated(self.config, self.record, self.artifact, self.receipt, self.signed)
        client.add('oversize', self.record.commit_object_name, signed, listed_size=16_385)
        result = self.reconcile(scope=scope, transport=client)
        self.assertEqual(result.evidence.as_value()['result'], 'verified_selected_pair')
        self.assertEqual(result.rejected_candidates, 1)
        self.assertNotIn(('get', 'oversize', self.record.commit_object_name), client.calls)

    def test_wrong_operation_uuid_digest_and_descriptor_extra_keys_rejected(self):
        for kwargs in ({'local_operation_id': str(uuid.uuid4())}, {'local_operation_digest': '0' * 64}):
            with self.subTest(kwargs=kwargs), self.assertRaises(ReadbackError):
                self.make_scope(**kwargs)
        value = json.loads(self.raw)
        value['extra'] = 'not frozen'
        raw = canonical_json_bytes(value)
        with self.assertRaises(ValueError):
            ReconciliationScope.from_descriptor(raw, local_operation_id=self.operation_id,
                local_operation_digest=hashlib.sha256(b'home-offsite-local-operation-v1\n' + raw).hexdigest(),
                deployment=self.config, trusted_public_key=self.trusted)

    def test_signature_with_other_expected_pair_or_deployment_rejected(self):
        from offsite_verifier_test_support import sign_record
        value = self.record.as_value()
        value['artifact']['sha256'] = '0' * 64
        with self.assertRaises(ReadbackError):
            self.make_scope(frozen_signed_bytes=sign_record(value, self.key))
        with self.assertRaises(ReadbackError):
            self.make_scope(deployment=replace(self.config, bucket_id='foreign'))

    def test_conflicting_remote_bytes_ignored_and_reported(self):
        self.client.add('bad-artifact', self.record.artifact.object_name, b'x' * len(self.artifact))
        self.client.add('bad-size', self.record.receipt.object_name, b'bad')
        result = self.reconcile()
        self.assertEqual(result.evidence.as_value()['result'], 'verified_selected_pair')
        self.assertEqual(result.rejected_candidates, 2)

    def test_invalid_receipt_binding_prevents_selected_pair(self):
        from app.recovery.contracts import RecoveryReceipt
        invalid = replace(RecoveryReceipt.parse(self.receipt), backup_id=str(uuid.uuid4())).to_bytes()
        value = json.loads(self.raw)
        value['receipt']['size_bytes'] = len(invalid)
        value['receipt']['sha256'] = hashlib.sha256(invalid).hexdigest()
        self.raw = canonical_json_bytes(value)
        self.operation_digest = hashlib.sha256(b'home-offsite-local-operation-v1\n' + self.raw).hexdigest()
        self.scope = self.make_scope()
        self.client.objects['receipt-id'] = (replace(self.client.objects['receipt-id'][0], size_bytes=len(invalid)), invalid)
        self.client.rows = [self.client.objects[v.file_id][0] for v in self.client.rows]
        result = self.reconcile()
        self.assertEqual(result.evidence.as_value()['result'], 'no_match')
        self.assertEqual(result.rejected_candidates, 1)

    def test_short_or_interrupted_downloads_stay_incomplete(self):
        self.client.body_change = lambda file_id, raw: raw[:-1] if file_id == 'artifact-id' else raw
        result = self.reconcile().evidence.as_value()
        self.assertEqual((result['completion_status'], result['result']), ('incomplete', 'incomplete'))
        self.assertIsNone(result['artifact']['selected_version'])
        with patch.object(self.client, 'download_version', side_effect=TransportBoundaryError('network interruption')):
            self.assertEqual(self.reconcile().evidence.as_value()['completion_status'], 'incomplete')

    def test_reconciliation_budget_exhaustion_cannot_return_complete_pair(self):
        for limits in (ScanLimits(max_versions=2), ScanLimits(max_pages=1), ScanLimits(max_download_bytes=1)):
            with self.subTest(limits=limits):
                result = self.reconcile(limits=limits)
                self.assertEqual(result.evidence.as_value()['result'], 'incomplete')
                self.assertIsNotNone(result.stop_reason)

    def test_complete_downloads_but_unfinished_enumeration_remain_incomplete(self):
        self.client.rows = self.client.rows[1:]
        self.client.add('later', self.record.commit_object_name, b'bad')
        result = self.reconcile(limits=ScanLimits(max_versions=2))
        self.assertEqual(result.evidence.as_value()['result'], 'incomplete')
        self.assertEqual(len([c for c in self.client.calls if c[0] == 'download']), 2)

    def test_single_member_observation_survives_complete_no_match_with_deterministic_id(self):
        client = MemoryRestore(self.config)
        client.add('z-artifact', self.record.artifact.object_name, self.artifact)
        client.add('a-artifact', self.record.artifact.object_name, self.artifact)
        for reverse in (False, True):
            if reverse:
                client.rows.reverse()
            evidence = self.reconcile(transport=client).evidence
            value = evidence.as_value()
            self.assertEqual((value['completion_status'], value['result']), ('complete', 'no_match'))
            self.assertEqual(value['artifact']['selected_version']['file_id'], 'a-artifact')
            self.assertIsNone(value['receipt']['selected_version'])
            self.assertEqual(ReconciliationEvidence.parse(evidence.raw), evidence)
        unfinished = self.reconcile(transport=client, limits=ScanLimits(max_versions=1)).evidence.as_value()
        self.assertEqual(unfinished['result'], 'incomplete')
        self.assertIsNone(unfinished['artifact']['selected_version'])

    def test_empty_query_is_scoped_no_match_not_definite_absence(self):
        client = MemoryRestore(self.config)
        first = self.reconcile(transport=client)
        self.assertEqual(first.evidence.as_value()['result'], 'no_match')
        self.assertEqual(first.frozen_commit_status, 'not_requested')
        client.add('late-artifact', self.record.artifact.object_name, self.artifact)
        client.add('late-receipt', self.record.receipt.object_name, self.receipt)
        self.assertEqual(self.reconcile(transport=client).evidence.as_value()['result'], 'verified_selected_pair')

    def test_long_cursor_cycle_is_incomplete_for_exact_name_scope(self):
        cursors = iter(('first', 'second', 'first'))
        self.client.page_override = lambda cursor: VersionPage((), VersionCursor(self.record.artifact.object_name, next(cursors)))
        self.assertEqual(self.reconcile().evidence.as_value()['result'], 'incomplete')

    def test_evidence_exact_frozen_fields_and_canonical_roundtrip(self):
        evidence = self.reconcile().evidence
        value = evidence.as_value()
        self.assertEqual(set(value), {'contract_version', 'offsite_contract_version', 'backup_id',
            'local_operation_id', 'local_operation_digest', 'provider', 'realm', 'account_id',
            'bucket_id', 'bucket_name', 'prefix', 'artifact', 'receipt', 'completion_status', 'result'})
        self.assertEqual(ReconciliationEvidence.parse(evidence.to_bytes()), evidence)
        path = self.root / 'evidence.json'
        evidence.write_file(path)
        self.assertEqual(ReconciliationEvidence.read_file(path), evidence)
        self.assertEqual(path.read_bytes(), canonical_json_bytes(value))

    def test_evidence_wrong_operation_digest_expected_binding_and_frozen_ids(self):
        value = self.reconcile().evidence.as_value()
        for field, changed in (('backup_id', str(uuid.uuid4())), ('local_operation_id', str(uuid.uuid4())),
                               ('local_operation_digest', '0' * 64), ('bucket_name', 'foreign-bucket')):
            other = copy.deepcopy(value)
            other[field] = changed
            with self.subTest(field=field), self.assertRaises(ValueError):
                ReconciliationEvidence.parse(canonical_json_bytes(other)).validate_scope(self.scope)
        other = copy.deepcopy(value)
        other['artifact']['expected_sha256'] = other['artifact']['selected_version']['actual_sha256'] = '0' * 64
        with self.assertRaises(ReadbackError):
            ReconciliationEvidence.parse(canonical_json_bytes(other)).validate_scope(self.scope)
        with self.assertRaises(ReadbackError):
            ReconciliationEvidence.parse(canonical_json_bytes(value)).validate_scope(self.make_scope(frozen_artifact_id='different'))

    def test_evidence_rejects_unknown_duplicate_noncanonical_and_oversize(self):
        evidence = self.reconcile().evidence
        value = evidence.as_value()
        for raw in (b' ' + evidence.raw, evidence.raw + b'\n', b'\xef\xbb\xbf' + evidence.raw,
                    b'x' * 16385, b'{"a":1,"a":1}', canonical_json_bytes(value | {'extra': None}),
                    b'[' * 1000 + b']' * 1000):
            with self.subTest(length=len(raw)), self.assertRaises((ValueError, RecursionError)):
                ReconciliationEvidence.parse(raw)
        path = self.root / 'oversize'
        path.write_bytes(b'x' * 16385)
        with self.assertRaises(ValueError):
            ReconciliationEvidence.read_file(path)

    def test_evidence_nested_unknown_keys_types_depth_and_observation_mismatches(self):
        value = self.reconcile().evidence.as_value()
        mutations = (
            lambda v: v['artifact'].update(extra=None),
            lambda v: v['artifact'].update(expected_size_bytes=True),
            lambda v: v['artifact'].update(expected_size_bytes=1.5),
            lambda v: v['artifact'].update(expected_sha256='A' * 64),
            lambda v: v['artifact']['selected_version'].update(bucket_id='other'),
            lambda v: v['artifact']['selected_version'].update(action='hide'),
            lambda v: v['artifact']['selected_version'].update(actual_size_bytes=1),
            lambda v: v['artifact']['selected_version'].update(file_id='x' * 257),
            lambda v: v['artifact']['selected_version'].update(actual_sha256='0' * 64),
            lambda v: v['artifact']['selected_version'].update(extra={'nested': {}}),
            lambda v: v.update(completion_status='incomplete'),
            lambda v: v['artifact'].update(selected_version=None),
            lambda v: v.update(result='signed'),
            lambda v: v.update(provider='other'),
        )
        for mutate in mutations:
            other = copy.deepcopy(value)
            mutate(other)
            with self.subTest(other=other), self.assertRaises(ValueError):
                ReconciliationEvidence.parse(canonical_json_bytes(other))

    def test_evidence_atomic_publish_no_overwrite_and_local_failures(self):
        evidence = self.reconcile().evidence
        target = self.root / 'evidence.json'
        target.write_bytes(b'foreign')
        with self.assertRaises(FileExistsError):
            evidence.write_file(target)
        self.assertEqual(target.read_bytes(), b'foreign')
        target = self.root / 'new.json'
        with patch('app.recovery.offsite_readback.os.fsync', side_effect=OSError('injected disk failure')):
            with self.assertRaises(OSError):
                evidence.write_file(target)
        self.assertFalse(target.exists())
        def observer(stage):
            if stage == 'evidence_staged':
                target.write_bytes(b'concurrent foreign file')
        with self.assertRaises(FileExistsError):
            evidence.write_file(target, _stage_observer=observer)
        self.assertEqual(target.read_bytes(), b'concurrent foreign file')

    def test_reconciliation_never_calls_producer_uploader_or_signer(self):
        from app.recovery.offsite_producer import ProducerOperation
        from app.recovery.offsite_transport import B2Uploader
        with patch.object(ProducerOperation, 'create', side_effect=AssertionError('producer')) as create, \
             patch.object(ProducerOperation, 'resume', side_effect=AssertionError('journal')) as resume, \
             patch.object(B2Uploader, 'upload_file', side_effect=AssertionError('upload')) as upload, \
             patch('app.recovery.offsite_crypto._sign_for_checked_producer', side_effect=AssertionError('sign')) as sign:
            result = self.reconcile(scope=self.make_scope(frozen_signed_bytes=self.signed))
        self.assertEqual(result.evidence.as_value()['result'], 'verified_selected_pair')
        for call in (create, resume, upload, sign):
            call.assert_not_called()
