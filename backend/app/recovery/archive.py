from __future__ import annotations

import hashlib
import shutil
import stat
import struct
import zipfile
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

from .contracts import (
    DATABASE_MEMBER_NAME,
    MANIFEST_MEMBER_NAME,
    MAX_DATABASE_BYTES,
    MAX_PRIVATE_MANIFEST_BYTES,
    MAX_RECOVERY_ENVELOPE_BYTES,
    PrivateRecoveryManifest,
    RecoveryContractError,
)
from .permissions import restrict_private_path


MAX_TOTAL_UNCOMPRESSED_BYTES = MAX_DATABASE_BYTES + MAX_PRIVATE_MANIFEST_BYTES
MAX_COMPRESSION_RATIO = 20
MAX_CENTRAL_DIRECTORY_BYTES = 4_096
MAX_ZIP64_EOCD_BYTES = 1_024
_EXPECTED_MEMBERS = frozenset((MANIFEST_MEMBER_NAME, DATABASE_MEMBER_NAME))
_EOCD_SIGNATURE = b"PK\x05\x06"
_ZIP64_EOCD_SIGNATURE = b"PK\x06\x06"
_ZIP64_LOCATOR_SIGNATURE = b"PK\x06\x07"


class RecoveryArchiveError(RuntimeError):
    """Raised when a recovery envelope is unsafe or inconsistent."""


@dataclass(frozen=True, slots=True)
class ExtractedRecoveryEnvelope:
    manifest: PrivateRecoveryManifest
    database_path: Path


def create_recovery_envelope(
    *,
    database_path: Path,
    manifest: PrivateRecoveryManifest,
    output_path: Path,
) -> Path:
    database_size = database_path.stat().st_size
    if database_size != manifest.database_size_bytes or database_size > MAX_DATABASE_BYTES:
        raise RecoveryArchiveError("Database size does not match the private manifest.")
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(
        output_path,
        "w",
        compression=zipfile.ZIP_STORED,
        allowZip64=True,
    ) as archive:
        _write_bytes(archive, MANIFEST_MEMBER_NAME, manifest.to_bytes())
        _write_file(archive, DATABASE_MEMBER_NAME, database_path)
    return output_path


def inspect_recovery_envelope(envelope_path: Path) -> PrivateRecoveryManifest:
    _require_bounded_envelope(envelope_path)
    _preflight_zip_inventory(envelope_path)
    try:
        with zipfile.ZipFile(envelope_path, "r") as archive:
            members = _validated_members(archive)
            raw_manifest = _read_bounded(
                archive,
                members[MANIFEST_MEMBER_NAME],
                MAX_PRIVATE_MANIFEST_BYTES,
            )
            manifest = PrivateRecoveryManifest.parse(raw_manifest)
            database = members[DATABASE_MEMBER_NAME]
            if database.file_size != manifest.database_size_bytes:
                raise RecoveryArchiveError(
                    "Database member size does not match the private manifest."
                )
            return manifest
    except (OSError, zipfile.BadZipFile, RecoveryContractError) as error:
        if isinstance(error, RecoveryArchiveError):
            raise
        raise RecoveryArchiveError("Recovery envelope is invalid.") from error


def extract_recovery_envelope(
    *,
    envelope_path: Path,
    destination_directory: Path,
) -> ExtractedRecoveryEnvelope:
    _require_bounded_envelope(envelope_path)
    _preflight_zip_inventory(envelope_path)
    destination_directory.mkdir(parents=False, exist_ok=False)
    database_path = destination_directory / DATABASE_MEMBER_NAME
    try:
        with zipfile.ZipFile(envelope_path, "r") as archive:
            members = _validated_members(archive)
            raw_manifest = _read_bounded(
                archive,
                members[MANIFEST_MEMBER_NAME],
                MAX_PRIVATE_MANIFEST_BYTES,
            )
            manifest = PrivateRecoveryManifest.parse(raw_manifest)
            database_member = members[DATABASE_MEMBER_NAME]
            if database_member.file_size != manifest.database_size_bytes:
                raise RecoveryArchiveError(
                    "Database member size does not match the private manifest."
                )
            digest = hashlib.sha256()
            written = 0
            with archive.open(database_member, "r") as source, database_path.open(
                "xb"
            ) as target:
                while chunk := source.read(1024 * 1024):
                    written += len(chunk)
                    if written > MAX_DATABASE_BYTES:
                        raise RecoveryArchiveError("Database member exceeds its size limit.")
                    target.write(chunk)
                    digest.update(chunk)
            if (
                written != manifest.database_size_bytes
                or digest.hexdigest() != manifest.database_sha256
            ):
                raise RecoveryArchiveError(
                    "Database member does not match the private manifest digest."
                )
        restrict_private_path(database_path, directory=False)
        return ExtractedRecoveryEnvelope(manifest, database_path)
    except Exception:
        try:
            shutil.rmtree(destination_directory)
        except OSError as cleanup_error:
            raise RecoveryArchiveError(
                "Recovery extraction failed and plaintext cleanup also failed."
            ) from cleanup_error
        raise


def _require_bounded_envelope(envelope_path: Path) -> None:
    try:
        if not envelope_path.is_file() or envelope_path.is_symlink():
            raise RecoveryArchiveError("Recovery envelope must be a regular file.")
        if envelope_path.stat().st_size > MAX_RECOVERY_ENVELOPE_BYTES:
            raise RecoveryArchiveError("Recovery envelope exceeds its encoded size limit.")
    except OSError as error:
        raise RecoveryArchiveError("Recovery envelope is unavailable.") from error


def _validated_members(archive: zipfile.ZipFile) -> dict[str, zipfile.ZipInfo]:
    members: dict[str, zipfile.ZipInfo] = {}
    total_size = 0
    for member in archive.infolist():
        name = member.filename
        _validate_member_name(member)
        if name in members:
            raise RecoveryArchiveError("Recovery envelope contains duplicate members.")
        if _is_symlink(member) or member.is_dir():
            raise RecoveryArchiveError("Recovery envelope contains a non-regular member.")
        unix_mode = (member.external_attr >> 16) & 0xFFFF
        unix_file_type = stat.S_IFMT(unix_mode)
        if member.create_system == 3 and unix_file_type not in (0, stat.S_IFREG):
            raise RecoveryArchiveError("Recovery envelope contains a non-regular member.")
        if member.flag_bits & 0x1:
            raise RecoveryArchiveError("Nested ZIP encryption is unsupported.")
        if member.compress_type != zipfile.ZIP_STORED:
            if member.compress_size == 0 or (
                member.file_size > member.compress_size * MAX_COMPRESSION_RATIO
            ):
                raise RecoveryArchiveError("Recovery envelope compression ratio is unsafe.")
            raise RecoveryArchiveError("Compressed recovery envelope members are unsupported.")
        maximum = (
            MAX_PRIVATE_MANIFEST_BYTES
            if name == MANIFEST_MEMBER_NAME
            else MAX_DATABASE_BYTES
        )
        if member.file_size < 0 or member.file_size > maximum:
            raise RecoveryArchiveError("Recovery envelope member exceeds its size limit.")
        total_size += member.file_size
        if total_size > MAX_TOTAL_UNCOMPRESSED_BYTES:
            raise RecoveryArchiveError("Recovery envelope exceeds its total size limit.")
        members[name] = member
    if set(members) != _EXPECTED_MEMBERS:
        raise RecoveryArchiveError("Recovery envelope member set is not exact.")
    return members


def _validate_member_name(member: zipfile.ZipInfo) -> None:
    name = member.filename
    original = getattr(member, "orig_filename", name)
    if original != name or not name or "\x00" in original or "\\" in name:
        raise RecoveryArchiveError("Recovery envelope member path is unsafe.")
    path = PurePosixPath(name)
    if (
        path.is_absolute()
        or len(path.parts) != 1
        or path.parts[0] in (".", "..")
        or ":" in path.parts[0]
        or name not in _EXPECTED_MEMBERS
    ):
        raise RecoveryArchiveError("Recovery envelope member path is unsafe.")


def _preflight_zip_inventory(envelope_path: Path) -> None:
    """Bound the tiny Home ZIP inventory before zipfile parses it."""
    size = envelope_path.stat().st_size
    tail_size = min(size, 22 + 65_535 + 20)
    with envelope_path.open("rb") as source:
        source.seek(size - tail_size)
        tail = source.read(tail_size)
        tail_start = size - tail_size
        relative_eocd = tail.rfind(_EOCD_SIGNATURE)
        if relative_eocd < 0:
            raise RecoveryArchiveError("Recovery envelope has no valid ZIP terminator.")
        eocd_offset = tail_start + relative_eocd
        if len(tail) - relative_eocd < 22:
            raise RecoveryArchiveError("Recovery envelope ZIP terminator is truncated.")
        (
            _signature,
            disk_number,
            central_disk,
            entries_on_disk,
            entry_count,
            central_size,
            central_offset,
            comment_length,
        ) = struct.unpack_from("<4s4H2IH", tail, relative_eocd)
        if eocd_offset + 22 + comment_length != size:
            raise RecoveryArchiveError("Recovery envelope ZIP terminator is inconsistent.")
        sentinel = (
            disk_number == 0xFFFF
            or central_disk == 0xFFFF
            or entry_count == 0xFFFF
            or entries_on_disk == 0xFFFF
            or central_size == 0xFFFFFFFF
            or central_offset == 0xFFFFFFFF
        )
        locator_offset = eocd_offset - 20
        locator = b""
        if locator_offset >= 0:
            source.seek(locator_offset)
            locator = source.read(20)
        has_zip64_locator = (
            len(locator) == 20 and locator[:4] == _ZIP64_LOCATOR_SIGNATURE
        )
        directory_end = eocd_offset
        if has_zip64_locator:
            _, zip64_disk, zip64_offset, total_disks = struct.unpack("<4sIQI", locator)
            if zip64_disk != 0 or total_disks != 1 or zip64_offset >= locator_offset:
                raise RecoveryArchiveError("Recovery envelope ZIP64 layout is invalid.")
            source.seek(zip64_offset)
            header = source.read(56)
            if len(header) != 56 or header[:4] != _ZIP64_EOCD_SIGNATURE:
                raise RecoveryArchiveError("Recovery envelope ZIP64 record is invalid.")
            record_size = struct.unpack_from("<Q", header, 4)[0]
            if record_size < 44 or record_size + 12 > MAX_ZIP64_EOCD_BYTES:
                raise RecoveryArchiveError("Recovery envelope ZIP64 record is oversized.")
            if zip64_offset + 12 + record_size != locator_offset:
                raise RecoveryArchiveError("Recovery envelope ZIP64 record is inconsistent.")
            (
                _sig,
                _record_size,
                _made_by,
                _needed,
                zip64_disk_number,
                zip64_central_disk,
                zip64_entries_on_disk,
                zip64_entry_count,
                zip64_central_size,
                zip64_central_offset,
            ) = struct.unpack("<4sQ2H2I4Q", header)
            if (
                zip64_disk_number
                or zip64_central_disk
                or zip64_entries_on_disk != zip64_entry_count
            ):
                raise RecoveryArchiveError("Multi-disk recovery envelopes are unsupported.")
            classic_zip64_pairs = (
                (disk_number, 0xFFFF, zip64_disk_number),
                (central_disk, 0xFFFF, zip64_central_disk),
                (entries_on_disk, 0xFFFF, zip64_entries_on_disk),
                (entry_count, 0xFFFF, zip64_entry_count),
                (central_size, 0xFFFFFFFF, zip64_central_size),
                (central_offset, 0xFFFFFFFF, zip64_central_offset),
            )
            if any(
                classic != marker and classic != effective
                for classic, marker, effective in classic_zip64_pairs
            ):
                raise RecoveryArchiveError(
                    "Recovery envelope classic and ZIP64 inventories conflict."
                )
            entry_count = zip64_entry_count
            central_size = zip64_central_size
            central_offset = zip64_central_offset
            directory_end = zip64_offset
        elif sentinel:
            raise RecoveryArchiveError("Recovery envelope ZIP64 locator is missing.")
        elif disk_number or central_disk or entries_on_disk != entry_count:
            raise RecoveryArchiveError("Multi-disk recovery envelopes are unsupported.")

        if entry_count > len(_EXPECTED_MEMBERS):
            raise RecoveryArchiveError("Recovery envelope contains too many members.")
        if central_size > MAX_CENTRAL_DIRECTORY_BYTES:
            raise RecoveryArchiveError("Recovery envelope central directory is oversized.")
        if central_offset > size or central_size > size - central_offset:
            raise RecoveryArchiveError("Recovery envelope central directory is out of bounds.")
        if central_offset + central_size != directory_end:
            raise RecoveryArchiveError("Recovery envelope central directory layout is invalid.")


def _is_symlink(member: zipfile.ZipInfo) -> bool:
    mode = (member.external_attr >> 16) & 0xFFFF
    return stat.S_IFMT(mode) == stat.S_IFLNK


def _read_bounded(archive: zipfile.ZipFile, member: zipfile.ZipInfo, limit: int) -> bytes:
    with archive.open(member, "r") as source:
        raw = source.read(limit + 1)
    if len(raw) > limit:
        raise RecoveryArchiveError("Recovery envelope member exceeds its size limit.")
    return raw


def _write_bytes(archive: zipfile.ZipFile, name: str, value: bytes) -> None:
    info = zipfile.ZipInfo(name)
    info.create_system = 3
    info.compress_type = zipfile.ZIP_STORED
    info.external_attr = (stat.S_IFREG | 0o600) << 16
    archive.writestr(info, value)


def _write_file(archive: zipfile.ZipFile, name: str, path: Path) -> None:
    info = zipfile.ZipInfo(name)
    info.create_system = 3
    info.compress_type = zipfile.ZIP_STORED
    info.external_attr = (stat.S_IFREG | 0o600) << 16
    with archive.open(info, "w", force_zip64=True) as target, path.open("rb") as source:
        while chunk := source.read(1024 * 1024):
            target.write(chunk)
