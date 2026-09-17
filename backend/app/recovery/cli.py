from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Sequence

from .age_tool import verify_age_tool_installation
from .audit import audit_database
from .service import cleanup_stale_staging, create_encrypted_backup, restore_encrypted_backup
from .revision import verify_runtime_repository_checkout


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Mori & Silas Home local recovery tooling.")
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
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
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
    raise AssertionError(f"Unsupported recovery command: {args.command}")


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
