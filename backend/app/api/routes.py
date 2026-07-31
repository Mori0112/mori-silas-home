from __future__ import annotations

import sqlite3
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Response

from ..db.repositories import (
    DEFAULT_SESSION_ID,
    MessageIdempotencyConflictError,
    MessageRepository,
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
from .cursor import CursorError, decode_message_cursor, encode_message_cursor
from .database import database_connection
from .errors import ApiProblem
from .models import (
    MessageCreateData,
    MessageCreateRequest,
    MessageData,
    MessageListData,
    MessageTombstoneData,
    SessionData,
    SessionListData,
    SettingData,
    SettingListData,
    SettingUpdateData,
    SettingUpdateRequest,
)


router = APIRouter(prefix="/api")
Database = Annotated[sqlite3.Connection, Depends(database_connection)]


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


def _message_data(record) -> MessageData:
    return MessageData.model_validate(record)


def _setting_data(record) -> SettingData:
    return SettingData.model_validate(record)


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

    records = MessageRepository(connection).list_for_session(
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
            items=[_message_data(record) for record in reversed(selected)],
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
        result = MessageRepository(connection).create_idempotent(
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
            message=_message_data(result.message),
            replayed=result.replayed,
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
