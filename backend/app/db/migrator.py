from __future__ import annotations

import argparse
import hashlib
import re
import sqlite3
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Sequence

from .connection import (
    connect_database,
    connect_existing_database,
    database_path_from_env,
)
from .repositories import SessionRepository


MIGRATIONS_DIR = Path(__file__).with_name("migrations")
MIGRATION_FILENAME = re.compile(r"^(?P<version>\d{4})_(?P<name>[a-z0-9_]+)\.sql$")


class MigrationError(RuntimeError):
    pass


@dataclass(frozen=True)
class Migration:
    version: int
    name: str
    checksum: str
    sql: str
    path: Path


@dataclass(frozen=True)
class MigrationResult:
    applied_versions: tuple[int, ...]
    current_version: int


@dataclass(frozen=True)
class MigrationValidation:
    current_version: int


def load_migrations(migrations_dir: str | Path = MIGRATIONS_DIR) -> tuple[Migration, ...]:
    directory = Path(migrations_dir)
    migrations: list[Migration] = []
    for path in sorted(directory.glob("*.sql")):
        match = MIGRATION_FILENAME.fullmatch(path.name)
        if match is None:
            raise MigrationError(f"Invalid migration filename: {path.name}")
        raw = path.read_bytes()
        migrations.append(
            Migration(
                version=int(match.group("version")),
                name=match.group("name"),
                checksum=hashlib.sha256(raw).hexdigest(),
                sql=raw.decode("utf-8"),
                path=path,
            )
        )

    if not migrations:
        raise MigrationError(f"No migrations found in {directory}.")

    versions = [migration.version for migration in migrations]
    expected = list(range(1, len(migrations) + 1))
    if versions != expected:
        raise MigrationError(
            f"Migration versions must be consecutive from 0001; found {versions}."
        )
    return tuple(migrations)


def split_sql_statements(sql: str) -> tuple[str, ...]:
    statements: list[str] = []
    buffer: list[str] = []
    for line in sql.splitlines(keepends=True):
        buffer.append(line)
        candidate = "".join(buffer)
        if sqlite3.complete_statement(candidate):
            statement = candidate.strip()
            if statement:
                statements.append(statement)
            buffer = []

    remainder = "".join(buffer).strip()
    if remainder:
        raise MigrationError("Migration SQL ends with an incomplete statement.")
    return tuple(statements)


def _applied_migrations(connection: sqlite3.Connection) -> dict[int, sqlite3.Row]:
    rows = connection.execute(
        """
        SELECT version, name, checksum, applied_at_ms
        FROM schema_migrations
        ORDER BY version
        """
    ).fetchall()
    return {row["version"]: row for row in rows}


def _migration_table_exists(connection: sqlite3.Connection) -> bool:
    return (
        connection.execute(
            """
            SELECT 1
            FROM sqlite_master
            WHERE type = 'table' AND name = 'schema_migrations'
            """
        ).fetchone()
        is not None
    )


def _validate_applied(
    applied: dict[int, sqlite3.Row],
    migrations: Sequence[Migration],
) -> None:
    applied_versions = sorted(applied)
    if applied_versions:
        expected_versions = list(range(1, len(applied_versions) + 1))
        if applied_versions != expected_versions:
            raise MigrationError(
                "Applied migration history is not consecutive from 0001."
            )

    available = {migration.version: migration for migration in migrations}
    for version, row in applied.items():
        migration = available.get(version)
        if migration is None:
            raise MigrationError(
                f"Applied migration {version:04d} is missing from the repository."
            )
        if row["name"] != migration.name:
            raise MigrationError(
                f"Applied migration {version:04d} has a different name."
            )
        if row["checksum"] != migration.checksum:
            raise MigrationError(
                f"Checksum mismatch for applied migration {version:04d}_{migration.name}."
            )


def upgrade_database(
    database_path: str | Path,
    *,
    migrations_dir: str | Path = MIGRATIONS_DIR,
    timeout_seconds: float = 5.0,
) -> MigrationResult:
    migrations = load_migrations(migrations_dir)
    applied_now: list[int] = []
    connection = connect_database(database_path, timeout_seconds=timeout_seconds)
    try:
        for migration in migrations:
            connection.execute("BEGIN IMMEDIATE")
            try:
                applied = (
                    _applied_migrations(connection)
                    if _migration_table_exists(connection)
                    else {}
                )
                _validate_applied(applied, migrations)
                if migration.version not in applied:
                    try:
                        for statement in split_sql_statements(migration.sql):
                            connection.execute(statement)
                        if not _migration_table_exists(connection):
                            raise MigrationError(
                                "The initial migration did not create "
                                "schema_migrations."
                            )
                        connection.execute(
                            """
                            INSERT INTO schema_migrations (
                                version,
                                name,
                                checksum,
                                applied_at_ms
                            ) VALUES (?, ?, ?, ?)
                            """,
                            (
                                migration.version,
                                migration.name,
                                migration.checksum,
                                int(time.time() * 1_000),
                            ),
                        )
                    except (sqlite3.DatabaseError, MigrationError) as error:
                        raise MigrationError(
                            f"Migration {migration.version:04d}_{migration.name} failed."
                        ) from error
                    applied_now.append(migration.version)
                connection.commit()
            except Exception:
                if connection.in_transaction:
                    connection.rollback()
                raise

        connection.execute("BEGIN IMMEDIATE")
        try:
            if not _migration_table_exists(connection):
                raise MigrationError(
                    "schema_migrations is missing after the migration run."
                )
            applied = _applied_migrations(connection)
            _validate_applied(applied, migrations)
            connection.commit()
        except Exception:
            if connection.in_transaction:
                connection.rollback()
            raise
    finally:
        connection.close()

    current_version = max((migration.version for migration in migrations), default=0)
    return MigrationResult(tuple(applied_now), current_version)


def validate_database(
    database_path: str | Path,
    *,
    migrations_dir: str | Path = MIGRATIONS_DIR,
) -> MigrationValidation:
    migrations = load_migrations(migrations_dir)
    connection = connect_existing_database(database_path, read_only=True)
    try:
        if not _migration_table_exists(connection):
            raise MigrationError("schema_migrations is missing.")
        applied = _applied_migrations(connection)
        _validate_applied(applied, migrations)
        expected = {migration.version for migration in migrations}
        if set(applied) != expected:
            raise MigrationError("The database schema is not at the latest version.")
    finally:
        connection.close()

    return MigrationValidation(
        current_version=max((migration.version for migration in migrations), default=0)
    )


def initialize_database(
    database_path: str | Path,
    *,
    migrations_dir: str | Path = MIGRATIONS_DIR,
    timeout_seconds: float = 5.0,
) -> MigrationResult:
    result = upgrade_database(
        database_path,
        migrations_dir=migrations_dir,
        timeout_seconds=timeout_seconds,
    )
    connection = connect_database(database_path, timeout_seconds=timeout_seconds)
    try:
        SessionRepository(connection).ensure_default()
    finally:
        connection.close()
    return result


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Manage the Mori & Silas SQLite schema.")
    subparsers = parser.add_subparsers(dest="command", required=True)
    upgrade = subparsers.add_parser("upgrade", help="Upgrade the database to latest.")
    upgrade.add_argument(
        "--database-path",
        help="SQLite file path. Defaults to DATABASE_PATH or backend/data.",
    )
    upgrade.add_argument(
        "--migrations-dir",
        type=Path,
        default=MIGRATIONS_DIR,
        help="Override the numbered SQL migration directory.",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.command == "upgrade":
        database_path = database_path_from_env(args.database_path)
        result = initialize_database(
            database_path,
            migrations_dir=args.migrations_dir,
        )
        versions = ", ".join(f"{version:04d}" for version in result.applied_versions)
        applied = versions or "none"
        print(
            f"Database ready at version {result.current_version:04d}; "
            f"applied: {applied}."
        )
        return 0
    raise AssertionError(f"Unsupported command: {args.command}")


if __name__ == "__main__":
    raise SystemExit(main())
