from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from pathlib import Path

from fastapi import Request

from ..db.connection import connect_existing_database
from ..db.migrator import MigrationError, validate_database
from ..db.repositories import DEFAULT_SESSION_ID, SessionRepository
from .errors import ApiProblem


class DatastoreNotReadyError(RuntimeError):
    pass


def validate_datastore(database_path: str | Path) -> None:
    try:
        validate_database(database_path)
        connection = connect_existing_database(database_path, read_only=True)
        try:
            default_session = SessionRepository(connection).get(DEFAULT_SESSION_ID)
            if (
                default_session is None
                or default_session.archived_at_ms is not None
            ):
                raise DatastoreNotReadyError(
                    "The active default Home session is missing."
                )
        finally:
            connection.close()
    except DatastoreNotReadyError:
        raise
    except (FileNotFoundError, ValueError, sqlite3.DatabaseError, MigrationError) as error:
        raise DatastoreNotReadyError(
            "The datastore is not ready. Run the explicit database upgrade command."
        ) from error


def database_connection(request: Request) -> Iterator[sqlite3.Connection]:
    try:
        connection = connect_existing_database(
            request.app.state.database_path,
            check_same_thread=False,
        )
    except (
        FileNotFoundError,
        ValueError,
        RuntimeError,
        sqlite3.DatabaseError,
    ) as error:
        raise ApiProblem(
            status_code=503,
            code="DATASTORE_UNAVAILABLE",
            message="数据存储暂时不可用。",
        ) from error
    try:
        yield connection
    finally:
        connection.close()
