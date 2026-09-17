from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import tarfile
import tempfile
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import BinaryIO, Sequence

from .contracts import (
    AGE_TOOL_VERSION,
    RECOVERY_TOOL_LOCK_CONTRACT_VERSION,
    RECOVERY_TOOL_VERIFICATION_CONTRACT_VERSION,
    RecoveryContractError,
    canonical_json_bytes,
)


_PQ_RECIPIENT = re.compile(r"^age1pq1[023456789acdefghjklmnpqrstuvwxyz]{1,4090}$")
_ARTIFACT_NAME = re.compile(
    r"^age-v[0-9]+\.[0-9]+\.[0-9]+-[a-z0-9-]+\.(?:tar\.gz|zip)$"
)


class AgeToolError(RuntimeError):
    """Raised when verified age tooling or an age operation fails."""


@dataclass(frozen=True, slots=True)
class AgeToolArtifact:
    platform: str
    name: str
    sha256: str
    proof_sha256: str


@dataclass(frozen=True, slots=True)
class AgeToolLock:
    version: str
    artifacts: tuple[AgeToolArtifact, ...]


@dataclass(frozen=True, slots=True, init=False)
class VerifiedAgeTool:
    """Opaque evidence that an executable matches a locked official archive."""

    binary_path: Path
    platform: str
    artifact_name: str
    artifact_sha256: str
    proof_sha256: str
    executable_sha256: str
    version: str

    @classmethod
    def _from_verification(
        cls,
        *,
        binary_path: Path,
        artifact: AgeToolArtifact,
        executable_sha256: str,
    ) -> VerifiedAgeTool:
        instance = object.__new__(cls)
        object.__setattr__(instance, "binary_path", binary_path)
        object.__setattr__(instance, "platform", artifact.platform)
        object.__setattr__(instance, "artifact_name", artifact.name)
        object.__setattr__(instance, "artifact_sha256", artifact.sha256)
        object.__setattr__(instance, "proof_sha256", artifact.proof_sha256)
        object.__setattr__(instance, "executable_sha256", executable_sha256)
        object.__setattr__(instance, "version", AGE_TOOL_VERSION)
        return instance

    def receipt_evidence(self) -> dict[str, str]:
        return {
            "artifact_name": self.artifact_name,
            "artifact_sha256": self.artifact_sha256,
            "contract_version": RECOVERY_TOOL_VERIFICATION_CONTRACT_VERSION,
            "executable_sha256": self.executable_sha256,
            "platform": self.platform,
            "proof_sha256": self.proof_sha256,
            "tool": "age",
            "version": self.version,
        }


def validate_public_recipients(recipients: Sequence[str]) -> tuple[str, ...]:
    if not recipients or len(recipients) > 8:
        raise RecoveryContractError(
            "At least one bounded age public recipient is required."
        )
    normalized: list[str] = []
    for recipient in recipients:
        if (
            type(recipient) is not str
            or len(recipient.encode("ascii", errors="ignore")) > 4096
            or not _PQ_RECIPIENT.fullmatch(recipient)
        ):
            raise RecoveryContractError(
                "Only native age post-quantum public recipients are accepted."
            )
        normalized.append(recipient)
    if len(set(normalized)) != len(normalized):
        raise RecoveryContractError("Duplicate age recipients are not allowed.")
    return tuple(normalized)


def load_tool_lock(path: Path) -> AgeToolLock:
    try:
        raw = path.read_bytes()
        value = json.loads(raw.decode("utf-8"))
        canonical = canonical_json_bytes(value)
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, RecoveryContractError) as error:
        raise AgeToolError("Recovery tool lock is unavailable or malformed.") from error
    if raw not in (canonical, canonical + b"\n"):
        raise AgeToolError("Recovery tool lock is not canonically encoded.")
    if type(value) is not dict or set(value) != {
        "artifacts",
        "contract_version",
        "tool",
        "version",
    }:
        raise AgeToolError("Recovery tool lock has an unexpected field set.")
    if (
        value["contract_version"] != RECOVERY_TOOL_LOCK_CONTRACT_VERSION
        or value["tool"] != "age"
        or value["version"] != AGE_TOOL_VERSION
        or type(value["artifacts"]) is not list
    ):
        raise AgeToolError("Recovery tool lock contract is unsupported.")
    artifacts: list[AgeToolArtifact] = []
    platforms: set[str] = set()
    for item in value["artifacts"]:
        if type(item) is not dict or set(item) != {
            "name",
            "platform",
            "proof_sha256",
            "sha256",
        }:
            raise AgeToolError("Recovery tool lock artifact is malformed.")
        platform = item["platform"]
        name = item["name"]
        if (
            type(platform) is not str
            or not platform
            or platform in platforms
            or type(name) is not str
            or not _ARTIFACT_NAME.fullmatch(name)
        ):
            raise AgeToolError("Recovery tool lock artifact identity is invalid.")
        artifacts.append(
            AgeToolArtifact(
                platform,
                name,
                _require_digest(item["sha256"]),
                _require_digest(item["proof_sha256"]),
            )
        )
        platforms.add(platform)
    if not artifacts:
        raise AgeToolError("Recovery tool lock has no artifacts.")
    return AgeToolLock(value["version"], tuple(artifacts))


def verify_age_tool_installation(
    *,
    lock_path: Path,
    platform: str,
    artifact_path: Path,
    proof_path: Path,
    age_binary: Path,
) -> VerifiedAgeTool:
    lock = load_tool_lock(lock_path)
    artifact = next((item for item in lock.artifacts if item.platform == platform), None)
    if artifact is None:
        raise AgeToolError("Recovery tool platform is not present in the lock.")
    if artifact_path.name != artifact.name:
        raise AgeToolError("Downloaded age artifact name does not match the tool lock.")
    if proof_path.name != f"{artifact.name}.proof":
        raise AgeToolError("Downloaded age proof name does not match the tool lock.")
    if _sha256_path(artifact_path) != artifact.sha256:
        raise AgeToolError("Downloaded age artifact hash does not match the tool lock.")
    if _sha256_path(proof_path) != artifact.proof_sha256:
        raise AgeToolError("Downloaded age proof hash does not match the tool lock.")
    expected_executable_digest = _archive_executable_digest(artifact_path, platform)
    if not age_binary.is_file() or age_binary.is_symlink():
        raise AgeToolError("Runtime age executable is not a regular file.")
    executable_digest = _sha256_path(age_binary)
    if executable_digest != expected_executable_digest:
        raise AgeToolError(
            "Runtime age executable does not match the verified official archive."
        )
    _verify_age_binary_version(age_binary)
    return VerifiedAgeTool._from_verification(
        binary_path=age_binary.resolve(),
        artifact=artifact,
        executable_sha256=executable_digest,
    )


def encrypt_with_age(
    *,
    age_tool: VerifiedAgeTool,
    recipients: Sequence[str],
    plaintext_path: Path,
    ciphertext_path: Path,
) -> None:
    _require_current_verified_tool(age_tool)
    public_recipients = validate_public_recipients(recipients)
    command = [str(age_tool.binary_path), "--encrypt"]
    for recipient in public_recipients:
        command.extend(("--recipient", recipient))
    command.extend(("--output", str(ciphertext_path), str(plaintext_path)))
    _run(tuple(command))


def decrypt_with_age(
    *,
    age_tool: VerifiedAgeTool,
    identity_path: Path,
    ciphertext_path: Path,
    plaintext_path: Path,
    maximum_plaintext_bytes: int,
) -> None:
    _require_current_verified_tool(age_tool)
    if not identity_path.is_file() or identity_path.is_symlink():
        raise AgeToolError("Restore identity must be an existing regular file.")
    if maximum_plaintext_bytes < 1:
        raise ValueError("maximum_plaintext_bytes must be positive.")
    command = (
        str(age_tool.binary_path),
        "--decrypt",
        "--identity",
        str(identity_path),
        str(ciphertext_path),
    )
    environment = _age_environment()
    process: subprocess.Popen[bytes] | None = None
    completed = False
    output_created = False
    try:
        with tempfile.TemporaryFile(mode="w+b") as diagnostics, plaintext_path.open(
            "xb"
        ) as target:
            output_created = True
            process = subprocess.Popen(
                command,
                stdout=subprocess.PIPE,
                stderr=diagnostics,
                env=environment,
            )
            assert process.stdout is not None
            written = 0
            while chunk := process.stdout.read(1024 * 1024):
                written += len(chunk)
                if written > maximum_plaintext_bytes:
                    if process.poll() is None:
                        process.kill()
                    process.wait(timeout=30)
                    raise AgeToolError(
                        "Decrypted recovery envelope exceeds its size bound."
                    )
                target.write(chunk)
            return_code = process.wait(timeout=120)
            if return_code != 0:
                raise AgeToolError("The verified age decryption failed.")
            completed = True
    except (OSError, subprocess.SubprocessError) as error:
        if process is not None and process.poll() is None:
            process.kill()
            process.wait(timeout=30)
        raise AgeToolError("The verified age decryption failed.") from error
    except Exception:
        if process is not None and process.poll() is None:
            process.kill()
            process.wait(timeout=30)
        raise
    finally:
        if process is not None and process.stdout is not None:
            process.stdout.close()
        if output_created and not completed and plaintext_path.exists():
            try:
                plaintext_path.unlink()
            except OSError as cleanup_error:
                raise AgeToolError(
                    "Partial decrypted recovery material could not be removed."
                ) from cleanup_error


def _require_current_verified_tool(age_tool: VerifiedAgeTool) -> None:
    if type(age_tool) is not VerifiedAgeTool:
        raise TypeError("Recovery operations require VerifiedAgeTool evidence.")
    if _sha256_path(age_tool.binary_path) != age_tool.executable_sha256:
        raise AgeToolError("Verified runtime age executable changed after verification.")
    _verify_age_binary_version(age_tool.binary_path)


def _archive_executable_digest(artifact_path: Path, platform: str) -> str:
    expected = "age/age.exe" if platform.startswith("windows-") else "age/age"
    try:
        if artifact_path.name.endswith(".zip"):
            with zipfile.ZipFile(artifact_path, "r") as archive:
                if archive.namelist().count(expected) != 1:
                    raise AgeToolError("Official archive has an unexpected age member set.")
                with archive.open(expected, "r") as source:
                    return _sha256_stream(source)
        with tarfile.open(artifact_path, "r:gz") as archive:
            members = [member for member in archive.getmembers() if member.name == expected]
            if len(members) != 1 or not members[0].isfile():
                raise AgeToolError("Official archive has an unexpected age member set.")
            source = archive.extractfile(members[0])
            if source is None:
                raise AgeToolError("Official archive age member is unreadable.")
            with source:
                return _sha256_stream(source)
    except (OSError, zipfile.BadZipFile, tarfile.TarError) as error:
        raise AgeToolError("Official age archive cannot be inspected.") from error


def _verify_age_binary_version(age_binary: Path) -> None:
    result = _run((str(age_binary), "--version"))
    version_line = (result.stdout or result.stderr).strip().splitlines()
    if not version_line or version_line[0].strip() not in (
        AGE_TOOL_VERSION,
        f"v{AGE_TOOL_VERSION}",
    ):
        raise AgeToolError("age executable version does not match the recovery lock.")


def _sha256_path(path: Path) -> str:
    try:
        with path.open("rb") as source:
            return _sha256_stream(source)
    except OSError as error:
        raise AgeToolError("Recovery tool evidence file is unavailable.") from error


def _sha256_stream(source: BinaryIO) -> str:
    digest = hashlib.sha256()
    while chunk := source.read(1024 * 1024):
        digest.update(chunk)
    return digest.hexdigest()


def _run(command: tuple[str, ...]) -> subprocess.CompletedProcess[str]:
    environment = _age_environment()
    try:
        return subprocess.run(
            command,
            check=True,
            capture_output=True,
            text=True,
            timeout=120,
            env=environment,
        )
    except (OSError, subprocess.SubprocessError) as error:
        raise AgeToolError("The verified age operation failed.") from error


def _age_environment() -> dict[str, str]:
    environment = os.environ.copy()
    environment.pop("AGE_IDENTITIES", None)
    environment.pop("AGE_PLUGIN", None)
    return environment


def _require_digest(value: object) -> str:
    if (
        type(value) is not str
        or len(value) != 64
        or any(character not in "0123456789abcdef" for character in value)
    ):
        raise AgeToolError("Recovery tool artifact digest is invalid.")
    return value
