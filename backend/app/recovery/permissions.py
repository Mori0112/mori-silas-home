from __future__ import annotations

import csv
import io
import os
import subprocess
from pathlib import Path


class RecoveryPermissionError(RuntimeError):
    """Raised when private recovery staging cannot be restricted."""


def restrict_private_path(path: Path, *, directory: bool) -> None:
    if os.name != "nt":
        try:
            os.chmod(path, 0o700 if directory else 0o600)
        except OSError as error:
            raise RecoveryPermissionError(
                "Recovery path permissions could not be restricted."
            ) from error
        return

    sid = _current_windows_sid()
    inheritance = "(OI)(CI)F" if directory else "F"
    _run_acl(("icacls", str(path), "/inheritance:r"))
    _run_acl(("icacls", str(path), "/grant:r", f"*{sid}:{inheritance}"))


def _current_windows_sid() -> str:
    try:
        result = subprocess.run(
            ("whoami", "/user", "/fo", "csv", "/nh"),
            check=True,
            capture_output=True,
            text=True,
            timeout=10,
        )
        row = next(csv.reader(io.StringIO(result.stdout)))
    except (OSError, subprocess.SubprocessError, StopIteration, csv.Error) as error:
        raise RecoveryPermissionError("Current Windows identity could not be resolved.") from error
    if len(row) < 2 or not row[1].startswith("S-1-"):
        raise RecoveryPermissionError("Current Windows SID is invalid.")
    return row[1]


def _run_acl(command: tuple[str, ...]) -> None:
    try:
        subprocess.run(
            command,
            check=True,
            capture_output=True,
            text=True,
            timeout=10,
        )
    except (OSError, subprocess.SubprocessError) as error:
        raise RecoveryPermissionError("Recovery Windows ACL restriction failed.") from error
