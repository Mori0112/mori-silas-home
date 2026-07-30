from __future__ import annotations

import json
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


MAX_CONTENT_LENGTH = 65_536
MAX_METADATA_BYTES = 16_384
MAX_METADATA_DEPTH = 8
MAX_SEMANTIC_PAYLOAD_BYTES = 131_072


def _container_depth(value: Any, current: int = 0) -> int:
    if isinstance(value, dict):
        if not value:
            return current + 1
        return max(_container_depth(item, current + 1) for item in value.values())
    if isinstance(value, list):
        if not value:
            return current + 1
        return max(_container_depth(item, current + 1) for item in value)
    return current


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
        if _container_depth(value) > MAX_METADATA_DEPTH:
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
