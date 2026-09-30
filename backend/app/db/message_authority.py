from __future__ import annotations

import sqlite3
import time
import uuid
from dataclasses import dataclass
from typing import Any, Mapping, Sequence

from .connection import immediate_transaction
from .repositories import (
    HomeAuthorityInvariantError,
    MessageRecord,
    MessageRepository,
    _message_from_row,
)


TURN_ATTEMPT_TTL_MS = 30_000
TURN_ATTEMPT_INTERRUPTED = "TURN_ATTEMPT_INTERRUPTED"
REGENERATION_TARGET_NOT_LATEST = "REGENERATION_TARGET_NOT_LATEST"


class TurnIdempotencyConflictError(ValueError):
    pass


class TurnAttemptMismatchError(ValueError):
    pass


class TurnStateNotActionableError(ValueError):
    pass


class TurnNotFoundError(LookupError):
    pass


class RegenerationTargetNotLatestError(ValueError):
    pass


@dataclass(frozen=True)
class MoriMessageInput:
    client_id: str
    type: str
    content: str
    reply_to_id: str | None
    group_id: str | None
    metadata: Mapping[str, Any]


@dataclass(frozen=True)
class ProviderMessage:
    type: str
    content: str
    metadata: Mapping[str, Any]


@dataclass(frozen=True)
class TurnRecord:
    id: str
    session_id: str
    client_turn_id: str
    kind: str
    status: str
    regenerate_from_message_id: str | None
    expected_message_version: int | None
    replaces_turn_id: str | None
    error_code: str | None
    attempt_no: int
    attempt_started_at_ms: int | None
    attempt_expires_at_ms: int | None
    created_at_ms: int
    updated_at_ms: int
    completed_at_ms: int | None
    failed_at_ms: int | None
    canceled_at_ms: int | None


@dataclass(frozen=True)
class TurnSnapshot:
    turn: TurnRecord
    mori_messages: tuple[MessageRecord, ...]
    silas_messages: tuple[MessageRecord, ...]


@dataclass(frozen=True)
class BeginTurnResult:
    snapshot: TurnSnapshot
    replayed: bool
    started: bool


@dataclass(frozen=True)
class TurnTransitionResult:
    snapshot: TurnSnapshot
    applied: bool
    regeneration_conflict: bool = False


def _now_ms() -> int:
    return int(time.time() * 1_000)


def _turn_from_row(row: sqlite3.Row) -> TurnRecord:
    return TurnRecord(
        id=row["id"],
        session_id=row["session_id"],
        client_turn_id=row["client_turn_id"],
        kind=row["kind"],
        status=row["status"],
        regenerate_from_message_id=row["regenerate_from_message_id"],
        expected_message_version=row["expected_message_version"],
        replaces_turn_id=row["replaces_turn_id"],
        error_code=row["error_code"],
        attempt_no=row["attempt_no"],
        attempt_started_at_ms=row["attempt_started_at_ms"],
        attempt_expires_at_ms=row["attempt_expires_at_ms"],
        created_at_ms=row["created_at_ms"],
        updated_at_ms=row["updated_at_ms"],
        completed_at_ms=row["completed_at_ms"],
        failed_at_ms=row["failed_at_ms"],
        canceled_at_ms=row["canceled_at_ms"],
    )


class TurnRepository:
    def __init__(self, connection: sqlite3.Connection) -> None:
        self.connection = connection

    def is_scene_managed(self, turn_id: str) -> bool:
        row = self.connection.execute("SELECT execution_protocol FROM turns WHERE id=?", (turn_id,)).fetchone()
        return row is not None and row[0] == "scene-v1"

    def _scene_allowed(self, row, guard, operation):
        if row["execution_protocol"] == "home-v1":
            return True
        return (self.connection.in_transaction and guard is not None
                and guard(self.connection, row, operation) is True)

    def extend_scene_attempt(self, turn_id, attempt_no, deadline, *, _scene_guard):
        if not self.connection.in_transaction:
            raise TurnStateNotActionableError("Scene/Home renewal requires one transaction.")
        row = self._row_by_id(turn_id)
        if (row is None or row["execution_protocol"] != "scene-v1" or row["status"] != "pending"
                or row["attempt_no"] != attempt_no or not self._scene_allowed(row,_scene_guard,"renew")):
            raise TurnStateNotActionableError("Scene/Home attempt no longer current.")
        self.connection.execute("UPDATE turns SET attempt_expires_at_ms=? WHERE id=?",(deadline,turn_id))

    def audit_recovery_state(self) -> tuple[TurnSnapshot, ...]:
        """Read and validate every canonical Turn and its owned batches."""
        rows = self.connection.execute(
            "SELECT * FROM turns ORDER BY created_at_ms ASC, id ASC"
        ).fetchall()
        snapshots: list[TurnSnapshot] = []
        for row in rows:
            turn = _turn_from_row(row)
            if not self._is_recovery_row_valid(row, turn):
                raise HomeAuthorityInvariantError(
                    "Persisted Home Turn state is invalid."
                )
            snapshot = self._snapshot_from_row(row)
            if any(
                message.session_id != turn.session_id
                or message.turn_id != turn.id
                or message.role != expected_role
                for expected_role, messages in (
                    ("mori", snapshot.mori_messages),
                    ("silas", snapshot.silas_messages),
                )
                for message in messages
            ):
                raise HomeAuthorityInvariantError(
                    "Persisted Home Turn batch ownership is invalid."
                )
            unexpected = self.connection.execute(
                """
                SELECT 1 FROM messages
                WHERE turn_id = ? AND role NOT IN ('mori', 'silas')
                LIMIT 1
                """,
                (turn.id,),
            ).fetchone()
            if unexpected is not None:
                raise HomeAuthorityInvariantError(
                    "Persisted Home Turn contains an unsupported message role."
                )
            snapshots.append(snapshot)
        return tuple(snapshots)

    @staticmethod
    def _is_recovery_row_valid(row: sqlite3.Row, turn: TurnRecord) -> bool:
        optional_text = (
            turn.regenerate_from_message_id,
            turn.replaces_turn_id,
            turn.error_code,
        )
        if (
            type(turn.id) is not str
            or not turn.id
            or type(turn.session_id) is not str
            or not turn.session_id
            or type(turn.client_turn_id) is not str
            or not turn.client_turn_id
            or any(value is not None and type(value) is not str for value in optional_text)
            or turn.kind not in ("submit", "regenerate")
            or row["execution_protocol"] not in ("home-v1", "scene-v1")
            or (row["execution_protocol"] == "scene-v1" and turn.kind != "submit")
            or turn.status not in ("pending", "completed", "failed", "canceled")
            or type(row["request_hash"]) is not str
            or len(row["request_hash"]) != 64
            or any(character not in "0123456789abcdef" for character in row["request_hash"])
            or type(turn.attempt_no) is not int
            or turn.attempt_no < 1
            or type(turn.created_at_ms) is not int
            or type(turn.updated_at_ms) is not int
            or turn.created_at_ms < 0
            or turn.updated_at_ms < turn.created_at_ms
        ):
            return False
        for value in (
            turn.attempt_started_at_ms,
            turn.attempt_expires_at_ms,
            turn.completed_at_ms,
            turn.failed_at_ms,
            turn.canceled_at_ms,
        ):
            if value is not None and (type(value) is not int or value < 0):
                return False
        if turn.kind == "submit":
            if any(
                value is not None
                for value in (
                    turn.regenerate_from_message_id,
                    turn.expected_message_version,
                    turn.replaces_turn_id,
                )
            ):
                return False
        elif (
            turn.regenerate_from_message_id is None
            or type(turn.expected_message_version) is not int
            or turn.expected_message_version < 1
            or turn.replaces_turn_id is None
        ):
            return False
        if turn.status == "pending":
            return (
                turn.error_code is None
                and turn.attempt_started_at_ms is not None
                and turn.attempt_expires_at_ms is not None
                and turn.completed_at_ms is None
                and turn.failed_at_ms is None
                and turn.canceled_at_ms is None
            )
        if turn.status == "completed":
            return (
                turn.error_code is None
                and turn.completed_at_ms is not None
                and turn.failed_at_ms is None
                and turn.canceled_at_ms is None
            )
        if turn.status == "failed":
            return (
                turn.error_code is not None
                and turn.completed_at_ms is None
                and turn.failed_at_ms is not None
                and turn.canceled_at_ms is None
            )
        return (
            turn.error_code is None
            and turn.completed_at_ms is None
            and turn.failed_at_ms is None
            and turn.canceled_at_ms is not None
        )

    def _row(self, session_id: str, client_turn_id: str) -> sqlite3.Row | None:
        return self.connection.execute(
            """
            SELECT * FROM turns
            WHERE session_id = ? AND client_turn_id = ?
            """,
            (session_id, client_turn_id),
        ).fetchone()

    def _row_by_id(self, turn_id: str) -> sqlite3.Row | None:
        return self.connection.execute(
            "SELECT * FROM turns WHERE id = ?",
            (turn_id,),
        ).fetchone()

    def _messages(self, turn_id: str, role: str) -> tuple[MessageRecord, ...]:
        rows = self.connection.execute(
            """
            SELECT * FROM messages
            WHERE turn_id = ? AND role = ?
            ORDER BY created_at_ms ASC, id ASC
            """,
            (turn_id, role),
        ).fetchall()
        return tuple(_message_from_row(row) for row in rows)

    def _snapshot_from_row(self, row: sqlite3.Row) -> TurnSnapshot:
        turn = _turn_from_row(row)
        return TurnSnapshot(
            turn=turn,
            mori_messages=self._messages(turn.id, "mori"),
            silas_messages=self._messages(turn.id, "silas"),
        )

    def snapshot(self, session_id: str, client_turn_id: str) -> TurnSnapshot:
        row = self._row(session_id, client_turn_id)
        if row is None:
            raise TurnNotFoundError("Turn does not exist.")
        return self._snapshot_from_row(row)

    def _recover_row_if_expired(
        self,
        row: sqlite3.Row,
        now_ms: int,
    ) -> sqlite3.Row:
        if (
            row["execution_protocol"] == "home-v1"
            and
            row["status"] == "pending"
            and row["attempt_expires_at_ms"] is not None
            and row["attempt_expires_at_ms"] <= now_ms
        ):
            self.connection.execute(
                """
                UPDATE turns
                SET status = 'failed', error_code = ?, failed_at_ms = ?,
                    updated_at_ms = ?
                WHERE id = ? AND status = 'pending' AND attempt_no = ?
                    AND attempt_expires_at_ms <= ?
                """,
                (
                    TURN_ATTEMPT_INTERRUPTED,
                    now_ms,
                    now_ms,
                    row["id"],
                    row["attempt_no"],
                    now_ms,
                ),
            )
            refreshed = self._row_by_id(row["id"])
            if refreshed is None:
                raise RuntimeError("Recovered turn disappeared.")
            return refreshed
        return row

    def recover_all_expired(self, *, now_ms: int | None = None) -> int:
        timestamp = _now_ms() if now_ms is None else now_ms
        with immediate_transaction(self.connection):
            cursor = self.connection.execute(
                """
                UPDATE turns
                SET status = 'failed', error_code = ?, failed_at_ms = ?,
                    updated_at_ms = ?
                WHERE status = 'pending' AND attempt_expires_at_ms <= ? AND execution_protocol='home-v1'
                """,
                (TURN_ATTEMPT_INTERRUPTED, timestamp, timestamp, timestamp),
            )
        return cursor.rowcount

    def get_and_recover(
        self,
        session_id: str,
        client_turn_id: str,
        *,
        now_ms: int | None = None,
    ) -> TurnSnapshot:
        timestamp = _now_ms() if now_ms is None else now_ms
        with immediate_transaction(self.connection):
            row = self._row(session_id, client_turn_id)
            if row is None:
                raise TurnNotFoundError("Turn does not exist.")
            row = self._recover_row_if_expired(row, timestamp)
        return self._snapshot_from_row(row)

    def _last_message_timestamp(self, session_id: str, now_ms: int) -> int:
        row = self.connection.execute(
            "SELECT last_message_at_ms FROM sessions WHERE id = ?",
            (session_id,),
        ).fetchone()
        if row is None:
            raise LookupError("Session does not exist.")
        last = row["last_message_at_ms"]
        return now_ms if last is None else max(now_ms, last + 1)

    def _regeneration_batch(
        self,
        session_id: str,
        message_id: str,
        expected_version: int,
    ) -> tuple[str, tuple[sqlite3.Row, ...]]:
        target = self.connection.execute(
            "SELECT * FROM messages WHERE session_id = ? AND id = ?",
            (session_id, message_id),
        ).fetchone()
        if (
            target is None
            or target["role"] != "silas"
            or target["turn_id"] is None
            or target["deleted_at_ms"] is not None
            or target["recalled_at_ms"] is not None
            or target["status"] != "sent"
            or target["version"] != expected_version
        ):
            raise RegenerationTargetNotLatestError("Regeneration target is not current.")
        source = self._row_by_id(target["turn_id"])
        if source is None or source["status"] != "completed":
            raise RegenerationTargetNotLatestError("Reply source is not completed.")
        batch = tuple(
            self.connection.execute(
                """
                SELECT * FROM messages
                WHERE session_id = ? AND turn_id = ? AND role = 'silas'
                ORDER BY created_at_ms ASC, id ASC
                """,
                (session_id, target["turn_id"]),
            ).fetchall()
        )
        if (
            not batch
            or batch[-1]["id"] != target["id"]
            or any(
                message["deleted_at_ms"] is not None
                or message["recalled_at_ms"] is not None
                or message["status"] != "sent"
                for message in batch
            )
        ):
            raise RegenerationTargetNotLatestError("Target is not the complete reply batch.")
        later = self.connection.execute(
            """
            SELECT 1 FROM messages
            WHERE session_id = ? AND deleted_at_ms IS NULL
                AND (created_at_ms > ? OR (created_at_ms = ? AND id > ?))
            LIMIT 1
            """,
            (
                session_id,
                target["created_at_ms"],
                target["created_at_ms"],
                target["id"],
            ),
        ).fetchone()
        if later is not None:
            raise RegenerationTargetNotLatestError("Newer visible messages exist.")
        return target["turn_id"], batch

    def begin(
        self,
        *,
        session_id: str,
        client_turn_id: str,
        kind: str,
        request_hash: str,
        mori_messages: Sequence[MoriMessageInput],
        regenerate_from_message_id: str | None,
        expected_message_version: int | None,
        now_ms: int | None = None,
        attempt_ttl_ms: int = TURN_ATTEMPT_TTL_MS,
        execution_protocol: str = "home-v1",
    ) -> BeginTurnResult:
        timestamp = _now_ms() if now_ms is None else now_ms
        with immediate_transaction(self.connection):
            existing = self._row(session_id, client_turn_id)
            if existing is not None:
                existing = self._recover_row_if_expired(existing, timestamp)
                if existing["request_hash"] != request_hash:
                    raise TurnIdempotencyConflictError("Turn payload differs.")
                return BeginTurnResult(
                    snapshot=self._snapshot_from_row(existing),
                    replayed=True,
                    started=False,
                )

            replaces_turn_id = None
            if kind == "regenerate":
                if regenerate_from_message_id is None or expected_message_version is None:
                    raise RegenerationTargetNotLatestError("Regeneration target is missing.")
                replaces_turn_id, _ = self._regeneration_batch(
                    session_id,
                    regenerate_from_message_id,
                    expected_message_version,
                )

            turn_id = str(uuid.uuid4())
            self.connection.execute(
                """
                INSERT INTO turns (
                    id, session_id, client_turn_id, kind, request_hash, status,
                    regenerate_from_message_id, expected_message_version,
                    replaces_turn_id, attempt_no, attempt_started_at_ms,
                    attempt_expires_at_ms, created_at_ms, updated_at_ms, execution_protocol
                ) VALUES (?, ?, ?, ?, ?, 'pending', ?, ?, ?, 1, ?, ?, ?, ?, ?)
                """,
                (
                    turn_id,
                    session_id,
                    client_turn_id,
                    kind,
                    request_hash,
                    regenerate_from_message_id,
                    expected_message_version,
                    replaces_turn_id,
                    timestamp,
                    timestamp + attempt_ttl_ms,
                    timestamp,
                    timestamp,
                    execution_protocol,
                ),
            )
            if kind == "submit":
                next_timestamp = self._last_message_timestamp(session_id, timestamp)
                messages = MessageRepository(self.connection)
                for index, message in enumerate(mori_messages):
                    messages.create_idempotent(
                        session_id=session_id,
                        role="mori",
                        message_type=message.type,
                        content=message.content,
                        status="sent",
                        client_id=message.client_id,
                        reply_to_id=message.reply_to_id,
                        group_id=message.group_id,
                        metadata=message.metadata,
                        created_at_ms=next_timestamp + index,
                        turn_id=turn_id,
                    )
            row = self._row_by_id(turn_id)
            if row is None:
                raise RuntimeError("Turn creation did not produce a row.")
        return BeginTurnResult(
            snapshot=self._snapshot_from_row(row),
            replayed=False,
            started=True,
        )

    def provider_context(self, session_id: str) -> tuple[MessageRecord, ...]:
        rows = self.connection.execute(
            """
            SELECT * FROM messages
            WHERE session_id = ? AND deleted_at_ms IS NULL
                AND recalled_at_ms IS NULL AND status = 'sent'
                AND type IN ('text', 'link')
            ORDER BY created_at_ms ASC, id ASC
            """,
            (session_id,),
        ).fetchall()
        return tuple(_message_from_row(row) for row in rows)

    def complete(
        self,
        turn_id: str,
        expected_attempt_no: int,
        provider_messages: Sequence[ProviderMessage],
        *,
        now_ms: int | None = None,
        _scene_guard=None,
    ) -> TurnTransitionResult:
        timestamp = _now_ms() if now_ms is None else now_ms
        regeneration_conflict = False
        with immediate_transaction(self.connection):
            row = self._row_by_id(turn_id)
            if row is None:
                raise TurnNotFoundError("Turn does not exist.")
            if not self._scene_allowed(row, _scene_guard, "complete"):
                return TurnTransitionResult(self._snapshot_from_row(row), applied=False)
            if row["status"] != "pending" or row["attempt_no"] != expected_attempt_no:
                return TurnTransitionResult(self._snapshot_from_row(row), applied=False)

            batch: tuple[sqlite3.Row, ...] = ()
            if row["kind"] == "regenerate":
                try:
                    replaces_turn_id, batch = self._regeneration_batch(
                        row["session_id"],
                        row["regenerate_from_message_id"],
                        row["expected_message_version"],
                    )
                    if replaces_turn_id != row["replaces_turn_id"]:
                        raise RegenerationTargetNotLatestError("Reply batch changed.")
                except RegenerationTargetNotLatestError:
                    self.connection.execute(
                        """
                        UPDATE turns
                        SET status = 'failed', error_code = ?, failed_at_ms = ?,
                            updated_at_ms = ?
                        WHERE id = ? AND status = 'pending' AND attempt_no = ?
                        """,
                        (
                            REGENERATION_TARGET_NOT_LATEST,
                            timestamp,
                            timestamp,
                            turn_id,
                            expected_attempt_no,
                        ),
                    )
                    regeneration_conflict = True
                    refreshed = self._row_by_id(turn_id)
                    if refreshed is None:
                        raise RuntimeError("Failed turn disappeared.")
                    return TurnTransitionResult(
                        self._snapshot_from_row(refreshed),
                        applied=True,
                        regeneration_conflict=True,
                    )

            next_timestamp = self._last_message_timestamp(row["session_id"], timestamp)
            if batch:
                for index, message in enumerate(batch):
                    changed_at = next_timestamp + index
                    self.connection.execute(
                        """
                        UPDATE messages
                        SET deleted_at_ms = ?, delete_reason = 'regenerated',
                            updated_at_ms = ?, version = version + 1
                        WHERE id = ? AND deleted_at_ms IS NULL
                        """,
                        (changed_at, changed_at, message["id"]),
                    )
                next_timestamp += len(batch)

            messages = MessageRepository(self.connection)
            for index, message in enumerate(provider_messages):
                messages.create(
                    session_id=row["session_id"],
                    role="silas",
                    message_type=message.type,
                    content=message.content,
                    status="sent",
                    metadata=message.metadata,
                    created_at_ms=next_timestamp + index,
                    turn_id=turn_id,
                )
            completed_at = next_timestamp + len(provider_messages)
            self.connection.execute(
                """
                UPDATE turns
                SET status = 'completed', error_code = NULL,
                    completed_at_ms = ?, failed_at_ms = NULL,
                    canceled_at_ms = NULL, updated_at_ms = ?
                WHERE id = ? AND status = 'pending' AND attempt_no = ?
                """,
                (completed_at, completed_at, turn_id, expected_attempt_no),
            )
            refreshed = self._row_by_id(turn_id)
            if refreshed is None:
                raise RuntimeError("Completed turn disappeared.")
            from .reply_acceptance import record_completion
            record_completion(self.connection, refreshed)
        return TurnTransitionResult(
            self._snapshot_from_row(refreshed),
            applied=True,
            regeneration_conflict=regeneration_conflict,
        )

    def fail(
        self,
        turn_id: str,
        expected_attempt_no: int,
        error_code: str,
        *,
        now_ms: int | None = None,
        _scene_guard=None,
    ) -> TurnTransitionResult:
        timestamp = _now_ms() if now_ms is None else now_ms
        with immediate_transaction(self.connection):
            row = self._row_by_id(turn_id)
            if row is None:
                raise TurnNotFoundError("Turn does not exist.")
            if not self._scene_allowed(row, _scene_guard, "fail"):
                return TurnTransitionResult(self._snapshot_from_row(row), applied=False)
            cursor = self.connection.execute(
                """
                UPDATE turns
                SET status = 'failed', error_code = ?, failed_at_ms = ?,
                    updated_at_ms = ?
                WHERE id = ? AND status = 'pending' AND attempt_no = ?
                """,
                (error_code, timestamp, timestamp, turn_id, expected_attempt_no),
            )
            refreshed = self._row_by_id(turn_id)
            if refreshed is None:
                raise RuntimeError("Failed turn disappeared.")
        return TurnTransitionResult(
            self._snapshot_from_row(refreshed),
            applied=cursor.rowcount == 1,
        )

    def retry(
        self,
        session_id: str,
        client_turn_id: str,
        expected_attempt_no: int,
        *,
        now_ms: int | None = None,
        attempt_ttl_ms: int = TURN_ATTEMPT_TTL_MS,
        _scene_guard=None,
    ) -> BeginTurnResult:
        timestamp = _now_ms() if now_ms is None else now_ms
        with immediate_transaction(self.connection):
            row = self._row(session_id, client_turn_id)
            if row is None:
                raise TurnNotFoundError("Turn does not exist.")
            if not self._scene_allowed(row, _scene_guard, "retry"):
                raise TurnStateNotActionableError("Scene continuation authority required.")
            row = self._recover_row_if_expired(row, timestamp)
            if row["attempt_no"] == expected_attempt_no + 1:
                return BeginTurnResult(
                    self._snapshot_from_row(row), replayed=True, started=False
                )
            if row["status"] != "failed":
                if row["attempt_no"] != expected_attempt_no:
                    raise TurnAttemptMismatchError("Turn attempt does not match.")
                raise TurnStateNotActionableError("Turn cannot be retried.")
            if row["attempt_no"] != expected_attempt_no:
                raise TurnAttemptMismatchError("Turn attempt does not match.")
            if row["kind"] == "regenerate":
                try:
                    self._regeneration_batch(
                        session_id,
                        row["regenerate_from_message_id"],
                        row["expected_message_version"],
                    )
                except RegenerationTargetNotLatestError:
                    return BeginTurnResult(
                        self._snapshot_from_row(row), replayed=False, started=False
                    )
            next_attempt = row["attempt_no"] + 1
            self.connection.execute(
                """
                UPDATE turns
                SET status = 'pending', error_code = NULL, attempt_no = ?,
                    attempt_started_at_ms = ?, attempt_expires_at_ms = ?,
                    completed_at_ms = NULL, failed_at_ms = NULL,
                    canceled_at_ms = NULL, updated_at_ms = ?
                WHERE id = ? AND status = 'failed' AND attempt_no = ?
                """,
                (
                    next_attempt,
                    timestamp,
                    timestamp + attempt_ttl_ms,
                    timestamp,
                    row["id"],
                    expected_attempt_no,
                ),
            )
            refreshed = self._row_by_id(row["id"])
            if refreshed is None:
                raise RuntimeError("Retried turn disappeared.")
        return BeginTurnResult(
            self._snapshot_from_row(refreshed), replayed=False, started=True
        )

    def cancel(
        self,
        session_id: str,
        client_turn_id: str,
        expected_attempt_no: int,
        *,
        now_ms: int | None = None,
        _scene_guard=None,
    ) -> tuple[TurnSnapshot, bool]:
        timestamp = _now_ms() if now_ms is None else now_ms
        with immediate_transaction(self.connection):
            row = self._row(session_id, client_turn_id)
            if row is None:
                raise TurnNotFoundError("Turn does not exist.")
            if not self._scene_allowed(row, _scene_guard, "cancel"):
                raise TurnStateNotActionableError("Scene cancellation authority required.")
            row = self._recover_row_if_expired(row, timestamp)
            if row["status"] == "canceled" and row["attempt_no"] == expected_attempt_no:
                return self._snapshot_from_row(row), True
            if row["attempt_no"] != expected_attempt_no:
                raise TurnAttemptMismatchError("Turn attempt does not match.")
            if row["status"] != "pending":
                raise TurnStateNotActionableError("Turn cannot be canceled.")
            self.connection.execute(
                """
                UPDATE turns
                SET status = 'canceled', error_code = NULL,
                    canceled_at_ms = ?, updated_at_ms = ?
                WHERE id = ? AND status = 'pending' AND attempt_no = ?
                """,
                (timestamp, timestamp, row["id"], expected_attempt_no),
            )
            refreshed = self._row_by_id(row["id"])
            if refreshed is None:
                raise RuntimeError("Canceled turn disappeared.")
        return self._snapshot_from_row(refreshed), False
