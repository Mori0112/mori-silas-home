from __future__ import annotations

import argparse
import json
import os
import sys
from dataclasses import asdict
from pathlib import Path
from typing import Sequence

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey

from .age_tool import verify_age_tool_installation
from .audit import audit_database
from .service import cleanup_stale_staging, create_encrypted_backup, restore_encrypted_backup
from .revision import verify_runtime_repository_checkout
from .contracts import read_bounded_file
from .offsite_contracts import _parse_canonical_json, _require_exact_keys
from .offsite_crypto import TrustedEd25519PublicKey
from .offsite_discovery import discover, download_selected
from .offsite_producer import ProducerOperation, initialize_operational_root
from .offsite_reconciliation import ReconciliationScope, reconcile
from .offsite_supervisor import RestoreSource
from .offsite_transport import B2Credentials, B2Deployment, B2Uploader, Role


EXIT_BY_STATUS = {
    "NOT_DISPATCHED": 10,
    "RESULT_UNKNOWN": 11,
    "RECONCILIATION_REQUIRED": 12,
    "CONFLICT": 13,
    "INCOMPLETE": 14,
    "NO_MATCH": 15,
}


class RoleEnvironmentError(ValueError):
    """An offsite command inherited secrets from an incompatible role."""


class _ArgumentParser(argparse.ArgumentParser):
    def error(self, message):
        # argparse's default error includes rejected argv values.
        self.exit(2, json.dumps({"status": "ERROR", "error_type": "ArgumentError"},
                                sort_keys=True) + "\n")


def build_parser() -> argparse.ArgumentParser:
    parser = _ArgumentParser(description="Mori & Silas Home local recovery tooling.")
    subparsers = parser.add_subparsers(dest="command", required=True)

    backup = subparsers.add_parser("backup", help="Create a verified encrypted local artifact.")
    backup.add_argument("--database", type=Path, required=True)
    backup.add_argument("--artifact", type=Path, required=True)
    backup.add_argument("--receipt", type=Path, required=True)
    backup.add_argument("--repository-revision", required=True)
    _add_verified_age_arguments(backup)
    backup.add_argument("--recipient", action="append", required=True)

    restore = subparsers.add_parser("restore", help="Restore to a new database path.")
    restore.add_argument("--artifact", type=Path, required=True)
    restore.add_argument("--receipt", type=Path, required=True)
    restore.add_argument("--identity", type=Path, required=True)
    restore.add_argument("--target", type=Path, required=True)
    restore.add_argument("--repository-revision", required=True)
    _add_verified_age_arguments(restore)

    verify = subparsers.add_parser("verify", help="Audit an existing authoritative database.")
    verify.add_argument("--database", type=Path, required=True)
    verify.add_argument("--repository-revision", required=True)
    verify_tool = subparsers.add_parser(
        "verify-tool",
        help="Bind a runtime age executable to its locked official release evidence.",
    )
    _add_verified_age_arguments(verify_tool)
    cleanup = subparsers.add_parser(
        "cleanup-staging",
        help="Explicitly remove a strictly owned target-bound stale stage.",
    )
    cleanup.add_argument("--target", type=Path, required=True)
    cleanup.add_argument("--operation", choices=("backup", "restore"), required=True)

    offsite_init = subparsers.add_parser("offsite-init", help="Initialize a private offsite operational root.")
    offsite_init.add_argument("--operational-root", type=Path, required=True)
    offsite_init.add_argument("--repository-revision", required=True)

    create = subparsers.add_parser("offsite-create", help="Create an operation from an existing D-1A pair.")
    _add_producer_arguments(create, backup=False)
    create.add_argument("--artifact", type=Path, required=True)
    create.add_argument("--receipt", type=Path, required=True)

    for name, help_text in (
        ("offsite-status", "Inspect one local producer operation."),
        ("offsite-export-scope", "Export non-secret verifier reconciliation scope."),
        ("offsite-recover-intent", "Explicitly mark an intact interrupted intent as unknown."),
        ("offsite-import-evidence", "Explicitly adopt checked verifier evidence."),
        ("offsite-publish", "Run ordered producer publication."),
        ("offsite-replay-commit", "Explicitly replay the exact frozen signed commit."),
    ):
        command = subparsers.add_parser(name, help=help_text)
        _add_producer_arguments(command, backup=True)
        if name == "offsite-export-scope":
            command.add_argument("--output", type=Path, required=True)
        elif name == "offsite-import-evidence":
            command.add_argument("--evidence", type=Path, required=True)
        elif name == "offsite-publish":
            command.add_argument("--signing-private-key", type=Path, required=True)
            command.add_argument("--retry-not-dispatched", action="store_true")

    reconcile_command = subparsers.add_parser("offsite-reconcile", help="Run independent scoped reconciliation.")
    _add_verifier_arguments(reconcile_command)
    reconcile_command.add_argument("--scope", type=Path, required=True)
    reconcile_command.add_argument("--evidence-output", type=Path, required=True)

    discovery = subparsers.add_parser("offsite-discover", help="Discover signed offsite candidates.")
    _add_verifier_arguments(discovery)

    download = subparsers.add_parser("offsite-download", help="Explicitly select and download exact versions.")
    _add_verifier_arguments(download)
    download.add_argument("--backup-id", required=True)
    download.add_argument("--record-digest", required=True)
    download.add_argument("--artifact-output", type=Path, required=True)
    download.add_argument("--receipt-output", type=Path, required=True)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return _run(args)
    except Exception as error:
        print(json.dumps({"status": "ERROR", "error_type": type(error).__name__},
                         sort_keys=True), file=sys.stderr)
        return 2


def _run(args) -> int:
    if args.command.startswith("offsite-"):
        role = Role.RESTORE if args.command in {
            "offsite-reconcile", "offsite-discover", "offsite-download",
        } else Role.UPLOADER
        _check_role_environment(role)
    age_tool = None
    if args.command in ("backup", "restore", "verify-tool"):
        age_tool = verify_age_tool_installation(
            lock_path=args.age_lock,
            platform=args.age_platform,
            artifact_path=args.age_artifact,
            proof_path=args.age_proof,
            age_binary=args.age_binary,
        )
    if args.command == "verify-tool":
        print(json.dumps(age_tool.receipt_evidence(), sort_keys=True))
        return 0
    if args.command == "backup":
        revision_evidence = verify_runtime_repository_checkout(
            requested_revision=args.repository_revision,
        )
        result = create_encrypted_backup(
            source_database_path=args.database,
            encrypted_artifact_path=args.artifact,
            receipt_path=args.receipt,
            repository_revision=revision_evidence,
            age_tool=age_tool,
            recipients=args.recipient,
        )
        print(result.receipt.to_bytes().decode("utf-8"))
        return 0
    if args.command == "restore":
        revision_evidence = verify_runtime_repository_checkout(
            requested_revision=args.repository_revision,
        )
        result = restore_encrypted_backup(
            encrypted_artifact_path=args.artifact,
            receipt_path=args.receipt,
            identity_path=args.identity,
            target_database_path=args.target,
            repository_revision=revision_evidence,
            age_tool=age_tool,
        )
        print(json.dumps({"restored": True, "backup_id": result.manifest.backup_id}))
        return 0
    if args.command == "verify":
        revision_evidence = verify_runtime_repository_checkout(
            requested_revision=args.repository_revision,
        )
        result = audit_database(
            args.database,
            repository_revision=revision_evidence,
        )
        print(json.dumps({"verified": True, "counts": result.counts}, sort_keys=True))
        return 0
    if args.command == "cleanup-staging":
        removed = cleanup_stale_staging(args.target, operation=args.operation)
        print(json.dumps({"removed_owned_stage": bool(removed)}, sort_keys=True))
        return 0
    if args.command == "offsite-init":
        initialize_operational_root(args.operational_root,
                                    requested_revision=args.repository_revision)
        return _emit("success", operation="root_initialized")
    if args.command.startswith("offsite-"):
        deployment = _load_deployment(args.deployment)
        trusted = _load_public_key(args.trusted_public_key)
    if args.command == "offsite-create":
        with ProducerOperation.create(
                operational_root=args.operational_root, artifact_path=args.artifact,
                receipt_path=args.receipt, deployment=deployment,
                trusted_public_key=trusted,
                requested_revision=args.repository_revision) as operation:
            return _emit("success", operation="created", backup_id=operation._descriptor["backup_id"],
                         local_operation_id=operation._descriptor["local_operation_id"])
    if args.command in {"offsite-status", "offsite-export-scope", "offsite-import-evidence",
                        "offsite-publish", "offsite-replay-commit", "offsite-recover-intent"}:
        with ProducerOperation.resume(
                operational_root=args.operational_root, backup_id=args.backup_id,
                deployment=deployment, trusted_public_key=trusted,
                requested_revision=args.repository_revision) as operation:
            if args.command == "offsite-status":
                status = operation.status
                return _emit(status, backup_id=args.backup_id)
            if args.command == "offsite-export-scope":
                operation.export_reconciliation_scope(args.output)
                return _emit("success", operation="scope_exported", backup_id=args.backup_id)
            if args.command == "offsite-recover-intent":
                status = operation.recover_interrupted_intent()
                return _emit(status, operation="crash_unknown_recorded", backup_id=args.backup_id)
            if args.command == "offsite-import-evidence":
                status = operation.adopt_reconciliation_evidence(args.evidence)
                return _emit(status, operation="evidence_adopted", backup_id=args.backup_id)
            uploader = B2Uploader(deployment, _credentials(Role.UPLOADER))
            try:
                if args.command == "offsite-replay-commit":
                    status = operation.replay_frozen_commit(uploader=uploader)
                else:
                    key = _load_private_key(args.signing_private_key)
                    status = operation.publish(
                        uploader=uploader, signing_key=key,
                        retry_not_dispatched=args.retry_not_dispatched)
            finally:
                uploader.close()
            return _emit(status, backup_id=args.backup_id)
    if args.command in {"offsite-reconcile", "offsite-discover", "offsite-download"}:
        source = RestoreSource(deployment, _credentials(Role.RESTORE))
        common = dict(transport=source, deployment=deployment,
                      trusted_public_key=trusted,
                      requested_revision=args.repository_revision)
        if args.command == "offsite-reconcile":
            scope = ReconciliationScope.read_file(
                args.scope, deployment=deployment, trusted_public_key=trusted)
            result = reconcile(scope=scope, **common)
            result.evidence.write_file(args.evidence_output)
            value = result.evidence.as_value()
            status = {"verified_selected_pair": "verified", "conflict": "CONFLICT",
                      "incomplete": "INCOMPLETE", "no_match": "NO_MATCH"}[value["result"]]
            return _emit(status, completion_status=value["completion_status"],
                         result=value["result"], frozen_commit_status=result.frozen_commit_status)
        found = discover(**common)
        if args.command == "offsite-discover":
            status = "INCOMPLETE" if found.completion_status == "incomplete" else (
                "CONFLICT" if found.conflicts else "success")
            candidates = [{"backup_id": c.backup_id, "record_digest": c.record_digest,
                           "backup_created_at_ms": c.backup_created_at_ms,
                           "commit_file_ids": list(c.commit_file_ids)} for c in found.candidates]
            return _emit(status, completion_status=found.completion_status,
                         conflicts=list(found.conflicts), candidates=candidates)
        selection = found.select(backup_id=args.backup_id,
                                 record_digest=args.record_digest)
        result = download_selected(
            selection=selection, artifact_path=args.artifact_output,
            receipt_path=args.receipt_output,
            **common)
        return _emit("verified", backup_id=result.backup_id,
                     record_digest=result.record_digest,
                     content_status=result.content_status,
                     discovery_completion_status=result.discovery_completion_status,
                     protection={
                         "status": result.protection.status,
                         "observed_at_ms": result.protection.versions[0].observed_at_ms,
                         "protected_until_ms": result.protection.protected_until_ms,
                         "versions": {
                             name: asdict(check) for name, check in zip(
                                 ("artifact", "receipt", "commit"), result.protection.versions)
                         },
                     })
    raise AssertionError(f"Unsupported recovery command: {args.command}")


def _emit(status: str, **values) -> int:
    print(json.dumps({"status": status, **values}, sort_keys=True))
    return EXIT_BY_STATUS.get(status, 0)


def _load_deployment(path: Path) -> B2Deployment:
    raw = read_bounded_file(path, maximum_bytes=8192, name="offsite deployment")
    value = _parse_canonical_json(raw, maximum_bytes=8192, maximum_depth=2,
                                  name="offsite deployment")
    _require_exact_keys(value, set(B2Deployment.__dataclass_fields__), "offsite deployment")
    return B2Deployment(**value)


def _load_public_key(path: Path) -> TrustedEd25519PublicKey:
    raw = read_bounded_file(path, maximum_bytes=4096, name="trusted public key")
    key = serialization.load_pem_public_key(raw)
    if not isinstance(key, Ed25519PublicKey):
        raise ValueError("Trusted public key must be Ed25519.")
    return TrustedEd25519PublicKey.from_raw_bytes(key.public_bytes_raw())


def _load_private_key(path: Path) -> Ed25519PrivateKey:
    raw = read_bounded_file(path, maximum_bytes=16_384, name="signing private key")
    password = os.environ.get("HOME_RECOVERY_SIGNING_KEY_PASSPHRASE")
    key = serialization.load_pem_private_key(
        raw, password=None if password is None else password.encode("utf-8"))
    if not isinstance(key, Ed25519PrivateKey):
        raise ValueError("Signing private key must be Ed25519.")
    return key


def _check_role_environment(role: Role) -> None:
    # Check presence, including empty values, before any file/network/signing
    # operation. This is a launch-environment guard, not an OS security sandbox.
    forbidden = ("HOME_RECOVERY_B2_RESTORE_",) if role is Role.UPLOADER else (
        "HOME_RECOVERY_B2_UPLOADER_", "HOME_RECOVERY_SIGNING_", "HOME_RECOVERY_SIGNER_",
    )
    if any(name.upper().startswith(forbidden) for name in os.environ):
        raise RoleEnvironmentError("Incompatible offsite role environment.")


def _credentials(role: Role) -> B2Credentials:
    _check_role_environment(role)
    prefix = "HOME_RECOVERY_B2_UPLOADER" if role is Role.UPLOADER else "HOME_RECOVERY_B2_RESTORE"
    key_id, key = os.environ.get(prefix + "_KEY_ID"), os.environ.get(prefix + "_APPLICATION_KEY")
    if key_id is None or key is None:
        raise ValueError("Required role-specific credential environment is unavailable.")
    return B2Credentials(role, key_id, key)


def _add_common_offsite_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--deployment", type=Path, required=True)
    parser.add_argument("--trusted-public-key", type=Path, required=True)
    parser.add_argument("--repository-revision", required=True)


def _add_producer_arguments(parser: argparse.ArgumentParser, *, backup: bool) -> None:
    _add_common_offsite_arguments(parser)
    parser.add_argument("--operational-root", type=Path, required=True)
    if backup:
        parser.add_argument("--backup-id", required=True)


def _add_verifier_arguments(parser: argparse.ArgumentParser) -> None:
    _add_common_offsite_arguments(parser)


def _add_verified_age_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--age-lock",
        type=Path,
        default=Path(__file__).resolve().parents[2] / "recovery-tools.lock.json",
    )
    parser.add_argument("--age-platform", required=True)
    parser.add_argument("--age-artifact", type=Path, required=True)
    parser.add_argument("--age-proof", type=Path, required=True)
    parser.add_argument("--age-binary", type=Path, required=True)


if __name__ == "__main__":
    raise SystemExit(main())
