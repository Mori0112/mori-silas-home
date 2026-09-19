"""Real Windows process / loopback socket deadline regressions. NOT real B2."""
from __future__ import annotations

import hashlib
import json
import os
import subprocess
import tempfile
import threading
import time
import unittest
from contextlib import contextmanager
from dataclasses import replace
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch
from urllib.parse import parse_qs, quote, urlparse

from app.recovery.contracts import RecoveryReceipt
from app.recovery.offsite_discovery import discover, download_selected
from app.recovery.offsite_readback import ScanBudget, ScanIncomplete, ScanLimits, restore_operation, versions
from app.recovery.offsite_reconciliation import ReconciliationScope, reconcile
from app.recovery.offsite_supervisor import RestoreSource, RestoreCleanupError, CLEANUP_SECONDS
from app.recovery.offsite_transport import B2Credentials, CAPABILITIES, Role
from offsite_verifier_test_support import NOW, fixture, descriptor, sign_record
from recovery_test_support import REPOSITORY_REVISION


class LocalProvider:
    def __init__(self, config, objects):
        self.config, self.objects = config, objects
        self.rows = list(objects)
        self.calls, self.fragments = [], []
        self.disconnects = []
        self.slow_op = self.slow_id = None
        self.mode = ''
        self.page_size = 100
        self.delay = 0
        self.bad_auth = False
        self.delay_after_file = None
        self.active = 0
        self.stopping = threading.Event()
        self.request_started = threading.Event()
        provider = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_GET(self):
                self.respond()

            def do_POST(self):
                self.respond()

            def respond(self):
                provider.active += 1
                try:
                    self.serve()
                except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
                    provider.disconnects.append(time.monotonic())
                finally:
                    provider.active -= 1

            def serve(self):
                op = urlparse(self.path).path.rsplit('/', 1)[-1]
                data = self.rfile.read(int(self.headers.get('Content-Length', 0)))
                args = json.loads(data) if data else {k: v[0] for k, v in parse_qs(urlparse(self.path).query).items()}
                file_id = args.get('fileId')
                provider.calls.append((op, file_id, time.monotonic()))
                target = op == provider.slow_op and (provider.slow_id is None or provider.slow_id == file_id)
                if target:
                    provider.request_started.set()
                config = provider.config
                status, headers = 200, {}
                if op == 'b2_authorize_account':
                    value = {'accountId': config.account_id, 'authorizationToken': 'controlled-token',
                        'apiInfo': {'storageApi': {'allowed': {
                            'buckets': [{'id': config.bucket_id, 'name': config.bucket_name}],
                            'capabilities': sorted(CAPABILITIES[Role.RESTORE]) if not provider.bad_auth else ['writeFiles'],
                            'namePrefix': config.prefix}, 'apiUrl': provider.endpoint,
                            'downloadUrl': provider.endpoint, 's3ApiUrl': provider.endpoint,
                            'absoluteMinimumPartSize': 5_000_000, 'recommendedPartSize': 5_000_000}}}
                elif op == 'b2_list_file_versions':
                    start = provider.rows.index(args['startFileId']) if args.get('startFileId') else 0
                    end = start + provider.page_size
                    next_id = provider.rows[end] if end < len(provider.rows) else None
                    value = {'files': [provider.version(i) for i in provider.rows[start:end]],
                             'nextFileName': provider.objects[next_id][0] if next_id else None, 'nextFileId': next_id}
                elif op == 'b2_get_file_info':
                    value = provider.version(file_id)
                elif op == 'b2_download_file_by_id':
                    name, body = provider.objects[file_id]
                    value = None
                    headers = {'x-bz-file-id': file_id, 'x-bz-file-name': quote(name),
                               'x-bz-content-sha1': hashlib.sha1(body).hexdigest(), 'x-bz-upload-timestamp': str(NOW)}
                else:
                    raise AssertionError('Forbidden restore endpoint: ' + op)
                if value is not None:
                    body = json.dumps(value).encode('utf-8')
                if op == 'b2_download_file_by_id' and file_id == provider.delay_after_file:
                    provider.slow_op, provider.delay = 'b2_list_file_versions', 10
                if target and provider.mode == 'retry':
                    status, body = 429, b'{"status":429,"code":"too_many_requests","message":"controlled"}'
                    headers['Retry-After'] = '10'
                if target and provider.mode == 'headers':
                    self.wfile.write(b'HTTP/1.1 200 OK\r\nX-Slow: ')
                    self.wfile.flush()
                    while not provider.stopping.wait(0.04):
                        self.wfile.write(b'x')
                        self.wfile.flush()
                    return
                if target and provider.delay:
                    provider.stopping.wait(provider.delay)
                self.send_response(status)
                self.send_header('Content-Length', str(len(body)))
                self.send_header('Content-Type', 'application/octet-stream')
                for name, value in headers.items():
                    self.send_header(name, value)
                self.end_headers()
                if target and provider.mode == 'body':
                    # Active body: far below the SDK inactivity timeout. Large
                    # artifact delivers a complete chunk before trickling.
                    first = min(len(body) - 1, 65536) if len(body) > 65536 else 1
                    self.wfile.write(body[:first])
                    self.wfile.flush()
                    provider.fragments.append(time.monotonic())
                    for offset in range(first, len(body)):
                        if provider.stopping.wait(0.15):
                            return
                        self.wfile.write(body[offset:offset + 1])
                        self.wfile.flush()
                        provider.fragments.append(time.monotonic())
                else:
                    self.wfile.write(body)

        self.server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        self.endpoint = f'http://127.0.0.1:{self.server.server_port}'
        self.thread = threading.Thread(target=self.server.serve_forever, kwargs={'poll_interval': 0.05})

    def version(self, file_id):
        name, raw = self.objects[file_id]
        return {'fileId': file_id, 'fileName': name, 'action': 'upload', 'contentLength': len(raw),
                'contentSha1': hashlib.sha1(raw).hexdigest(), 'contentType': 'application/octet-stream',
                'fileInfo': {}, 'accountId': self.config.account_id, 'bucketId': self.config.bucket_id,
                'uploadTimestamp': NOW, 'legalHold': {'isClientAuthorizedToRead': False, 'value': None},
                'fileRetention': {'isClientAuthorizedToRead': True,
                    'value': {'mode': 'governance', 'retainUntilTimestamp': NOW + 30 * 86400 * 1000}}}

    def close(self):
        self.stopping.set()
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(3)
        assert not self.thread.is_alive() and self.active == 0


class SupervisorTests(unittest.TestCase):
    def setUp(self):
        self.key, self.trusted, self.config, self.record, self.artifact, self.receipt, self.signed = fixture()
        self.credentials = B2Credentials(Role.RESTORE, 'controlled-key', 'controlled-secret')
        self.source = RestoreSource(self.config, self.credentials)
        self.common = dict(transport=self.source, deployment=self.config, trusted_public_key=self.trusted,
                           requested_revision=REPOSITORY_REVISION)
        self.processes = []
        self.temporary = tempfile.TemporaryDirectory(prefix='i4-r1-受控-')
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)

    def objects(self):
        return {'commit-id': (self.record.commit_object_name, self.signed),
                self.record.artifact.file_id: (self.record.artifact.object_name, self.artifact),
                self.record.receipt.file_id: (self.record.receipt.object_name, self.receipt)}

    @contextmanager
    def provider(self, *, fault=''):
        server = LocalProvider(self.config, self.objects())
        server.thread.start()
        popen = subprocess.Popen

        def spawn(args, **kwargs):
            if isinstance(args, list) and args[-1] == 'app.recovery.offsite_restore_worker':
                if fault == 'spawn-failure':
                    raise OSError('Controlled process creation failure')
                self.assertNotIn('controlled-secret', repr((args, kwargs['env'])))
                self.assertNotIn('HOME_RECOVERY_AGE_DIR', kwargs['env'])
                self.assertNotIn('I4_FORBIDDEN_UPLOADER_SECRET', kwargs['env'])
                kwargs['env'].update(I4_TEST_ENDPOINT=server.endpoint, I4_TEST_FAULT=fault)
                args = [*args[:-1], 'tests.offsite_worker_test_support']
                process = popen(args, **kwargs)
                self.processes.append(process)
                return process
            return popen(args, **kwargs)

        try:
            with patch.dict(os.environ, I4_FORBIDDEN_UPLOADER_SECRET='never-send-this'), \
                 patch('app.recovery.offsite_supervisor.subprocess.Popen', side_effect=spawn):
                yield server
        finally:
            server.close()
            self.assertTrue(all(p.poll() is not None for p in self.processes))

    def assert_reaped(self, *, timed=False):
        evidence = self.source.last_run
        self.assertTrue(evidence['reaped'])
        self.assertTrue(evidence['ipc_threads_joined'])
        self.assertLessEqual(evidence['cleanup_finished_at'] - evidence['cleanup_started_at'], CLEANUP_SECONDS + 0.5)
        if timed:
            # 0.8 seconds work scheduling tolerance plus separate 3 s maximum
            # cleanup; observed cleanup is printed, never hidden in max_seconds.
            self.assertLessEqual(evidence['work_finished_at'], evidence['deadline'] + 0.8)
        self.assertLessEqual(evidence['max_received_frame'], 512 * 1024)
        self.assertFalse(any(t.name.startswith('restore-') for t in threading.enumerate()))
        print('R1 WORKER:', json.dumps(evidence, sort_keys=True), flush=True)

    def assert_no_late_requests(self, server):
        self.assertTrue(all(at <= self.source.last_run['deadline'] + 0.10 for _, _, at in server.calls))
        end = time.monotonic() + 1.0
        while server.active and time.monotonic() < end:
            time.sleep(0.01)
        self.assertEqual(server.active, 0, 'Connection still active before server teardown')
        print('R1 REQUESTS:', json.dumps(server.calls), 'fragments=', len(server.fragments),
              'peer_disconnects=', len(server.disconnects), 'active_before_teardown=', server.active, flush=True)

    def scope(self, frozen=False):
        raw, operation, digest = descriptor(self.record)
        return ReconciliationScope.from_descriptor(raw, local_operation_id=operation, local_operation_digest=digest,
            deployment=self.config, trusted_public_key=self.trusted,
            **({'frozen_artifact_id': self.record.artifact.file_id, 'frozen_receipt_id': self.record.receipt.file_id,
                'frozen_signed_bytes': self.signed} if frozen else {}))

    def test_slow_headers_body_and_retry_after_stop_real_sdk(self):
        for mode in ('headers', 'body', 'retry'):
            with self.subTest(mode=mode), self.provider() as server:
                server.mode, server.slow_op = mode, 'b2_list_file_versions'
                result = discover(**self.common, limits=ScanLimits(max_seconds=4))
                self.assertEqual((result.completion_status, result.stop_reason), ('incomplete', 'time_budget'))
                self.assertEqual(sum(op == server.slow_op for op, _, _ in server.calls), 1)
                self.assert_reaped(timed=True)
                self.assert_no_late_requests(server)

    def test_authorization_and_process_start_are_inside_budget(self):
        with self.provider() as server:
            server.mode, server.slow_op = 'headers', 'b2_authorize_account'
            found = discover(**self.common, limits=ScanLimits(max_seconds=4))
            self.assertEqual(found.stop_reason, 'time_budget')
            self.assertEqual([c[0] for c in server.calls], ['b2_authorize_account'])
            self.assert_reaped(timed=True)
        with self.provider(fault='startup-wait') as server:
            found = discover(**self.common, limits=ScanLimits(max_seconds=1))
            self.assertEqual(found.stop_reason, 'time_budget')
            self.assertEqual(server.calls, [])
            self.assert_reaped(timed=True)

    def test_authorization_failure_is_incomplete_and_reaped(self):
        with self.provider() as server:
            server.bad_auth = True
            result = discover(**self.common, limits=ScanLimits(max_seconds=5))
            self.assertEqual((result.completion_status, result.stop_reason), ('incomplete', 'worker_authorization_failed'))
            self.assertEqual([c[0] for c in server.calls], ['b2_authorize_account'])
            self.assert_reaped()

    def test_metadata_and_download_have_real_deadline(self):
        for op in ('b2_get_file_info', 'b2_download_file_by_id'):
            with self.subTest(op=op), self.provider() as server:
                server.mode, server.slow_op = 'body', op
                result = discover(**self.common, limits=ScanLimits(max_seconds=4))
                self.assertEqual(result.stop_reason, 'time_budget')
                self.assertEqual(result.candidates, ())
                self.assertTrue(server.request_started.is_set())
                self.assert_reaped(timed=True)
                self.assert_no_late_requests(server)

    def test_reconciliation_download_budget_and_no_verified_pair(self):
        with self.provider() as server:
            server.mode, server.slow_op, server.slow_id = 'body', 'b2_download_file_by_id', self.record.artifact.file_id
            result = reconcile(scope=self.scope(), **self.common, limits=ScanLimits(max_seconds=4))
            self.assertTrue(server.request_started.is_set())
            self.assertEqual(result.stop_reason, 'time_budget')
            self.assertEqual(result.evidence.as_value()['result'], 'incomplete')
            self.assert_reaped(timed=True)
            self.assert_no_late_requests(server)

    def test_one_worker_one_authorization_normal_discovery_pair_and_reconciliation(self):
        with self.provider() as server:
            found = discover(**self.common, limits=ScanLimits(max_seconds=5))
            self.assertEqual(found.completion_status, 'complete', repr((found, server.calls)))
            self.assertEqual(len(self.processes), 1)
            self.assertEqual(sum(c[0] == 'b2_authorize_account' for c in server.calls), 1)
            self.assert_reaped()
            selected = found.select(backup_id=self.record.backup_id, record_digest=self.record.record_digest)
            path = self.root / 'pair.age'
            result = download_selected(selection=selected, **self.common, artifact_path=path,
                receipt_path=self.root / 'pair.receipt', _wall_clock_ms=lambda: NOW, limits=ScanLimits(max_seconds=5))
            self.assertEqual(result.content_status, 'OFFSITE_COMMITTED_VERIFIED')
            self.assertEqual(path.read_bytes(), self.artifact)
            self.assertEqual(len(self.processes), 2)
            self.assert_reaped()
            result = reconcile(scope=self.scope(True), **self.common, limits=ScanLimits(max_seconds=5))
            self.assertEqual(result.evidence.as_value()['result'], 'verified_selected_pair')
            self.assertEqual(len(self.processes), 3)
            self.assertEqual(sum(c[0] == 'b2_authorize_account' for c in server.calls), 3)
            self.assert_reaped()

    def test_page_progress_does_not_reset_deadline(self):
        with self.provider() as server:
            # Unique opaque IDs so the existing repeated-cursor guard does not
            # end this time-budget test first.
            server.rows = []
            for n in range(8):
                key = 'extra-' + str(n)
                server.objects[key] = (self.record.artifact.object_name, self.artifact)
                server.rows.append(key)
            server.page_size = 1
            server.slow_op, server.delay = 'b2_list_file_versions', 0.6
            found = discover(**self.common, limits=ScanLimits(max_seconds=4))
            self.assertEqual(found.stop_reason, 'time_budget')
            pages = sum(c[0] == server.slow_op for c in server.calls)
            self.assertGreaterEqual(pages, 2)
            self.assertLess(pages, 8)
            self.assertEqual(len(self.processes), 1)
            self.assert_reaped(timed=True)
            self.assert_no_late_requests(server)

    def test_running_cancel_reaps_retry_wait_and_discards_channel(self):
        cancel = threading.Event()
        with self.provider() as server:
            server.mode, server.slow_op = 'retry', 'b2_list_file_versions'
            def stop():
                self.assertTrue(server.request_started.wait(4))
                cancel.set()
            stopper = threading.Thread(target=stop)
            stopper.start()
            found = discover(**self.common, limits=ScanLimits(max_seconds=10), cancel_event=cancel)
            stopper.join(4)
            self.assertFalse(stopper.is_alive())
            self.assertEqual(found.stop_reason, 'cancelled')
            old_pid = self.source.last_run['pid']
            self.assert_reaped()
            server.mode = ''
            retry = discover(**self.common, limits=ScanLimits(max_seconds=5))
            self.assertEqual(retry.completion_status, 'complete')
            self.assertNotEqual(old_pid, self.source.last_run['pid'])
            self.assert_reaped()

    def test_worker_exit_partial_frame_oversize_and_malformed_control(self):
        for fault in ('exit', 'partial-frame', 'oversized-frame', 'bad-json'):
            with self.subTest(fault=fault), self.provider(fault=fault) as server:
                result = discover(**self.common, limits=ScanLimits(max_seconds=1))
                self.assertEqual(result.completion_status, 'incomplete')
                self.assertIn(result.stop_reason, ('time_budget', 'worker_channel_closed', 'worker_protocol_failure'))
                self.assertEqual(server.calls, [])
                self.assert_reaped(timed=True)

    def test_worker_killed_during_network_read(self):
        with self.provider() as server:
            server.mode, server.slow_op = 'headers', 'b2_list_file_versions'
            def terminate():
                if server.request_started.wait(4):
                    self.processes[-1].kill()
            killer = threading.Thread(target=terminate)
            killer.start()
            found = discover(**self.common, limits=ScanLimits(max_seconds=5))
            killer.join(4)
            self.assertEqual(found.stop_reason, 'worker_channel_closed')
            self.assert_reaped()

    def test_partial_artifact_stays_unpublished_and_owned_staging_is_cleaned(self):
        self.artifact = b'controlled ciphertext' * 20000
        receipt = replace(RecoveryReceipt.parse(self.receipt), encrypted_size_bytes=len(self.artifact),
                          encrypted_sha256=hashlib.sha256(self.artifact).hexdigest())
        self.receipt = receipt.to_bytes()
        self.record = replace(self.record,
            artifact=replace(self.record.artifact, size_bytes=len(self.artifact), sha256=hashlib.sha256(self.artifact).hexdigest()),
            receipt=replace(self.record.receipt, size_bytes=len(self.receipt), sha256=hashlib.sha256(self.receipt).hexdigest()))
        self.signed = sign_record(self.record.as_value(), self.key)
        with self.provider() as server:
            found = discover(**self.common, limits=ScanLimits(max_seconds=5))
            selected = found.select(backup_id=self.record.backup_id, record_digest=self.record.record_digest)
            server.mode, server.slow_op, server.slow_id = 'body', 'b2_download_file_by_id', self.record.artifact.file_id
            (self.root / 'foreign').write_bytes(b'keep')
            with self.assertRaisesRegex(ScanIncomplete, 'time_budget'):
                download_selected(selection=selected, **self.common, artifact_path=self.root / 'pair.age',
                    receipt_path=self.root / 'pair.receipt', _wall_clock_ms=lambda: NOW, limits=ScanLimits(max_seconds=4))
            self.assertGreaterEqual(self.source.last_run['received_bytes'], 65536)
            self.assertEqual(sorted(p.name for p in self.root.iterdir()), ['foreign'])
            self.assertEqual((self.root / 'foreign').read_bytes(), b'keep')
            self.assert_reaped(timed=True)
            self.assert_no_late_requests(server)

    def test_conflicts_remain_known_when_later_page_times_out(self):
        other = replace(self.record, repository_revision='7' * 40)
        with self.provider() as server:
            server.objects['conflict-id'] = (other.commit_object_name, sign_record(other.as_value(), self.key))
            server.rows = ['commit-id', 'conflict-id', self.record.artifact.file_id]
            server.page_size = 1
            server.delay_after_file = 'conflict-id'
            result = reconcile(scope=self.scope(True), **self.common, limits=ScanLimits(max_seconds=4))
            self.assertEqual(result.evidence.as_value()['result'], 'incomplete')
            self.assertEqual(result.frozen_commit_status, 'conflict')
            self.assert_reaped(timed=True)

    def test_expired_deadline_dispatches_nothing(self):
        budget = ScanBudget(ScanLimits(max_seconds=1))
        budget.deadline = time.monotonic() - 1
        with self.provider() as server:
            with self.assertRaisesRegex(ScanIncomplete, 'time_budget'):
                with restore_operation(self.source, budget, REPOSITORY_REVISION):
                    self.fail('expired operation entered')
            self.assertFalse(self.processes)
            self.assertFalse(server.calls)
            self.assert_reaped()

    def test_process_creation_failure_is_explicit_incomplete(self):
        with self.provider(fault='spawn-failure') as server:
            result = discover(**self.common, limits=ScanLimits(max_seconds=4))
            self.assertEqual(result.completion_status, 'incomplete')
            self.assertEqual(result.stop_reason, 'provider_or_interruption')
            self.assertFalse(server.calls)
            self.assertFalse(self.processes)
            self.assert_reaped()

    def test_watchdog_stops_sdk_even_while_parent_is_not_receiving(self):
        with self.provider() as server:
            server.mode, server.slow_op = 'headers', 'b2_list_file_versions'
            budget = ScanBudget(ScanLimits(max_seconds=4))
            with self.assertRaisesRegex(ScanIncomplete, 'time_budget'):
                with restore_operation(self.source, budget, REPOSITORY_REVISION) as reader:
                    reader._send({'op': 'list', 'cursor': None})
                    self.assertTrue(server.request_started.wait(2))
                    time.sleep(max(0, budget.deadline - time.monotonic()) + 0.2)
                    self.assertIsNotNone(self.processes[-1].poll(), 'Worker survived deadline while parent was busy')
            self.assert_reaped(timed=True)
            self.assert_no_late_requests(server)

    def test_unconfirmed_cleanup_blocks_publication_and_preserves_stage(self):
        # Controlled loss of cleanup confirmation after a real reap. We do not
        # deliberately leave an unkillable process on the user's computer.
        from app.recovery.offsite_supervisor import _RestoreWorker
        actual_close = _RestoreWorker.close
        with self.provider() as server:
            found = discover(**self.common, limits=ScanLimits(max_seconds=5))
            selected = found.select(backup_id=self.record.backup_id, record_digest=self.record.record_digest)
            def uncertain(worker):
                actual_close(worker)
                raise RestoreCleanupError('Controlled unavailable cleanup confirmation')
            with patch.object(_RestoreWorker, 'close', uncertain):
                with self.assertRaises(RestoreCleanupError):
                    download_selected(selection=selected, **self.common, artifact_path=self.root / 'pair.age',
                        receipt_path=self.root / 'pair.receipt', _wall_clock_ms=lambda: NOW, limits=ScanLimits(max_seconds=5))
            self.assertFalse((self.root / 'pair.age').exists())
            self.assertFalse((self.root / 'pair.receipt').exists())
            self.assertEqual(len(list(self.root.glob('*/.recovery-staging-owner.json'))), 1)
            self.assert_reaped()
            count = len(self.processes)
            with self.assertRaises(RestoreCleanupError):
                discover(**self.common)
            self.assertEqual(len(self.processes), count)
            print('R1 CLEANUP CONFIRMATION FAULT: publication blocked; owned stage preserved', flush=True)
