from __future__ import annotations

import hashlib
import ctypes
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from app.recovery.contracts import MAX_ENCRYPTED_ARTIFACT_BYTES, RecoveryReceipt, canonical_json_bytes
from app.recovery.offsite_crypto import verify_signed_commit
from app.recovery.offsite_journal import ProducerConflict, ProducerError, write_private
from app.recovery.offsite_producer import ProducerOperation, initialize_operational_root, operation_digest
from app.recovery.offsite_transport import DispatchEvidence, UploadFailure
from app.recovery.revision import verify_runtime_repository_checkout
from offsite_producer_test_support import InstrumentedUploader, configuration, pair
from recovery_test_support import (
    REPOSITORY_REVISION, configured_age_tools, create_authoritative_recovery_database,
    generate_pq_identity,
)


class ProducerTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.key = Ed25519PrivateKey.generate()
        self.config, self.trusted = configuration(self.key)
        self.artifact, self.receipt_path, self.receipt = pair(self.root)
        self.operations = self.root / "operations"
        initialize_operational_root(self.operations, requested_revision=REPOSITORY_REVISION)
        self.uploader = InstrumentedUploader(self.config)

    def common(self):
        return dict(operational_root=self.operations, deployment=self.config,
                    trusted_public_key=self.trusted, requested_revision=REPOSITORY_REVISION)

    def create(self, observer=None):
        operation = ProducerOperation.create(artifact_path=self.artifact, receipt_path=self.receipt_path,
                                             _stage_observer=observer, **self.common())
        self.addCleanup(operation.close)
        return operation

    def resume(self):
        operation = ProducerOperation.resume(backup_id=self.receipt.backup_id, **self.common())
        self.addCleanup(operation.close)
        return operation

    def publish(self, operation, **kwargs):
        return operation.publish(uploader=self.uploader, signing_key=self.key, **kwargs)

    def test_ordered_publish_real_signature_exact_bytes_and_old_revision(self):
        original = self.receipt_path.read_bytes()
        operation = self.create()
        descriptor = (operation._path / "descriptor.json").read_bytes()
        self.assertEqual(self.publish(operation), "COMMIT_PUBLICATION_ACKNOWLEDGED")
        self.assertEqual([c[0].rsplit("/", 1)[1] for c in self.uploader.calls], ["artifact", "receipt", "commit"])
        self.assertEqual(self.uploader.calls[1][1], original)
        record = verify_signed_commit(self.uploader.calls[2][1], trusted_public_key=self.trusted).commit.record
        self.assertEqual(record.repository_revision, "1" * 40)
        self.assertEqual(record.publisher_repository_revision, REPOSITORY_REVISION)
        self.assertEqual(record.artifact.file_id, "exact-artifact")
        self.assertEqual(record.receipt.file_id, "exact-receipt")
        self.assertEqual(record.backup_id, self.receipt.backup_id)
        self.assertEqual(record.receipt.sha256, hashlib.sha256(original).hexdigest())
        self.assertEqual((operation._path / "descriptor.json").read_bytes(), descriptor)
        self.assertEqual(self.publish(operation), "COMMIT_PUBLICATION_ACKNOWLEDGED")
        self.assertEqual(len(self.uploader.calls), 3)
        operation.close()
        self.assertEqual(self.resume().status, "COMMIT_PUBLICATION_ACKNOWLEDGED")

    def test_frozen_pair_survives_original_source_change(self):
        operation = self.create()
        self.artifact.write_bytes(b"changed after completed freeze")
        self.receipt_path.unlink()
        self.assertEqual(self.publish(operation), "COMMIT_PUBLICATION_ACKNOWLEDGED")

    def test_source_change_during_freeze_preserves_incomplete_operation(self):
        def mutate(stage):
            if stage == "input_freezing":
                self.artifact.write_bytes(b"changed during freeze")
        with self.assertRaises(ProducerConflict):
            self.create(mutate)
        self.assertTrue((self.operations / self.receipt.backup_id / "descriptor.json").exists())
        with self.assertRaises(Exception):
            self.resume()
        self.assertFalse(self.uploader.calls)

    def test_invalid_missing_oversize_and_mismatched_pair(self):
        raw, artifact = self.receipt_path.read_bytes(), self.artifact.read_bytes()
        for mode in ("missing", "invalid", "oversize", "mismatch", "uuid", "artifact-oversize"):
            with self.subTest(mode=mode):
                self.artifact.write_bytes(artifact)
                self.receipt_path.write_bytes(raw)
                if mode == "missing": self.receipt_path.unlink()
                elif mode == "invalid": self.receipt_path.write_bytes(b"{}")
                elif mode == "oversize": self.receipt_path.write_bytes(b" " * 16385)
                elif mode == "mismatch": self.artifact.write_bytes(b"wrong")
                elif mode == "uuid":
                    value = json.loads(raw); value["backup_id"] = "invalid"
                    self.receipt_path.write_bytes(canonical_json_bytes(value))
                else:
                    with self.artifact.open("wb") as stream:
                        if os.name == "nt":
                            import msvcrt
                            kernel = ctypes.WinDLL("kernel32", use_last_error=True)
                            kernel.DeviceIoControl.argtypes = [ctypes.c_void_p, ctypes.c_uint32, ctypes.c_void_p, ctypes.c_uint32, ctypes.c_void_p, ctypes.c_uint32, ctypes.c_void_p, ctypes.c_void_p]
                            returned = ctypes.c_uint32()
                            self.assertTrue(kernel.DeviceIoControl(msvcrt.get_osfhandle(stream.fileno()), 0x900C4, None, 0, None, 0, ctypes.byref(returned), None))
                        stream.truncate(MAX_ENCRYPTED_ARTIFACT_BYTES + 1)
                with self.assertRaises(Exception): self.create()
                self.assertFalse((self.operations / self.receipt.backup_id).exists())

    def test_wrong_deployment_key_and_actual_revision_fail_closed(self):
        operation = self.create()
        with self.assertRaises(ProducerConflict):
            operation.publish(uploader=self.uploader, signing_key=Ed25519PrivateKey.generate())
        self.uploader._config = replace(self.config, account_id="foreign-account")
        with self.assertRaises(ProducerConflict): self.publish(operation)
        operation.close()
        common = self.common() | {"requested_revision": "0" * 40}
        with self.assertRaises(Exception): ProducerOperation.resume(backup_id=self.receipt.backup_id, **common)
        common = self.common() | {"deployment": replace(self.config, bucket_id="foreign")}
        with self.assertRaises(ProducerConflict): ProducerOperation.resume(backup_id=self.receipt.backup_id, **common)
        self.assertFalse(self.uploader.calls)

    def test_altered_descriptor_and_pair_block_upload_and_signing(self):
        operation = self.create()
        path = operation._path / "descriptor.json"
        original = path.read_bytes()
        value = json.loads(original)
        value["descriptor"]["artifact"]["sha256"] = "a" * 64
        value["digest"] = operation_digest(value["descriptor"])
        path.write_bytes(canonical_json_bytes(value))
        with self.assertRaises(ProducerConflict): self.publish(operation)
        path.write_bytes(original)
        (operation._path / "artifact").write_bytes(b"tamper")
        with self.assertRaises(ProducerConflict): self.publish(operation)
        self.assertFalse(self.uploader.calls)

    def test_not_dispatched_requires_explicit_same_byte_retry(self):
        operation = self.create()
        self.uploader.failure = UploadFailure(DispatchEvidence.NOT_DISPATCHED)
        self.assertEqual(self.publish(operation), "NOT_DISPATCHED")
        self.assertEqual(self.publish(operation), "NOT_DISPATCHED")
        self.assertEqual(len(self.uploader.calls), 1)
        operation.close()
        operation = self.resume()
        self.uploader.failure = None
        self.assertEqual(self.publish(operation, retry_not_dispatched=True), "COMMIT_PUBLICATION_ACKNOWLEDGED")
        self.assertEqual(self.uploader.calls[0], self.uploader.calls[1])

    def test_unknown_bad_ack_and_cancellation_never_replay(self):
        for mode in ("unknown", "bad_ack", "cancel", "raw_exception"):
            with self.subTest(mode=mode):
                root = self.root / mode; root.mkdir()
                artifact, receipt_path, receipt = pair(root)
                operation = ProducerOperation.create(artifact_path=artifact, receipt_path=receipt_path, **self.common())
                self.addCleanup(operation.close)
                uploader = InstrumentedUploader(self.config)
                uploader.bad_ack = mode == "bad_ack"
                uploader.failure = {"unknown": UploadFailure(DispatchEvidence.RESULT_UNKNOWN), "cancel": KeyboardInterrupt(), "raw_exception": RuntimeError("SECRET-provider-token")}.get(mode)
                self.assertEqual(operation.publish(uploader=uploader, signing_key=self.key), "RESULT_UNKNOWN")
                self.assertEqual(operation.publish(uploader=uploader, signing_key=self.key, retry_not_dispatched=True), "RECONCILIATION_REQUIRED")
                self.assertEqual(len(uploader.calls), 1)
                for path in operation._path.glob("*.json"): self.assertNotIn(b"SECRET", path.read_bytes())

    def test_each_phase_failure_and_ack_disk_failure(self):
        for phase in ("artifact", "receipt", "commit"):
            for mode in ("not_dispatched", "unknown", "bad_ack", "ack_disk"):
                with self.subTest(phase=phase, mode=mode):
                    root = self.root / (phase + mode); root.mkdir()
                    artifact, receipt_path, receipt = pair(root)
                    operation = ProducerOperation.create(artifact_path=artifact, receipt_path=receipt_path, **self.common())
                    self.addCleanup(operation.close)
                    uploader = InstrumentedUploader(self.config)
                    upload = uploader.upload_file
                    def controlled(path, **kwargs):
                        selected = kwargs["object_name"].endswith("/" + phase)
                        if selected:
                            uploader.failure = UploadFailure(DispatchEvidence.NOT_DISPATCHED if mode == "not_dispatched" else DispatchEvidence.RESULT_UNKNOWN) if mode in ("not_dispatched", "unknown") else None
                            uploader.bad_ack = mode == "bad_ack"
                        return upload(path, **kwargs)
                    uploader.upload_file = controlled
                    def writer(path, raw, **kwargs):
                        if mode == "ack_disk" and path.name.startswith("journal"):
                            value = json.loads(raw)
                            if value["phase"] == phase and value["event"] == "ACK": raise OSError("disk failure")
                        write_private(path, raw, **kwargs)
                    with patch("app.recovery.offsite_producer.write_private", side_effect=writer):
                        if mode == "ack_disk":
                            with self.assertRaises(ProducerError): operation.publish(uploader=uploader, signing_key=self.key)
                        else:
                            self.assertEqual(operation.publish(uploader=uploader, signing_key=self.key), "NOT_DISPATCHED" if mode == "not_dispatched" else "RESULT_UNKNOWN")
                    self.assertEqual(len(uploader.calls), ("artifact", "receipt", "commit").index(phase) + 1)
                    operation.close()
                    if mode == "ack_disk":
                        # The ACK witness was published before the failed journal
                        # write. Preserve both sides; do not repair on resume.
                        with self.assertRaises(ProducerConflict):
                            ProducerOperation.resume(backup_id=receipt.backup_id, **self.common())
                        continue
                    with ProducerOperation.resume(backup_id=receipt.backup_id, **self.common()) as resumed:
                        self.assertEqual(resumed.status, "NOT_DISPATCHED" if mode == "not_dispatched" else "RECONCILIATION_REQUIRED")
                        if mode == "not_dispatched":
                            retry = InstrumentedUploader(self.config)
                            self.assertEqual(resumed.publish(uploader=retry, signing_key=self.key, retry_not_dispatched=True), "COMMIT_PUBLICATION_ACKNOWLEDGED")
                            self.assertEqual(retry.calls[0], uploader.calls[-1])

    def test_journal_truncation_duplicate_unknown_version_and_illegal_jump(self):
        operation = self.create(); operation.close()
        path = operation._path / "journal-000.json"
        original = path.read_bytes()
        value = json.loads(original)
        variants = [original[:-1], b'{"duplicate":1,"duplicate":2}', b" " * 32769,
                    canonical_json_bytes(value | {"contract_version": "unknown"}),
                    canonical_json_bytes(value | {"event": "ACK"}),
                    canonical_json_bytes(value | {"extra": 1}),
                    canonical_json_bytes(value | {"attempt": True}),
                    canonical_json_bytes(value | {"sequence": True})]
        for raw in variants:
            with self.subTest(raw=raw[:50]):
                path.write_bytes(raw)
                with self.assertRaises(Exception): self.resume()
        path.unlink()
        with self.assertRaises(ProducerConflict): self.resume()
        with self.assertRaises(Exception): self.create()

    def test_no_overwrite_foreign_root_operation_or_pending_files(self):
        with self.assertRaises(Exception): initialize_operational_root(self.operations, requested_revision=REPOSITORY_REVISION)
        foreign = self.operations / self.receipt.backup_id
        foreign.mkdir(); (foreign / "keep").write_bytes(b"foreign")
        with self.assertRaises(Exception): self.create()
        self.assertEqual((foreign / "keep").read_bytes(), b"foreign")
        target = self.root / "output"; target.write_bytes(b"foreign")
        with self.assertRaises(Exception): write_private(target, b"replacement")
        self.assertEqual(target.read_bytes(), b"foreign")
        self.assertTrue((self.root / "output.pending").exists())

    def test_private_publication_fsync_and_permission_failures_are_preserved(self):
        for boundary in ("publish", "os.fsync", "restrict_private_path"):
            with self.subTest(boundary=boundary):
                target = self.root / boundary.replace(".", "-")
                with patch("app.recovery.offsite_journal." + boundary, side_effect=OSError("failure")):
                    with self.assertRaises(Exception): write_private(target, b"controlled")
                self.assertFalse(target.exists())
                self.assertTrue(target.with_name(target.name + ".pending").exists())

    def test_intent_durability_failure_prevents_handoff_and_poisoned_handle(self):
        operation = self.create()
        with patch("app.recovery.offsite_producer.write_private", side_effect=OSError("failure")):
            with self.assertRaises(ProducerError): self.publish(operation)
        self.assertFalse(self.uploader.calls)
        with self.assertRaises(ProducerConflict): self.publish(operation)

    def test_storage_failure_prevents_any_upload(self):
        operation = self.create()
        with patch("app.recovery.offsite_producer.require_storage", side_effect=ProducerError("unsupported")):
            with self.assertRaises(ProducerError): self.publish(operation)
        self.assertFalse(self.uploader.calls)

    def test_changed_pair_after_receipt_ack_cannot_reach_signer(self):
        def observer(stage):
            if stage == "receipt_ack": (self.operations / self.receipt.backup_id / "artifact").write_bytes(b"tamper")
        operation = self.create(observer)
        with patch("app.recovery.offsite_producer._sign_for_checked_producer") as signer:
            with self.assertRaises(ProducerConflict): self.publish(operation)
            signer.assert_not_called()
        self.assertEqual(len(self.uploader.calls), 2)

    def test_closed_handle_cannot_upload(self):
        operation = self.create(); operation.close()
        with self.assertRaises(ProducerConflict): self.publish(operation)

    def test_lost_operation_directory_cannot_recreate_authority(self):
        operation = self.create(); operation.close()
        # Rename the owned test directory rather than destroying its evidence.
        operation._path.rename(operation._path.with_name("lost-operation"))
        with self.assertRaises(Exception): self.create()
        with self.assertRaises(Exception): self.resume()
        self.assertTrue((self.operations / (self.receipt.backup_id + ".claim")).exists())

    def test_real_i2_upload_file_method_composition(self):
        import threading
        from types import SimpleNamespace
        from app.recovery.offsite_transport import B2Uploader
        calls = []
        config = self.config
        class Bucket:
            def upload_local_file(self, path, name, **kwargs):
                calls.append((name, Path(path).read_bytes(), kwargs))
                return SimpleNamespace(id_="sdk-" + name.rsplit("/", 1)[1], account_id=config.account_id,
                    bucket_id=config.bucket_id, file_name=name, size=Path(path).stat().st_size, action="upload")
        uploader = object.__new__(B2Uploader)
        uploader._config = config
        uploader._lock = threading.Lock()
        uploader._check_scope = lambda: None  # Role authorization is covered by I2 HTTP tests.
        uploader._bucket = Bucket()  # Instrumented SDK handoff, real I2 upload_file.
        operation = self.create()
        self.assertEqual(operation.publish(uploader=uploader, signing_key=self.key), "COMMIT_PUBLICATION_ACKNOWLEDGED")
        self.assertEqual(len(calls), 3)
        self.assertTrue(all(call[2]["file_info"] == {} for call in calls))
        record = verify_signed_commit(calls[-1][1], trusted_public_key=self.trusted).commit.record
        self.assertEqual(record.artifact.file_id, "sdk-artifact")

    def test_real_d1a_sqlite_age_pair_composition(self):
        tools = configured_age_tools()
        if tools is None: self.skipTest("Pinned age test installation is not configured; NOT RUN.")
        from app.recovery.service import create_encrypted_backup
        database = self.root / "controlled.sqlite3"
        create_authoritative_recovery_database(database)
        recipient = generate_pq_identity(tools.keygen, self.root / "ephemeral-age-identity")
        self.artifact.unlink(); self.receipt_path.unlink()
        backup = create_encrypted_backup(source_database_path=database,
            encrypted_artifact_path=self.artifact, receipt_path=self.receipt_path,
            repository_revision=verify_runtime_repository_checkout(requested_revision=REPOSITORY_REVISION),
            age_tool=tools.verified, recipients=(recipient,))
        self.receipt = backup.receipt
        operation = self.create()
        self.assertEqual(self.publish(operation), "COMMIT_PUBLICATION_ACKNOWLEDGED")
        record = verify_signed_commit(self.uploader.calls[-1][1], trusted_public_key=self.trusted).commit.record
        self.assertEqual(record.artifact.sha256, backup.receipt.encrypted_sha256)
        self.assertEqual(record.repository_revision, REPOSITORY_REVISION)


class ProducerProcessTests(ProducerTests):
    # Only process tests below; inherited unit cases are intentionally excluded
    # by load_tests, so unittest does not duplicate the whole parent suite.
    def worker(self, root, stage, mode="create", **kwargs):
        return subprocess.Popen([sys.executable, str(Path(__file__).with_name("offsite_producer_test_support.py")), str(root), REPOSITORY_REVISION, stage, mode],
                                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, **kwargs)

    def prepare_worker(self, root):
        root.mkdir()
        (root / "remote").mkdir()
        pair(root)
        (root / "ephemeral-test-key").write_bytes(self.key.private_bytes_raw())
        initialize_operational_root(root / "operations", requested_revision=REPOSITORY_REVISION)

    def test_real_process_death_matrix_and_restart(self):
        stages = ["input_freezing", "descriptor_frozen", "artifact_pair_frozen", "commit_signed"]
        stages += [phase + "_" + suffix for phase in ("artifact", "receipt", "commit") for suffix in ("intent", "remote_accepted", "ack_received", "ack")]
        for stage in stages:
            with self.subTest(stage=stage):
                root = self.root / stage; self.prepare_worker(root)
                process = self.worker(root, stage)
                stdout, stderr = process.communicate(timeout=45)
                self.assertEqual(process.returncode, 73, stderr.decode(errors="replace"))
                receipt = RecoveryReceipt.parse((root / "source.receipt").read_bytes())
                path = root / "operations" / receipt.backup_id
                descriptor = (path / "descriptor.json").read_bytes()
                remote_before = {p.name: p.read_bytes() for p in (root / "remote").iterdir()}
                common = self.common() | {"operational_root": root / "operations"}
                if stage in ("input_freezing", "descriptor_frozen"):
                    with self.assertRaises(Exception): ProducerOperation.resume(backup_id=receipt.backup_id, **common)
                    continue
                with ProducerOperation.resume(backup_id=receipt.backup_id, **common) as operation:
                    uploader = InstrumentedUploader(self.config, remote=root / "remote")
                    if stage.endswith(("_intent", "_remote_accepted", "_ack_received")):
                        self.assertEqual(operation.status, "RECONCILIATION_REQUIRED")
                        self.assertEqual(operation.publish(uploader=uploader, signing_key=self.key, retry_not_dispatched=True), "RECONCILIATION_REQUIRED")
                        self.assertFalse(uploader.calls)
                        self.assertEqual(remote_before, {p.name: p.read_bytes() for p in (root / "remote").iterdir()})
                    else:
                        with patch("app.recovery.offsite_producer._sign_for_checked_producer", wraps=__import__("app.recovery.offsite_crypto", fromlist=["_sign_for_checked_producer"])._sign_for_checked_producer) as signer:
                            self.assertEqual(operation.publish(uploader=uploader, signing_key=self.key), "COMMIT_PUBLICATION_ACKNOWLEDGED")
                            if stage in ("commit_signed", "commit_ack"): signer.assert_not_called()
                    self.assertEqual((path / "descriptor.json").read_bytes(), descriptor)

    def test_two_real_processes_only_one_executor_and_kernel_lock_release(self):
        root = self.root / "competition"; self.prepare_worker(root)
        first = self.worker(root, "artifact_pair_frozen", "hold")
        try:
            deadline = time.monotonic() + 30
            while not (root / "lock-held").exists() and first.poll() is None and time.monotonic() < deadline:
                time.sleep(0.05)
            self.assertTrue((root / "lock-held").exists())
            second = self.worker(root, "none", "resume")
            stdout, stderr = second.communicate(timeout=30)
            self.assertNotEqual(second.returncode, 0)
            self.assertEqual(list((root / "remote").iterdir()), [])
        finally:
            first.kill(); first.communicate(timeout=10)
        restarted = self.worker(root, "none", "resume")
        stdout, stderr = restarted.communicate(timeout=45)
        self.assertEqual(restarted.returncode, 0, stderr.decode(errors="replace"))
        self.assertIn(b"COMMIT_PUBLICATION_ACKNOWLEDGED", stdout)
        self.assertEqual(len(list((root / "remote").iterdir())), 3)

    def interrupted(self, name, stage):
        root = self.root / name
        self.prepare_worker(root)
        process = self.worker(root, stage)
        stdout, stderr = process.communicate(timeout=60)
        self.assertEqual(process.returncode, 73, stderr.decode(errors="replace"))
        receipt = RecoveryReceipt.parse((root / "source.receipt").read_bytes())
        path = root / "operations" / receipt.backup_id
        return root, path, receipt.backup_id, self.common() | {"operational_root": root / "operations"}

    def assert_resume_blocks_handoff(self, root, backup_id, common):
        remote_before = {p.name: p.read_bytes() for p in (root / "remote").iterdir()}
        uploader = InstrumentedUploader(self.config)
        with self.assertRaises(ProducerConflict):
            with ProducerOperation.resume(backup_id=backup_id, **common) as operation:
                operation.publish(uploader=uploader, signing_key=self.key)
        self.assertFalse(uploader.calls)
        self.assertEqual(remote_before, {p.name: p.read_bytes() for p in (root / "remote").iterdir()})

    def test_missing_tail_intent_blocks_all_three_phases(self):
        for phase in ("artifact", "receipt", "commit"):
            with self.subTest(phase=phase):
                root, path, backup_id, common = self.interrupted(phase, phase + "_remote_accepted")
                with ProducerOperation.resume(backup_id=backup_id, **common) as intact:
                    self.assertEqual(intact.status, "RECONCILIATION_REQUIRED")
                tail = sorted(path.glob("journal-*.json"))[-1]
                entry = json.loads(tail.read_bytes())
                self.assertEqual((entry["event"], entry["phase"]), ("INTENT", phase))
                before = {p: p.read_bytes() for p in (root / "operations").rglob("*") if p.is_file()}
                preserved = root / "preserved"
                preserved.mkdir()
                tail.rename(preserved / tail.name)
                for p, raw in before.items():
                    if p != tail:
                        self.assertEqual(p.read_bytes(), raw)
                self.assert_resume_blocks_handoff(root, backup_id, common)

    def test_witness_process_death_boundaries(self):
        events = [(phase, event) for phase in ("artifact", "receipt", "commit") for event in ("intent", "ack")]
        events += [("artifact", "pair_frozen"), ("commit", "signed")]
        for phase, event in events:
            for boundary in ("witness_pending_created", "witness_pending_synced", "witness_published",
                             "journal_pending_created", "journal_pending_synced"):
                stage = f"{phase}_{event}_{boundary}"
                with self.subTest(stage=stage):
                    root, path, backup_id, common = self.interrupted(stage, stage)
                    self.assert_resume_blocks_handoff(root, backup_id, common)

    def test_missing_or_conflicting_witness_blocks_handoff(self):
        for phase, stage in (("fresh", "artifact_pair_frozen"), ("artifact", "artifact_remote_accepted"),
                             ("receipt", "receipt_remote_accepted"), ("commit", "commit_remote_accepted")):
            with self.subTest(phase=phase):
                root, path, backup_id, common = self.interrupted(phase, stage)
                witness = sorted(path.glob("witness-*.json"))[-1]
                original = witness.read_bytes()
                preserved = root / witness.name
                witness.rename(preserved)
                self.assert_resume_blocks_handoff(root, backup_id, common)
                preserved.rename(witness)
                for change in ({"entry_sha256": "0" * 64}, {"operation_digest": "1" * 64}, {"sequence": False}):
                    witness.write_bytes(canonical_json_bytes(json.loads(original) | change))
                    self.assert_resume_blocks_handoff(root, backup_id, common)
                witness.write_bytes(original)
                # No implicit upgrade of pre-witness journals, even a fresh pair.
                preserved = root / "witnesses"
                preserved.mkdir()
                for item in path.glob("witness-*.json"):
                    item.rename(preserved / item.name)
                self.assert_resume_blocks_handoff(root, backup_id, common)

    def test_witness_write_failure_blocks_handoff(self):
        ready = {"artifact": "artifact_pair_frozen", "receipt": "artifact_ack", "commit": "commit_signed"}
        for phase, stage in ready.items():
            for boundary in ("os.fsync", "publish", "published", "journal"):
                with self.subTest(phase=phase, boundary=boundary):
                    root, path, backup_id, common = self.interrupted(phase + boundary, stage)
                    uploader = InstrumentedUploader(self.config)
                    def writer(target, raw, **kwargs):
                        if target.name.startswith("witness-"):
                            if boundary in ("os.fsync", "publish"):
                                with patch("app.recovery.offsite_journal." + boundary, side_effect=OSError("injected witness write failure")):
                                    return write_private(target, raw, **kwargs)
                            write_private(target, raw, **kwargs)
                            if boundary == "published":
                                raise OSError("failure after durable witness")
                        elif boundary == "journal" and target.name.startswith("journal-"):
                            raise OSError("failure between witness and journal")
                        else:
                            write_private(target, raw, **kwargs)
                    with ProducerOperation.resume(backup_id=backup_id, **common) as operation:
                        with patch("app.recovery.offsite_producer.write_private", side_effect=writer):
                            with self.assertRaises(ProducerError):
                                operation.publish(uploader=uploader, signing_key=self.key)
                        with self.assertRaises(ProducerConflict):
                            operation.publish(uploader=uploader, signing_key=self.key)
                    self.assertFalse(uploader.calls)
                    self.assert_resume_blocks_handoff(root, backup_id, common)


def load_tests(loader, tests, pattern):
    suite = unittest.TestSuite(loader.loadTestsFromTestCase(ProducerTests))
    for name in ProducerProcessTests.__dict__:
        if name.startswith("test_"): suite.addTest(ProducerProcessTests(name))
    return suite
