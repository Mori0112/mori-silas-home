from __future__ import annotations

import base64
import binascii
import json
from dataclasses import dataclass
from typing import Any


CURSOR_VERSION = 1
SQLITE_MAX_INTEGER = 2**63 - 1


class CursorError(ValueError):
    pass


@dataclass(frozen=True)
class MessageCursor:
    created_at_ms: int
    message_id: str


def encode_message_cursor(created_at_ms: int, message_id: str) -> str:
    payload = json.dumps(
        {
            "v": CURSOR_VERSION,
            "created_at_ms": created_at_ms,
            "id": message_id,
        },
        separators=(",", ":"),
        sort_keys=True,
    ).encode("utf-8")
    return base64.urlsafe_b64encode(payload).decode("ascii").rstrip("=")


def decode_message_cursor(value: str) -> MessageCursor:
    if not value or len(value) > 512:
        raise CursorError("Cursor is empty or too long.")
    try:
        padding = "=" * (-len(value) % 4)
        raw = base64.b64decode(
            value + padding,
            altchars=b"-_",
            validate=True,
        )
        payload: Any = json.loads(raw.decode("utf-8"))
    except (binascii.Error, UnicodeDecodeError, json.JSONDecodeError) as error:
        raise CursorError("Cursor is not valid Base64URL JSON.") from error

    if not isinstance(payload, dict) or set(payload) != {
        "v",
        "created_at_ms",
        "id",
    }:
        raise CursorError("Cursor has an invalid shape.")
    if payload["v"] != CURSOR_VERSION:
        raise CursorError("Cursor version is not supported.")
    created_at_ms = payload["created_at_ms"]
    message_id = payload["id"]
    if (
        isinstance(created_at_ms, bool)
        or not isinstance(created_at_ms, int)
        or created_at_ms < 0
        or created_at_ms > SQLITE_MAX_INTEGER
    ):
        raise CursorError("Cursor timestamp is invalid.")
    if (
        not isinstance(message_id, str)
        or not message_id
        or len(message_id) > 128
    ):
        raise CursorError("Cursor message ID is invalid.")
    return MessageCursor(
        created_at_ms=created_at_ms,
        message_id=message_id,
    )
