from __future__ import annotations

import hashlib
import json
import logging
import sqlite3
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request, Response

from ..db.message_authority import (
    MoriMessageInput,
    RegenerationTargetNotLatestError,
    TurnAttemptMismatchError,
    TurnIdempotencyConflictError,
    TurnNotFoundError,
    TurnRepository,
    TurnSnapshot,
    TurnStateNotActionableError,
)
from ..db.repositories import (
    DEFAULT_SESSION_ID,
    MessageIdempotencyConflictError,
    MessageRepository,
    MessageStateNotActionableError,
    MessageVersionConflictError,
    ReplyTargetNotFoundError,
    ReplyTargetSessionMismatchError,
    SessionRepository,
    SettingRepository,
    SettingVersionConflictError,
)
from ..settings_contract import (
    InvalidSettingValueError,
    InvalidSettingValueTypeError,
    InvalidStoredSettingError,
    UnsupportedSettingKeyError,
    setting_definition,
)
from ..schemas import ApiResponse
from ..turn_service import TurnAdmissionUnavailableError, TurnOrchestrator
from ..whole_mind.accepted_occurrence_admission import (
    AcceptedOccurrenceAdmissionCoordinator,
    PreparedAcceptedOccurrence,
)
from ..whole_mind.durable_activation import DurableActivationState
from ..whole_mind.evidence_admission import (
    AdmissionEpochLifecycle,
    EvidenceAdmissionError,
    EvidenceAdmissionOutOfScopeError,
    EvidenceAdmissionRequestConflictError,
)
from ..whole_mind.evidence_admission_repository import EvidenceAdmissionRepository
from ..whole_mind.identity import SubjectIdentityRepository
from ..whole_mind.ingress import (
    build_chat_shadow_observation,
    deliver_shadow_observation,
)
from ..whole_mind.runtime_gate import (
    CHAT_TYPED_INGRESS_GATE,
    WholeMindMode,
)
from .cursor import CursorError, decode_message_cursor, encode_message_cursor
from .database import database_connection
from .errors import ApiProblem
from .models import (
    MessageCreateData,
    MessageCreateRequest,
    MessageData,
    MessageFavoriteRequest,
    MessageListData,
    MessageMutationData,
    MessageRecallRequest,
    MessageTombstoneData,
    ReplyPreviewData,
    SessionData,
    SessionListData,
    SettingData,
    SettingListData,
    SettingUpdateData,
    SettingUpdateRequest,
    TurnAttemptRequest,
    TurnCreateRequest,
    TurnData,
    TurnResourceData,
)


router = APIRouter(prefix="/api")
Database = Annotated[sqlite3.Connection, Depends(database_connection)]
logger = logging.getLogger(__name__)


def _require_session(
    connection: sqlite3.Connection,
    session_id: str,
):
    session = SessionRepository(connection).get(session_id)
    if session is None or session.archived_at_ms is not None:
        raise ApiProblem(
            status_code=404,
            code="SESSION_NOT_FOUND",
            message="会话不存在。",
        )
    return session


def _message_data(record, repository: MessageRepository) -> MessageData:
    reply_preview = None
    recalled = record.recalled_at_ms is not None or record.status == "recalled"
    deleted = record.deleted_at_ms is not None
    if record.reply_to_id is not None and not recalled and not deleted:
        target = repository.get_for_session(record.session_id, record.reply_to_id)
        if (
            target is None
            or target.deleted_at_ms is not None
            or target.recalled_at_ms is not None
            or target.status == "recalled"
        ):
            reply_preview = ReplyPreviewData(
                available=False,
                content="原消息已不可用",
            )
        else:
            reply_preview = ReplyPreviewData(
                available=True,
                content=target.content[:256],
                role=target.role,
                type=target.type,
            )
    return MessageData(
        id=record.id,
        session_id=record.session_id,
        client_id=record.client_id,
        role=record.role,
        type=record.type,
        content=(
            "消息已撤回"
            if recalled
            else "消息已删除"
            if deleted
            else record.content
        ),
        status=record.status,
        reply_to_id=record.reply_to_id,
        group_id=record.group_id,
        is_favorite=record.is_favorite,
        original_content=None,
        metadata={} if recalled or deleted else record.metadata,
        created_at_ms=record.created_at_ms,
        updated_at_ms=record.updated_at_ms,
        recalled_at_ms=record.recalled_at_ms,
        deleted_at_ms=record.deleted_at_ms,
        delete_reason=record.delete_reason,
        turn_id=record.turn_id,
        version=record.version,
        reply_preview=reply_preview,
    )


def _setting_data(record) -> SettingData:
    return SettingData.model_validate(record)


def _turn_resource(
    snapshot: TurnSnapshot,
    repository: MessageRepository,
    *,
    replayed: bool,
    recovery_required: bool,
) -> TurnResourceData:
    return TurnResourceData(
        turn=TurnData.model_validate(snapshot.turn),
        mori_messages=[
            _message_data(message, repository) for message in snapshot.mori_messages
        ],
        silas_messages=[
            _message_data(message, repository) for message in snapshot.silas_messages
        ],
        replayed=replayed,
        recovery_required=recovery_required,
    )


def _request_hash(payload: TurnCreateRequest) -> str:
    encoded = json.dumps(
        payload.model_dump(mode="json"),
        ensure_ascii=False,
        allow_nan=False,
        separators=(",", ":"),
        sort_keys=True,
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _prepare_whole_mind_chat_admission(
    *,
    request: Request,
    connection: sqlite3.Connection,
    session_id: UUID,
    client_turn_id: UUID,
    request_hash: str,
    turn_kind: str,
    expected_mori_message_count: int,
) -> tuple[
    AcceptedOccurrenceAdmissionCoordinator,
    PreparedAcceptedOccurrence,
] | None:
    decision = request.app.state.whole_mind_runtime_gate.decide(
        CHAT_TYPED_INGRESS_GATE
    )
    if decision.mode is WholeMindMode.OFF:
        return None

    if decision.mode is WholeMindMode.SHADOW:
        try:
            subject = SubjectIdentityRepository(connection).resolve_silas()
            observation = build_chat_shadow_observation(
                decision=decision,
                subject=subject,
                session_id=session_id,
                client_turn_id=client_turn_id,
                request_hash=request_hash,
            )
            delivered = deliver_shadow_observation(
                request.app.state.whole_mind_shadow_observer,
                observation,
            )
        except Exception:
            logger.warning(
                "Whole Mind Shadow observation was skipped before Home admission."
            )
            return None
        if not delivered:
            logger.warning(
                "Whole Mind Shadow observer failed before Home admission."
            )
        return None

    # F1-3B owns only newly accepted Mori submit occurrences. Regeneration is
    # existing Home history and must not mint another Raw Evidence occurrence.
    if turn_kind != "submit" or str(session_id) != DEFAULT_SESSION_ID:
        return None

    durable_activation = request.app.state.whole_mind_durable_activation
    if durable_activation.state is not DurableActivationState.READY:
        raise ApiProblem(
            status_code=503,
            code="WHOLE_MIND_CAPABILITY_NOT_READY",
            message="Whole Mind 功能尚未开放。",
        )

    coordinator = _active_admission_coordinator(request, connection)
    _continue_admission_recovery(request, coordinator)
    try:
        prepared = coordinator.prepare_submit(
            session_id=session_id,
            client_turn_id=client_turn_id,
            request_hash=request_hash,
            expected_mori_message_count=expected_mori_message_count,
        )
    except EvidenceAdmissionRequestConflictError as error:
        _raise_turn_problem(TurnIdempotencyConflictError(str(error)))
        raise AssertionError("unreachable")
    except EvidenceAdmissionOutOfScopeError:
        logger.warning(
            "Whole Mind Active admission skipped an existing out-of-scope Home occurrence."
        )
        return None
    except EvidenceAdmissionError as error:
        logger.warning("Whole Mind Active admission preparation failed closed.")
        raise ApiProblem(
            status_code=503,
            code="WHOLE_MIND_ADMISSION_UNAVAILABLE",
            message="Whole Mind 暂时无法接纳这条消息。",
        ) from error
    return coordinator, prepared


def _prepare_whole_mind_retry_admission(
    *,
    request: Request,
    connection: sqlite3.Connection,
    session_id: UUID,
    client_turn_id: UUID,
) -> tuple[
    AcceptedOccurrenceAdmissionCoordinator,
    PreparedAcceptedOccurrence,
] | None:
    decision = request.app.state.whole_mind_runtime_gate.decide(
        CHAT_TYPED_INGRESS_GATE
    )
    if decision.mode is not WholeMindMode.ACTIVE:
        return None
    if str(session_id) != DEFAULT_SESSION_ID:
        return None
    existing = connection.execute(
        "SELECT kind FROM turns WHERE session_id = ? AND client_turn_id = ?",
        (str(session_id), str(client_turn_id)),
    ).fetchone()
    if existing is None or existing["kind"] != "submit":
        return None
    durable_activation = request.app.state.whole_mind_durable_activation
    if durable_activation.state is not DurableActivationState.READY:
        raise ApiProblem(
            status_code=503,
            code="WHOLE_MIND_CAPABILITY_NOT_READY",
            message="Whole Mind 功能尚未开放。",
        )
    coordinator = _active_admission_coordinator(request, connection)
    _continue_admission_recovery(request, coordinator)
    try:
        prepared = coordinator.prepare_existing_submit(
            session_id=session_id,
            client_turn_id=client_turn_id,
        )
    except EvidenceAdmissionOutOfScopeError:
        return None
    except EvidenceAdmissionError as error:
        logger.warning("Whole Mind retry admission preparation failed closed.")
        raise ApiProblem(
            status_code=503,
            code="WHOLE_MIND_ADMISSION_UNAVAILABLE",
            message="Whole Mind 暂时无法接纳这条消息。",
        ) from error
    return None if prepared is None else (coordinator, prepared)


def _active_admission_coordinator(request: Request, connection: sqlite3.Connection):
    state = request.app.state
    with state.whole_mind_admission_lock:
        coordinator = AcceptedOccurrenceAdmissionCoordinator(
            connection,
            runtime_gate_generation=state.whole_mind_runtime_gate.generation,
            durable_activation_generation=state.whole_mind_durable_activation.generation,
            epoch_fence=state.whole_mind_epoch_fence,
        )
        try:
            if state.whole_mind_admission_initialized and state.whole_mind_epoch_fence is None:
                raise EvidenceAdmissionError("Startup admission authority is unavailable.")
            # Also supports in-process ASGI fixtures which omit the lifespan.
            state.whole_mind_epoch_fence = coordinator.activate_epoch()
        except EvidenceAdmissionError as error:
            raise ApiProblem(
                status_code=503, code="WHOLE_MIND_ADMISSION_UNAVAILABLE",
                message="Whole Mind 暂时无法接纳这条消息。",
            ) from error
        return coordinator


def _continue_admission_recovery(request: Request, coordinator: AcceptedOccurrenceAdmissionCoordinator) -> None:
    # Each Active ingress does at most one page. End-of-sweep None starts a
    # new sweep on the next ingress, retrying failures without pinning progress.
    state = request.app.state
    if not state.whole_mind_admission_lock.acquire(blocking=False):
        return
    try:
        cursor = state.whole_mind_recovery_cursor
        page = coordinator.recover_matching_prepared(after=cursor)
        state.whole_mind_recovery_cursor = page.next_cursor
    except (EvidenceAdmissionError, sqlite3.DatabaseError):
        logger.warning("Whole Mind recovery continuation remained unresolved.")
    finally:
        state.whole_mind_admission_lock.release()


def _build_pre_provider_admission_gate(
    admission: tuple[
        AcceptedOccurrenceAdmissionCoordinator,
        PreparedAcceptedOccurrence,
    ] | None,
):
    if admission is None:
        return None
    coordinator, prepared = admission

    def gate(_) -> bool:
        try:
            coordinator.settle(prepared)
        except (EvidenceAdmissionError, sqlite3.DatabaseError):
            logger.warning(
                "Whole Mind accepted-occurrence settlement failed before provider work."
            )
            return False
        return True

    return gate


def _budget_dispatcher(request, connection):
    composition = request.app.state.whole_mind_budget
    decision = request.app.state.whole_mind_runtime_gate.decide(CHAT_TYPED_INGRESS_GATE)
    if (composition is None or decision.mode is not WholeMindMode.ACTIVE
            or not request.app.state.whole_mind_budget_admitted
            or request.app.state.whole_mind_durable_activation.state is not DurableActivationState.READY):
        return None
    fence = request.app.state.whole_mind_epoch_fence
    def execution_guard():
        if fence is None:
            return False
        repository = EvidenceAdmissionRepository(connection)
        epoch = repository.get_epoch(fence.epoch_id)
        return (epoch.lifecycle is AdmissionEpochLifecycle.CURRENT and epoch.fence() == fence
                and not repository.is_epoch_disabled(fence.epoch_id))
    # A configured Active budget path has no fallback to unmetered generate.
    return composition.bind(connection, execution_guard=execution_guard)


def _scene_recovery_guard(request, connection):
    state = request.app.state
    composition = state.whole_mind_scene
    decision = state.whole_mind_runtime_gate.decide(CHAT_TYPED_INGRESS_GATE)
    if (composition is None or composition.enabled is not True or decision.mode is not WholeMindMode.ACTIVE
            or state.whole_mind_durable_activation.state is not DurableActivationState.READY):
        return None
    if not state.whole_mind_scene_admitted:
        raise ApiProblem(status_code=503,code="WHOLE_MIND_SCENE_UNAVAILABLE",message="此入口尚未具备 Scene 执行条件。")
    fence = state.whole_mind_epoch_fence
    def ingress_guard(c):
        if fence is None or composition.enabled is not True:
            return False
        repository = EvidenceAdmissionRepository(c)
        epoch = repository.get_epoch(fence.epoch_id)
        return (epoch.lifecycle is AdmissionEpochLifecycle.CURRENT and epoch.fence() == fence
                and not repository.is_epoch_disabled(fence.epoch_id))
    from ..whole_mind.scene import SceneError
    try:
        state.whole_mind_scene_recovery_cursor = composition.recover_page(
            connection,ingress_guard,after=state.whole_mind_scene_recovery_cursor or "")
    except SceneError as error:
        _raise_turn_problem(error)
    return ingress_guard


def _scene_runtime(request, connection, admission, session_id, kind="submit"):
    ingress_guard=_scene_recovery_guard(request,connection)
    if ingress_guard is None:
        return None
    if str(session_id) != DEFAULT_SESSION_ID or kind != "submit" or admission is None:
        raise ApiProblem(status_code=503,code="WHOLE_MIND_SCENE_UNAVAILABLE",message="此入口尚未具备 Scene 执行条件。")
    composition=request.app.state.whole_mind_scene
    return composition.bind(connection,_budget_dispatcher(request,connection),admission,ingress_guard)


def _build_pre_begin_admission_gate(admission):
    if admission is None:
        return None
    coordinator, prepared = admission

    def gate() -> None:
        try:
            coordinator.require_begin_authority(prepared)
        except EvidenceAdmissionError as error:
            raise ApiProblem(
                status_code=503,
                code="WHOLE_MIND_ADMISSION_UNAVAILABLE",
                message="Whole Mind 暂时无法接纳这条消息。",
            ) from error

    return gate


def _build_post_begin_admission_gate(admission):
    if admission is None:
        return None
    coordinator, prepared = admission

    def gate(begin) -> None:
        try:
            coordinator.bind_home_acceptance(prepared, begin)
        except EvidenceAdmissionError as error:
            raise ApiProblem(
                status_code=503, code="WHOLE_MIND_ADMISSION_UNAVAILABLE",
                message="Whole Mind 暂时无法接纳这条消息。",
            ) from error

    return gate

def _raise_turn_problem(error: Exception) -> None:
    from ..whole_mind.scene import SceneError
    if isinstance(error, SceneError):
        raise ApiProblem(status_code=409,code="WHOLE_MIND_SCENE_RECOVERY_REQUIRED",message="Scene 需要继续恢复或等待当前执行结束。") from error
    if isinstance(error, TurnAdmissionUnavailableError):
        raise ApiProblem(
            status_code=503, code="WHOLE_MIND_ADMISSION_UNAVAILABLE",
            message="Whole Mind 接纳结算暂不可用；已接收的聊天记录保持不变。",
        ) from error
    if isinstance(error, TurnNotFoundError):
        raise ApiProblem(status_code=404, code="TURN_NOT_FOUND", message="生成记录不存在。") from error
    if isinstance(error, TurnIdempotencyConflictError):
        raise ApiProblem(status_code=409, code="TURN_IDEMPOTENCY_CONFLICT", message="该生成编号已用于其他内容。") from error
    if isinstance(error, TurnAttemptMismatchError):
        raise ApiProblem(status_code=409, code="TURN_ATTEMPT_MISMATCH", message="生成尝试编号不匹配。") from error
    if isinstance(error, TurnStateNotActionableError):
        raise ApiProblem(status_code=409, code="TURN_STATE_NOT_ACTIONABLE", message="当前生成状态不可执行该操作。") from error
    if isinstance(error, RegenerationTargetNotLatestError):
        raise ApiProblem(status_code=409, code="REGENERATION_TARGET_NOT_LATEST", message="只能重新生成最新回复。") from error
    raise error


@router.get("/sessions", response_model=ApiResponse[SessionListData])
def list_sessions(connection: Database) -> ApiResponse[SessionListData]:
    session = SessionRepository(connection).get(DEFAULT_SESSION_ID)
    if session is None or session.archived_at_ms is not None:
        raise ApiProblem(
            status_code=503,
            code="DATASTORE_UNAVAILABLE",
            message="数据存储暂时不可用。",
        )
    return ApiResponse(
        ok=True,
        data=SessionListData(
            items=[SessionData.model_validate(session)],
            default_session_id=DEFAULT_SESSION_ID,
        ),
    )


@router.get(
    "/sessions/{session_id}/messages",
    response_model=ApiResponse[MessageListData],
)
def list_messages(
    session_id: UUID,
    connection: Database,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    cursor: str | None = None,
) -> ApiResponse[MessageListData]:
    resolved_session_id = str(session_id)
    _require_session(connection, resolved_session_id)

    before = None
    if cursor is not None:
        try:
            decoded = decode_message_cursor(cursor)
        except CursorError as error:
            raise ApiProblem(
                status_code=400,
                code="INVALID_CURSOR",
                message="分页游标无效。",
            ) from error
        before = (decoded.created_at_ms, decoded.message_id)

    repository = MessageRepository(connection)
    records = repository.list_for_session(
        resolved_session_id,
        limit=limit + 1,
        before=before,
    )
    has_more = len(records) > limit
    selected = records[:limit]
    next_cursor = (
        encode_message_cursor(
            selected[-1].created_at_ms,
            selected[-1].id,
        )
        if has_more and selected
        else None
    )
    return ApiResponse(
        ok=True,
        data=MessageListData(
            items=[_message_data(record, repository) for record in reversed(selected)],
            next_cursor=next_cursor,
            has_more=has_more,
        ),
    )


@router.post(
    "/sessions/{session_id}/messages",
    response_model=ApiResponse[MessageCreateData],
    status_code=201,
)
def create_message(
    session_id: UUID,
    payload: MessageCreateRequest,
    response: Response,
    connection: Database,
) -> ApiResponse[MessageCreateData]:
    resolved_session_id = str(session_id)
    _require_session(connection, resolved_session_id)

    try:
        repository = MessageRepository(connection)
        result = repository.create_idempotent(
            session_id=resolved_session_id,
            client_id=payload.client_id,
            role="mori",
            message_type=payload.type,
            content=payload.content,
            status="sent",
            reply_to_id=(
                None if payload.reply_to_id is None else str(payload.reply_to_id)
            ),
            group_id=payload.group_id,
            metadata=payload.metadata,
        )
    except MessageIdempotencyConflictError as error:
        raise ApiProblem(
            status_code=409,
            code="MESSAGE_IDEMPOTENCY_CONFLICT",
            message="该客户端消息编号已用于其他内容。",
        ) from error
    except ReplyTargetNotFoundError as error:
        raise ApiProblem(
            status_code=404,
            code="REPLY_TARGET_NOT_FOUND",
            message="被引用的消息不存在。",
        ) from error
    except ReplyTargetSessionMismatchError as error:
        raise ApiProblem(
            status_code=409,
            code="REPLY_TARGET_SESSION_MISMATCH",
            message="被引用的消息不属于当前会话。",
        ) from error

    response.status_code = 200 if result.replayed else 201
    return ApiResponse(
        ok=True,
        data=MessageCreateData(
            message=_message_data(result.message, repository),
            replayed=result.replayed,
        ),
    )


@router.get(
    "/sessions/{session_id}/messages/search",
    response_model=ApiResponse[MessageListData],
)
def search_messages(
    session_id: UUID,
    request: Request,
    connection: Database,
    query: Annotated[str, Query(min_length=1, max_length=256)],
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    cursor: str | None = None,
) -> ApiResponse[MessageListData]:
    if set(request.query_params) - {"query", "limit", "cursor"}:
        raise ApiProblem(
            status_code=422,
            code="VALIDATION_ERROR",
            message="请求参数无效。",
        )
    normalized_query = query.strip()
    if not normalized_query:
        raise ApiProblem(
            status_code=422,
            code="VALIDATION_ERROR",
            message="请求参数无效。",
        )
    resolved_session_id = str(session_id)
    _require_session(connection, resolved_session_id)
    before = None
    if cursor is not None:
        try:
            decoded = decode_message_cursor(cursor)
        except CursorError as error:
            raise ApiProblem(
                status_code=400,
                code="INVALID_CURSOR",
                message="分页游标无效。",
            ) from error
        before = (decoded.created_at_ms, decoded.message_id)
    repository = MessageRepository(connection)
    records = repository.search_for_session(
        resolved_session_id,
        normalized_query,
        limit=limit + 1,
        before=before,
    )
    has_more = len(records) > limit
    selected = records[:limit]
    next_cursor = (
        encode_message_cursor(selected[-1].created_at_ms, selected[-1].id)
        if has_more and selected
        else None
    )
    return ApiResponse(
        ok=True,
        data=MessageListData(
            items=[_message_data(record, repository) for record in reversed(selected)],
            next_cursor=next_cursor,
            has_more=has_more,
        ),
    )


@router.post(
    "/sessions/{session_id}/turns",
    response_model=ApiResponse[TurnResourceData],
    status_code=201,
)
def create_turn(
    session_id: UUID,
    payload: TurnCreateRequest,
    response: Response,
    request: Request,
    connection: Database,
) -> ApiResponse[TurnResourceData]:
    resolved_session_id = str(session_id)
    _require_session(connection, resolved_session_id)
    unsupported = [
        message.type
        for message in payload.mori_messages
        if message.type not in {"text", "link"}
    ]
    if unsupported:
        raise ApiProblem(
            status_code=400,
            code="MESSAGE_TYPE_NOT_SUPPORTED",
            message="该消息类型暂不支持。",
        )
    inputs = tuple(
        MoriMessageInput(
            client_id=message.client_id,
            type=message.type,
            content=message.content,
            reply_to_id=(
                None if message.reply_to_id is None else str(message.reply_to_id)
            ),
            group_id=message.group_id,
            metadata=message.metadata,
        )
        for message in payload.mori_messages
    )
    request_hash = _request_hash(payload)
    admission = _prepare_whole_mind_chat_admission(
        request=request,
        connection=connection,
        session_id=session_id,
        client_turn_id=payload.client_turn_id,
        request_hash=request_hash,
        turn_kind=payload.kind,
        expected_mori_message_count=len(inputs),
    )
    try:
        result = TurnOrchestrator(
            connection,
            request.app.state.turn_provider,
            budget_dispatcher=_budget_dispatcher(request, connection),
            scene_runtime=_scene_runtime(request,connection,admission,session_id,payload.kind),
        ).create(
            session_id=resolved_session_id,
            client_turn_id=str(payload.client_turn_id),
            kind=payload.kind,
            request_hash=request_hash,
            mori_messages=inputs,
            regenerate_from_message_id=(
                None
                if payload.regenerate_from_message_id is None
                else str(payload.regenerate_from_message_id)
            ),
            expected_message_version=payload.expected_message_version,
            pre_begin_gate=_build_pre_begin_admission_gate(admission),
            post_begin_gate=_build_post_begin_admission_gate(admission),
            pre_provider_gate=_build_pre_provider_admission_gate(admission),
        )
    except (
        TurnAdmissionUnavailableError,
        TurnNotFoundError,
        TurnIdempotencyConflictError,
        RegenerationTargetNotLatestError,
    ) as error:
        _raise_turn_problem(error)
        raise AssertionError("unreachable")
    except MessageIdempotencyConflictError as error:
        raise ApiProblem(
            status_code=409,
            code="MESSAGE_IDEMPOTENCY_CONFLICT",
            message="该客户端消息编号已用于其他内容。",
        ) from error
    except ReplyTargetNotFoundError as error:
        raise ApiProblem(
            status_code=404,
            code="REPLY_TARGET_NOT_FOUND",
            message="被引用的消息不存在。",
        ) from error
    except ReplyTargetSessionMismatchError as error:
        raise ApiProblem(
            status_code=409,
            code="REPLY_TARGET_SESSION_MISMATCH",
            message="被引用的消息不属于当前会话。",
        ) from error

    if result.replayed:
        response.status_code = 202 if result.snapshot.turn.status == "pending" else 200
    elif result.recovery_required:
        response.status_code = 202
    elif result.regeneration_conflict:
        response.status_code = 200
    else:
        response.status_code = 201
    repository = MessageRepository(connection)
    return ApiResponse(
        ok=True,
        data=_turn_resource(
            result.snapshot,
            repository,
            replayed=result.replayed,
            recovery_required=result.recovery_required,
        ),
    )


@router.get(
    "/sessions/{session_id}/turns/{client_turn_id}",
    response_model=ApiResponse[TurnResourceData],
)
def get_turn(
    session_id: UUID,
    client_turn_id: UUID,
    connection: Database,
    request: Request,
) -> ApiResponse[TurnResourceData]:
    resolved_session_id = str(session_id)
    _require_session(connection, resolved_session_id)
    try:
        _scene_recovery_guard(request,connection)
        snapshot = TurnRepository(connection).get_and_recover(
            resolved_session_id,
            str(client_turn_id),
        )
    except TurnNotFoundError as error:
        _raise_turn_problem(error)
        raise AssertionError("unreachable")
    return ApiResponse(
        ok=True,
        data=_turn_resource(
            snapshot,
            MessageRepository(connection),
            replayed=False,
            recovery_required=snapshot.turn.status == "pending",
        ),
    )


@router.post(
    "/sessions/{session_id}/turns/{client_turn_id}/retry",
    response_model=ApiResponse[TurnResourceData],
)
def retry_turn(
    session_id: UUID,
    client_turn_id: UUID,
    payload: TurnAttemptRequest,
    response: Response,
    request: Request,
    connection: Database,
) -> ApiResponse[TurnResourceData]:
    resolved_session_id = str(session_id)
    _require_session(connection, resolved_session_id)
    admission = _prepare_whole_mind_retry_admission(
        request=request,
        connection=connection,
        session_id=session_id,
        client_turn_id=client_turn_id,
    )
    from ..whole_mind.scene import SceneError
    try:
        result = TurnOrchestrator(
            connection,
            request.app.state.turn_provider,
            budget_dispatcher=_budget_dispatcher(request, connection),
            scene_runtime=_scene_runtime(request,connection,admission,session_id),
        ).retry(
            session_id=resolved_session_id,
            client_turn_id=str(client_turn_id),
            expected_attempt_no=payload.expected_attempt_no,
            pre_begin_gate=_build_pre_begin_admission_gate(admission),
            pre_provider_gate=_build_pre_provider_admission_gate(admission),
        )
    except (
        TurnAdmissionUnavailableError,
        TurnNotFoundError,
        TurnAttemptMismatchError,
        TurnStateNotActionableError,
        SceneError,
    ) as error:
        _raise_turn_problem(error)
        raise AssertionError("unreachable")
    response.status_code = 202 if result.snapshot.turn.status == "pending" else 200
    return ApiResponse(
        ok=True,
        data=_turn_resource(
            result.snapshot,
            MessageRepository(connection),
            replayed=result.replayed,
            recovery_required=result.recovery_required,
        ),
    )


@router.post(
    "/sessions/{session_id}/turns/{client_turn_id}/cancel",
    response_model=ApiResponse[TurnResourceData],
)
def cancel_turn(
    session_id: UUID,
    client_turn_id: UUID,
    payload: TurnAttemptRequest,
    request: Request,
    connection: Database,
) -> ApiResponse[TurnResourceData]:
    resolved_session_id = str(session_id)
    _require_session(connection, resolved_session_id)
    from ..whole_mind.scene import SceneError
    try:
        repository=TurnRepository(connection)
        current=repository.snapshot(resolved_session_id,str(client_turn_id))
        if repository.is_scene_managed(current.turn.id):
            admission=_prepare_whole_mind_retry_admission(request=request,connection=connection,
                session_id=session_id,client_turn_id=client_turn_id)
            runtime=_scene_runtime(request,connection,admission,session_id)
            if runtime is None:
                raise TurnStateNotActionableError("Scene cancellation unavailable under current mode.")
            snapshot,replayed=runtime.cancel(resolved_session_id,str(client_turn_id),payload.expected_attempt_no)
        else:
            snapshot, replayed = repository.cancel(resolved_session_id,str(client_turn_id),payload.expected_attempt_no)
    except (
        TurnNotFoundError,
        TurnAttemptMismatchError,
        TurnStateNotActionableError,
        SceneError,
    ) as error:
        _raise_turn_problem(error)
        raise AssertionError("unreachable")
    return ApiResponse(
        ok=True,
        data=_turn_resource(
            snapshot,
            MessageRepository(connection),
            replayed=replayed,
            recovery_required=False,
        ),
    )


@router.delete(
    "/sessions/{session_id}/messages/{message_id}",
    response_model=ApiResponse[MessageTombstoneData],
)
def delete_message(
    session_id: UUID,
    message_id: UUID,
    connection: Database,
) -> ApiResponse[MessageTombstoneData]:
    resolved_session_id = str(session_id)
    _require_session(connection, resolved_session_id)

    deleted = MessageRepository(connection).soft_delete_for_session(
        resolved_session_id,
        str(message_id),
        reason="user",
    )
    if deleted is None:
        raise ApiProblem(
            status_code=404,
            code="MESSAGE_NOT_FOUND",
            message="消息不存在。",
        )
    if deleted.deleted_at_ms is None or deleted.delete_reason is None:
        raise RuntimeError("Soft deletion did not produce a tombstone.")
    return ApiResponse(
        ok=True,
        data=MessageTombstoneData(
            id=deleted.id,
            session_id=deleted.session_id,
            deleted_at_ms=deleted.deleted_at_ms,
            delete_reason=deleted.delete_reason,
            version=deleted.version,
        ),
    )


@router.patch(
    "/sessions/{session_id}/messages/{message_id}/favorite",
    response_model=ApiResponse[MessageMutationData],
)
def set_message_favorite(
    session_id: UUID,
    message_id: UUID,
    payload: MessageFavoriteRequest,
    connection: Database,
) -> ApiResponse[MessageMutationData]:
    resolved_session_id = str(session_id)
    _require_session(connection, resolved_session_id)
    repository = MessageRepository(connection)
    try:
        message, changed = repository.set_favorite_for_session(
            resolved_session_id,
            str(message_id),
            is_favorite=payload.is_favorite,
            expected_version=payload.expected_version,
        )
    except LookupError as error:
        raise ApiProblem(
            status_code=404,
            code="MESSAGE_NOT_FOUND",
            message="消息不存在。",
        ) from error
    except MessageVersionConflictError as error:
        raise ApiProblem(
            status_code=409,
            code="MESSAGE_VERSION_CONFLICT",
            message="消息已在其他位置更新。",
        ) from error
    except MessageStateNotActionableError as error:
        raise ApiProblem(
            status_code=409,
            code="MESSAGE_STATE_NOT_ACTIONABLE",
            message="当前消息状态不可执行该操作。",
        ) from error
    return ApiResponse(
        ok=True,
        data=MessageMutationData(
            message=_message_data(message, repository),
            changed=changed,
        ),
    )


@router.post(
    "/sessions/{session_id}/messages/{message_id}/recall",
    response_model=ApiResponse[MessageMutationData],
)
def recall_message(
    session_id: UUID,
    message_id: UUID,
    payload: MessageRecallRequest,
    connection: Database,
) -> ApiResponse[MessageMutationData]:
    resolved_session_id = str(session_id)
    _require_session(connection, resolved_session_id)
    repository = MessageRepository(connection)
    try:
        message, changed = repository.recall_for_session(
            resolved_session_id,
            str(message_id),
            expected_version=payload.expected_version,
        )
    except LookupError as error:
        raise ApiProblem(
            status_code=404,
            code="MESSAGE_NOT_FOUND",
            message="消息不存在。",
        ) from error
    except MessageVersionConflictError as error:
        raise ApiProblem(
            status_code=409,
            code="MESSAGE_VERSION_CONFLICT",
            message="消息已在其他位置更新。",
        ) from error
    except MessageStateNotActionableError as error:
        raise ApiProblem(
            status_code=409,
            code="MESSAGE_STATE_NOT_ACTIONABLE",
            message="当前消息状态不可执行该操作。",
        ) from error
    return ApiResponse(
        ok=True,
        data=MessageMutationData(
            message=_message_data(message, repository),
            changed=changed,
        ),
    )


@router.get(
    "/sessions/{session_id}/settings",
    response_model=ApiResponse[SettingListData],
)
def list_settings(
    session_id: UUID,
    connection: Database,
) -> ApiResponse[SettingListData]:
    resolved_session_id = str(session_id)
    _require_session(connection, resolved_session_id)
    try:
        records = SettingRepository(connection).list_for_session(
            resolved_session_id
        )
    except InvalidStoredSettingError as error:
        raise ApiProblem(
            status_code=503,
            code="DATASTORE_UNAVAILABLE",
            message="数据存储暂时不可用。",
        ) from error
    return ApiResponse(
        ok=True,
        data=SettingListData(
            items=[_setting_data(record) for record in records],
        ),
    )


@router.patch(
    "/sessions/{session_id}/settings/{key}",
    response_model=ApiResponse[SettingUpdateData],
)
def update_setting(
    session_id: UUID,
    key: str,
    payload: SettingUpdateRequest,
    connection: Database,
) -> ApiResponse[SettingUpdateData]:
    try:
        setting_definition(key)
    except UnsupportedSettingKeyError as error:
        raise ApiProblem(
            status_code=400,
            code="SETTING_KEY_NOT_SUPPORTED",
            message="该设置项不支持同步。",
        ) from error

    resolved_session_id = str(session_id)
    _require_session(connection, resolved_session_id)
    try:
        result = SettingRepository(connection).update(
            resolved_session_id,
            key,
            payload.value,
            expected_version=payload.expected_version,
        )
    except InvalidSettingValueTypeError as error:
        raise ApiProblem(
            status_code=422,
            code="VALIDATION_ERROR",
            message="请求参数无效。",
        ) from error
    except InvalidSettingValueError as error:
        raise ApiProblem(
            status_code=422,
            code="INVALID_SETTING_VALUE",
            message="设置值无效。",
        ) from error
    except SettingVersionConflictError as error:
        raise ApiProblem(
            status_code=409,
            code="SETTING_VERSION_CONFLICT",
            message="设置已在其他位置更新。",
        ) from error
    except InvalidStoredSettingError as error:
        raise ApiProblem(
            status_code=503,
            code="DATASTORE_UNAVAILABLE",
            message="数据存储暂时不可用。",
        ) from error
    return ApiResponse(
        ok=True,
        data=SettingUpdateData(
            setting=_setting_data(result.setting),
            changed=result.changed,
        ),
    )
