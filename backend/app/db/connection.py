from __future__ import annotations

import os
import sqlite3
import time
from contextlib import contextmanager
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
    connection.row_factory = sqlite3.Row
    try:
        connection.execute("PRAGMA foreign_keys = ON")
        connection.execute(f"PRAGMA busy_timeout = {int(timeout_seconds * 1_000)}")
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
            raise RuntimeError(f"SQLite WAL mode could not be enabled: {journal_mode}")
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
    source = connect_database(source_path)
    destination_path = Path(backup_path)
    destination_path.parent.mkdir(parents=True, exist_ok=True)
    destination = sqlite3.connect(destination_path)
    try:
        source.backup(destination)
        integrity = destination.execute("PRAGMA integrity_check").fetchone()[0]
        if integrity != "ok":
            raise RuntimeError(f"SQLite backup integrity check failed: {integrity}")
    finally:
        destination.close()
        source.close()
    return destination_path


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
            connection.commit()
