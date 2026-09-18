"""Child-only socket routing/fault injection for supervised restore tests.

Production never imports this module. Real SDK, Requests, worker and I4 code
remain intact; only the authorization URL is routed to a controlled local server.
"""
import os
import struct
import sys
import time
from urllib.parse import urlparse

import requests


def main():
    assert 'HOME_RECOVERY_AGE_DIR' not in os.environ
    assert 'I4_FORBIDDEN_UPLOADER_SECRET' not in os.environ
    mode = os.environ.get('I4_TEST_FAULT', '')
    if mode == 'startup-wait':
        time.sleep(30)
    if mode == 'exit':
        os._exit(71)
    if mode in ('partial-frame', 'oversized-frame', 'bad-json'):
        if mode == 'bad-json':
            sys.stdout.buffer.write(struct.pack('!I', 2) + b'J{')
        else:
            size = 600_000 if mode == 'oversized-frame' else 100
            sys.stdout.buffer.write(struct.pack('!I', size) + b'J{')
        sys.stdout.buffer.flush()
        time.sleep(30)
    endpoint = os.environ['I4_TEST_ENDPOINT']
    original = requests.adapters.HTTPAdapter.send

    def send(adapter, request, **kwargs):
        if request.url.endswith('/b2_authorize_account'):
            request.url = endpoint + '/b2api/v3/b2_authorize_account'
        assert urlparse(request.url).hostname == '127.0.0.1', 'Non-local test request forbidden'
        return original(adapter, request, **kwargs)

    requests.adapters.HTTPAdapter.send = send
    from app.recovery.offsite_restore_worker import main as worker_main
    worker_main()


if __name__ == '__main__':
    main()
