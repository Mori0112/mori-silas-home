"""Private I3 files and append-only journal publication, outside Home SQLite.

Linux: fsync file, link without replacement, fsync directory, unlink temporary,
fsync directory. Windows local NTFS: fsync file then same-volume MoveFileExW
with WRITE_THROUGH and without REPLACE_EXISTING. A failed boundary is fatal;
pending files remain evidence. Neither API promises survival of lying hardware.
Locks are kernel-held, released by process death, never reclaimed by PID/age.
"""
from __future__ import annotations

import ctypes
import os
import stat
from pathlib import Path

from .contracts import read_bounded_file
from .permissions import restrict_private_path


class ProducerError(RuntimeError):
    """Sanitized failure; preserve the operation for explicit inspection."""


class ProducerConflict(ProducerError):
    pass


def plain_path(path: Path) -> Path:
    path = Path(os.path.abspath(path))
    for part in (path, *path.parents):
        if os.path.lexists(part):
            info = part.lstat()
            if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & 0x400:
                raise ProducerConflict("Links/reparse points are not operational paths.")
    return path


def _windows_kernel():
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.MoveFileExW.argtypes = [ctypes.c_wchar_p, ctypes.c_wchar_p, ctypes.c_uint32]
    kernel.MoveFileExW.restype = ctypes.c_int
    kernel.GetVolumePathNameW.argtypes = [ctypes.c_wchar_p, ctypes.c_wchar_p, ctypes.c_uint32]
    kernel.GetVolumePathNameW.restype = ctypes.c_int
    kernel.GetVolumeInformationW.argtypes = [ctypes.c_wchar_p, ctypes.c_wchar_p, ctypes.c_uint32, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_wchar_p, ctypes.c_uint32]
    kernel.GetVolumeInformationW.restype = ctypes.c_int
    return kernel


def require_storage(path: Path) -> None:
    if os.name == "nt":
        kernel = _windows_kernel()
        volume = ctypes.create_unicode_buffer(1024)
        filesystem = ctypes.create_unicode_buffer(64)
        if not kernel.GetVolumePathNameW(str(path), volume, len(volume)):
            raise ProducerError("Operational volume could not be identified.")
        kernel.GetDriveTypeW.argtypes = [ctypes.c_wchar_p]
        if kernel.GetDriveTypeW(volume.value) != 3:
            raise ProducerError("Operational storage must be a local fixed volume.")
        if not kernel.GetVolumeInformationW(volume.value, None, 0, None, None, None, filesystem, len(filesystem)) or filesystem.value != "NTFS":
            raise ProducerError("Windows operational storage requires NTFS.")
    elif os.name == "posix":
        sync_directory(path)
    else:
        raise ProducerError("Unsupported operational durability platform.")


def sync_directory(path: Path) -> None:
    if os.name == "nt":
        # Windows publication below is write-through; no pretend directory fsync.
        return
    descriptor = os.open(path, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(descriptor)
    finally:
        os.close(descriptor)


def publish(source: Path, target: Path, *, directory: bool = False) -> None:
    plain_path(source)
    plain_path(target)
    if source.parent != target.parent:
        raise ProducerError("Operational publication must stay in one directory.")
    if os.name == "nt":
        if not _windows_kernel().MoveFileExW("\\\\?\\" + str(source), "\\\\?\\" + str(target), 0x8):
            raise ProducerError("Private write-through publication failed.")
    else:
        if directory:
            # Directory creation is exclusive; its parent is synced by the caller.
            raise ProducerError("Directory rename is not used on POSIX.")
        os.link(source, target)
        sync_directory(target.parent)
        source.unlink()
        sync_directory(target.parent)


def private_directory(path: Path) -> None:
    plain_path(path)
    require_storage(path.parent)
    if os.name == "nt":
        pending = path.with_name(path.name + ".creating")
        pending.mkdir(mode=0o700)
        restrict_private_path(pending, directory=True)
        publish(pending, path, directory=True)
    else:
        path.mkdir(mode=0o700)
        restrict_private_path(path, directory=True)
        sync_directory(path.parent)


def write_private(path: Path, raw: bytes, *, observer=None) -> None:
    """Publish once. Never replace even an apparently owned historical file."""
    plain_path(path)
    pending = path.with_name(path.name + ".pending")
    with pending.open("xb") as stream:
        restrict_private_path(pending, directory=False)
        if observer is not None:
            observer("pending_created")
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())
        if observer is not None:
            observer("pending_synced")
    publish(pending, path)
    if observer is not None:
        observer("published")


def freeze_file(source: Path, target: Path, *, maximum: int, observer=None) -> None:
    plain_path(source)
    before = source.stat()
    if not source.is_file() or before.st_size > maximum:
        raise ProducerError("Invalid source for private freezing.")
    pending = target.with_name(target.name + ".pending")
    total = 0
    with source.open("rb") as incoming, pending.open("xb") as outgoing:
        restrict_private_path(pending, directory=False)
        while chunk := incoming.read(min(1024 * 1024, maximum - total + 1)):
            total += len(chunk)
            if total > maximum:
                raise ProducerError("Source exceeded its frozen bound.")
            outgoing.write(chunk)
            if observer is not None:
                observer("input_freezing")
        outgoing.flush()
        os.fsync(outgoing.fileno())
    after = source.stat()
    if (before.st_dev, before.st_ino, before.st_size, before.st_mtime_ns, before.st_ctime_ns) != (after.st_dev, after.st_ino, after.st_size, after.st_mtime_ns, after.st_ctime_ns) or total != before.st_size:
        raise ProducerConflict("Source changed during freezing.")
    publish(pending, target)


class OperationLock:
    """Retain the lock inode forever; acquisition never removes stale evidence."""
    def __init__(self, path: Path, expected: bytes):
        self.stream = None
        self.path = path
        plain_path(path)
        if read_bounded_file(path, maximum_bytes=4096, name="operation lock") != expected:
            raise ProducerConflict("Foreign operation lock.")
        stream = path.open("r+b", buffering=0)
        try:
            if os.name == "nt":
                import msvcrt
                msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(stream.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            if not os.path.samestat(os.fstat(stream.fileno()), path.stat()):
                raise ProducerConflict("Operation lock identity changed.")
        except BaseException:
            stream.close()
            raise ProducerConflict("Operation is busy or its lock is unavailable.") from None
        self.stream = stream

    def require_owned(self):
        if self.stream is None or not os.path.samestat(os.fstat(self.stream.fileno()), plain_path(self.path).stat()):
            raise ProducerConflict("Operation lock was closed or replaced.")

    def close(self):
        if self.stream is not None:
            self.stream.close()
            self.stream = None
