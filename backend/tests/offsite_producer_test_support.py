"""Controlled NON-PRIVATE fixtures; fake B2 acceptance is not real B2 evidence."""
from __future__ import annotations

import hashlib
import os
import sys
import uuid
from pathlib import Path

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from app.recovery.contracts import RecoveryReceipt
from app.recovery.offsite_crypto import TrustedEd25519PublicKey
from app.recovery.offsite_journal import write_private
from app.recovery.offsite_producer import ProducerOperation
from app.recovery.offsite_transport import B2Deployment, B2Uploader, UploadAcknowledgement


def configuration(key):
    trusted = TrustedEd25519PublicKey.from_raw_bytes(key.public_key().public_bytes_raw())
    return B2Deployment("controlled-account", "controlled-bucket", "controlled-test-bucket", trusted.fingerprint), trusted


def pair(root, *, backup_id=None):
    artifact = root / "source.age"
    receipt_path = root / "source.receipt"
    artifact.write_bytes(b"NON-PRIVATE synthetic ciphertext boundary fixture\n")
    receipt = RecoveryReceipt.create(
        backup_id=backup_id or str(uuid.uuid4()), created_at_ms=1234,
        repository_revision="1" * 40,
        encrypted_size_bytes=artifact.stat().st_size,
        encrypted_sha256=hashlib.sha256(artifact.read_bytes()).hexdigest(),
        age_tool_evidence={"artifact_name": "controlled-fixture.zip", "artifact_sha256": "c" * 64,
            "contract_version": "mori-silas-home-age-tool-verification-v1", "executable_sha256": "d" * 64,
            "platform": "windows-amd64", "proof_sha256": "e" * 64, "tool": "age", "version": "1.3.2"},
    )
    receipt_path.write_bytes(receipt.to_bytes())
    return artifact, receipt_path, receipt


class InstrumentedUploader(B2Uploader):
    """I2 upload boundary replacement; no real credentials or network."""
    def __init__(self, config, *, remote=None, observer=None):
        self._config = config
        self.calls = []
        self.remote, self.observer = remote, observer
        self.failure = None
        self.bad_ack = False

    def upload_file(self, path, *, object_name, size_bytes, sha256):
        phase = object_name.rsplit("/", 1)[1]
        raw = path.read_bytes()
        assert len(raw) == size_bytes and hashlib.sha256(raw).hexdigest() == sha256
        self.calls.append((object_name, raw, sha256))
        if self.failure:
            raise self.failure
        if self.remote:
            write_private(self.remote / (phase + ".accepted"), raw)
        if self.observer:
            self.observer(phase + "_remote_accepted")
        return UploadAcknowledgement("exact-" + phase, object_name, size_bytes + int(self.bad_ack), "upload")


def worker():
    root, revision, crash, mode = Path(sys.argv[1]), sys.argv[2], sys.argv[3], sys.argv[4]
    key = Ed25519PrivateKey.from_private_bytes((root / "ephemeral-test-key").read_bytes())
    config, trusted = configuration(key)
    receipt = RecoveryReceipt.parse((root / "source.receipt").read_bytes())

    def observer(stage):
        if stage == crash:
            if mode == "hold":
                (root / "lock-held").write_text("held", encoding="ascii")
                sys.stdin.read(1)
            else:
                os._exit(73)  # Real abrupt death: no Python finally/cleanup.

    common = dict(operational_root=root / "operations", deployment=config,
                  trusted_public_key=trusted, requested_revision=revision, _stage_observer=observer)
    if mode in ("resume", "adopt"):
        operation = ProducerOperation.resume(backup_id=receipt.backup_id, **common)
    else:
        operation = ProducerOperation.create(artifact_path=root / "source.age", receipt_path=root / "source.receipt", **common)
    with operation:
        if mode == "adopt":
            print(operation.adopt_reconciliation_evidence(root / "evidence.json"), flush=True)
            return
        uploader = InstrumentedUploader(config, remote=root / "remote", observer=observer)
        print(operation.publish(uploader=uploader, signing_key=key), flush=True)


if __name__ == "__main__":
    worker()
