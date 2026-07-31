"""SQLite data foundations for the Mori & Silas backend."""

from .connection import backup_database, connect_database, database_path_from_env
from .migrator import initialize_database, upgrade_database
from .repositories import (
    DEFAULT_SESSION_ID,
    MessageIdempotencyConflictError,
    MessageRepository,
    SessionRepository,
    SettingRepository,
    SettingVersionConflictError,
)

__all__ = [
    "DEFAULT_SESSION_ID",
    "MessageIdempotencyConflictError",
    "MessageRepository",
    "SessionRepository",
    "SettingRepository",
    "SettingVersionConflictError",
    "backup_database",
    "connect_database",
    "database_path_from_env",
    "initialize_database",
    "upgrade_database",
]
