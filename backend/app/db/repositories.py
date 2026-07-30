from __future__ import annotations

import json
import sqlite3
import time
import uuid
from dataclasses import dataclass
from typing import Any, Mapping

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


@dataclass(frozen=True)
class MessageCreateResult:
    message: MessageRecord
    replayed: bool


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


class MessageRepository:
    def __init__(self, connection: sqlite3.Connection) -> None:
        self.connection = connection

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
                        updated_at_ms
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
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
