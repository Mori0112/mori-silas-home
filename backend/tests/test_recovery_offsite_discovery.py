from __future__ import annotations

import base64
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

from app.recovery.contracts import RecoveryReceipt, canonical_json_bytes
from app.recovery.offsite_discovery import discover, download_selected
from app.recovery.offsite_http import TransportBoundaryError
from app.recovery.offsite_readback import ReadbackError, ScanIncomplete, ScanLimits, ScanBudget, DAY_MS, versions
from app.recovery.offsite_transport import RetentionObservation, VersionPage, VersionCursor
from app.recovery.service import RecoveryCleanupError, _stage_name
from offsite_verifier_test_support import fixture, sign_record, populated, MemoryRestore, NOW, write_remote_fixture
from recovery_test_support import REPOSITORY_REVISION


class DiscoveryTests(unittest.TestCase):
    def setUp(self):
        self.key, self.trusted, self.config, self.record, self.artifact, self.receipt, self.signed = fixture()
        self.client = populated(self.config, self.record, self.artifact, self.receipt, self.signed)
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)

    def common(self):
        return dict(transport=self.client, deployment=self.config, trusted_public_key=self.trusted,
                    requested_revision=REPOSITORY_REVISION)

    def discover(self, **kwargs):
        return discover(**(self.common() | kwargs))

    def selected(self, result=None):
        result = result or self.discover()
        return result.select(backup_id=self.record.backup_id, record_digest=self.record.record_digest)

    def retrieve(self, selection=None, **kwargs):
        selection = selection or self.selected()
        return download_selected(**(self.common() | dict(selection=selection, artifact_path=self.root / 'out.age',
            receipt_path=self.root / 'out.receipt', _wall_clock_ms=lambda: NOW) | kwargs))

    def test_pagination_hide_start_bad_signature_then_old_valid_commit(self):
        original = list(self.client.rows)
        self.client.rows = []
        self.client.add('hide', self.record.commit_object_name, b'', action='hide')
        self.client.add('start', self.record.commit_object_name, b'', action='start')
        value = json.loads(self.signed)
        value['signature_b64'] = base64.b64encode(bytes(64)).decode()
        self.client.add('bad-new', self.record.commit_object_name, canonical_json_bytes(value))
        self.client.rows.extend(original)
        found = self.discover()
        self.assertEqual(found.completion_status, 'complete')
        self.assertEqual(len(found.candidates), 1)
        cursors = [call[1] for call in self.client.calls if call[0] == 'list']
        self.assertGreater(len(cursors), 1)
        self.assertEqual(cursors[1], VersionCursor(self.record.commit_object_name, 'bad-new'))
        self.assertNotIn('hide', [c[1] for c in self.client.calls if c[0] == 'download'])
        result = self.retrieve(self.selected(found))
        self.assertEqual(result.content_status, 'OFFSITE_COMMITTED_VERIFIED')
        self.assertEqual((self.root / 'out.age').read_bytes(), self.artifact)
        self.assertEqual((self.root / 'out.receipt').read_bytes(), self.receipt)

    def test_replicas_collapse_and_lexical_commit_id_selected(self):
        self.client.add('commit-a', self.record.commit_object_name, self.signed)
        found = self.discover()
        self.assertEqual(len(found.candidates), 1)
        self.assertEqual(found.candidates[0].commit_file_ids, ('commit-a', 'commit-z'))
        self.assertEqual(self.retrieve(self.selected(found)).commit_file_id, 'commit-a')

    def test_valid_signed_conflict_forbids_even_explicit_digest_selection(self):
        value = self.record.as_value()
        value['artifact']['file_id'] = 'another-valid-record-id'
        self.client.add('conflict', self.record.commit_object_name, sign_record(value, self.key))
        found = self.discover()
        self.assertEqual(found.conflicts, (self.record.backup_id,))
        self.assertEqual(len(found.candidates), 2)
        with self.assertRaises(ReadbackError):
            self.selected(found)

    def test_order_is_signed_time_descending_then_uuid_and_digest(self):
        import uuid
        for timestamp in (1234, 2000, 1000):
            value = self.record.as_value()
            value['backup_id'] = backup = str(uuid.uuid4())
            value['backup_created_at_ms'] = timestamp
            value['commit_object_name'] = name = self.config.prefix + backup + '/commit'
            for phase in ('artifact', 'receipt'):
                value[phase]['object_name'] = self.config.prefix + backup + '/' + phase
            self.client.add(backup, name, sign_record(value, self.key))
        found = self.discover()
        order = [(-c.backup_created_at_ms, c.backup_id, c.record_digest) for c in found.candidates]
        self.assertEqual(order, sorted(order))

    def test_wrong_trust_key_and_configuration_rejected(self):
        other_key, other_trusted, *_ = fixture()
        with self.assertRaises(ReadbackError):
            self.discover(trusted_public_key=other_trusted)
        value = json.loads(self.signed)
        value['signature_b64'] = base64.b64encode(other_key.sign(b'wrong')).decode()
        self.client.objects['commit-z'] = (self.client.rows[0], canonical_json_bytes(value))
        self.assertFalse(self.discover().candidates)
        with self.assertRaises(ReadbackError):
            self.discover(deployment=replace(self.config, account_id='foreign'))

    def test_signature_valid_foreign_deployment_is_not_candidate(self):
        for field, value in (('account_id', 'foreign'), ('bucket_id', 'foreign'), ('bucket_name', 'foreign-bucket')):
            with self.subTest(field=field):
                record = self.record.as_value()
                record[field] = value
                client = MemoryRestore(self.config)
                client.add('foreign', self.record.commit_object_name, sign_record(record, self.key))
                found = self.discover(transport=client)
                self.assertEqual(found.completion_status, 'complete')
                self.assertFalse(found.candidates)

    def test_authenticated_unsupported_record_reported_separately(self):
        value = self.record.as_value()
        value['contract_version'] = 'unsupported-record-v2'
        self.client.add('unsupported', self.record.commit_object_name, sign_record(value, self.key))
        found = self.discover()
        self.assertEqual(dict(found.rejected)['authenticated_unsupported_record'], 1)
        self.assertEqual(len(found.candidates), 1)

    def test_invalid_name_action_and_declared_size_skipped_without_download(self):
        for identifier, name, action, size in (
            ('name', self.config.prefix + 'bad/commit', 'upload', 1),
            ('large', self.record.commit_object_name, 'upload', 16385),
            ('negative', self.record.commit_object_name, 'upload', -1),
            ('bool', self.record.commit_object_name, 'upload', True),
            ('folder', self.record.commit_object_name, 'folder', 0),
            ('unknown', self.record.commit_object_name, 'other', 0),
        ):
            self.client.add(identifier, name, b'', action=action, listed_size=size)
        found = self.discover()
        self.assertEqual(len(found.candidates), 1)
        self.assertEqual([c[1] for c in self.client.calls if c[0] == 'download'], ['commit-z'])

    def test_version_page_and_commit_download_limits_are_incomplete(self):
        for limits, reason in (
            (ScanLimits(max_versions=1), 'version_budget'),
            (ScanLimits(max_pages=1), 'page_budget'),
            (ScanLimits(max_commit_bytes=len(self.signed) - 1), 'commit_byte_budget'),
            (ScanLimits(max_download_bytes=len(self.signed) - 1), 'download_byte_budget'),
        ):
            with self.subTest(reason=reason):
                found = self.discover(limits=limits)
                self.assertEqual(found.completion_status, 'incomplete')
                self.assertEqual(found.stop_reason, reason)

    def test_accumulated_download_budget_counts_bad_commits(self):
        self.client.rows = []
        self.client.add('bad', self.record.commit_object_name, b'x' * len(self.signed))
        self.client.add('valid', self.record.commit_object_name, self.signed)
        found = self.discover(limits=ScanLimits(max_commit_bytes=len(self.signed)))
        self.assertEqual(found.completion_status, 'incomplete')
        self.assertEqual(found.commit_bytes_downloaded, len(self.signed))
        self.assertFalse(found.candidates)

    def test_starvation_before_old_valid_commit_each_scan_ceiling(self):
        self.client.rows = []
        self.client.page_size = 1
        self.client.add('newer-forged', self.record.commit_object_name, b'x' * len(self.signed))
        self.client.add('old-valid', self.record.commit_object_name, self.signed)
        for limits in (ScanLimits(max_versions=1), ScanLimits(max_pages=1),
                       ScanLimits(max_commit_bytes=len(self.signed))):
            with self.subTest(limits=limits):
                found = self.discover(limits=limits)
                self.assertEqual(found.completion_status, 'incomplete')
                self.assertFalse(found.candidates)
        ticks = iter(range(10000))
        def timed(limits):
            return ScanBudget(limits, clock=lambda: next(ticks))
        with patch('app.recovery.offsite_discovery.ScanBudget', side_effect=timed):
            found = self.discover(limits=ScanLimits(max_seconds=6))
        self.assertEqual(found.stop_reason, 'time_budget')
        self.assertFalse(found.candidates)

    def test_signed_artifact_and_receipt_upper_bounds_rejected_before_data_read(self):
        from app.recovery.contracts import MAX_ENCRYPTED_ARTIFACT_BYTES, MAX_RECOVERY_RECEIPT_BYTES
        for phase, maximum in (('artifact', MAX_ENCRYPTED_ARTIFACT_BYTES), ('receipt', MAX_RECOVERY_RECEIPT_BYTES)):
            with self.subTest(phase=phase):
                value = self.record.as_value()
                value[phase]['size_bytes'] = maximum + 1
                client = MemoryRestore(self.config)
                client.add('oversize-signed', self.record.commit_object_name, sign_record(value, self.key))
                found = self.discover(transport=client)
                self.assertFalse(found.candidates)
                self.assertEqual([c[1] for c in client.calls if c[0] == 'download'], ['oversize-signed'])

    def test_finite_budgets_reject_zero_bool_and_above_contract(self):
        for kwargs in ({'max_versions': 0}, {'max_versions': True}, {'max_versions': 100001},
                       {'max_commit_bytes': 128 * 1024 * 1024 + 1}, {'max_pages': -1},
                       {'max_seconds': float('inf')}, {'max_download_bytes': 1 << 63}):
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                ScanLimits(**kwargs)

    def test_time_budget_checked_after_provider_page(self):
        ticks = iter((0, 0, 2))
        budget = ScanBudget(ScanLimits(max_seconds=1), clock=lambda: next(ticks))
        with self.assertRaisesRegex(ScanIncomplete, 'time_budget'):
            list(versions(self.client, budget))

    def test_repeated_and_long_cycle_cursors_are_incomplete(self):
        first = VersionCursor(self.record.commit_object_name, 'A')
        second = VersionCursor(self.record.commit_object_name, 'B')
        for cycle in ((first, first), (first, second, first)):
            with self.subTest(cycle=cycle):
                values = iter(cycle)
                self.client.page_override = lambda cursor: VersionPage((), next(values))
                found = self.discover()
                self.assertEqual(found.stop_reason, 'repeated_cursor')
                self.assertEqual(found.completion_status, 'incomplete')

    def test_oversized_page_and_empty_page_budget(self):
        self.client.page_override = lambda cursor: VersionPage(tuple([self.client.rows[0]] * 101), None)
        self.assertEqual(self.discover().stop_reason, 'invalid_page')
        values = iter(range(10))
        self.client.page_override = lambda cursor: VersionPage((), VersionCursor(self.record.commit_object_name, str(next(values))))
        self.assertEqual(self.discover(limits=ScanLimits(max_pages=2)).stop_reason, 'page_budget')

    def test_network_failure_and_cancel_are_incomplete(self):
        import asyncio
        for error in (TransportBoundaryError('test'), OSError('test'), KeyboardInterrupt(), asyncio.CancelledError()):
            with self.subTest(error=type(error)):
                self.client.failure = error
                found = self.discover()
                self.assertEqual(found.completion_status, 'incomplete')
                self.assertEqual(found.stop_reason, 'provider_or_interruption')

    def test_explicit_selection_preserves_incomplete_scan(self):
        found = self.discover(limits=ScanLimits(max_versions=1))
        result = self.retrieve(self.selected(found))
        self.assertEqual(result.discovery_completion_status, 'incomplete')
        with self.assertRaises(ReadbackError):
            found.select(backup_id=self.record.backup_id, record_digest='0' * 64)

    def test_exact_id_metadata_mismatch_has_no_fallback(self):
        selected = self.selected()
        for changes in ({'file_id': 'same-name-other-id'}, {'object_name': self.record.receipt.object_name},
                        {'action': 'hide'}, {'size_bytes': len(self.artifact) + 1}):
            with self.subTest(changes=changes):
                self.client.metadata_change = lambda v: replace(v, **changes) if v.file_id == self.record.artifact.file_id else v
                with self.assertRaises(ReadbackError):
                    self.retrieve(selected)
                self.assertFalse((self.root / 'out.receipt').exists())

    def test_actual_hash_length_and_download_report_mismatch(self):
        selected = self.selected()
        for body in (self.artifact[:-1], self.artifact + b'x', b'x' * len(self.artifact)):
            with self.subTest(length=len(body)):
                self.client.body_change = lambda file_id, raw: body if file_id == self.record.artifact.file_id else raw
                with self.assertRaises((ReadbackError, ScanIncomplete)):
                    self.retrieve(selected)
                self.assertFalse((self.root / 'out.age').exists())
        self.client.body_change = lambda file_id, raw: raw
        self.client.observation_change = lambda obs: replace(obs, actual_sha256='0' * 64)
        with self.assertRaises(ReadbackError):
            self.retrieve(selected)

    def test_selected_commit_exact_bytes_must_still_exist(self):
        selected = self.selected()
        self.client.body_change = lambda file_id, raw: b'x' * len(raw) if file_id == 'commit-z' else raw
        with self.assertRaises(ReadbackError):
            self.retrieve(selected)
        self.assertFalse((self.root / 'out.age').exists())

    def test_receipt_all_signed_pair_bindings_rejected(self):
        import uuid
        for field, value in (('backup_id', str(uuid.uuid4())), ('created_at_ms', 9999),
                             ('repository_revision', '3' * 40), ('encrypted_sha256', '0' * 64),
                             ('encrypted_size_bytes', len(self.artifact) + 1)):
            with self.subTest(field=field):
                changed = replace(RecoveryReceipt.parse(self.receipt), **{field: value}).to_bytes()
                record = self.record.as_value()
                record['receipt']['size_bytes'] = len(changed)
                record['receipt']['sha256'] = hashlib.sha256(changed).hexdigest()
                signed = sign_record(record, self.key)
                from app.recovery.offsite_contracts import OffsiteCommitRecord
                new_record = OffsiteCommitRecord.from_value(record)
                self.client = populated(self.config, new_record, self.artifact, changed, signed)
                found = self.discover()
                selection = found.select(backup_id=new_record.backup_id, record_digest=new_record.record_digest)
                with self.assertRaises(ReadbackError):
                    self.retrieve(selection)
                self.assertFalse((self.root / 'out.receipt').exists())

    def test_retention_clock_is_sampled_after_exact_version_observations(self):
        selected = self.selected()
        self.client.calls.clear()
        def clock():
            self.assertEqual([call[1] for call in self.client.calls if call[0] == 'download'],
                             ['commit-z', self.record.artifact.file_id, self.record.receipt.file_id])
            return NOW + 2 * DAY_MS
        result = self.retrieve(selected, _wall_clock_ms=clock)
        self.assertEqual(result.content_status, 'OFFSITE_COMMITTED_VERIFIED')
        self.assertEqual(result.protection.status, 'POLICY_NOT_MET')
        self.assertTrue(all(c.observed_at_ms == NOW + 2 * DAY_MS for c in result.protection.versions))

    def test_retention_met_expired_not_met_unavailable_are_separate_from_content(self):
        selected = self.selected()
        for index, (retention, expected) in enumerate((
            (RetentionObservation('governance', NOW + 30 * DAY_MS), 'POLICY_MET'),
            (RetentionObservation('governance', NOW - 1), 'EXPIRED'),
            (RetentionObservation('governance', NOW + 28 * DAY_MS), 'POLICY_NOT_MET'),
            (RetentionObservation('none', None), 'POLICY_NOT_MET'),
            (RetentionObservation('compliance', NOW + 40 * DAY_MS), 'POLICY_NOT_MET'),
            (RetentionObservation('unknown', None), 'UNAVAILABLE'),
            (RetentionObservation('governance', None), 'UNAVAILABLE'),
        )):
            with self.subTest(expected=expected, retention=retention):
                version, raw = self.client.objects[self.record.receipt.file_id]
                self.client.objects[self.record.receipt.file_id] = (replace(version, retention=retention), raw)
                result = self.retrieve(selected, artifact_path=self.root / f'{index}.age', receipt_path=self.root / f'{index}.receipt')
                self.assertEqual(result.protection.status, expected)
                self.assertEqual(result.content_status, 'OFFSITE_COMMITTED_VERIFIED')
                self.assertEqual(len(result.protection.versions), 3)
                self.assertEqual(result.protection.versions[1].status, expected)

    def test_retention_checks_upload_window_remaining_window_and_group_minimum(self):
        from app.recovery.offsite_readback import retention_report
        a, r, c = self.client.rows
        a = replace(a, retention=RetentionObservation('governance', NOW + 31 * DAY_MS))
        report = retention_report((a, r, c), observed_at_ms=NOW)
        self.assertEqual(report.protected_until_ms, NOW + 30 * DAY_MS)
        self.assertEqual(retention_report((a, r, c), observed_at_ms=NOW + 2 * DAY_MS).status, 'POLICY_NOT_MET')
        self.assertEqual(retention_report((replace(a, upload_timestamp_ms=None), r, c), observed_at_ms=NOW).status, 'UNAVAILABLE')

    def test_no_overwrite_existing_outputs_and_foreign_stage(self):
        selected = self.selected()
        target = self.root / 'out.age'
        target.write_bytes(b'foreign')
        with self.assertRaises(FileExistsError):
            self.retrieve(selected)
        self.assertEqual(target.read_bytes(), b'foreign')
        other = self.root / 'other.age'
        stage = self.root / _stage_name(other, 'backup')
        stage.mkdir()
        (stage / 'foreign').write_bytes(b'foreign')
        with self.assertRaises(Exception):
            self.retrieve(selected, artifact_path=other)
        self.assertEqual((stage / 'foreign').read_bytes(), b'foreign')

    def test_same_output_and_checkout_output_rejected(self):
        selected = self.selected()
        with self.assertRaises(ReadbackError):
            self.retrieve(selected, receipt_path=self.root / 'out.age')
        with self.assertRaises(ReadbackError):
            self.retrieve(selected, artifact_path=Path(__file__).parents[1] / 'forbidden.age')

    def test_local_write_fsync_permission_and_cleanup_failure_not_success(self):
        selected = self.selected()
        for target in ('os.fsync', 'restrict_private_path'):
            with self.subTest(target=target), patch('app.recovery.offsite_readback.' + target, side_effect=OSError('injected disk failure')):
                with self.assertRaises(OSError):
                    self.retrieve(selected)
            self.assertFalse((self.root / 'out.receipt').exists())
        with patch('app.recovery.offsite_discovery._cleanup_owned_stage', side_effect=RecoveryCleanupError('injected cleanup failure')):
            with self.assertRaises(RecoveryCleanupError):
                self.retrieve(selected)
        self.assertEqual((self.root / 'out.receipt').read_bytes(), self.receipt)

    def test_partial_publication_preserves_artifact_and_foreign_receipt(self):
        def observer(stage):
            if stage == 'download_artifact_published':
                (self.root / 'out.receipt').write_bytes(b'foreign receipt')
        with self.assertRaises(FileExistsError):
            self.retrieve(_stage_observer=observer)
        self.assertEqual((self.root / 'out.age').read_bytes(), self.artifact)
        self.assertEqual((self.root / 'out.receipt').read_bytes(), b'foreign receipt')

    def test_wrong_actual_revision_fails_before_provider_work(self):
        from app.recovery.revision import RevisionEvidenceError
        with self.assertRaises(RevisionEvidenceError):
            self.discover(requested_revision='f' * 40)
        self.assertFalse(self.client.calls)

    def test_real_i2_sdk_restore_methods_and_bucket_binding(self):
        # Only Requests' socket adapter is fake. Use real I2 authorization,
        # pagination, metadata, download, response bounds and b2sdk parsing.
        from urllib.parse import urlparse, parse_qs, quote
        from b2sdk.v3 import B2Api
        from app.recovery.offsite_http import BoundedSdkSession
        from app.recovery.offsite_transport import B2RestoreTransport, B2Credentials, Role
        from test_recovery_offsite_transport import Provider, ProviderAdapter, response
        from offsite_verifier_test_support import InProcessSdkRestore
        objects, rows = self.client.objects, self.client.rows

        class WireProvider(Provider):
            def __init__(self):
                super().__init__(Role.RESTORE)
                self.wrong_bucket = False
                self.corrupt_artifact = False

            def version_value(self, file_id):
                version, raw = objects[file_id]
                value = self.version(file_id=file_id, name=version.object_name, data=raw)
                if self.wrong_bucket:
                    value['bucketId'] = 'wrong-bucket'
                return value

            def request(self, method, url, **kwargs):
                op = urlparse(url).path.rsplit('/', 1)[-1]
                if op == 'b2_authorize_account':
                    return super().request(method, url, **kwargs)
                self.calls.append((op, None, {}))
                params = json.loads(kwargs['data']) if kwargs.get('data') else {}
                if op == 'b2_list_file_versions':
                    start_id = params.get('startFileId')
                    index = 0 if start_id is None else next(i for i, v in enumerate(rows) if v.file_id == start_id)
                    page = rows[index:index + 1]
                    next_row = rows[index + 1] if index + 1 < len(rows) else None
                    value = {'files': [self.version_value(v.file_id) for v in page],
                             'nextFileName': next_row.object_name if next_row else None,
                             'nextFileId': next_row.file_id if next_row else None}
                    return response(json.dumps(value).encode(), url=url)
                if op == 'b2_get_file_info':
                    return response(json.dumps(self.version_value(params['fileId'])).encode(), url=url)
                if op == 'b2_download_file_by_id':
                    file_id = parse_qs(urlparse(url).query)['fileId'][0]
                    version, raw = objects[file_id]
                    if self.corrupt_artifact and file_id == 'artifact-id':
                        raw = b'x' * len(raw)
                    return response(raw, url=url, headers={'x-bz-file-id': file_id,
                        'x-bz-file-name': quote(version.object_name), 'Content-Type': 'application/octet-stream',
                        'x-bz-content-sha1': hashlib.sha1(raw).hexdigest(),
                        'x-bz-upload-timestamp': str(NOW)})
                raise AssertionError('Forbidden/unexpected verifier endpoint: ' + op)

        provider = WireProvider()
        with patch.object(BoundedSdkSession, 'get_adapter', return_value=ProviderAdapter(provider.request)), \
             patch.object(B2Api, 'list_buckets', side_effect=AssertionError('listBuckets forbidden')):
            client = B2RestoreTransport(self.config, B2Credentials(Role.RESTORE, 'controlled-key', 'controlled-secret'))
            source = InProcessSdkRestore(client)
            try:
                found = self.discover(transport=source)
                self.assertEqual(found.completion_status, 'complete')
                selected = self.selected(found)
                result = self.retrieve(selected, transport=source)
                self.assertEqual(result.content_status, 'OFFSITE_COMMITTED_VERIFIED')
                provider.corrupt_artifact = True
                with self.assertRaises(ReadbackError):
                    self.retrieve(selected, transport=source, artifact_path=self.root / 'tampered.age', receipt_path=self.root / 'tampered.receipt')
                provider.wrong_bucket = True
                self.assertEqual(self.discover(transport=source).completion_status, 'incomplete')
                self.assertTrue(all('upload' not in c[0] and 'delete' not in c[0] for c in provider.calls))
            finally:
                client.close()


class IndependentProcessTests(unittest.TestCase):
    def run_worker(self, root, crash='none'):
        return subprocess.run([sys.executable, '-m', 'offsite_verifier_test_support', str(root),
                               REPOSITORY_REVISION, crash], capture_output=True, text=True,
                              encoding='utf-8', errors='strict',
                              env=dict(os.environ, PYTHONIOENCODING='utf-8'), timeout=90)

    def test_real_subprocess_death_pair_publication_boundaries_and_restart(self):
        for crash in ('download_stage_created', 'download_pair_verified', 'download_artifact_published', 'download_receipt_published'):
            with self.subTest(crash=crash), tempfile.TemporaryDirectory(prefix='i4-中断-') as directory:
                root = Path(directory)
                _, trusted, config, record, artifact, receipt, signed = fixture()
                client = populated(config, record, artifact, receipt, signed)
                write_remote_fixture(root / 'remote-fixture.json', client, trusted)
                result = self.run_worker(root, crash)
                self.assertEqual(result.returncode, 73, result.stderr)
                self.assertEqual((result.stdout, result.stderr), ('', ''))
                self.assertEqual((root / 'download.age').exists(), crash in ('download_artifact_published', 'download_receipt_published'))
                self.assertEqual((root / 'download.receipt').exists(), crash == 'download_receipt_published')
                stage = root / _stage_name(root / 'download.age', 'backup')
                self.assertTrue((stage / '.recovery-staging-owner.json').is_file())
                stage_before = {p.name: p.read_bytes() for p in stage.iterdir()}
                retry = self.run_worker(root)
                self.assertEqual(retry.returncode, 1, retry.stderr)
                self.assertEqual(retry.stdout, '')
                if crash in ('download_stage_created', 'download_pair_verified'):
                    expected = ('app.recovery.service.RecoveryStagingConflictError: Target-bound recovery staging '
                                'already exists; explicit inspection and cleanup are required.')
                    self.assertIn(root.name, retry.stderr)
                else:
                    expected = 'FileExistsError: Readback output exists; overwrite is forbidden.'
                self.assertEqual(retry.stderr.splitlines()[-1], expected, retry.stderr)
                self.assertTrue(stage.is_dir())
                self.assertEqual({p.name: p.read_bytes() for p in stage.iterdir()}, stage_before)
                for name, raw, present in (('download.age', artifact, crash in ('download_artifact_published', 'download_receipt_published')),
                                           ('download.receipt', receipt, crash == 'download_receipt_published')):
                    self.assertEqual((root / name).exists(), present)
                    if present:
                        self.assertEqual((root / name).read_bytes(), raw)
                print('I4 PROCESS RETRY STDERR BEGIN:', crash, '\n' + retry.stderr + 'I4 PROCESS RETRY STDERR END', flush=True)
                print('I4 PROCESS DEATH:', crash, 'exit=73; retry=1;', expected, '; marked stage preserved', flush=True)

    def test_real_d1a_i3_signed_pair_independent_process_without_original_inputs(self):
        from app.recovery.offsite_producer import ProducerOperation, initialize_operational_root
        from app.recovery.offsite_crypto import verify_signed_commit
        from app.recovery.service import create_encrypted_backup
        from app.recovery.revision import verify_runtime_repository_checkout
        from offsite_producer_test_support import InstrumentedUploader, configuration
        from recovery_test_support import configured_age_tools, create_authoritative_recovery_database, generate_pq_identity
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
        tools = configured_age_tools()
        if tools is None:
            self.skipTest('Verified age tool is not configured')
        with tempfile.TemporaryDirectory() as out_dir:
            output = Path(out_dir)
            with tempfile.TemporaryDirectory() as source_dir:
                source = Path(source_dir)
                database = source / 'original.sqlite3'
                create_authoritative_recovery_database(database)
                recipient = generate_pq_identity(tools.keygen, source / 'age-identity')
                revision = verify_runtime_repository_checkout(requested_revision=REPOSITORY_REVISION)
                pair = create_encrypted_backup(source_database_path=database,
                    encrypted_artifact_path=source / 'pair.age', receipt_path=source / 'pair.receipt',
                    repository_revision=revision, age_tool=tools.verified, recipients=[recipient], created_at_ms=1234)
                key = Ed25519PrivateKey.generate()
                config, trusted = configuration(key)
                operations = source / 'operations'
                initialize_operational_root(operations, requested_revision=REPOSITORY_REVISION)
                uploader = InstrumentedUploader(config)
                with ProducerOperation.create(operational_root=operations, artifact_path=pair.encrypted_artifact_path,
                    receipt_path=pair.receipt_path, deployment=config, trusted_public_key=trusted,
                    requested_revision=REPOSITORY_REVISION) as operation:
                    self.assertEqual(operation.publish(uploader=uploader, signing_key=key), 'COMMIT_PUBLICATION_ACKNOWLEDGED')
                raw_artifact, raw_receipt, signed = [c[1] for c in uploader.calls]
                record = verify_signed_commit(signed, trusted_public_key=trusted).commit.record
                client = populated(config, record, raw_artifact, raw_receipt, signed)
                write_remote_fixture(output / 'remote-fixture.json', client, trusted)
                expected = (len(raw_artifact), hashlib.sha256(raw_artifact).hexdigest())
                del operation, key, recipient, uploader, pair
            self.assertFalse(source.exists())  # DB/WAL, pair, identity, operations/journal gone.
            result = self.run_worker(output)
            self.assertEqual(result.returncode, 0, result.stderr)
            evidence = json.loads(result.stdout)
            self.assertEqual(tuple(evidence['artifact_size_sha256']), expected)
            self.assertEqual((output / 'download.receipt').read_bytes(), raw_receipt)
            self.assertEqual(evidence['uploader_calls'], 0)
            self.assertEqual(evidence['signer_calls'], 0)
            self.assertEqual(evidence['producer_calls'], 0)
            print('I4 REAL D1A + I3/I1 COMPOSITION:', json.dumps(evidence, sort_keys=True), flush=True)
