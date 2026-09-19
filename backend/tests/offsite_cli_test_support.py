"""Subprocess CLI harness: fake B2 boundaries only; NOT real B2 acceptance.

The production parser, role guard, producer, signer and readback run unchanged.
No production flag/environment variable enables this harness.
"""
from __future__ import annotations

import base64
import json
import sys
from contextlib import ExitStack
from pathlib import Path
from unittest.mock import patch

from app.recovery import cli
from app.recovery.offsite_transport import RetentionObservation, Role
from offsite_producer_test_support import InstrumentedUploader
from offsite_verifier_test_support import MemoryRestore


def worker():
    root = Path(sys.argv[1])
    trace = {"uploader": 0, "restore": 0, "provider_calls": 0}

    def uploader(config, credentials):
        assert credentials.role is Role.UPLOADER
        trace["uploader"] += 1
        client = InstrumentedUploader(config)
        client.close = lambda: None
        return client

    def restore(config, credentials):
        assert credentials.role is Role.RESTORE
        trace["restore"] += 1
        client = MemoryRestore(config)
        value = json.loads((root / "remote.json").read_text(encoding="utf-8"))
        for item in value["versions"]:
            from dataclasses import replace
            version = item["version"]
            row = client.add(version["file_id"], version["object_name"],
                            base64.b64decode(item["bytes_b64"]),
                            retention=RetentionObservation(**version["retention"]))
            updated = replace(row, upload_timestamp_ms=version["upload_timestamp_ms"])
            client.rows[-1] = updated
            client.objects[row.file_id] = (updated, client.objects[row.file_id][1])
        return client

    with ExitStack() as stack:
        stack.enter_context(patch.object(cli, "B2Uploader", uploader))
        stack.enter_context(patch.object(cli, "RestoreSource", restore))
        if sys.argv[2] in ("offsite-discover", "offsite-download", "offsite-reconcile"):
            forbidden = AssertionError("Verifier reached producer or signer")
            stack.enter_context(patch.object(cli.ProducerOperation, "create", side_effect=forbidden))
            stack.enter_context(patch.object(cli.ProducerOperation, "resume", side_effect=forbidden))
            stack.enter_context(patch.object(cli, "_load_private_key", side_effect=forbidden))
        code = cli.main(sys.argv[2:])
    (root / "trace.json").write_text(json.dumps(trace), encoding="utf-8")
    raise SystemExit(code)


if __name__ == "__main__":
    worker()
