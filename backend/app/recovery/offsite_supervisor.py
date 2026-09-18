"""One supervised restore process per I4 operation, with bounded private IPC."""
from __future__ import annotations

import os
import queue
import subprocess
import sys
import threading
import time
from contextlib import contextmanager
from dataclasses import asdict
from pathlib import Path

from .offsite_http import TRANSFER_CHUNK_BYTES, TransportBoundaryError
from .offsite_restore_worker import decode, encode, read_frame, write_frame
from .offsite_transport import (
    B2Credentials, B2Deployment, DownloadObservation, LIST_PAGE_SIZE, Role,
    RetentionObservation, VersionCursor, VersionObservation, VersionPage,
)


CLEANUP_SECONDS = 3.0  # Separate from the operation's absolute work deadline.


class RestoreStopped(TransportBoundaryError):
    pass


class RestoreCleanupError(RuntimeError):
    """Reaping was not confirmed: never publish, retry, or claim normal success."""


class RestoreSource:
    """Unauthorised restore inputs. Construction performs no network work.

    I4 accepts this instead of an already-authorised in-process I2 transport.
    Credentials stay in memory and the inherited private stdin pipe, not argv,
    environment, logs, filesystem, or result observations.
    """
    def __init__(self, config: B2Deployment, credentials: B2Credentials):
        if type(config) is not B2Deployment or type(credentials) is not B2Credentials or credentials.role is not Role.RESTORE:
            raise TransportBoundaryError('Restore-only deployment and credentials required.')
        self._config, self._credentials = config, credentials
        self.last_run = None
        self._cleanup_failed = False

    @contextmanager
    def operation(self, budget, revision):
        if self._cleanup_failed:
            raise RestoreCleanupError('Previous restore cleanup is unconfirmed; source reuse forbidden.')
        worker = _RestoreWorker(self._config, budget)
        try:
            worker.start(self._credentials)
            yield worker
            budget.check_time()
        finally:
            try:
                worker.close()
            except RestoreCleanupError:
                self._cleanup_failed = True
                worker.evidence['cleanup_error'] = True
                raise
            finally:
                self.last_run = worker.evidence


def _version(value):
    try:
        value = dict(value)
        value['retention'] = RetentionObservation(**value['retention'])
        return VersionObservation(**value)
    except (TypeError, ValueError, KeyError):
        raise RestoreStopped('worker_protocol_failure') from None


def _control(frame):
    try:
        return decode(frame)
    except (ValueError, RecursionError, TransportBoundaryError):
        raise RestoreStopped('worker_protocol_failure') from None


class _RestoreWorker:
    def __init__(self, config, budget):
        self._config, self.budget = config, budget
        self.process = None
        self.incoming, self.outgoing = queue.Queue(maxsize=1), queue.Queue(maxsize=1)
        self.stopping = threading.Event()
        self.threads = []
        self.evidence = {'deadline': budget.deadline, 'started_at': time.monotonic(),
                         'pid': None, 'max_received_frame': 0, 'received_bytes': 0}

    def _put(self, value):
        while not self.stopping.is_set():
            try:
                self.incoming.put(value, timeout=0.05)
                return
            except queue.Full:
                pass

    def _read(self):
        try:
            while not self.stopping.is_set():
                frame = read_frame(self.process.stdout)
                self._put(frame)
        except BaseException:
            # No child bytes, commands, credentials or exception text escape.
            self._put(None)

    def _write(self):
        try:
            while not self.stopping.is_set():
                try:
                    frame = self.outgoing.get(timeout=0.05)
                except queue.Empty:
                    continue
                write_frame(self.process.stdin, frame)
        except BaseException:
            self._put(None)

    def _watch(self):
        # Independent of parent hashing/writes and IPC backpressure. The SDK
        # cannot keep transmitting while the parent is busy with local work.
        while not self.stopping.is_set():
            remaining = self.budget.deadline - time.monotonic()
            cancelled = self.budget.cancel_event is not None and self.budget.cancel_event.is_set()
            if remaining <= 0 or cancelled:
                self.evidence['stop_requested_at'] = time.monotonic()
                if self.process.poll() is None:
                    try:
                        self.process.kill()
                    except OSError:
                        # close() retries termination and must confirm reaping.
                        pass
                return
            self.stopping.wait(min(0.05, remaining))

    def start(self, credentials):
        self.budget.check_time()
        root = Path(__file__).resolve().parents[3]
        # Do not inherit arbitrary environment secrets (including uploader,
        # age identities and database settings). No parent handles are passed.
        env = {k: v for k, v in os.environ.items() if k.upper() in {
            'SYSTEMROOT', 'WINDIR', 'PATH', 'TEMP', 'TMP', 'PATHEXT',
            'PYTHONPATH', 'SSL_CERT_FILE', 'REQUESTS_CA_BUNDLE',
        }}
        env.update(PYTHONIOENCODING='utf-8', PYTHONDONTWRITEBYTECODE='1',
                   PYTHONUNBUFFERED='1')
        self.process = subprocess.Popen([sys.executable, '-u', '-m', 'app.recovery.offsite_restore_worker'],
            cwd=root / 'backend', env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL, bufsize=0, close_fds=True,
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0)
        self.evidence['pid'] = self.process.pid
        for suffix, target in (('read', self._read), ('write', self._write), ('watch', self._watch)):
            thread = threading.Thread(target=target, name=f'restore-{self.process.pid}-{suffix}')
            thread.start()
            self.threads.append(thread)
        self._send({'op': 'authorize', 'deployment': asdict(self._config),
                    'key_id': credentials.application_key_id, 'key': credentials.application_key,
                    'deadline': self.budget.deadline})
        if _control(self._receive()) != {'type': 'ready'}:
            raise RestoreStopped('worker_authorization_failed')

    def _send(self, value):
        self.budget.check_time()
        try:
            self.outgoing.put_nowait(encode(value))
        except queue.Full:
            raise RestoreStopped('worker_protocol_failure') from None

    def _receive(self):
        while True:
            self.budget.check_time()
            remaining = self.budget.deadline - time.monotonic()
            try:
                frame = self.incoming.get(timeout=max(0, min(0.05, remaining)))
            except queue.Empty:
                continue
            self.budget.check_time()  # No late result can become success.
            if frame is None:
                raise RestoreStopped('worker_channel_closed')
            self.evidence['max_received_frame'] = max(self.evidence['max_received_frame'], len(frame))
            return frame

    def _result(self, command, sink=None, maximum=0):
        self._send(command)
        count = 0
        while True:
            frame = self._receive()
            if frame[:1] == b'B':
                data = frame[1:]
                count += len(data)
                if sink is None or not 0 < len(data) <= TRANSFER_CHUNK_BYTES or count > maximum:
                    raise RestoreStopped('worker_stream_bound')
                if sink.write(data) != len(data):
                    raise OSError('Incomplete staging write.')
                self.evidence['received_bytes'] += len(data)
                continue
            result = _control(frame)
            if type(result) is not dict or set(result) != {'type', 'value'} or result['type'] != 'result':
                raise RestoreStopped('worker_transport_failure')
            return result['value']

    def list_version_page(self, cursor=None):
        value = self._result({'op': 'list', 'cursor': asdict(cursor) if cursor else None})
        if type(value['versions']) is not list or len(value['versions']) > LIST_PAGE_SIZE:
            raise RestoreStopped('worker_page_bound')
        cursor = value['next_cursor']
        return VersionPage(tuple(_version(v) for v in value['versions']),
                           None if cursor is None else VersionCursor(**cursor))

    def get_version(self, file_id, *, object_name):
        return _version(self._result({'op': 'metadata', 'file_id': file_id, 'object_name': object_name}))

    def download_version(self, file_id, *, object_name, expected_size, sink):
        value = self._result({'op': 'download', 'file_id': file_id, 'object_name': object_name,
                              'expected_size': expected_size}, sink, expected_size)
        return DownloadObservation(_version(value['version']), value['actual_size_bytes'], value['actual_sha256'])

    def close(self):
        started = time.monotonic()
        self.evidence.update(work_finished_at=started, cleanup_started_at=started)
        end = started + CLEANUP_SECONDS
        process = self.process
        try:
            if process is not None:
                # Normal idle worker may close gracefully. Expired/cancelled or
                # failed operations are terminated immediately, including sleep.
                normal = sys.exc_info()[0] is None and started < self.budget.deadline
                if normal and process.poll() is None:
                    try:
                        self.outgoing.put_nowait(encode({'op': 'stop'}))
                        process.wait(timeout=min(0.25, end - time.monotonic()))
                    except (queue.Full, subprocess.TimeoutExpired):
                        pass
                if process.poll() is None:
                    process.kill()
                process.wait(timeout=max(0, end - time.monotonic()))
        finally:
            self.stopping.set()
            for thread in self.threads:
                thread.join(timeout=max(0, end - time.monotonic()))
            joined = all(not t.is_alive() for t in self.threads)
            reaped = process is None or process.poll() is not None
            # Don't call blocking buffered close on a concurrent reader. Pipes
            # are unbuffered; after join neither thread can access them again.
            if joined and process is not None:
                process.stdin.close()
                process.stdout.close()
            self.evidence.update(cleanup_finished_at=time.monotonic(), reaped=reaped,
                                 ipc_threads_joined=joined, exit_code=process.returncode if process else None)
            if not reaped or not joined:
                raise RestoreCleanupError('Restore worker cleanup could not be confirmed; publication forbidden.')
