from __future__ import annotations

import re
import subprocess
from dataclasses import dataclass
from pathlib import Path


REVISION_EVIDENCE_CONTRACT_VERSION = "home-runtime-checkout-revision-v2"
_FULL_REVISION = re.compile(r"^[0-9a-f]{40}$")
_RUNTIME_SOURCE_ROOT = Path(__file__).resolve().parents[3]


class RevisionEvidenceError(RuntimeError):
    """Raised when checkout provenance cannot be bound to a clean Git HEAD."""


@dataclass(frozen=True, slots=True, init=False)
class VerifiedRepositoryRevision:
    """Opaque evidence issued only after inspecting a source checkout."""

    revision: str
    contract_version: str
    repository_root: Path

    @classmethod
    def _from_verification(
        cls, revision: str, repository_root: Path
    ) -> VerifiedRepositoryRevision:
        instance = object.__new__(cls)
        object.__setattr__(instance, "revision", revision)
        object.__setattr__(
            instance, "contract_version", REVISION_EVIDENCE_CONTRACT_VERSION
        )
        object.__setattr__(instance, "repository_root", repository_root)
        return instance


def verify_runtime_repository_checkout(
    *, requested_revision: str
) -> VerifiedRepositoryRevision:
    """Bind recovery execution to the checkout containing this package."""

    return _verify_repository_checkout(
        repository_root=_RUNTIME_SOURCE_ROOT,
        requested_revision=requested_revision,
    )


def _verify_repository_checkout(
    *, repository_root: str | Path, requested_revision: str
) -> VerifiedRepositoryRevision:

    if type(requested_revision) is not str or not _FULL_REVISION.fullmatch(
        requested_revision
    ):
        raise RevisionEvidenceError("Requested repository revision is invalid.")
    root = Path(repository_root).expanduser().resolve(strict=True)
    if not root.is_dir():
        raise RevisionEvidenceError("Repository root is not a directory.")
    if _git(root, "rev-parse", "--is-inside-work-tree") != "true":
        raise RevisionEvidenceError("Repository root is not a Git worktree.")
    # Avoid round-tripping a Unicode Windows path through Git's output
    # encoding. An empty prefix proves that cwd is the checkout root.
    if _git(root, "rev-parse", "--show-prefix"):
        raise RevisionEvidenceError("Revision evidence must use the checkout root.")
    head = _git(root, "rev-parse", "--verify", "HEAD")
    if not _FULL_REVISION.fullmatch(head):
        raise RevisionEvidenceError("Git HEAD is not a full lowercase commit SHA.")
    if head != requested_revision:
        raise RevisionEvidenceError("Requested revision does not match Git HEAD.")
    tracked_status = _git(
        root,
        "status",
        "--porcelain=v1",
        "--untracked-files=no",
    )
    if tracked_status:
        raise RevisionEvidenceError(
            "Tracked source changes prevent clean Git HEAD provenance."
        )
    untracked_application_source = _git(
        root,
        "ls-files",
        "--others",
        "--exclude-standard",
        "--",
        "backend/app",
    )
    if untracked_application_source:
        raise RevisionEvidenceError(
            "Untracked application source prevents clean Git HEAD provenance."
        )
    expected_migrations = root / "backend" / "app" / "db" / "migrations"
    runtime_migrations = Path(__file__).resolve().parents[1] / "db" / "migrations"
    if (
        not expected_migrations.is_dir()
        or runtime_migrations.resolve(strict=True) != expected_migrations.resolve(strict=True)
    ):
        raise RevisionEvidenceError(
            "Recovery migrations do not belong to the executing checkout."
        )
    return VerifiedRepositoryRevision._from_verification(head, root)


def require_verified_revision(
    evidence: VerifiedRepositoryRevision,
) -> VerifiedRepositoryRevision:
    if type(evidence) is not VerifiedRepositoryRevision:
        raise TypeError("Recovery operations require verified revision evidence.")
    if (
        evidence.contract_version != REVISION_EVIDENCE_CONTRACT_VERSION
        or not _FULL_REVISION.fullmatch(evidence.revision)
        or not evidence.repository_root.is_absolute()
    ):
        raise RevisionEvidenceError("Repository revision evidence is malformed.")
    if evidence.repository_root.resolve(strict=True) != _RUNTIME_SOURCE_ROOT:
        raise RevisionEvidenceError(
            "Revision evidence belongs to a foreign repository checkout."
        )
    current = verify_runtime_repository_checkout(
        requested_revision=evidence.revision,
    )
    if current != evidence:
        raise RevisionEvidenceError("Repository revision evidence changed after issue.")
    return current


def _git(root: Path, *arguments: str) -> str:
    try:
        result = subprocess.run(
            ("git", "-C", str(root), *arguments),
            check=True,
            capture_output=True,
            text=True,
            timeout=30,
        )
    except (OSError, subprocess.SubprocessError) as error:
        raise RevisionEvidenceError("Git revision evidence could not be verified.") from error
    return result.stdout.strip()
