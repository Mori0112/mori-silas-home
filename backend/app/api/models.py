from __future__ import annotations

import json
from typing import Any, Literal
from uuid import UUID

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StrictBool,
    StrictInt,
    StrictStr,
    field_validator,
    model_validator,
)

from ..settings_contract import SQLITE_MAX_INTEGER


MAX_CONTENT_LENGTH = 65_536
MAX_METADATA_BYTES = 16_384
MAX_METADATA_DEPTH = 8
MAX_SEMANTIC_PAYLOAD_BYTES = 131_072
MAX_TURN_MESSAGES = 16
MAX_SEARCH_QUERY_LENGTH = 256


def _container_depth_exceeds(value: Any, limit: int) -> bool:
    pending: list[tuple[Any, int]] = [(value, 0)]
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


class SessionData(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    kind: str
    title: str
    created_at_ms: int
    updated_at_ms: int
    last_message_at_ms: int | None
    archived_at_ms: int | None


class SessionListData(BaseModel):
    items: list[SessionData]
    default_session_id: str


class MessageData(BaseModel):
    model_config = ConfigDict(from_attributes=True)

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
    reply_preview: "ReplyPreviewData | None" = None


class ReplyPreviewData(BaseModel):
    available: bool
    content: str
    role: str | None = None
    type: str | None = None


class MessageListData(BaseModel):
    items: list[MessageData]
    next_cursor: str | None
    has_more: bool


class MessageCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    client_id: str = Field(min_length=1, max_length=128)
    type: Literal["text", "link", "nudge"] = "text"
    content: str = Field(default="", max_length=MAX_CONTENT_LENGTH)
    reply_to_id: UUID | None = None
    group_id: str | None = Field(default=None, min_length=1, max_length=128)
    metadata: dict[str, Any] = Field(default_factory=dict)

    @field_validator("client_id")
    @classmethod
    def client_id_must_not_be_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("client_id must not be blank.")
        return value

    @field_validator("group_id")
    @classmethod
    def group_id_must_not_be_blank(cls, value: str | None) -> str | None:
        if value is not None and not value.strip():
            raise ValueError("group_id must not be blank.")
        return value

    @field_validator("metadata")
    @classmethod
    def metadata_must_be_bounded(cls, value: dict[str, Any]) -> dict[str, Any]:
        if _container_depth_exceeds(value, MAX_METADATA_DEPTH):
            raise ValueError("metadata nesting is too deep.")
        try:
            encoded = json.dumps(
                value,
                ensure_ascii=False,
                allow_nan=False,
                separators=(",", ":"),
                sort_keys=True,
            ).encode("utf-8")
        except (TypeError, ValueError) as error:
            raise ValueError("metadata must be valid JSON.") from error
        if len(encoded) > MAX_METADATA_BYTES:
            raise ValueError("metadata is too large.")
        return value

    @model_validator(mode="after")
    def semantic_payload_must_be_valid(self) -> "MessageCreateRequest":
        if self.type == "text" and not self.content.strip():
            raise ValueError("text content must not be blank.")
        encoded = json.dumps(
            self.model_dump(mode="json"),
            ensure_ascii=False,
            allow_nan=False,
            separators=(",", ":"),
            sort_keys=True,
        ).encode("utf-8")
        if len(encoded) > MAX_SEMANTIC_PAYLOAD_BYTES:
            raise ValueError("message payload is too large.")
        return self


class MessageCreateData(BaseModel):
    message: MessageData
    replayed: bool


class MessageTombstoneData(BaseModel):
    id: str
    session_id: str
    deleted_at_ms: int
    delete_reason: str
    version: int


class MessageFavoriteRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    is_favorite: StrictBool
    expected_version: StrictInt = Field(ge=1, le=SQLITE_MAX_INTEGER)


class MessageRecallRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expected_version: StrictInt = Field(ge=1, le=SQLITE_MAX_INTEGER)


class MessageMutationData(BaseModel):
    message: MessageData
    changed: bool


class TurnMoriMessageRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    client_id: StrictStr = Field(min_length=1, max_length=128)
    type: StrictStr
    content: StrictStr = Field(default="", max_length=MAX_CONTENT_LENGTH)
    reply_to_id: UUID | None = None
    group_id: StrictStr | None = Field(default=None, min_length=1, max_length=128)
    metadata: dict[str, Any] = Field(default_factory=dict)

    @field_validator("client_id")
    @classmethod
    def turn_client_id_must_not_be_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("client_id must not be blank.")
        return value

    @field_validator("group_id")
    @classmethod
    def turn_group_id_must_not_be_blank(cls, value: str | None) -> str | None:
        if value is not None and not value.strip():
            raise ValueError("group_id must not be blank.")
        return value

    @field_validator("metadata")
    @classmethod
    def turn_metadata_must_be_bounded(cls, value: dict[str, Any]) -> dict[str, Any]:
        return MessageCreateRequest.metadata_must_be_bounded(value)

    @model_validator(mode="after")
    def turn_message_payload_must_be_bounded(self) -> "TurnMoriMessageRequest":
        if self.type == "text" and not self.content.strip():
            raise ValueError("text content must not be blank.")
        encoded = json.dumps(
            self.model_dump(mode="json"),
            ensure_ascii=False,
            allow_nan=False,
            separators=(",", ":"),
            sort_keys=True,
        ).encode("utf-8")
        if len(encoded) > MAX_SEMANTIC_PAYLOAD_BYTES:
            raise ValueError("message payload is too large.")
        return self


class TurnCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    client_turn_id: UUID
    kind: Literal["submit", "regenerate"]
    mori_messages: list[TurnMoriMessageRequest] = Field(
        default_factory=list,
        max_length=MAX_TURN_MESSAGES,
    )
    regenerate_from_message_id: UUID | None = None
    expected_message_version: StrictInt | None = Field(
        default=None,
        ge=1,
        le=SQLITE_MAX_INTEGER,
    )

    @model_validator(mode="after")
    def turn_shape_matches_kind(self) -> "TurnCreateRequest":
        client_ids = [message.client_id for message in self.mori_messages]
        if len(client_ids) != len(set(client_ids)):
            raise ValueError("mori_messages client_id values must be unique.")
        if self.kind == "submit":
            if not self.mori_messages:
                raise ValueError("submit requires Mori messages.")
            if (
                self.regenerate_from_message_id is not None
                or self.expected_message_version is not None
            ):
                raise ValueError("submit cannot carry a regeneration target.")
        elif (
            self.mori_messages
            or self.regenerate_from_message_id is None
            or self.expected_message_version is None
        ):
            raise ValueError("regenerate requires exactly one target and no Mori messages.")
        return self


class TurnAttemptRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expected_attempt_no: StrictInt = Field(ge=1, le=SQLITE_MAX_INTEGER)


class TurnData(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    client_turn_id: str
    session_id: str
    kind: str
    status: str
    attempt_no: int
    error_code: str | None
    replaces_turn_id: str | None
    created_at_ms: int
    updated_at_ms: int
    completed_at_ms: int | None
    failed_at_ms: int | None
    canceled_at_ms: int | None


class TurnResourceData(BaseModel):
    turn: TurnData
    mori_messages: list[MessageData]
    silas_messages: list[MessageData]
    replayed: bool
    recovery_required: bool


class SettingData(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    key: str
    value: str | bool
    version: int
    updated_at_ms: int | None
    persisted: bool


class SettingListData(BaseModel):
    items: list[SettingData]


class SettingUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    value: StrictStr | StrictBool
    expected_version: StrictInt = Field(ge=0, le=SQLITE_MAX_INTEGER)


class SettingUpdateData(BaseModel):
    setting: SettingData
    changed: bool
