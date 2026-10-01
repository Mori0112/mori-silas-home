from __future__ import annotations

import json
import sqlite3
import time
import uuid
from dataclasses import dataclass
from typing import Any, Mapping

from ..settings_contract import (
    SQLITE_MAX_INTEGER,
    SETTING_KEYS,
    InvalidStoredSettingError,
    SettingValue,
    UnsupportedSettingKeyError,
    default_setting_value,
    normalize_setting_value,
    parse_stored_setting_value,
    serialize_setting_value,
    setting_definition,
)
from .connection import immediate_transaction


DEFAULT_SESSION_KIND = "home"
DEFAULT_SESSION_TITLE = "Mori & Silas"
DEFAULT_SESSION_ID = str(
    uuid.uuid5(
        uuid.NAMESPACE_URL,
        "https://mori-silas.invalid/sessions/home",
    )
)


class MessageIdempotencyConflictError(ValueError):
    """Raised when a client ID is reused for a different message payload."""


class ReplyTargetNotFoundError(ValueError):
    """Raised when a referenced message does not exist."""


class ReplyTargetSessionMismatchError(ValueError):
    """Raised when a referenced message belongs to another session."""


class SettingVersionConflictError(ValueError):
    """Raised when a changed setting is written against a stale version."""


class MessageVersionConflictError(ValueError):
    """Raised when a message action uses a stale version."""


class MessageStateNotActionableError(ValueError):
    """Raised when a message cannot perform the requested action."""


class HomeAuthorityInvariantError(RuntimeError):
    """Raised when persisted Home authority state cannot be trusted."""


@dataclass(frozen=True)
class SessionRecord:
    id: str
    kind: str
    title: str
    created_at_ms: int
    updated_at_ms: int
    last_message_at_ms: int | None
    archived_at_ms: int | None


@dataclass(frozen=True)
class MessageRecord:
    id: str
    session_id: str
    client_id: str | None
    role: str
    type: str
    content: str
    status: str
    reply_to_id: str | None
    group_id: str | None
    is_favorite: bool
    original_content: str | None
    metadata: dict[str, Any]
    created_at_ms: int
    updated_at_ms: int
    recalled_at_ms: int | None
    deleted_at_ms: int | None
    delete_reason: str | None
    turn_id: str | None
    version: int


@dataclass(frozen=True)
class MessageCreateResult:
    message: MessageRecord
    replayed: bool


@dataclass(frozen=True)
class SettingRecord:
    session_id: str
    key: str
    value: SettingValue
    version: int
    updated_at_ms: int | None
    persisted: bool


@dataclass(frozen=True)
class SettingUpdateResult:
    setting: SettingRecord
    changed: bool


def _now_ms() -> int:
    return int(time.time() * 1_000)


def _session_from_row(row: sqlite3.Row) -> SessionRecord:
    return SessionRecord(
        id=row["id"],
        kind=row["kind"],
        title=row["title"],
        created_at_ms=row["created_at_ms"],
        updated_at_ms=row["updated_at_ms"],
        last_message_at_ms=row["last_message_at_ms"],
        archived_at_ms=row["archived_at_ms"],
    )


def _message_from_row(row: sqlite3.Row) -> MessageRecord:
    metadata = json.loads(row["metadata_json"])
    if not isinstance(metadata, dict):
        raise ValueError(f"Message {row['id']} metadata must be a JSON object.")
    return MessageRecord(
        id=row["id"],
        session_id=row["session_id"],
        client_id=row["client_id"],
        role=row["role"],
        type=row["type"],
        content=row["content"],
        status=row["status"],
        reply_to_id=row["reply_to_id"],
        group_id=row["group_id"],
        is_favorite=bool(row["is_favorite"]),
        original_content=row["original_content"],
        metadata=metadata,
        created_at_ms=row["created_at_ms"],
        updated_at_ms=row["updated_at_ms"],
        recalled_at_ms=row["recalled_at_ms"],
        deleted_at_ms=row["deleted_at_ms"],
        delete_reason=row["delete_reason"],
        turn_id=row["turn_id"],
        version=row["version"],
    )


def _setting_from_row(row: sqlite3.Row) -> SettingRecord:
    key = row["key"]
    try:
        setting_definition(key)
        value = parse_stored_setting_value(key, row["value_json"])
    except (TypeError, UnsupportedSettingKeyError) as error:
        raise InvalidStoredSettingError("Stored setting key is invalid.") from error

    version = row["version"]
    updated_at_ms = row["updated_at_ms"]
    if (
        type(version) is not int
        or not 1 <= version <= SQLITE_MAX_INTEGER
        or type(updated_at_ms) is not int
        or not 0 <= updated_at_ms <= SQLITE_MAX_INTEGER
    ):
        raise InvalidStoredSettingError("Stored setting metadata is invalid.")
    return SettingRecord(
        session_id=row["session_id"],
        key=key,
        value=value,
        version=version,
        updated_at_ms=updated_at_ms,
        persisted=True,
    )


def _default_setting_record(session_id: str, key: str) -> SettingRecord:
    return SettingRecord(
        session_id=session_id,
        key=key,
        value=default_setting_value(key),
        version=0,
        updated_at_ms=None,
        persisted=False,
    )


def _ensure_idempotency_payload_matches(
    row: sqlite3.Row,
    expected: Mapping[str, Any],
) -> None:
    conflicting_fields = tuple(
        field
        for field, expected_value in expected.items()
        if row[field] != expected_value
    )
    if conflicting_fields:
        fields = ", ".join(conflicting_fields)
        raise MessageIdempotencyConflictError(
            "client_id already exists with a different message "
            f"payload (conflicting fields: {fields})."
        )


class SessionRepository:
    def __init__(self, connection: sqlite3.Connection) -> None:
        self.connection = connection

    def ensure_default(
        self,
        *,
        now_ms: int | None = None,
    ) -> SessionRecord:
        timestamp = _now_ms() if now_ms is None else now_ms
        with immediate_transaction(self.connection):
            row = self.connection.execute(
                """
                SELECT *
                FROM sessions
                WHERE id = ?
                """,
                (DEFAULT_SESSION_ID,),
            ).fetchone()
            if row is None:
                self.connection.execute(
                    """
                    INSERT INTO sessions (
                        id,
                        kind,
                        title,
                        created_at_ms,
                        updated_at_ms
                    ) VALUES (?, ?, ?, ?, ?)
                    """,
                    (
                        DEFAULT_SESSION_ID,
                        DEFAULT_SESSION_KIND,
                        DEFAULT_SESSION_TITLE,
                        timestamp,
                        timestamp,
                    ),
                )
                row = self.connection.execute(
                    "SELECT * FROM sessions WHERE id = ?",
                    (DEFAULT_SESSION_ID,),
                ).fetchone()
        if row is None:
            raise RuntimeError("Default session could not be created.")
        return _session_from_row(row)

    def get(self, session_id: str) -> SessionRecord | None:
        row = self.connection.execute(
            "SELECT * FROM sessions WHERE id = ?",
            (session_id,),
        ).fetchone()
        return None if row is None else _session_from_row(row)

    def list_active(self) -> tuple[SessionRecord, ...]:
        rows = self.connection.execute(
            """
            SELECT *
            FROM sessions
            WHERE archived_at_ms IS NULL
            ORDER BY created_at_ms ASC, id ASC
            """
        ).fetchall()
        return tuple(_session_from_row(row) for row in rows)

    def audit_recovery_state(self) -> tuple[SessionRecord, ...]:
        """Read and validate every canonical Session for recovery."""
        rows = self.connection.execute(
            "SELECT * FROM sessions ORDER BY created_at_ms ASC, id ASC"
        ).fetchall()
        records: list[SessionRecord] = []
        for row in rows:
            record = _session_from_row(row)
            if (
                type(record.id) is not str
                or not record.id
                or type(record.kind) is not str
                or not record.kind
                or type(record.title) is not str
                or type(record.created_at_ms) is not int
                or type(record.updated_at_ms) is not int
                or record.created_at_ms < 0
                or record.updated_at_ms < 0
                or (
                    record.last_message_at_ms is not None
                    and (
                        type(record.last_message_at_ms) is not int
                        or record.last_message_at_ms < 0
                    )
                )
                or (
                    record.archived_at_ms is not None
                    and (
                        type(record.archived_at_ms) is not int
                        or record.archived_at_ms < 0
                    )
                )
            ):
                raise HomeAuthorityInvariantError(
                    "Persisted Home Session state is invalid."
                )
            highest = self.connection.execute(
                "SELECT MAX(created_at_ms) FROM messages WHERE session_id = ?",
                (record.id,),
            ).fetchone()[0]
            if record.last_message_at_ms != highest:
                raise HomeAuthorityInvariantError(
                    "Persisted Home Session timeline head is inconsistent."
                )
            records.append(record)
        return tuple(records)


class SettingRepository:
    def __init__(self, connection: sqlite3.Connection) -> None:
        self.connection = connection

    def audit_recovery_state(self) -> tuple[SettingRecord, ...]:
        """Read and validate every persisted synchronized setting."""
        rows = self.connection.execute(
            "SELECT * FROM session_settings ORDER BY session_id ASC, key ASC"
        ).fetchall()
        records: list[SettingRecord] = []
        for row in rows:
            try:
                record = _setting_from_row(row)
            except (TypeError, ValueError) as error:
                raise HomeAuthorityInvariantError(
                    "Persisted Home setting state is invalid."
                ) from error
            if type(record.session_id) is not str or not record.session_id:
                raise HomeAuthorityInvariantError(
                    "Persisted Home setting owner is invalid."
                )
            records.append(record)
        return tuple(records)

    def list_for_session(self, session_id: str) -> tuple[SettingRecord, ...]:
        placeholders = ", ".join("?" for _ in SETTING_KEYS)
        rows = self.connection.execute(
            f"""
            SELECT session_id, key, value_json, version, updated_at_ms
            FROM session_settings
            WHERE session_id = ? AND key IN ({placeholders})
            """,
            (session_id, *SETTING_KEYS),
        ).fetchall()
        stored = {row["key"]: _setting_from_row(row) for row in rows}
        return tuple(
            stored.get(key, _default_setting_record(session_id, key))
            for key in SETTING_KEYS
        )

    def get(self, session_id: str, key: str) -> SettingRecord:
        setting_definition(key)
        row = self.connection.execute(
            """
            SELECT session_id, key, value_json, version, updated_at_ms
            FROM session_settings
            WHERE session_id = ? AND key = ?
            """,
            (session_id, key),
        ).fetchone()
        return (
            _default_setting_record(session_id, key)
            if row is None
            else _setting_from_row(row)
        )

    def update(
        self,
        session_id: str,
        key: str,
        value: object,
        *,
        expected_version: int,
        updated_at_ms: int | None = None,
    ) -> SettingUpdateResult:
        if (
            type(expected_version) is not int
            or not 0 <= expected_version <= SQLITE_MAX_INTEGER
        ):
            raise ValueError("expected_version is outside the SQLite integer range.")

        with immediate_transaction(self.connection):
            normalized = normalize_setting_value(key, value)
            row = self.connection.execute(
                """
                SELECT session_id, key, value_json, version, updated_at_ms
                FROM session_settings
                WHERE session_id = ? AND key = ?
                """,
                (session_id, key),
            ).fetchone()
            current = (
                _default_setting_record(session_id, key)
                if row is None
                else _setting_from_row(row)
            )

            if normalized == current.value:
                return SettingUpdateResult(setting=current, changed=False)
            if expected_version != current.version:
                raise SettingVersionConflictError(
                    "Setting version does not match the stored version."
                )

            timestamp = _now_ms() if updated_at_ms is None else updated_at_ms
            if type(timestamp) is not int or not 0 <= timestamp <= SQLITE_MAX_INTEGER:
                raise ValueError("updated_at_ms is outside the SQLite integer range.")
            if current.updated_at_ms is not None and timestamp <= current.updated_at_ms:
                if current.updated_at_ms == SQLITE_MAX_INTEGER:
                    raise InvalidStoredSettingError(
                        "Stored setting timestamp cannot advance."
                    )
                timestamp = current.updated_at_ms + 1

            next_version = current.version + 1
            if next_version > SQLITE_MAX_INTEGER:
                raise InvalidStoredSettingError(
                    "Stored setting version cannot advance."
                )
            encoded = serialize_setting_value(key, normalized)
            if row is None:
                self.connection.execute(
                    """
                    INSERT INTO session_settings (
                        session_id,
                        key,
                        value_json,
                        version,
                        updated_at_ms
                    ) VALUES (?, ?, ?, ?, ?)
                    """,
                    (session_id, key, encoded, next_version, timestamp),
                )
            else:
                self.connection.execute(
                    """
                    UPDATE session_settings
                    SET value_json = ?,
                        version = ?,
                        updated_at_ms = ?
                    WHERE session_id = ? AND key = ?
                    """,
                    (encoded, next_version, timestamp, session_id, key),
                )
            written = self.connection.execute(
                """
                SELECT session_id, key, value_json, version, updated_at_ms
                FROM session_settings
                WHERE session_id = ? AND key = ?
                """,
                (session_id, key),
            ).fetchone()
            if written is None:
                raise RuntimeError("Setting update did not produce a row.")
            setting = _setting_from_row(written)
        return SettingUpdateResult(setting=setting, changed=True)


class MessageRepository:
    def __init__(self, connection: sqlite3.Connection) -> None:
        self.connection = connection

    def audit_recovery_state(self) -> tuple[MessageRecord, ...]:
        """Read and validate every canonical Home Message for recovery."""
        rows = self.connection.execute(
            "SELECT * FROM messages ORDER BY created_at_ms ASC, id ASC"
        ).fetchall()
        records: list[MessageRecord] = []
        for row in rows:
            try:
                record = _message_from_row(row)
            except (TypeError, ValueError, json.JSONDecodeError) as error:
                raise HomeAuthorityInvariantError(
                    "Persisted Home Message state is invalid."
                ) from error
            if not self._is_recovery_record_valid(record):
                raise HomeAuthorityInvariantError(
                    "Persisted Home Message state is invalid."
                )
            if record.reply_to_id is not None:
                reply = self.connection.execute(
                    "SELECT session_id FROM messages WHERE id = ?",
                    (record.reply_to_id,),
                ).fetchone()
                if reply is None or reply["session_id"] != record.session_id:
                    raise HomeAuthorityInvariantError(
                        "Persisted Home Message reply ownership is invalid."
                    )
            if record.turn_id is not None:
                turn = self.connection.execute(
                    "SELECT session_id FROM turns WHERE id = ?",
                    (record.turn_id,),
                ).fetchone()
                if turn is None or turn["session_id"] != record.session_id:
                    raise HomeAuthorityInvariantError(
                        "Persisted Home Message turn ownership is invalid."
                    )
            records.append(record)
        return tuple(records)

    @staticmethod
    def _is_recovery_record_valid(record: MessageRecord) -> bool:
        optional_text = (
            record.client_id,
            record.reply_to_id,
            record.group_id,
            record.original_content,
            record.delete_reason,
            record.turn_id,
        )
        if (
            type(record.id) is not str
            or not record.id
            or type(record.session_id) is not str
            or not record.session_id
            or any(value is not None and type(value) is not str for value in optional_text)
            or record.role not in ("mori", "silas", "system")
            or record.type
            not in ("text", "image", "video", "file", "link", "nudge", "recall")
            or record.status not in ("sending", "sent", "failed", "recalled")
            or type(record.content) is not str
            or type(record.metadata) is not dict
            or type(record.is_favorite) is not bool
            or type(record.created_at_ms) is not int
            or type(record.updated_at_ms) is not int
            or record.created_at_ms < 0
            or record.updated_at_ms < record.created_at_ms
            or type(record.version) is not int
            or record.version < 1
        ):
            return False
        for value in (record.recalled_at_ms, record.deleted_at_ms):
            if value is not None and (type(value) is not int or value < record.created_at_ms):
                return False
        if (record.deleted_at_ms is None) != (record.delete_reason is None):
            return False
        if record.recalled_at_ms is None:
            if record.status == "recalled":
                return False
        elif record.status != "recalled" or record.original_content is None:
            return False
        return True

    def create(
        self,
        *,
        session_id: str,
        role: str,
        message_type: str,
        content: str = "",
        status: str = "sent",
        client_id: str | None = None,
        reply_to_id: str | None = None,
        group_id: str | None = None,
        is_favorite: bool = False,
        original_content: str | None = None,
        metadata: Mapping[str, Any] | None = None,
        created_at_ms: int | None = None,
        message_id: str | None = None,
        turn_id: str | None = None,
    ) -> MessageRecord:
        return self.create_idempotent(
            session_id=session_id,
            role=role,
            message_type=message_type,
            content=content,
            status=status,
            client_id=client_id,
            reply_to_id=reply_to_id,
            group_id=group_id,
            is_favorite=is_favorite,
            original_content=original_content,
            metadata=metadata,
            created_at_ms=created_at_ms,
            message_id=message_id,
            turn_id=turn_id,
        ).message

    def create_idempotent(
        self,
        *,
        session_id: str,
        role: str,
        message_type: str,
        content: str = "",
        status: str = "sent",
        client_id: str | None = None,
        reply_to_id: str | None = None,
        group_id: str | None = None,
        is_favorite: bool = False,
        original_content: str | None = None,
        metadata: Mapping[str, Any] | None = None,
        created_at_ms: int | None = None,
        message_id: str | None = None,
        turn_id: str | None = None,
    ) -> MessageCreateResult:
        timestamp = _now_ms() if created_at_ms is None else created_at_ms
        created_id = message_id or str(uuid.uuid4())
        metadata_json = json.dumps(
            dict(metadata or {}),
            ensure_ascii=False,
            separators=(",", ":"),
            sort_keys=True,
        )
        idempotency_payload = {
            # Identity, lifecycle status, and timestamps belong to the first
            # successful write. Retries compare only message semantics.
            "role": role,
            "type": message_type,
            "content": content,
            "reply_to_id": reply_to_id,
            "group_id": group_id,
            "is_favorite": int(is_favorite),
            "original_content": original_content,
            "metadata_json": metadata_json,
            "turn_id": turn_id,
        }

        with immediate_transaction(self.connection):
            row = None
            replayed = False
            if client_id is not None:
                row = self.connection.execute(
                    """
                    SELECT *
                    FROM messages
                    WHERE session_id = ? AND client_id = ?
                    """,
                    (session_id, client_id),
                ).fetchone()
                if row is not None:
                    _ensure_idempotency_payload_matches(
                        row,
                        idempotency_payload,
                    )
                    replayed = True

            if row is None and reply_to_id is not None:
                reply_row = self.connection.execute(
                    "SELECT session_id FROM messages WHERE id = ?",
                    (reply_to_id,),
                ).fetchone()
                if reply_row is None:
                    raise ReplyTargetNotFoundError(
                        "Reply target does not exist."
                    )
                if reply_row["session_id"] != session_id:
                    raise ReplyTargetSessionMismatchError(
                        "Reply target belongs to a different session."
                    )

            if row is None:
                cursor = self.connection.execute(
                    """
                    INSERT INTO messages (
                        id,
                        session_id,
                        client_id,
                        role,
                        type,
                        content,
                        status,
                        reply_to_id,
                        group_id,
                        is_favorite,
                        original_content,
                        metadata_json,
                        created_at_ms,
                        updated_at_ms,
                        turn_id,
                        version
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1)
                    ON CONFLICT(session_id, client_id) WHERE client_id IS NOT NULL
                    DO NOTHING
                    """,
                    (
                        created_id,
                        session_id,
                        client_id,
                        role,
                        message_type,
                        content,
                        status,
                        reply_to_id,
                        group_id,
                        int(is_favorite),
                        original_content,
                        metadata_json,
                        timestamp,
                        timestamp,
                        turn_id,
                    ),
                )
                if cursor.rowcount == 1:
                    self.connection.execute(
                        """
                        UPDATE sessions
                        SET updated_at_ms = ?,
                            last_message_at_ms = CASE
                                WHEN last_message_at_ms IS NULL
                                    OR last_message_at_ms < ?
                                THEN ?
                                ELSE last_message_at_ms
                            END
                        WHERE id = ?
                        """,
                        (timestamp, timestamp, timestamp, session_id),
                    )
                    row = self.connection.execute(
                        "SELECT * FROM messages WHERE id = ?",
                        (created_id,),
                    ).fetchone()
                else:
                    row = self.connection.execute(
                        """
                        SELECT *
                        FROM messages
                        WHERE session_id = ? AND client_id = ?
                        """,
                        (session_id, client_id),
                    ).fetchone()
                    if row is not None:
                        _ensure_idempotency_payload_matches(
                            row,
                            idempotency_payload,
                        )
                        replayed = True

        if row is None:
            raise RuntimeError("Message could not be created or recovered.")
        return MessageCreateResult(
            message=_message_from_row(row),
            replayed=replayed,
        )

    def get(self, message_id: str) -> MessageRecord | None:
        row = self.connection.execute(
            "SELECT * FROM messages WHERE id = ?",
            (message_id,),
        ).fetchone()
        return None if row is None else _message_from_row(row)

    def get_for_session(
        self,
        session_id: str,
        message_id: str,
    ) -> MessageRecord | None:
        row = self.connection.execute(
            """
            SELECT *
            FROM messages
            WHERE session_id = ? AND id = ?
            """,
            (session_id, message_id),
        ).fetchone()
        return None if row is None else _message_from_row(row)

    def list_for_session(
        self,
        session_id: str,
        *,
        limit: int = 50,
        before: tuple[int, str] | None = None,
        include_deleted: bool = False,
    ) -> tuple[MessageRecord, ...]:
        if not 1 <= limit <= 200:
            raise ValueError("limit must be between 1 and 200.")

        where = ["session_id = ?"]
        parameters: list[Any] = [session_id]
        if not include_deleted:
            where.append("deleted_at_ms IS NULL")
        if before is not None:
            before_created_at_ms, before_id = before
            where.append(
                "(created_at_ms < ? OR (created_at_ms = ? AND id < ?))"
            )
            parameters.extend(
                [before_created_at_ms, before_created_at_ms, before_id]
            )
        parameters.append(limit)

        rows = self.connection.execute(
            f"""
            SELECT *
            FROM messages
            WHERE {" AND ".join(where)}
            ORDER BY created_at_ms DESC, id DESC
            LIMIT ?
            """,
            parameters,
        ).fetchall()
        return tuple(_message_from_row(row) for row in rows)

    def soft_delete(
        self,
        message_id: str,
        *,
        reason: str = "user",
        deleted_at_ms: int | None = None,
    ) -> MessageRecord | None:
        timestamp = _now_ms() if deleted_at_ms is None else deleted_at_ms
        with immediate_transaction(self.connection):
            self.connection.execute(
                """
                UPDATE messages
                SET deleted_at_ms = COALESCE(deleted_at_ms, ?),
                    delete_reason = COALESCE(delete_reason, ?),
                    updated_at_ms = CASE
                        WHEN deleted_at_ms IS NULL THEN ?
                        ELSE updated_at_ms
                    END,
                    version = CASE
                        WHEN deleted_at_ms IS NULL THEN version + 1
                        ELSE version
                    END
                WHERE id = ?
                """,
                (timestamp, reason, timestamp, message_id),
            )
            row = self.connection.execute(
                "SELECT * FROM messages WHERE id = ?",
                (message_id,),
            ).fetchone()
        return None if row is None else _message_from_row(row)

    def soft_delete_for_session(
        self,
        session_id: str,
        message_id: str,
        *,
        reason: str = "user",
        deleted_at_ms: int | None = None,
    ) -> MessageRecord | None:
        timestamp = _now_ms() if deleted_at_ms is None else deleted_at_ms
        with immediate_transaction(self.connection):
            self.connection.execute(
                """
                UPDATE messages
                SET deleted_at_ms = COALESCE(deleted_at_ms, ?),
                    delete_reason = COALESCE(delete_reason, ?),
                    updated_at_ms = CASE
                        WHEN deleted_at_ms IS NULL THEN ?
                        ELSE updated_at_ms
                    END,
                    version = CASE
                        WHEN deleted_at_ms IS NULL THEN version + 1
                        ELSE version
                    END
                WHERE session_id = ? AND id = ?
                """,
                (timestamp, reason, timestamp, session_id, message_id),
            )
            row = self.connection.execute(
                """
                SELECT *
                FROM messages
                WHERE session_id = ? AND id = ?
                """,
                (session_id, message_id),
            ).fetchone()
        return None if row is None else _message_from_row(row)

    def set_favorite_for_session(
        self,
        session_id: str,
        message_id: str,
        *,
        is_favorite: bool,
        expected_version: int,
        updated_at_ms: int | None = None,
    ) -> tuple[MessageRecord, bool]:
        timestamp = _now_ms() if updated_at_ms is None else updated_at_ms
        with immediate_transaction(self.connection):
            row = self.connection.execute(
                "SELECT * FROM messages WHERE session_id = ? AND id = ?",
                (session_id, message_id),
            ).fetchone()
            if row is None:
                raise LookupError("Message does not exist.")
            current = _message_from_row(row)
            if current.deleted_at_ms is not None:
                raise MessageStateNotActionableError("Deleted message is not actionable.")
            if current.is_favorite == is_favorite:
                return current, False
            if current.version != expected_version:
                raise MessageVersionConflictError("Message version does not match.")
            timestamp = max(timestamp, current.updated_at_ms + 1)
            self.connection.execute(
                """
                UPDATE messages
                SET is_favorite = ?, version = version + 1, updated_at_ms = ?
                WHERE session_id = ? AND id = ? AND version = ?
                """,
                (int(is_favorite), timestamp, session_id, message_id, expected_version),
            )
            written = self.connection.execute(
                "SELECT * FROM messages WHERE session_id = ? AND id = ?",
                (session_id, message_id),
            ).fetchone()
        if written is None:
            raise RuntimeError("Favorite update did not produce a row.")
        return _message_from_row(written), True

    def recall_for_session(
        self,
        session_id: str,
        message_id: str,
        *,
        expected_version: int,
        recalled_at_ms: int | None = None,
    ) -> tuple[MessageRecord, bool]:
        timestamp = _now_ms() if recalled_at_ms is None else recalled_at_ms
        with immediate_transaction(self.connection):
            row = self.connection.execute(
                "SELECT * FROM messages WHERE session_id = ? AND id = ?",
                (session_id, message_id),
            ).fetchone()
            if row is None:
                raise LookupError("Message does not exist.")
            current = _message_from_row(row)
            if current.recalled_at_ms is not None or current.status == "recalled":
                return current, False
            if (
                current.deleted_at_ms is not None
                or current.role == "system"
                or current.status == "failed"
            ):
                raise MessageStateNotActionableError("Message is not recallable.")
            if current.version != expected_version:
                raise MessageVersionConflictError("Message version does not match.")
            timestamp = max(timestamp, current.updated_at_ms + 1)
            self.connection.execute(
                """
                UPDATE messages
                SET original_content = COALESCE(original_content, content),
                    content = '消息已撤回',
                    status = 'recalled',
                    recalled_at_ms = ?,
                    version = version + 1,
                    updated_at_ms = ?
                WHERE session_id = ? AND id = ? AND version = ?
                """,
                (timestamp, timestamp, session_id, message_id, expected_version),
            )
            written = self.connection.execute(
                "SELECT * FROM messages WHERE session_id = ? AND id = ?",
                (session_id, message_id),
            ).fetchone()
        if written is None:
            raise RuntimeError("Recall did not produce a row.")
        return _message_from_row(written), True

    def recall_source_rows(self, subject, session, query, after, limit):
        """Internal bounded Recall primitive over the existing Home authority.

        Caller must already hold Subject/session/source read authority and an
        actual local-dispatch budget. Public history/search does not issue it.
        No evidence admission, reply binding, body mirror or FTS is created.
        """
        from ..whole_mind.identity import SubjectId
        from ..whole_mind.recall import RecallQuery
        if (type(subject) is not SubjectId or type(query) is not RecallQuery
                or query.source not in ('mori_evidence','accepted_silas_reply')
                or type(limit) is not int or not 1<=limit<=64):
            raise ValueError('Invalid Recall Home range')
        where=['m.session_id=?',"m.type IN ('text','link')"]
        parameters=[session]
        if query.source=='mori_evidence':
            join=' JOIN mind_raw_evidence e ON e.source_message_id=m.id'
            columns='e.id AS source_id,e.current_head_version AS source_version,e.ingested_at_ms AS accepted_at'
            where += ["m.role='mori'",'e.subject_id=?',"e.source_owner='home_message_authority'",
                      "e.source_kind='home_turn_submit_mori_text_link_v1'"]
            parameters.append(subject.to_database())
            identity,version,stamp='e.id','e.current_head_version','e.ingested_at_ms'
        else:
            # Missing acceptance is distinguishable from a historical legacy
            # completion, not silently promoted from a provider/final-text string.
            join=' JOIN turns t ON t.id=m.turn_id LEFT JOIN home_reply_acceptances a ON a.turn_id=t.id'
            columns='m.id AS source_id,m.version AS source_version,t.completed_at_ms AS accepted_at,a.turn_id AS witnessed'
            where += ["m.role='silas'","t.status='completed'"]
            identity,version,stamp='m.id','m.version','t.completed_at_ms'
        if query.exact is not None:
            where.append(identity+'=?'); parameters.append(query.exact)
        # A known but stale exact reference must be denied by its owner, not
        # silently filtered into a false "not found" result.
        if query.start is not None or query.end is not None:
            # Chat acceptance time is known, but event time claimed INSIDE the
            # text is not. Never relabel acceptance as that unknown event time.
            if query.time_field=='occurred_at_ms':
                where.append('0')
            else:
                for operator,value in (('>=',query.start),('<=',query.end)):
                    if value is not None:
                        where.append(stamp+operator+'?'); parameters.append(value)
        if after is not None:
            where.append('(m.created_at_ms,m.id)>(?,?)'); parameters.extend(after)
        parameters.append(limit)
        # Return only headers. Lifecycle/acceptance authorization is checked
        # before separately fetching content, including during cheap matching.
        return self.connection.execute('SELECT m.id,m.version,m.turn_id,m.created_at_ms,m.status,'
            'm.deleted_at_ms,m.delete_reason,m.recalled_at_ms,'+columns+' FROM messages m'+join+' WHERE '+
            ' AND '.join(where)+' ORDER BY m.created_at_ms,m.id LIMIT ?',parameters).fetchall()

    def search_for_session(
        self,
        session_id: str,
        query: str,
        *,
        limit: int = 50,
        before: tuple[int, str] | None = None,
    ) -> tuple[MessageRecord, ...]:
        if not 1 <= limit <= 200:
            raise ValueError("limit must be between 1 and 200.")
        escaped = query.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        where = [
            "session_id = ?",
            "deleted_at_ms IS NULL",
            "recalled_at_ms IS NULL",
            "status != 'recalled'",
            "type IN ('text', 'link', 'nudge')",
            "content LIKE ? ESCAPE '\\'",
        ]
        parameters: list[Any] = [session_id, f"%{escaped}%"]
        if before is not None:
            before_created_at_ms, before_id = before
            where.append("(created_at_ms < ? OR (created_at_ms = ? AND id < ?))")
            parameters.extend([before_created_at_ms, before_created_at_ms, before_id])
        parameters.append(limit)
        rows = self.connection.execute(
            f"""
            SELECT * FROM messages
            WHERE {" AND ".join(where)}
            ORDER BY created_at_ms DESC, id DESC
            LIMIT ?
            """,
            parameters,
        ).fetchall()
        return tuple(_message_from_row(row) for row in rows)
