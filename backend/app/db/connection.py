from __future__ import annotations

import os
import sqlite3
import tempfile
import time
from contextlib import closing, contextmanager
from pathlib import Path
from typing import Iterator


BACKEND_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_DATABASE_PATH = Path("data/mori-silas.sqlite3")


def database_path_from_env(value: str | None = None) -> Path:
    configured = value if value is not None else os.getenv("DATABASE_PATH")
    path = Path(configured) if configured else DEFAULT_DATABASE_PATH
    path = path.expanduser()
    if not path.is_absolute():
        path = BACKEND_ROOT / path
    return path.resolve()


def connect_database(
    database_path: str | Path,
    *,
    timeout_seconds: float = 5.0,
) -> sqlite3.Connection:
    path = Path(database_path)
    path.parent.mkdir(parents=True, exist_ok=True)

    connection = sqlite3.connect(
        path,
        timeout=timeout_seconds,
        isolation_level=None,
    )
    return _configure_connection(
        connection,
        timeout_seconds=timeout_seconds,
        enable_wal=True,
    )


def connect_existing_database(
    database_path: str | Path,
    *,
    timeout_seconds: float = 5.0,
    read_only: bool = False,
    check_same_thread: bool = True,
) -> sqlite3.Connection:
    candidate = Path(database_path).expanduser()
    try:
        path = candidate.resolve(strict=True)
    except FileNotFoundError as error:
        raise FileNotFoundError(
            f"SQLite database does not exist: {candidate}"
        ) from error
    if not path.is_file():
        raise ValueError("SQLite database must be a regular file.")

    mode = "ro" if read_only else "rw"
    connection = sqlite3.connect(
        f"{path.as_uri()}?mode={mode}",
        uri=True,
        timeout=timeout_seconds,
        isolation_level=None,
        check_same_thread=check_same_thread,
    )
    return _configure_connection(
        connection,
        timeout_seconds=timeout_seconds,
        enable_wal=not read_only,
    )


def _configure_connection(
    connection: sqlite3.Connection,
    *,
    timeout_seconds: float,
    enable_wal: bool,
) -> sqlite3.Connection:
    connection.row_factory = sqlite3.Row
    try:
        connection.execute("PRAGMA foreign_keys = ON")
        connection.execute(f"PRAGMA busy_timeout = {int(timeout_seconds * 1_000)}")
        if enable_wal:
            deadline = time.monotonic() + timeout_seconds
            while True:
                try:
                    journal_mode = connection.execute(
                        "PRAGMA journal_mode = WAL"
                    ).fetchone()[0]
                    break
                except sqlite3.OperationalError as error:
                    is_locked = "locked" in str(error).lower()
                    if not is_locked or time.monotonic() >= deadline:
                        raise
                    time.sleep(0.025)
            if journal_mode.lower() != "wal":
                raise RuntimeError(
                    f"SQLite WAL mode could not be enabled: {journal_mode}"
                )
            connection.execute("PRAGMA synchronous = NORMAL")
        if connection.execute("PRAGMA foreign_keys").fetchone()[0] != 1:
            raise RuntimeError("SQLite foreign key enforcement could not be enabled.")
    except Exception:
        connection.close()
        raise
    return connection


def backup_database(
    source_path: str | Path,
    backup_path: str | Path,
) -> Path:
    source = _validate_backup_source(source_path)
    destination_path = Path(backup_path).expanduser().resolve()
    if source == destination_path or (
        destination_path.exists() and source.samefile(destination_path)
    ):
        raise ValueError("SQLite backup source and destination must be different files.")
    if destination_path.exists() and not destination_path.is_file():
        raise ValueError("SQLite backup destination must be a regular file.")

    destination_path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary_name = tempfile.mkstemp(
        prefix=f".{destination_path.name}.",
        suffix=".tmp",
        dir=destination_path.parent,
    )
    os.close(descriptor)
    temporary_path = Path(temporary_name)
    try:
        _copy_and_validate_backup(source, temporary_path)
        os.replace(temporary_path, destination_path)
    finally:
        _remove_backup_artifacts(temporary_path)
    return destination_path


def _validate_backup_source(source_path: str | Path) -> Path:
    candidate = Path(source_path).expanduser()
    try:
        source = candidate.resolve(strict=True)
    except FileNotFoundError as error:
        raise FileNotFoundError(
            f"SQLite backup source does not exist: {candidate}"
        ) from error

    if not source.is_file():
        raise ValueError("SQLite backup source must be a regular file.")
    try:
        with source.open("rb"):
            pass
    except OSError as error:
        raise PermissionError(
            f"SQLite backup source is not readable: {source}"
        ) from error
    return source


def _copy_and_validate_backup(source_path: Path, destination_path: Path) -> None:
    with closing(
        sqlite3.connect(
            f"{source_path.as_uri()}?mode=ro",
            uri=True,
            isolation_level=None,
        )
    ) as source, closing(
        sqlite3.connect(destination_path, isolation_level=None)
    ) as destination:
        source.backup(destination)
        integrity = destination.execute("PRAGMA integrity_check").fetchone()[0]
        if integrity != "ok":
            raise RuntimeError(f"SQLite backup integrity check failed: {integrity}")


def _remove_backup_artifacts(path: Path) -> None:
    for candidate in (
        path,
        Path(f"{path}-journal"),
        Path(f"{path}-wal"),
        Path(f"{path}-shm"),
    ):
        try:
            candidate.unlink()
        except FileNotFoundError:
            pass


@contextmanager
def immediate_transaction(connection: sqlite3.Connection) -> Iterator[None]:
    owns_transaction = not connection.in_transaction
    if owns_transaction:
        connection.execute("BEGIN IMMEDIATE")
    try:
        yield
    except Exception:
        if owns_transaction and connection.in_transaction:
            connection.rollback()
        raise
    else:
        if owns_transaction and connection.in_transaction:
            try:
                connection.commit()
            except Exception:
                if connection.in_transaction:
                    connection.rollback()
                raise
