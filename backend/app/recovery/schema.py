from __future__ import annotations

import json
import sqlite3
import tempfile
from pathlib import Path

from ..db.connection import connect_existing_database
from ..db.migrator import initialize_database
from .revision import VerifiedRepositoryRevision, require_verified_revision


class RecoverySchemaError(RuntimeError):
    """Raised when a candidate schema differs from canonical migrations."""


def attest_canonical_schema(
    candidate: sqlite3.Connection,
    revision: VerifiedRepositoryRevision,
) -> None:
    evidence = require_verified_revision(revision)
    migrations = evidence.repository_root / "backend" / "app" / "db" / "migrations"
    with tempfile.TemporaryDirectory(prefix="home-recovery-schema-") as temporary:
        reference_path = Path(temporary) / "reference.sqlite3"
        initialize_database(reference_path, migrations_dir=migrations)
        reference = connect_existing_database(reference_path, read_only=True)
        try:
            expected = _schema_inventory(reference)
        finally:
            reference.close()
    actual = _schema_inventory(candidate)
    if actual != expected:
        raise RecoverySchemaError("Recovery database schema is not canonical.")


def _schema_inventory(connection: sqlite3.Connection) -> bytes:
    objects = []
    rows = connection.execute(
        """
        SELECT type, name, tbl_name, sql
        FROM sqlite_schema
        WHERE type IN ('table', 'index', 'trigger', 'view')
          AND name NOT GLOB 'sqlite_*'
        ORDER BY type, name
        """
    ).fetchall()
    for row in rows:
        objects.append(
            {
                "type": row["type"],
                "name": row["name"],
                "table": row["tbl_name"],
                "sql": row["sql"],
            }
        )

    tables = []
    for row in connection.execute(
        """
        SELECT name FROM sqlite_schema
        WHERE type = 'table' AND name NOT GLOB 'sqlite_*'
        ORDER BY name
        """
    ).fetchall():
        name = row["name"]
        quoted = name.replace('"', '""')
        columns = [dict(item) for item in connection.execute(
            f'PRAGMA table_xinfo("{quoted}")'
        ).fetchall()]
        foreign_keys = [dict(item) for item in connection.execute(
            f'PRAGMA foreign_key_list("{quoted}")'
        ).fetchall()]
        indexes = []
        for index in connection.execute(f'PRAGMA index_list("{quoted}")').fetchall():
            index_name = index["name"]
            index_quoted = index_name.replace('"', '""')
            indexes.append(
                {
                    "name": index_name,
                    "unique": index["unique"],
                    "origin": index["origin"],
                    "partial": index["partial"],
                    "columns": [
                        dict(item)
                        for item in connection.execute(
                            f'PRAGMA index_xinfo("{index_quoted}")'
                        ).fetchall()
                    ],
                }
            )
        indexes.sort(key=lambda item: item["name"])
        tables.append(
            {
                "name": name,
                "columns": columns,
                "foreign_keys": foreign_keys,
                "indexes": indexes,
            }
        )
    return json.dumps(
        {"objects": objects, "tables": tables},
        ensure_ascii=False,
        allow_nan=False,
        separators=(",", ":"),
        sort_keys=True,
    ).encode("utf-8")
