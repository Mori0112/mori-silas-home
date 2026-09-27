from __future__ import annotations

import json
import sqlite3
from contextlib import nullcontext
from dataclasses import dataclass
from typing import Callable, Mapping, Protocol, Sequence

from .db.message_authority import (
    BeginTurnResult,
    MoriMessageInput,
    ProviderMessage,
    TurnRepository,
    TurnSnapshot,
)
from .db.connection import immediate_transaction


MAX_PROVIDER_MESSAGES = 8
MAX_PROVIDER_CONTENT_LENGTH = 65_536
MAX_PROVIDER_METADATA_BYTES = 16_384
MAX_PROVIDER_METADATA_DEPTH = 8


class ProviderUnavailableError(RuntimeError):
    pass


class ProviderResponseContractError(ValueError):
    pass


class TurnAdmissionUnavailableError(RuntimeError):
    """Home replay exists, but its separate admission could not be reconciled."""


class TurnProvider(Protocol):
    def generate(
        self,
        context: Sequence[object],
        *,
        kind: str,
    ) -> Sequence[object]: ...


class FixedTurnProvider:
    def generate(
        self,
        context: Sequence[object],
        *,
        kind: str,
    ) -> Sequence[object]:
        del context, kind
        return (
            {
                "role": "silas",
                "type": "text",
                "content": "我在。",
                "metadata": {},
            },
        )


@dataclass(frozen=True)
class TurnOperationResult:
    snapshot: TurnSnapshot
    replayed: bool
    recovery_required: bool
    created: bool
    regeneration_conflict: bool = False


def _metadata_depth_exceeds(value: object, limit: int) -> bool:
    pending: list[tuple[object, int]] = [(value, 0)]
    while pending:
        current, parent_depth = pending.pop()
        if not isinstance(current, (dict, list)):
            continue
        depth = parent_depth + 1
        if depth > limit:
            return True
        children = current.values() if isinstance(current, dict) else current
        pending.extend((child, depth) for child in children)
    return False


def _normalize_provider_output(raw: Sequence[object]) -> tuple[ProviderMessage, ...]:
    if isinstance(raw, (str, bytes)) or not isinstance(raw, Sequence):
        raise ProviderResponseContractError("Provider output is not a sequence.")
    if not 1 <= len(raw) <= MAX_PROVIDER_MESSAGES:
        raise ProviderResponseContractError("Provider output count is invalid.")
    normalized: list[ProviderMessage] = []
    for item in raw:
        if not isinstance(item, Mapping):
            raise ProviderResponseContractError("Provider item is not an object.")
        if set(item) - {"role", "type", "content", "metadata"}:
            raise ProviderResponseContractError("Provider item has extra fields.")
        if item.get("role") != "silas":
            raise ProviderResponseContractError("Provider role is invalid.")
        message_type = item.get("type")
        content = item.get("content")
        metadata = item.get("metadata", {})
        if message_type not in {"text", "link"}:
            raise ProviderResponseContractError("Provider message type is invalid.")
        if type(content) is not str or len(content) > MAX_PROVIDER_CONTENT_LENGTH:
            raise ProviderResponseContractError("Provider content is invalid.")
        if message_type == "text" and not content.strip():
            raise ProviderResponseContractError("Provider text is blank.")
        if type(metadata) is not dict:
            raise ProviderResponseContractError("Provider metadata is invalid.")
        if _metadata_depth_exceeds(metadata, MAX_PROVIDER_METADATA_DEPTH):
            raise ProviderResponseContractError("Provider metadata is too deep.")
        try:
            encoded = json.dumps(
                metadata,
                ensure_ascii=False,
                allow_nan=False,
                separators=(",", ":"),
                sort_keys=True,
            ).encode("utf-8")
        except (TypeError, ValueError, OverflowError, RecursionError) as error:
            raise ProviderResponseContractError("Provider metadata is invalid.") from error
        if len(encoded) > MAX_PROVIDER_METADATA_BYTES:
            raise ProviderResponseContractError("Provider metadata is too large.")
        normalized.append(
            ProviderMessage(
                type=message_type,
                content=content,
                metadata=metadata,
            )
        )
    return tuple(normalized)


class TurnOrchestrator:
    def __init__(
        self,
        connection: sqlite3.Connection,
        provider: TurnProvider,
        budget_dispatcher=None,
        scene_runtime=None,
    ) -> None:
        self.repository = TurnRepository(connection)
        self.provider = provider
        self.budget_dispatcher = budget_dispatcher
        self.scene_runtime = scene_runtime

    def create(
        self,
        *,
        session_id: str,
        client_turn_id: str,
        kind: str,
        request_hash: str,
        mori_messages: Sequence[MoriMessageInput],
        regenerate_from_message_id: str | None,
        expected_message_version: int | None,
        pre_begin_gate: Callable[[], None] | None = None,
        post_begin_gate: Callable[[BeginTurnResult], None] | None = None,
        pre_provider_gate: Callable[[BeginTurnResult], bool] | None = None,
    ) -> TurnOperationResult:
        with immediate_transaction(self.repository.connection) if pre_begin_gate or post_begin_gate else nullcontext():
            if pre_begin_gate is not None:
                pre_begin_gate()
            begin = self.repository.begin(
                session_id=session_id,
                client_turn_id=client_turn_id,
                kind=kind,
                request_hash=request_hash,
                mori_messages=mori_messages,
                regenerate_from_message_id=regenerate_from_message_id,
                expected_message_version=expected_message_version,
                execution_protocol="scene-v1" if self.scene_runtime is not None else "home-v1",
            )
            if post_begin_gate is not None:
                post_begin_gate(begin)
        if self.scene_runtime is not None:
            self.scene_runtime.composition.phase_hook("home_accepted")
        if not begin.started:
            if pre_provider_gate is not None and not pre_provider_gate(begin):
                raise TurnAdmissionUnavailableError("Admission replay remains unresolved.")
            return TurnOperationResult(
                snapshot=begin.snapshot,
                replayed=begin.replayed,
                recovery_required=begin.snapshot.turn.status == "pending",
                created=False,
            )
        return self._execute(
            begin,
            created=True,
            pre_provider_gate=pre_provider_gate,
        )

    def retry(
        self,
        *,
        session_id: str,
        client_turn_id: str,
        expected_attempt_no: int,
        pre_begin_gate: Callable[[], None] | None = None,
        pre_provider_gate: Callable[[BeginTurnResult], bool] | None = None,
    ) -> TurnOperationResult:
        with immediate_transaction(self.repository.connection) if pre_begin_gate or self.scene_runtime else nullcontext():
            if pre_begin_gate is not None:
                pre_begin_gate()
            existing = self.repository.snapshot(session_id,client_turn_id)
            managed = self.repository.is_scene_managed(existing.turn.id)
            if managed and self.scene_runtime is not None:
                self.scene_runtime.prepare_retry(session_id,client_turn_id,expected_attempt_no)
            begin = self.repository.retry(
                session_id,
                client_turn_id,
                expected_attempt_no,
                _scene_guard=self.scene_runtime.retry_guard if managed and self.scene_runtime is not None else None,
            )
            if managed and self.scene_runtime is not None and begin.started:
                self.scene_runtime.claim_retry(begin)
        if not begin.started:
            if pre_provider_gate is not None and not pre_provider_gate(begin):
                raise TurnAdmissionUnavailableError("Admission replay remains unresolved.")
            return TurnOperationResult(
                snapshot=begin.snapshot,
                replayed=begin.replayed,
                recovery_required=begin.snapshot.turn.status == "pending",
                created=False,
            )
        return self._execute(
            begin,
            created=False,
            pre_provider_gate=pre_provider_gate,
        )

    def _execute(
        self,
        begin: BeginTurnResult,
        *,
        created: bool,
        pre_provider_gate: Callable[[BeginTurnResult], bool] | None = None,
    ) -> TurnOperationResult:
        turn = begin.snapshot.turn
        attempt_no = turn.attempt_no
        if self.repository.is_scene_managed(turn.id):
            if self.scene_runtime is None:
                return TurnOperationResult(begin.snapshot,False,True,created)
            return self.scene_runtime.run(begin,created=created,pre_provider_gate=pre_provider_gate)
        if pre_provider_gate is not None and not pre_provider_gate(begin):
            try:
                failed = self.repository.fail(
                    turn.id,
                    attempt_no,
                    "WHOLE_MIND_ADMISSION_UNAVAILABLE",
                )
            except sqlite3.DatabaseError:
                return TurnOperationResult(
                    snapshot=begin.snapshot,
                    replayed=False,
                    recovery_required=True,
                    created=created,
                )
            return TurnOperationResult(
                snapshot=failed.snapshot,
                replayed=False,
                recovery_required=failed.snapshot.turn.status == "pending",
                created=created,
            )
        try:
            context = self.repository.provider_context(turn.session_id)
        except sqlite3.DatabaseError:
            return TurnOperationResult(
                snapshot=begin.snapshot,
                replayed=False,
                recovery_required=True,
                created=created,
            )
        try:
            if self.budget_dispatcher is not None:
                raw = self.budget_dispatcher.generate(context, turn)
            else:
                raw = self.provider.generate(context, kind=turn.kind)
        except Exception:
            try:
                failed = self.repository.fail(
                    turn.id,
                    attempt_no,
                    "PROVIDER_UNAVAILABLE",
                )
            except sqlite3.DatabaseError:
                return TurnOperationResult(
                    snapshot=begin.snapshot,
                    replayed=False,
                    recovery_required=True,
                    created=created,
                )
            return TurnOperationResult(
                snapshot=failed.snapshot,
                replayed=False,
                recovery_required=failed.snapshot.turn.status == "pending",
                created=created,
            )
        try:
            messages = _normalize_provider_output(raw)
        except ProviderResponseContractError:
            try:
                failed = self.repository.fail(
                    turn.id,
                    attempt_no,
                    "RESPONSE_CONTRACT_ERROR",
                )
            except sqlite3.DatabaseError:
                return TurnOperationResult(
                    snapshot=begin.snapshot,
                    replayed=False,
                    recovery_required=True,
                    created=created,
                )
            return TurnOperationResult(
                snapshot=failed.snapshot,
                replayed=False,
                recovery_required=failed.snapshot.turn.status == "pending",
                created=created,
            )
        try:
            completed = self.repository.complete(turn.id, attempt_no, messages)
        except sqlite3.DatabaseError:
            return TurnOperationResult(
                snapshot=begin.snapshot,
                replayed=False,
                recovery_required=True,
                created=created,
            )
        return TurnOperationResult(
            snapshot=completed.snapshot,
            replayed=False,
            recovery_required=completed.snapshot.turn.status == "pending",
            created=created,
            regeneration_conflict=completed.regeneration_conflict,
        )
