"""Private, one-operation restore SDK worker. Not an operator CLI or generic RPC.

Only the supervisor supplies stdin/stdout. No file paths, URLs, callables,
producer state or signing material cross this boundary. Never log input/errors.
"""
from __future__ import annotations

import json
import logging
import math
import struct
import sys
import time
from dataclasses import asdict

from .offsite_http import TRANSFER_CHUNK_BYTES, TransportBoundaryError
from .offsite_transport import B2Credentials, B2Deployment, B2RestoreTransport, Role, VersionCursor


MAX_FRAME_BYTES = 512 * 1024  # Escaped 100-entry page, or one 64 KiB ciphertext chunk.


def read_frame(stream):
    def exact(size):
        parts = bytearray()
        while len(parts) < size:
            part = stream.read(size - len(parts))
            if not part:
                raise EOFError('Restore channel closed.')
            parts.extend(part)
        return bytes(parts)
    size = struct.unpack('!I', exact(4))[0]
    if not 1 <= size <= MAX_FRAME_BYTES:
        raise TransportBoundaryError('Invalid restore frame length.')
    return exact(size)


def write_frame(stream, value):
    if not 1 <= len(value) <= MAX_FRAME_BYTES:
        raise TransportBoundaryError('Restore frame exceeds bound.')
    raw = memoryview(struct.pack('!I', len(value)) + value)
    while raw:
        count = stream.write(raw)
        if not count:
            raise EOFError('Restore channel write failed.')
        raw = raw[count:]
    stream.flush()


def encode(value):
    return b'J' + json.dumps(value, separators=(',', ':'), ensure_ascii=True, allow_nan=False).encode('ascii')


def decode(frame):
    if frame[:1] != b'J':
        raise TransportBoundaryError('Expected restore control frame.')
    return json.loads(frame[1:])


def _keys(value, expected):
    if type(value) is not dict or set(value) != set(expected):
        raise TransportBoundaryError('Invalid restore command.')


def main():
    # SDK diagnostics can include provider bodies. Parent receives only fixed
    # error codes, and also redirects child stderr to the null device.
    logging.disable(logging.CRITICAL)
    source, output = sys.stdin.buffer, sys.stdout.buffer
    client = None
    try:
        initial = decode(read_frame(source))
        _keys(initial, ('op', 'deployment', 'key_id', 'key', 'deadline'))
        if initial['op'] != 'authorize':
            raise TransportBoundaryError('Restore authorization required.')
        deadline = initial['deadline']
        if type(deadline) not in (float, int) or not math.isfinite(deadline):
            raise TransportBoundaryError('Invalid restore deadline.')

        def check():
            if time.monotonic() >= deadline:
                raise TransportBoundaryError('Restore deadline reached.')

        check()
        # I4's parent already ran the real clean-checkout revision guard. This
        # worker spawns no subprocesses, including Git; termination therefore
        # retires every SDK thread and connection it owns.
        client = B2RestoreTransport(B2Deployment(**initial['deployment']),
            B2Credentials(Role.RESTORE, initial['key_id'], initial['key']), deadline=deadline)
        del initial
        check()
        write_frame(output, encode({'type': 'ready'}))

        class Sink:
            def write(self, data):
                # The SDK may change its chunking; IPC stays bounded regardless.
                for start in range(0, len(data), TRANSFER_CHUNK_BYTES):
                    check()
                    write_frame(output, b'B' + data[start:start + TRANSFER_CHUNK_BYTES])
                return len(data)

        while True:
            command = decode(read_frame(source))
            if command == {'op': 'stop'}:
                return
            check()
            if command.get('op') == 'list':
                _keys(command, ('op', 'cursor'))
                cursor = command['cursor']
                result = client.list_version_page(None if cursor is None else VersionCursor(**cursor))
            elif command.get('op') == 'metadata':
                _keys(command, ('op', 'file_id', 'object_name'))
                result = client.get_version(command['file_id'], object_name=command['object_name'])
            elif command.get('op') == 'download':
                _keys(command, ('op', 'file_id', 'object_name', 'expected_size'))
                result = client.download_version(command['file_id'], object_name=command['object_name'],
                    expected_size=command['expected_size'], sink=Sink())
            else:
                raise TransportBoundaryError('Unsupported restore command.')
            check()
            write_frame(output, encode({'type': 'result', 'value': asdict(result)}))
    except (Exception, KeyboardInterrupt):
        try:
            write_frame(output, encode({'type': 'error'}))
        except (Exception, KeyboardInterrupt):
            pass
    finally:
        # Best effort only. The parent owns termination/reaping, including SDK
        # waits and pool threads; it never depends on this finally completing.
        if client is not None:
            client.close()


if __name__ == '__main__':
    main()
