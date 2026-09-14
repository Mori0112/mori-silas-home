from __future__ import annotations

import hashlib
import json
import sqlite3
from dataclasses import dataclass
from typing import Any, Mapping

from .raw_evidence import (
    HOME_MESSAGE_FINGERPRINT_CONTRACT_VERSION,
    EvidenceSourceKind,
    EvidenceSourceOwner,
    HomeTurnSubmitMoriMessageSourceRef,
    SourceLifecycle,
)


MAX_HOME_EVIDENCE_CONTENT_LENGTH = 65_536
MAX_HOME_EVIDENCE_METADATA_BYTES = 16_384
MAX_HOME_EVIDENCE_METADATA_DEPTH = 8
MAX_HOME_EVIDENCE_CLIENT_ID_LENGTH = 128
MAX_HOME_EVIDENCE_GROUP_ID_LENGTH = 128
RECALLED_CONTENT_PLACEHOLDER = "消息已撤回"


class HomeEvidenceSourceError(RuntimeError):
    """Base error for read-only Home message authority inspection."""


class HomeEvidenceSourceNotFoundError(HomeEvidenceSourceError):
    """The typed Home source reference has no current backing row."""


class HomeEvidenceSourceInvariantError(HomeEvidenceSourceError):
    """The backing Home row cannot prove the approved occurrence shape."""


@dataclass(frozen=True, slots=True)
class HomeMessageFingerprintMaterial:
    message_id: str
    session_id: str
    turn_id: str
    turn_request_hash: str
    client_id: str
    role: str
    message_type: str
    accepted_content: str
    reply_to_id: str | None
    group_id: str | None
    metadata: Mapping[str, Any]
    created_at_ms: int

    def as_canonical_value(self) -> dict[str, object]:
        return {
            "accepted_content": self.accepted_content,
            "client_id": self.client_id,
            "contract_version": HOME_MESSAGE_FINGERPRINT_CONTRACT_VERSION,
            "created_at_ms": self.created_at_ms,
            "group_id": self.group_id,
            "message_id": self.message_id,
            "metadata": dict(self.metadata),
            "reply_to_id": self.reply_to_id,
            "role": self.role,
            "session_id": self.session_id,
            "source_kind": (
                EvidenceSourceKind.HOME_TURN_SUBMIT_MORI_TEXT_LINK_V1.value
            ),
            "source_owner": EvidenceSourceOwner.HOME_MESSAGE_AUTHORITY.value,
            "turn_id": self.turn_id,
            "turn_request_hash": self.turn_request_hash,
            "type": self.message_type,
        }


@dataclass(frozen=True, slots=True)
class ValidatedHomeTurnMoriMessageSource:
    reference: HomeTurnSubmitMoriMessageSourceRef
    material: HomeMessageFingerprintMaterial
    fingerprint: str
    lifecycle: SourceLifecycle
    recalled_at_ms: int | None
    deleted_at_ms: int | None
    delete_reason: str | None


def _reject_json_constant(value: str) -> None:
    raise ValueError(f"Non-finite JSON number is not allowed: {value}")


def _container_depth_exceeds(value: object, limit: int) -> bool:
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


def canonical_json_bytes(value: object) -> bytes:
    try:
        encoded = json.dumps(
            value,
            ensure_ascii=False,
            allow_nan=False,
            separators=(",", ":"),
            sort_keys=True,
        ).encode("utf-8")
    except (TypeError, ValueError) as error:
        raise HomeEvidenceSourceInvariantError(
            "Home source contains non-canonical JSON material."
        ) from error
    return encoded


def parse_bounded_home_metadata(raw: object) -> dict[str, Any]:
    if type(raw) is not str:
        raise HomeEvidenceSourceInvariantError(
            "Home source metadata storage is not text."
        )
    if len(raw.encode("utf-8")) > MAX_HOME_EVIDENCE_METADATA_BYTES:
        raise HomeEvidenceSourceInvariantError(
            "Home source metadata storage exceeds the accepted byte limit."
        )
    try:
        value = json.loads(raw, parse_constant=_reject_json_constant)
    except (TypeError, ValueError, json.JSONDecodeError) as error:
        raise HomeEvidenceSourceInvariantError(
            "Home source metadata is malformed JSON."
        ) from error
    if type(value) is not dict:
        raise HomeEvidenceSourceInvariantError(
            "Home source metadata is not a JSON object."
        )
    if _container_depth_exceeds(value, MAX_HOME_EVIDENCE_METADATA_DEPTH):
        raise HomeEvidenceSourceInvariantError(
            "Home source metadata nesting exceeds the accepted contract."
        )
    encoded = canonical_json_bytes(value)
    if len(encoded) > MAX_HOME_EVIDENCE_METADATA_BYTES:
        raise HomeEvidenceSourceInvariantError(
            "Home source metadata exceeds the accepted byte limit."
        )
    return value


def build_home_turn_submit_mori_message_fingerprint(
    material: HomeMessageFingerprintMaterial,
) -> str:
    if type(material) is not HomeMessageFingerprintMaterial:
        raise TypeError(
            "Fingerprinting requires HomeMessageFingerprintMaterial."
        )
    return hashlib.sha256(
        canonical_json_bytes(material.as_canonical_value())
    ).hexdigest()


def _require_canonical_uuid(value: object, field_name: str) -> str:
    if type(value) is not str:
        raise HomeEvidenceSourceInvariantError(
            f"Home source {field_name} is not text."
        )
    try:
        parsed = HomeTurnSubmitMoriMessageSourceRef.from_database(value)
    except (TypeError, ValueError) as error:
        raise HomeEvidenceSourceInvariantError(
            f"Home source {field_name} is not a canonical UUID."
        ) from error
    return parsed.to_database()


def _require_optional_canonical_uuid(value: object, field_name: str) -> str | None:
    if value is None:
        return None
    return _require_canonical_uuid(value, field_name)


def _require_nonnegative_integer(value: object, field_name: str) -> int:
    if type(value) is not int or value < 0:
        raise HomeEvidenceSourceInvariantError(
            f"Home source {field_name} is not a non-negative integer."
        )
    return value


def _require_bounded_text(
    value: object,
    field_name: str,
    *,
    maximum: int,
    allow_empty: bool = False,
) -> str:
    if type(value) is not str:
        raise HomeEvidenceSourceInvariantError(
            f"Home source {field_name} is not text."
        )
    if len(value) > maximum or (not allow_empty and not value.strip()):
        raise HomeEvidenceSourceInvariantError(
            f"Home source {field_name} violates its accepted bounds."
        )
    return value


class HomeTurnMoriMessageSourceReader:
    """Read-only adapter over the Home message/turn authority."""

    def __init__(self, connection: sqlite3.Connection) -> None:
        self.connection = connection

    def resolve(
        self,
        reference: HomeTurnSubmitMoriMessageSourceRef,
    ) -> ValidatedHomeTurnMoriMessageSource:
        if type(reference) is not HomeTurnSubmitMoriMessageSourceRef:
            raise TypeError("resolve requires a typed Home source reference.")
        row = self.connection.execute(
            """
            SELECT
                messages.id AS message_id,
                messages.session_id AS message_session_id,
                messages.client_id,
                messages.role,
                messages.type AS message_type,
                messages.content,
                messages.status AS message_status,
                messages.reply_to_id,
                messages.group_id,
                messages.original_content,
                messages.metadata_json,
                messages.created_at_ms,
                messages.recalled_at_ms,
                messages.deleted_at_ms,
                messages.delete_reason,
                messages.turn_id AS message_turn_id,
                turns.id AS turn_id,
                turns.session_id AS turn_session_id,
                turns.kind AS turn_kind,
                turns.request_hash AS turn_request_hash
            FROM messages
            LEFT JOIN turns ON turns.id = messages.turn_id
            WHERE messages.id = ?
            """,
            (reference.to_database(),),
        ).fetchone()
        if row is None:
            raise HomeEvidenceSourceNotFoundError(
                "The authoritative Home source does not exist."
            )

        message_id = _require_canonical_uuid(row["message_id"], "message_id")
        session_id = _require_canonical_uuid(
            row["message_session_id"], "session_id"
        )
        turn_id = _require_canonical_uuid(row["message_turn_id"], "turn_id")
        joined_turn_id = _require_canonical_uuid(row["turn_id"], "joined turn_id")
        turn_session_id = _require_canonical_uuid(
            row["turn_session_id"], "turn session_id"
        )
        if message_id != reference.to_database():
            raise HomeEvidenceSourceInvariantError(
                "Home source reference resolved a different message."
            )
        if turn_id != joined_turn_id or session_id != turn_session_id:
            raise HomeEvidenceSourceInvariantError(
                "Home message and turn ownership disagree."
            )
        if row["turn_kind"] != "submit":
            raise HomeEvidenceSourceInvariantError(
                "Home source is not a submit-turn occurrence."
            )
        request_hash = row["turn_request_hash"]
        if (
            type(request_hash) is not str
            or len(request_hash) != 64
            or any(character not in "0123456789abcdef" for character in request_hash)
        ):
            raise HomeEvidenceSourceInvariantError(
                "Home turn request hash is invalid."
            )
        if row["role"] != "mori":
            raise HomeEvidenceSourceInvariantError(
                "Home source role is outside the approved scope."
            )
        message_type = row["message_type"]
        if message_type not in ("text", "link"):
            raise HomeEvidenceSourceInvariantError(
                "Home source type is outside the approved scope."
            )

        client_id = _require_bounded_text(
            row["client_id"],
            "client_id",
            maximum=MAX_HOME_EVIDENCE_CLIENT_ID_LENGTH,
        )
        reply_to_id = _require_optional_canonical_uuid(
            row["reply_to_id"], "reply_to_id"
        )
        group_id_raw = row["group_id"]
        group_id = (
            None
            if group_id_raw is None
            else _require_bounded_text(
                group_id_raw,
                "group_id",
                maximum=MAX_HOME_EVIDENCE_GROUP_ID_LENGTH,
            )
        )
        metadata = parse_bounded_home_metadata(row["metadata_json"])
        created_at_ms = _require_nonnegative_integer(
            row["created_at_ms"], "created_at_ms"
        )

        recalled_at_raw = row["recalled_at_ms"]
        deleted_at_raw = row["deleted_at_ms"]
        recalled_at_ms = (
            None
            if recalled_at_raw is None
            else _require_nonnegative_integer(recalled_at_raw, "recalled_at_ms")
        )
        deleted_at_ms = (
            None
            if deleted_at_raw is None
            else _require_nonnegative_integer(deleted_at_raw, "deleted_at_ms")
        )
        delete_reason = row["delete_reason"]
        if deleted_at_ms is None:
            if delete_reason is not None:
                raise HomeEvidenceSourceInvariantError(
                    "Home source has a delete reason without deletion."
                )
        else:
            delete_reason = _require_bounded_text(
                delete_reason,
                "delete_reason",
                maximum=128,
            )

        status = row["message_status"]
        original_content = row["original_content"]
        content = row["content"]
        if recalled_at_ms is None:
            if status != "sent" or original_content is not None:
                raise HomeEvidenceSourceInvariantError(
                    "Home source current/recall fields disagree."
                )
            accepted_content = _require_bounded_text(
                content,
                "content",
                maximum=MAX_HOME_EVIDENCE_CONTENT_LENGTH,
                allow_empty=message_type == "link",
            )
        else:
            if (
                status != "recalled"
                or content != RECALLED_CONTENT_PLACEHOLDER
                or type(original_content) is not str
            ):
                raise HomeEvidenceSourceInvariantError(
                    "Home source recall fields disagree."
                )
            accepted_content = _require_bounded_text(
                original_content,
                "original_content",
                maximum=MAX_HOME_EVIDENCE_CONTENT_LENGTH,
                allow_empty=message_type == "link",
            )
            if deleted_at_ms is not None and recalled_at_ms > deleted_at_ms:
                raise HomeEvidenceSourceInvariantError(
                    "Home source deletion predates its recall."
                )

        if deleted_at_ms is not None:
            lifecycle = SourceLifecycle.SOFT_DELETED
        elif recalled_at_ms is not None:
            lifecycle = SourceLifecycle.RECALLED
        else:
            lifecycle = SourceLifecycle.CURRENT

        material = HomeMessageFingerprintMaterial(
            message_id=message_id,
            session_id=session_id,
            turn_id=turn_id,
            turn_request_hash=request_hash,
            client_id=client_id,
            role="mori",
            message_type=message_type,
            accepted_content=accepted_content,
            reply_to_id=reply_to_id,
            group_id=group_id,
            metadata=metadata,
            created_at_ms=created_at_ms,
        )
        return ValidatedHomeTurnMoriMessageSource(
            reference=reference,
            material=material,
            fingerprint=build_home_turn_submit_mori_message_fingerprint(material),
            lifecycle=lifecycle,
            recalled_at_ms=recalled_at_ms,
            deleted_at_ms=deleted_at_ms,
            delete_reason=delete_reason,
        )
