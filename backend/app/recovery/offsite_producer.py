"""D-1B I3: local producer authority and ordered ACK publication only.

Explicit checked reconciliation; no generic signing entry or discovery.
The private handle is interface discipline, not a same-process security sandbox.
All operations here run outside Home SQLite transactions.
"""
from __future__ import annotations

import base64
import hashlib
import os
import threading
import uuid
from dataclasses import asdict
from pathlib import Path

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from .contracts import (
    MAX_ENCRYPTED_ARTIFACT_BYTES, MAX_RECOVERY_RECEIPT_BYTES,
    RecoveryReceipt, canonical_json_bytes, read_bounded_file, sha256_file_bounded,
)
from .offsite_contracts import (
    MAX_SIGNED_COMMIT_BYTES, OffsiteCommitRecord, OffsiteObjectVersion,
    _parse_canonical_json, _require_backup_id, _require_exact_keys,
)
from .offsite_crypto import (
    TrustedEd25519PublicKey, _sign_for_checked_producer, verify_signed_commit,
)
from .offsite_journal import (
    OperationLock, ProducerConflict, ProducerError, freeze_file, plain_path,
    private_directory, require_storage, write_private,
)
from .offsite_reconciliation import ReconciliationEvidence, ReconciliationScope
from .offsite_transport import (
    B2Deployment, B2Uploader, DispatchEvidence, UploadAcknowledgement, UploadFailure,
)
from .revision import require_verified_revision, verify_runtime_repository_checkout


OPERATION_VERSION = "home-offsite-local-operation-v1"
JOURNAL_VERSION = "home-offsite-producer-journal-v1"
MAX_JOURNAL_ENTRIES = 128
MAX_JOURNAL_BYTES = 32768
_TOKEN = object()


def _read(path: Path, maximum: int):
    raw = read_bounded_file(plain_path(path), maximum_bytes=maximum, name="producer file")
    return _parse_canonical_json(raw, maximum_bytes=maximum, maximum_depth=8, name="producer file")


def _digest(value) -> str:
    return hashlib.sha256(canonical_json_bytes(value)).hexdigest()


def _pair(artifact: Path, receipt: Path):
    if plain_path(artifact) == plain_path(receipt):
        raise ProducerConflict("Pair inputs must be distinct.")
    raw = read_bounded_file(plain_path(receipt), maximum_bytes=MAX_RECOVERY_RECEIPT_BYTES, name="original receipt")
    parsed = RecoveryReceipt.parse(raw)
    size, digest = sha256_file_bounded(plain_path(artifact), maximum_bytes=MAX_ENCRYPTED_ARTIFACT_BYTES, name="ciphertext")
    if (size, digest) != (parsed.encrypted_size_bytes, parsed.encrypted_sha256):
        raise ProducerConflict("Ciphertext does not match original receipt.")
    return parsed, raw


def _descriptor(receipt, raw, config, revision, operation_id):
    _require_backup_id(operation_id)
    # Reuse I1 validation for every wire-bound field, including timestamp bounds.
    record = OffsiteCommitRecord(
        backup_id=receipt.backup_id, backup_created_at_ms=receipt.created_at_ms,
        repository_revision=receipt.repository_revision,
        publisher_repository_revision=revision,
        account_id=config.account_id, bucket_id=config.bucket_id, bucket_name=config.bucket_name,
        commit_object_name=f"{config.prefix}{receipt.backup_id}/commit",
        artifact=OffsiteObjectVersion(f"{config.prefix}{receipt.backup_id}/artifact", "unselected", receipt.encrypted_size_bytes, receipt.encrypted_sha256),
        receipt=OffsiteObjectVersion(f"{config.prefix}{receipt.backup_id}/receipt", "unselected", len(raw), hashlib.sha256(raw).hexdigest()),
        signer_key_fingerprint=config.signer_key_fingerprint,
    ).as_value()
    record["offsite_contract_version"] = record["contract_version"]
    record["contract_version"] = OPERATION_VERSION
    record["envelope_contract_version"] = config.envelope_contract_version
    record["local_operation_id"] = operation_id
    for phase in ("artifact", "receipt"):
        del record[phase]["file_id"]
    return record


def operation_digest(descriptor) -> str:
    return hashlib.sha256((OPERATION_VERSION + "\n").encode("ascii") + canonical_json_bytes(descriptor)).hexdigest()


def _revision(requested):
    return require_verified_revision(verify_runtime_repository_checkout(requested_revision=requested))


def _root_path(root, revision):
    path = plain_path(Path(root))
    if path == revision.repository_root or revision.repository_root in path.parents:
        raise ProducerConflict("Operational root must be outside the executing checkout.")
    # Also reject a different Git checkout, not just the executing worktree.
    if any((parent / ".git").exists() for parent in (path, *path.parents)):
        raise ProducerConflict("Operational root cannot be inside any Git checkout.")
    return path


def initialize_operational_root(root: Path, *, requested_revision: str) -> None:
    """Explicitly create a new private root; never adopt an existing directory."""
    path = _root_path(root, _revision(requested_revision))
    private_directory(path)
    write_private(path / "root.json", canonical_json_bytes({
        "contract_version": JOURNAL_VERSION, "root_id": str(uuid.uuid4()),
        "path_digest": hashlib.sha256(str(path).encode("utf-8")).hexdigest(),
    }))


def _root(root, revision):
    path = _root_path(root, revision)
    require_storage(path)
    marker = _read(path / "root.json", 4096)
    _require_exact_keys(marker, {"contract_version", "root_id", "path_digest"}, "root marker")
    _require_backup_id(marker["root_id"])
    if marker["contract_version"] != JOURNAL_VERSION or marker["path_digest"] != hashlib.sha256(str(path).encode("utf-8")).hexdigest():
        raise ProducerConflict("Operational root marker mismatch.")
    return path, marker["root_id"]


def _check_config(config, trusted):
    if type(config) is not B2Deployment or type(trusted) is not TrustedEd25519PublicKey or config.signer_key_fingerprint != trusted.fingerprint:
        raise ProducerConflict("Producer deployment/trusted signer mismatch.")
    B2Deployment(**asdict(config))


class ProducerOperation:
    def __init__(self, token, path, lock, descriptor, config, trusted, observer):
        if token is not _TOKEN:
            raise TypeError("Use create or resume with original local inputs.")
        self._path, self._lock = path, lock
        self._descriptor = descriptor
        self._config, self._trusted = config, trusted
        self._observer = observer
        self._poisoned = False
        self._publishing = threading.Lock()
        self._recoverable_intent = None

    @classmethod
    def create(cls, *, operational_root: Path, artifact_path: Path, receipt_path: Path,
               deployment: B2Deployment, trusted_public_key: TrustedEd25519PublicKey,
               requested_revision: str, _stage_observer=None):
        _check_config(deployment, trusted_public_key)
        revision = _revision(requested_revision)
        root, root_id = _root(operational_root, revision)
        receipt, raw = _pair(artifact_path, receipt_path)
        descriptor = _descriptor(receipt, raw, deployment, revision.revision, str(uuid.uuid4()))
        path = root / receipt.backup_id
        # A durable claim remains outside the operation directory. Losing that
        # directory/journal can never silently turn this backup into a new job.
        claim_path = root / (receipt.backup_id + ".claim")
        if os.path.lexists(claim_path) or os.path.lexists(path):
            raise ProducerConflict("Backup already claimed; use the original operation.")
        write_private(claim_path, canonical_json_bytes({
            "root_id": root_id, "descriptor_digest": operation_digest(descriptor),
            "local_operation_id": descriptor["local_operation_id"],
        }))
        private_directory(path)  # Existing, lost, incomplete and foreign operations all refuse.
        lock_bytes = canonical_json_bytes({"root_id": root_id, "backup_id": receipt.backup_id, "contract_version": JOURNAL_VERSION})
        write_private(path / "lock", lock_bytes)
        lock = OperationLock(path / "lock", lock_bytes)
        operation = cls(_TOKEN, path, lock, descriptor, deployment, trusted_public_key, _stage_observer)
        try:
            write_private(path / "descriptor.json", canonical_json_bytes({"descriptor": descriptor, "digest": operation_digest(descriptor)}))
            operation._notify("descriptor_frozen")
            freeze_file(artifact_path, path / "artifact", maximum=MAX_ENCRYPTED_ARTIFACT_BYTES, observer=_stage_observer)
            freeze_file(receipt_path, path / "receipt", maximum=MAX_RECOVERY_RECEIPT_BYTES)
            operation._validate_pair()
            operation._append("PAIR_FROZEN", "artifact", 0)
            return operation
        except BaseException:
            operation.close()
            raise

    @classmethod
    def resume(cls, *, operational_root: Path, backup_id: str,
               deployment: B2Deployment, trusted_public_key: TrustedEd25519PublicKey,
               requested_revision: str, _stage_observer=None):
        _require_backup_id(backup_id)
        _check_config(deployment, trusted_public_key)
        revision = _revision(requested_revision)
        root, root_id = _root(operational_root, revision)
        path = plain_path(root / backup_id)
        lock_bytes = canonical_json_bytes({"root_id": root_id, "backup_id": backup_id, "contract_version": JOURNAL_VERSION})
        lock = OperationLock(path / "lock", lock_bytes)
        try:
            value = _read(path / "descriptor.json", 16384)
            _require_exact_keys(value, {"descriptor", "digest"}, "descriptor envelope")
            descriptor = value["descriptor"]
            operation = cls(_TOKEN, path, lock, descriptor, deployment, trusted_public_key, _stage_observer)
            if descriptor["backup_id"] != backup_id or descriptor["publisher_repository_revision"] != revision.revision:
                raise ProducerConflict("Operation backup or publisher revision changed.")
            operation._validate_pair()
            state = operation._load()
            if state["event"] == "INTENT":
                operation._recoverable_intent = state["previous"]
            return operation
        except BaseException:
            lock.close()
            raise

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()

    def close(self):
        self._lock.close()

    def _notify(self, stage):
        if self._observer is not None:
            self._observer(stage)

    def _validate_pair(self):
        if self._lock.stream is None or self._poisoned:
            raise ProducerConflict("Closed or failed operation cannot continue.")
        _check_config(self._config, self._trusted)
        revision = _revision(self._descriptor["publisher_repository_revision"])
        _, root_id = _root(self._path.parent, revision)
        self._lock.require_owned()
        receipt, raw = _pair(self._path / "artifact", self._path / "receipt")
        expected = _descriptor(receipt, raw, self._config, revision.revision, self._descriptor["local_operation_id"])
        persisted = _read(self._path / "descriptor.json", 16384)
        if self._descriptor != expected or persisted != {"descriptor": expected, "digest": operation_digest(expected)}:
            raise ProducerConflict("Frozen descriptor/pair/configuration mismatch.")
        claim = _read(self._path.parent / (receipt.backup_id + ".claim"), 4096)
        if claim != {"root_id": root_id, "descriptor_digest": operation_digest(expected), "local_operation_id": expected["local_operation_id"]}:
            raise ProducerConflict("Missing or conflicting original operation claim.")

    def _record(self, acknowledgements):
        value = dict(self._descriptor)
        value["contract_version"] = value.pop("offsite_contract_version")
        del value["local_operation_id"]
        del value["envelope_contract_version"]
        for phase in ("artifact", "receipt"):
            value[phase] = {**value[phase], "file_id": acknowledgements[phase]["file_id"]}
        return OffsiteCommitRecord.from_value(value)

    def _check_ack(self, ack, phase, signed):
        _require_exact_keys(ack, {"file_id", "object_name", "size_bytes", "action"}, "upload ACK")
        expected = self._expected(phase, signed)
        OffsiteObjectVersion.parse({k: ack[k] for k in ("file_id", "object_name", "size_bytes")} | {"sha256": expected["sha256"]}, name="ACK", maximum_size=MAX_ENCRYPTED_ARTIFACT_BYTES)
        if ack["action"] != "upload" or ack["object_name"] != expected["object_name"] or ack["size_bytes"] != expected["size_bytes"]:
            raise ProducerConflict("Upload ACK does not match the frozen input.")

    def _expected(self, phase, signed):
        if phase != "commit":
            return self._descriptor[phase]
        return {"object_name": self._descriptor["commit_object_name"], "size_bytes": len(signed), "sha256": hashlib.sha256(signed).hexdigest()}

    def _load(self):
        names = []
        # Bound the directory walk as well as individual allocations.
        for item in self._path.iterdir():
            names.append(item.name)
            if len(names) > 3 * MAX_JOURNAL_ENTRIES + 5:
                raise ProducerConflict("Operation directory exceeds its entry bound.")
        fixed = {"lock", "descriptor.json", "artifact", "receipt", "commit"}
        journals = sorted(name for name in names if name.startswith("journal-"))
        if not journals or len(journals) > MAX_JOURNAL_ENTRIES or journals != [f"journal-{i:03d}.json" for i in range(len(journals))]:
            raise ProducerConflict("Missing, foreign, pending or nonconsecutive journal files.")
        witnesses = {f"witness-{i:03d}.json" for i in range(len(journals))}
        evidence_files = {name for name in names if name.startswith("reconciliation-") and name.endswith(".json")}
        if len(evidence_files) > MAX_JOURNAL_ENTRIES or any(
                len(name) != len("reconciliation-") + 64 + len(".json") or
                any(c not in "0123456789abcdef" for c in name[len("reconciliation-"):-len(".json")])
                for name in evidence_files):
            raise ProducerConflict("Malformed or excessive reconciliation material.")
        if set(names) - fixed != set(journals) | witnesses | evidence_files:
            raise ProducerConflict("Missing, foreign or pending journal witness files.")
        state = {"phase": "artifact", "attempt": 0, "event": None, "acks": {}, "signed": None, "entries": [], "previous": None,
                 "recovered": False, "pair_evidence": None}
        for sequence, name in enumerate(journals):
            entry = _read(self._path / name, MAX_JOURNAL_BYTES)
            allowed = {"contract_version", "operation_digest", "sequence", "previous_sha256", "event", "phase", "attempt", "ack", "signed_b64"}
            normalized = entry
            if set(entry) == allowed:
                normalized = {**entry, "reconciliation": None}
            else:
                _require_exact_keys(entry, allowed | {"reconciliation"}, "journal entry")
            if entry["contract_version"] != JOURNAL_VERSION or entry["operation_digest"] != operation_digest(self._descriptor) or type(entry["sequence"]) is not int or entry["sequence"] != sequence or entry["previous_sha256"] != state["previous"]:
                raise ProducerConflict("Journal identity or chain mismatch.")
            witness = _read(self._path / f"witness-{sequence:03d}.json", 4096)
            if witness != self._witness(entry) or type(witness["sequence"]) is not int:
                raise ProducerConflict("Journal witness does not match the recorded progress.")
            self._transition(state, normalized)
            state["previous"] = _digest(entry)
            state["entries"].append(normalized)
        if "commit" in names:
            if state["signed"] is None or read_bounded_file(plain_path(self._path / "commit"), maximum_bytes=MAX_SIGNED_COMMIT_BYTES, name="frozen commit") != state["signed"]:
                raise ProducerConflict("Unexpected or changed frozen commit file.")
        return state

    def _transition(self, state, entry):
        event, phase, attempt = entry["event"], entry["phase"], entry["attempt"]
        if phase != state["phase"] or type(attempt) is not int or not 0 <= attempt <= MAX_JOURNAL_ENTRIES:
            raise ProducerConflict("Journal phase/attempt mismatch.")
        previous = state["event"]
        if event == "PAIR_FROZEN":
            valid = previous is None and attempt == 0
        elif event == "INTENT":
            valid = (previous in ("PAIR_FROZEN", "ACK", "RECONCILED", "TRANSPORT_RECONCILED", "PAIR_VERIFIED", "SIGNED", "NOT_DISPATCHED") or
                     (previous in ("RESULT_UNKNOWN", "CRASH_UNKNOWN") and phase == "commit" and state["signed"] is not None))
            valid = valid and "commit" not in state["acks"] and attempt == state["attempt"] + 1 and (phase != "commit" or state["signed"] is not None)
        elif event in ("ACK", "NOT_DISPATCHED", "RESULT_UNKNOWN"):
            valid = previous == "INTENT" and attempt == state["attempt"]
        elif event == "CRASH_UNKNOWN":
            valid = previous == "INTENT" and attempt == state["attempt"]
        elif event in ("RECONCILED", "TRANSPORT_RECONCILED"):
            valid = previous in ("RESULT_UNKNOWN", "CRASH_UNKNOWN") and phase in ("artifact", "receipt") and attempt == state["attempt"]
        elif event == "PAIR_VERIFIED":
            valid = (previous in ("ACK", "RECONCILED", "TRANSPORT_RECONCILED") and
                     phase == "commit" and attempt == 0 and state["signed"] is None and state["recovered"])
        elif event == "SIGNED":
            valid = (previous in ("ACK", "RECONCILED", "PAIR_VERIFIED") and phase == "commit" and
                     state["signed"] is None and attempt == 0 and
                     (not state["recovered"] or state["pair_evidence"] is not None))
        else:
            valid = False
        if (not valid or (event != "ACK" and entry["ack"] is not None) or
                (event != "SIGNED" and entry["signed_b64"] is not None) or
                (event not in ("RECONCILED", "TRANSPORT_RECONCILED", "PAIR_VERIFIED") and entry.get("reconciliation") is not None)):
            raise ProducerConflict("Illegal journal transition or unexpected payload.")
        if event == "ACK":
            self._check_ack(entry["ack"], phase, state["signed"])
            state["acks"][phase] = entry["ack"]
        if event == "SIGNED":
            encoded = entry["signed_b64"]
            if type(encoded) is not str or len(encoded) > 4 * ((MAX_SIGNED_COMMIT_BYTES + 2) // 3):
                raise ProducerConflict("Frozen signature exceeds its bound.")
            try:
                signed = base64.b64decode(encoded, validate=True)
            except ValueError:
                raise ProducerConflict("Malformed frozen signature.") from None
            if base64.b64encode(signed).decode("ascii") != encoded:
                raise ProducerConflict("Noncanonical frozen signature.")
            verified = verify_signed_commit(signed, trusted_public_key=self._trusted)
            if verified.commit.record != self._record(state["acks"]):
                raise ProducerConflict("Frozen signature changed the selected record.")
            state["signed"] = signed
        if event in ("RECONCILED", "TRANSPORT_RECONCILED"):
            material = entry["reconciliation"]
            _require_exact_keys(material, {"evidence_sha256", "file_id"}, "reconciliation journal material")
            evidence = self._validated_reconciliation(
                material["evidence_sha256"], state,
                transport_phase=phase if event == "TRANSPORT_RECONCILED" else None)
            selected = evidence.as_value()[phase]["selected_version"]
            if selected["file_id"] != material["file_id"]:
                raise ProducerConflict("Journal adoption differs from checked evidence.")
            ack = {"file_id": selected["file_id"], "object_name": selected["object_name"],
                   "size_bytes": selected["actual_size_bytes"], "action": selected["action"]}
            self._check_ack(ack, phase, state["signed"])
            state["acks"][phase] = ack
            state["recovered"] = True
            if phase == "receipt" and event == "RECONCILED":
                state["pair_evidence"] = material["evidence_sha256"]
        if event == "PAIR_VERIFIED":
            material = entry["reconciliation"]
            _require_exact_keys(material, {"evidence_sha256"}, "pair verification material")
            self._validated_reconciliation(material["evidence_sha256"], state)
            state["pair_evidence"] = material["evidence_sha256"]
        state["event"], state["attempt"] = event, attempt
        if event in ("ACK", "RECONCILED", "TRANSPORT_RECONCILED") and phase != "commit":
            state["phase"] = "receipt" if phase == "artifact" else "commit"
            state["attempt"] = 0

    def _witness(self, entry):
        return {"contract_version": JOURNAL_VERSION, "operation_digest": operation_digest(self._descriptor),
                "sequence": entry["sequence"], "entry_sha256": _digest(entry)}

    def _append(self, event, phase, attempt, *, ack=None, signed=None, reconciliation=None):
        if event == "PAIR_FROZEN":
            entries, previous = [], None
        else:
            state = self._load()
            entries, previous = state["entries"], state["previous"]
        if len(entries) >= MAX_JOURNAL_ENTRIES:
            raise ProducerError("Journal attempt budget exhausted.")
        entry = {"contract_version": JOURNAL_VERSION, "operation_digest": operation_digest(self._descriptor), "sequence": len(entries), "previous_sha256": previous, "event": event, "phase": phase, "attempt": attempt, "ack": ack, "signed_b64": base64.b64encode(signed).decode("ascii") if signed is not None else None, "reconciliation": reconciliation}
        if event != "PAIR_FROZEN":
            self._transition(state, entry)
        try:
            # Independent, immutable progress evidence comes first. A lone
            # witness, missing witness, or pending write fails closed on load.
            # Never synthesize witnesses for old evidence or repair a prefix.
            # This detects partial loss, not coordinated rollback of both sets.
            write_private(self._path / f"witness-{len(entries):03d}.json",
                          canonical_json_bytes(self._witness(entry)),
                          observer=lambda stage: self._notify(f"{phase}_{event.lower()}_witness_{stage}"))
            write_private(self._path / f"journal-{len(entries):03d}.json", canonical_json_bytes(entry),
                          observer=lambda stage: self._notify(f"{phase}_{event.lower()}_journal_{stage}"))
        except BaseException:
            self._poisoned = True
            raise ProducerError("Journal durability failed; operation requires inspection.") from None
        self._notify(f"{phase}_{event.lower()}")

    @property
    def status(self):
        self._validate_pair()
        state = self._load()
        if state["event"] in ("INTENT", "RESULT_UNKNOWN", "CRASH_UNKNOWN"):
            return "RECONCILIATION_REQUIRED"
        if "commit" in state["acks"]:
            return "COMMIT_PUBLICATION_ACKNOWLEDGED"
        if state["phase"] == "commit" and state["signed"] is None and state["recovered"] and state["pair_evidence"] is None:
            return "RECONCILIATION_REQUIRED"
        if state["event"] in ("ACK", "RECONCILED", "TRANSPORT_RECONCILED", "PAIR_VERIFIED"):
            return "VERSION_ACKNOWLEDGED"
        if state["event"] == "PAIR_FROZEN":
            return "LOCAL_PAIR_VALIDATED"
        return state["event"]

    def _scope(self, state):
        return ReconciliationScope.from_descriptor(
            canonical_json_bytes(self._descriptor),
            local_operation_id=self._descriptor["local_operation_id"],
            local_operation_digest=operation_digest(self._descriptor),
            deployment=self._config, trusted_public_key=self._trusted,
            frozen_artifact_id=state["acks"].get("artifact", {}).get("file_id"),
            frozen_receipt_id=state["acks"].get("receipt", {}).get("file_id"),
            frozen_signed_bytes=state["signed"])

    def reconciliation_scope(self):
        self._validate_pair()
        return self._scope(self._load())

    def export_reconciliation_scope(self, path: Path, *, _stage_observer=None):
        self.reconciliation_scope().write_file(path, _stage_observer=_stage_observer)

    def _validated_reconciliation(self, digest, state, *, transport_phase=None):
        if type(digest) is not str or len(digest) != 64 or any(c not in "0123456789abcdef" for c in digest):
            raise ProducerConflict("Invalid reconciliation evidence digest.")
        raw = read_bounded_file(
            plain_path(self._path / f"reconciliation-{digest}.json"),
            maximum_bytes=16_384, name="adopted reconciliation evidence")
        if hashlib.sha256(raw).hexdigest() != digest:
            raise ProducerConflict("Adopted reconciliation evidence changed.")
        try:
            evidence = ReconciliationEvidence.parse(raw).validate_scope(self._scope(state))
        except Exception:
            raise ProducerConflict("Reconciliation evidence does not match the original operation.") from None
        self._check_reconciliation_result(evidence, transport_phase=transport_phase)
        return evidence

    @staticmethod
    def _check_reconciliation_result(evidence, *, transport_phase=None):
        value = evidence.as_value()
        complete_pair = (value["completion_status"], value["result"]) == ("complete", "verified_selected_pair")
        if transport_phase is None:
            if not complete_pair:
                raise ProducerConflict("Signing requires complete verified selected-pair evidence.")
        elif (value["completion_status"] != "complete" or
              value["result"] not in ("no_match", "verified_selected_pair") or
              value[transport_phase]["selected_version"] is None):
            raise ProducerConflict("Transport recovery requires a complete scoped verified member observation.")

    def recover_interrupted_intent(self):
        """Explicit operator transition after resume acquired the original lock.

        Keep INTENT unchanged. This records current uncertainty, not a historical
        upload response. No upload, adoption or signing is performed here.
        """
        if not self._publishing.acquire(blocking=False):
            raise ProducerConflict("This producer handle is already publishing.")
        try:
            self._validate_pair()
            state = self._load()
            if state["event"] != "INTENT" or state["previous"] != self._recoverable_intent:
                raise ProducerConflict("Only an intact INTENT observed on exclusive resume may be recovered.")
            self._append("CRASH_UNKNOWN", state["phase"], state["attempt"])
            self._recoverable_intent = None
            return self.status
        finally:
            self._publishing.release()

    def adopt_reconciliation_evidence(self, evidence_path: Path):
        """Check one operator file for transport adoption or final pair handoff.

        Partial observations freeze only the unresolved data member. They never
        enable record construction/signing; after receipt upload a new complete
        pair must bind both actual frozen IDs.
        """
        if not self._publishing.acquire(blocking=False):
            raise ProducerConflict("This producer handle is already publishing.")
        try:
            return self._adopt_reconciliation_evidence(evidence_path)
        finally:
            self._publishing.release()

    def _adopt_reconciliation_evidence(self, evidence_path):
        self._validate_pair()
        state = self._load()
        phase = state["phase"]
        adoption = state["event"] in ("RESULT_UNKNOWN", "CRASH_UNKNOWN") and phase in ("artifact", "receipt")
        pair_check = (phase == "commit" and state["signed"] is None and state["recovered"] and
                      state["pair_evidence"] is None and state["event"] in ("ACK", "TRANSPORT_RECONCILED"))
        if not (adoption or pair_check):
            raise ProducerConflict("The current producer phase is not eligible for checked handoff.")
        raw = read_bounded_file(plain_path(evidence_path), maximum_bytes=16_384,
                                name="operator reconciliation evidence")
        digest = hashlib.sha256(raw).hexdigest()
        try:
            evidence = ReconciliationEvidence.parse(raw).validate_scope(self._scope(state))
        except Exception:
            raise ProducerConflict("Reconciliation evidence does not match the original operation.") from None
        self._check_reconciliation_result(evidence, transport_phase=phase if adoption else None)
        value = evidence.as_value()
        target = self._path / f"reconciliation-{digest}.json"
        if target.exists():
            existing = read_bounded_file(plain_path(target), maximum_bytes=16_384,
                                         name="adopted reconciliation evidence")
            if existing != raw:
                raise ProducerConflict("Conflicting reconciliation evidence already exists.")
        else:
            write_private(target, raw, observer=lambda stage: self._notify(
                f"{phase}_evidence_{stage}"))
        self._notify(f"{phase}_evidence_checked")
        material = {"evidence_sha256": digest}
        event = "PAIR_VERIFIED"
        if adoption:
            material["file_id"] = value[phase]["selected_version"]["file_id"]
            event = "RECONCILED" if value["result"] == "verified_selected_pair" else "TRANSPORT_RECONCILED"
        self._append(event, phase, state["attempt"], reconciliation=material)
        return self.status

    def publish(self, *, uploader: B2Uploader, signing_key: Ed25519PrivateKey,
                retry_not_dispatched: bool = False) -> str:
        if (not isinstance(signing_key, Ed25519PrivateKey) or
                TrustedEd25519PublicKey.from_raw_bytes(
                    signing_key.public_key().public_bytes_raw()) != self._trusted):
            raise ProducerConflict("Checked operation signing key mismatch.")
        if not self._publishing.acquire(blocking=False):
            raise ProducerConflict("This producer handle is already publishing.")
        try:
            return self._publish(uploader=uploader, signing_key=signing_key,
                                 retry_not_dispatched=retry_not_dispatched)
        finally:
            self._publishing.release()

    def replay_frozen_commit(self, *, uploader: B2Uploader) -> str:
        if not self._publishing.acquire(blocking=False):
            raise ProducerConflict("This producer handle is already publishing.")
        try:
            return self._publish(uploader=uploader, signing_key=None,
                                 retry_not_dispatched=False, replay_frozen_commit=True)
        finally:
            self._publishing.release()

    def _publish(self, *, uploader, signing_key, retry_not_dispatched,
                 replay_frozen_commit=False):
        self._validate_pair()
        # The only production transport is I2. Test subclasses may instrument
        # upload_file; arbitrary transports/restore roles are not accepted.
        if not isinstance(uploader, B2Uploader) or uploader._config != self._config:
            raise ProducerConflict("An I2 uploader for the frozen deployment is required.")
        state = self._load()
        if state["event"] == "INTENT":
            return "RECONCILIATION_REQUIRED"
        if state["event"] in ("RESULT_UNKNOWN", "CRASH_UNKNOWN") and not (
                replay_frozen_commit and state["phase"] == "commit" and state["signed"] is not None):
            return "RECONCILIATION_REQUIRED"
        if replay_frozen_commit and not (state["event"] in ("RESULT_UNKNOWN", "CRASH_UNKNOWN") and
                                         state["phase"] == "commit" and state["signed"] is not None):
            raise ProducerConflict("No frozen unknown commit is eligible for explicit replay.")
        if state["event"] == "NOT_DISPATCHED" and not retry_not_dispatched:
            return "NOT_DISPATCHED"
        while "commit" not in state["acks"]:
            self._validate_pair()
            phase = state["phase"]
            if phase == "commit" and state["signed"] is None:
                if state["recovered"]:
                    if state["pair_evidence"] is None:
                        return "RECONCILIATION_REQUIRED"
                    self._validated_reconciliation(state["pair_evidence"], state)
                if not isinstance(signing_key, Ed25519PrivateKey) or TrustedEd25519PublicKey.from_raw_bytes(signing_key.public_key().public_bytes_raw()) != self._trusted:
                    raise ProducerConflict("Checked operation signing key mismatch.")
                record = self._record(state["acks"])
                signed = _sign_for_checked_producer(record, private_key=signing_key).to_bytes()
                verify_signed_commit(signed, trusted_public_key=self._trusted)
                self._append("SIGNED", phase, 0, signed=signed)
                state = self._load()
            # Frozen signed bytes live in the durable journal. Materialize a
            # private upload file only within this operation, once, before intent.
            if phase == "commit":
                signed_path = self._path / "commit"
                if signed_path.exists():
                    if read_bounded_file(plain_path(signed_path), maximum_bytes=MAX_SIGNED_COMMIT_BYTES, name="frozen commit") != state["signed"]:
                        raise ProducerConflict("Foreign frozen commit output.")
                else:
                    write_private(signed_path, state["signed"])
                path = signed_path
            else:
                path = self._path / phase
            expected = self._expected(phase, state["signed"])
            attempt = state["attempt"] + 1
            self._append("INTENT", phase, attempt)
            try:
                ack = uploader.upload_file(path, **expected)
                if type(ack) is not UploadAcknowledgement:
                    raise ProducerConflict("Unusable upload ACK.")
                value = asdict(ack)
                self._check_ack(value, phase, state["signed"])
            except UploadFailure as failure:
                event = "NOT_DISPATCHED" if failure.evidence is DispatchEvidence.NOT_DISPATCHED else "RESULT_UNKNOWN"
                self._append(event, phase, attempt)
                return event
            except BaseException:
                self._append("RESULT_UNKNOWN", phase, attempt)
                return "RESULT_UNKNOWN"
            self._notify(f"{phase}_ack_received")
            self._append("ACK", phase, attempt, ack=value)
            state = self._load()
        return "COMMIT_PUBLICATION_ACKNOWLEDGED"
