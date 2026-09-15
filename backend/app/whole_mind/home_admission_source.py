from __future__ import annotations

import hashlib
import sqlite3
import uuid
from dataclasses import dataclass

from .evidence_admission import (
    HOME_SUBMIT_REQUEST_HASH_CONTRACT_VERSION,
    AdmissionEpochRecord,
    AdmissionObligationRecord,
    HomeReconciliationClassification,
    require_request_hash,
)
from .home_evidence_source import (
    HomeEvidenceSourceError,
    HomeTurnMoriMessageSourceReader,
    ValidatedHomeTurnMoriMessageSource,
    canonical_json_bytes,
)
from .raw_evidence import HomeTurnSubmitMoriMessageSourceRef


@dataclass(frozen=True, slots=True)
class ValidatedHomeSubmitBatch:
    turn_id: str
    turn_created_at_ms: int
    request_hash: str
    sources: tuple[ValidatedHomeTurnMoriMessageSource, ...]


@dataclass(frozen=True, slots=True)
class HomeReconciliationResult:
    classification: HomeReconciliationClassification
    batch: ValidatedHomeSubmitBatch | None = None


def build_home_turn_submit_request_hash(
    *,
    client_turn_id: str,
    sources: tuple[ValidatedHomeTurnMoriMessageSource, ...],
) -> str:
    """Rebuild the accepted submit request using authoritative Home rows."""
    try:
        parsed = uuid.UUID(client_turn_id)
    except (ValueError, AttributeError) as error:
        raise ValueError("Home client_turn_id is not a UUID.") from error
    if str(parsed) != client_turn_id:
        raise ValueError("Home client_turn_id is not canonically encoded.")
    material = {
        "client_turn_id": client_turn_id,
        "expected_message_version": None,
        "kind": "submit",
        "mori_messages": [
            {
                "client_id": source.material.client_id,
                "content": source.material.accepted_content,
                "group_id": source.material.group_id,
                "metadata": dict(source.material.metadata),
                "reply_to_id": source.material.reply_to_id,
                "type": source.material.message_type,
            }
            for source in sources
        ],
        "regenerate_from_message_id": None,
    }
    return hashlib.sha256(canonical_json_bytes(material)).hexdigest()


class HomeAcceptedTurnSourceReader:
    """Read-only reconciliation adapter over Home turn/message authority."""

    def __init__(self, connection: sqlite3.Connection) -> None:
        self.connection = connection
        self._message_reader = HomeTurnMoriMessageSourceReader(connection)

    def resolve(
        self,
        obligation: AdmissionObligationRecord,
        epoch: AdmissionEpochRecord,
    ) -> HomeReconciliationResult:
        if type(obligation) is not AdmissionObligationRecord:
            raise TypeError("resolve requires AdmissionObligationRecord.")
        if type(epoch) is not AdmissionEpochRecord:
            raise TypeError("resolve requires AdmissionEpochRecord.")
        if obligation.epoch_id != epoch.id:
            return HomeReconciliationResult(
                HomeReconciliationClassification.SOURCE_BATCH_CORRUPT
            )
        row = self.connection.execute(
            """
            SELECT id, session_id, client_turn_id, kind, request_hash, created_at_ms
            FROM turns
            WHERE session_id = ? AND client_turn_id = ?
            """,
            (
                obligation.covered_session_id.to_database(),
                str(obligation.client_turn_id),
            ),
        ).fetchone()
        if row is None:
            return HomeReconciliationResult(
                HomeReconciliationClassification.UNRESOLVED_NO_HOME_TURN
            )
        if row["request_hash"] != obligation.request_hash:
            return HomeReconciliationResult(
                HomeReconciliationClassification.REQUEST_HASH_CONFLICT
            )
        if row["kind"] != "submit":
            return HomeReconciliationResult(
                HomeReconciliationClassification.WRONG_TURN_KIND
            )
        try:
            turn_id = self._canonical_uuid(row["id"], "turn id")
            turn_session_id = self._canonical_uuid(row["session_id"], "turn session")
            client_turn_id = self._canonical_uuid(
                row["client_turn_id"], "client_turn_id"
            )
            turn_created_at_ms = self._nonnegative_integer(
                row["created_at_ms"], "turn created_at_ms"
            )
            home_request_hash = require_request_hash(row["request_hash"])
        except (TypeError, ValueError):
            return HomeReconciliationResult(
                HomeReconciliationClassification.SOURCE_BATCH_CORRUPT
            )
        if (
            turn_session_id != obligation.covered_session_id.to_database()
            or client_turn_id != str(obligation.client_turn_id)
        ):
            return HomeReconciliationResult(
                HomeReconciliationClassification.SOURCE_BATCH_CORRUPT
            )

        message_rows = self.connection.execute(
            """
            SELECT id
            FROM messages
            WHERE turn_id = ? AND role = 'mori'
            ORDER BY created_at_ms ASC, id ASC
            """,
            (turn_id,),
        ).fetchall()
        if not message_rows:
            return HomeReconciliationResult(
                HomeReconciliationClassification.SOURCE_BATCH_MISSING
            )
        if len(message_rows) != obligation.expected_mori_message_count:
            return HomeReconciliationResult(
                HomeReconciliationClassification.SOURCE_BATCH_MISSING
            )

        sources: list[ValidatedHomeTurnMoriMessageSource] = []
        try:
            for message_row in message_rows:
                message_id = self._canonical_uuid(message_row["id"], "message id")
                source = self._message_reader.resolve(
                    HomeTurnSubmitMoriMessageSourceRef(uuid.UUID(message_id))
                )
                if (
                    source.material.session_id
                    != obligation.covered_session_id.to_database()
                    or source.material.turn_id != turn_id
                ):
                    raise ValueError("Home batch ownership is inconsistent.")
                sources.append(source)
            reconstructed = build_home_turn_submit_request_hash(
                client_turn_id=client_turn_id,
                sources=tuple(sources),
            )
        except (HomeEvidenceSourceError, TypeError, ValueError):
            return HomeReconciliationResult(
                HomeReconciliationClassification.SOURCE_BATCH_CORRUPT
            )
        if (
            reconstructed != home_request_hash
            or reconstructed != obligation.request_hash
            or obligation.request_hash != home_request_hash
        ):
            return HomeReconciliationResult(
                HomeReconciliationClassification.SOURCE_BATCH_CORRUPT
            )

        boundary = self._boundary_classification(tuple(sources), epoch)
        if boundary is not None:
            return HomeReconciliationResult(boundary)
        return HomeReconciliationResult(
            HomeReconciliationClassification.MATCHING_ACCEPTED_BATCH,
            ValidatedHomeSubmitBatch(
                turn_id=turn_id,
                turn_created_at_ms=turn_created_at_ms,
                request_hash=reconstructed,
                sources=tuple(sources),
            ),
        )

    @staticmethod
    def _boundary_classification(
        sources: tuple[ValidatedHomeTurnMoriMessageSource, ...],
        epoch: AdmissionEpochRecord,
    ) -> HomeReconciliationClassification | None:
        if epoch.start_watermark_created_at_ms is None:
            return None
        watermark = (
            epoch.start_watermark_created_at_ms,
            epoch.start_watermark_message_id,
        )
        after = [
            (source.material.created_at_ms, source.material.message_id) > watermark
            for source in sources
        ]
        if all(after):
            return None
        if not any(after):
            return HomeReconciliationClassification.PRE_EPOCH_HISTORICAL_OCCURRENCE
        return HomeReconciliationClassification.SOURCE_BATCH_BOUNDARY_CORRUPT

    @staticmethod
    def _canonical_uuid(value: object, field_name: str) -> str:
        if type(value) is not str:
            raise TypeError(f"Home {field_name} is not text.")
        parsed = uuid.UUID(value)
        if str(parsed) != value:
            raise ValueError(f"Home {field_name} is not canonical.")
        return value

    @staticmethod
    def _nonnegative_integer(value: object, field_name: str) -> int:
        if type(value) is not int or value < 0:
            raise ValueError(f"Home {field_name} is not non-negative.")
        return value


def request_hash_contract_version() -> str:
    return HOME_SUBMIT_REQUEST_HASH_CONTRACT_VERSION
