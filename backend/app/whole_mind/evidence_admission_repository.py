from __future__ import annotations

import hashlib
import sqlite3
import time
import uuid
from dataclasses import dataclass
from typing import Sequence

from ..db.connection import immediate_transaction
from .evidence_admission import (
    ADMISSION_EPOCH_KEY_FINGERPRINT_CONTRACT_VERSION,
    ADMISSION_EPOCH_RECORD_CONTRACT_VERSION,
    ADMISSION_OBLIGATION_RECORD_CONTRACT_VERSION,
    ADMISSION_SETTLEMENT_MANIFEST_CONTRACT_VERSION,
    HOME_SUBMIT_REQUEST_HASH_CONTRACT_VERSION,
    RUNTIME_CONFIGURATION_GENERATION_REF_CONTRACT_VERSION,
    AdmissionEpochAuthorization,
    AdmissionEpochFence,
    AdmissionEpochId,
    AdmissionEpochKeyFingerprint,
    AdmissionEpochLifecycle,
    AdmissionEpochRecord,
    AdmissionObligationId,
    AdmissionObligationRecord,
    AdmissionObligationState,
    AdmissionSettlementAuthority,
    AdmissionSourceScope,
    CANONICAL_DEFAULT_HOME_SESSION_ID,
    CurrentPreparedObligation,
    EvidenceAdmissionConflictError,
    EvidenceAdmissionRequestConflictError,
    EvidenceAdmissionInvariantError,
    EvidenceAdmissionNotFoundError,
    EvidenceAdmissionOuterTransactionRequiredError,
    EvidenceAdmissionOutOfScopeError,
    EvidenceAdmissionStaleFenceError,
    HomeReconciliationClassification,
    HomeSessionId,
    AdmissionObligationReplay,
    RuntimeConfigurationGenerationRef,
    PreparedObligationCursor,
    fingerprint_admission_epoch_key,
    require_request_hash,
)
from .home_admission_source import (
    HomeAcceptedTurnSourceReader,
    HomeReconciliationResult,
    ValidatedHomeSubmitBatch,
)
from .home_evidence_source import canonical_json_bytes
from .identity import SubjectId, SubjectIdentityError, SubjectIdentityRepository
from .raw_evidence import EvidenceSourceKind, EvidenceSourceOwner, RawEvidenceRecord
from .raw_evidence_repository import RawEvidenceRepository


def _now_ms() -> int:
    return int(time.time() * 1_000)


def _nonnegative(value: int | None, name: str) -> int:
    if type(value) is not int or value < 0:
        raise ValueError(f"{name} must be a non-negative integer.")
    return value


def _canonical_uuid(value: object, name: str) -> str:
    if type(value) is not str:
        raise EvidenceAdmissionInvariantError(f"Persisted {name} is not text.")
    try:
        parsed = uuid.UUID(value)
    except (ValueError, AttributeError) as error:
        raise EvidenceAdmissionInvariantError(
            f"Persisted {name} is not a UUID."
        ) from error
    if str(parsed) != value:
        raise EvidenceAdmissionInvariantError(
            f"Persisted {name} is not canonically encoded."
        )
    return value


@dataclass(frozen=True, slots=True)
class _SettlementMaterial:
    digest: str
    message_count: int
    home_turn_id: str
    home_turn_created_at_ms: int


class EvidenceAdmissionRepository:
    """Owner for admission epochs and scoped operational obligations."""

    def __init__(self, connection: sqlite3.Connection) -> None:
        self.connection = connection
        self._home_reader = HomeAcceptedTurnSourceReader(connection)

    def audit_recovery_state(
        self,
    ) -> tuple[tuple[AdmissionEpochRecord, ...], tuple[AdmissionObligationRecord, ...]]:
        """Validate all canonical admission authority and settlement history."""
        epoch_rows = self.connection.execute(
            """
            SELECT * FROM mind_evidence_admission_epochs
            ORDER BY created_at_ms ASC, id ASC
            """
        ).fetchall()
        epochs = tuple(self._epoch_from_row(row) for row in epoch_rows)
        for epoch in epochs:
            self.is_epoch_disabled(epoch.id)
        by_id = {epoch.id: epoch for epoch in epochs}
        current_bindings: set[tuple[SubjectId, AdmissionSourceScope, HomeSessionId]] = set()
        for epoch in epochs:
            self._require_epoch_subject_authority(epoch)
            binding = (
                epoch.subject_id,
                epoch.source_scope,
                epoch.covered_session_id,
            )
            if epoch.lifecycle is AdmissionEpochLifecycle.CURRENT:
                if binding in current_bindings:
                    raise EvidenceAdmissionInvariantError(
                        "Multiple current epochs claim one admission scope."
                    )
                current_bindings.add(binding)
            else:
                successor = by_id.get(epoch.superseded_by_epoch_id)
                if successor is None or (
                    successor.subject_id,
                    successor.source_scope,
                    successor.covered_session_id,
                ) != binding:
                    raise EvidenceAdmissionInvariantError(
                        "Admission epoch successor binding is invalid."
                    )

        obligation_rows = self.connection.execute(
            """
            SELECT * FROM mind_evidence_admission_obligations
            ORDER BY created_at_ms ASC, id ASC
            """
        ).fetchall()
        obligations: list[AdmissionObligationRecord] = []
        evidence_owner = RawEvidenceRepository(self.connection)
        for row in obligation_rows:
            obligation = self._obligation_from_row(row)
            epoch = by_id.get(obligation.epoch_id)
            if epoch is None:
                raise EvidenceAdmissionInvariantError(
                    "Admission obligation owner epoch is missing."
                )
            self._require_obligation_epoch_binding(obligation, epoch)
            self._require_epoch_subject_authority(epoch)
            result = self._home_reader.resolve(obligation, epoch)
            if self.has_home_acceptance(obligation.id):
                self.require_home_acceptance(obligation.id)
            if obligation.state is AdmissionObligationState.SETTLED:
                if (
                    result.classification
                    is not HomeReconciliationClassification.MATCHING_ACCEPTED_BATCH
                    or result.batch is None
                ):
                    raise EvidenceAdmissionInvariantError(
                        "Settled admission no longer has a provable Home batch."
                    )
                evidence_records = tuple(
                    evidence_owner.get_by_source(
                        obligation.subject_id,
                        source.reference,
                    )
                    for source in result.batch.sources
                )
                material = self._settlement_material(
                    obligation,
                    result.batch,
                    evidence_records,
                )
                self._require_matching_settlement(obligation, material)
            else:
                classification = result.classification
                allowed = {
                    HomeReconciliationClassification.UNRESOLVED_NO_HOME_TURN,
                    HomeReconciliationClassification.MATCHING_ACCEPTED_BATCH,
                    HomeReconciliationClassification.PRE_EPOCH_HISTORICAL_OCCURRENCE,
                    HomeReconciliationClassification.UNOBLIGATED_EXISTING_OCCURRENCE,
                    HomeReconciliationClassification.REQUEST_HASH_CONFLICT,
                    HomeReconciliationClassification.WRONG_TURN_KIND,
                }
                if epoch.lifecycle is AdmissionEpochLifecycle.SUPERSEDED or self.is_epoch_disabled(epoch.id):
                    allowed = {
                        HomeReconciliationClassification.UNRESOLVED_NO_HOME_TURN,
                        HomeReconciliationClassification.STALE_EPOCH_UNRESOLVED_HISTORY,
                        HomeReconciliationClassification.PRE_EPOCH_HISTORICAL_OCCURRENCE,
                        HomeReconciliationClassification.UNOBLIGATED_EXISTING_OCCURRENCE,
                        HomeReconciliationClassification.REQUEST_HASH_CONFLICT,
                        HomeReconciliationClassification.WRONG_TURN_KIND,
                    }
                    if (
                        classification
                        is HomeReconciliationClassification.MATCHING_ACCEPTED_BATCH
                    ):
                        classification = (
                            HomeReconciliationClassification.STALE_EPOCH_UNRESOLVED_HISTORY
                        )
                if classification not in allowed:
                    raise EvidenceAdmissionInvariantError(
                        "Prepared admission reconciliation state is inconsistent."
                    )
            obligations.append(obligation)
        return epochs, tuple(obligations)

    def get_epoch(self, epoch_id: AdmissionEpochId) -> AdmissionEpochRecord:
        if type(epoch_id) is not AdmissionEpochId:
            raise TypeError("get_epoch requires AdmissionEpochId.")
        row = self.connection.execute(
            "SELECT * FROM mind_evidence_admission_epochs WHERE id = ?",
            (epoch_id.to_database(),),
        ).fetchone()
        if row is None:
            raise EvidenceAdmissionNotFoundError("Admission epoch was not found.")
        return self._epoch_from_row(row)

    def disable_current_epochs(self, *, reason: str) -> None:
        """Startup-only control-plane carve-out; never read Home/Evidence content."""
        if reason not in {"off", "shadow", "blocked"}:
            raise ValueError("Invalid admission disablement reason.")
        with immediate_transaction(self.connection):
            self.connection.execute(
                """
                INSERT INTO mind_evidence_admission_epoch_disablements (
                    epoch_id, record_contract_version, disabled_at_ms, reason
                )
                SELECT id, 'whole-mind-admission-disablement-v1',
                       MAX(created_at_ms, ?), ?
                FROM mind_evidence_admission_epochs
                WHERE lifecycle = 'current'
                ON CONFLICT(epoch_id) DO NOTHING
                """,
                (_now_ms(), reason),
            )

    def is_epoch_disabled(self, epoch_id: AdmissionEpochId) -> bool:
        row = self.connection.execute(
            "SELECT * FROM mind_evidence_admission_epoch_disablements WHERE epoch_id = ?",
            (epoch_id.to_database(),),
        ).fetchone()
        if row is None:
            return False
        epoch = self.get_epoch(epoch_id)
        if (
            row["record_contract_version"] != "whole-mind-admission-disablement-v1"
            or type(row["disabled_at_ms"]) is not int
            or row["disabled_at_ms"] < epoch.created_at_ms
            or row["reason"] not in {"off", "shadow", "blocked"}
        ):
            raise EvidenceAdmissionInvariantError("Invalid admission disablement record.")
        return True

    def current_epoch(self, authorization: AdmissionEpochAuthorization) -> AdmissionEpochRecord | None:
        self._require_authorized_subject(authorization.subject_id)
        return self._current_epoch(
            authorization.subject_id, authorization.source_scope, authorization.covered_session_id
        )

    def obligations_for_client_turn(self, client_turn_id: uuid.UUID) -> tuple[AdmissionObligationRecord, ...]:
        return self._validated_obligations_for_client_turn(client_turn_id)

    def get_obligation(
        self,
        obligation_id: AdmissionObligationId,
    ) -> AdmissionObligationRecord:
        if type(obligation_id) is not AdmissionObligationId:
            raise TypeError("get_obligation requires AdmissionObligationId.")
        row = self.connection.execute(
            "SELECT * FROM mind_evidence_admission_obligations WHERE id = ?",
            (obligation_id.to_database(),),
        ).fetchone()
        if row is None:
            raise EvidenceAdmissionNotFoundError(
                "Admission obligation was not found."
            )
        return self._obligation_from_row(row)

    def create_or_replay_epoch(
        self,
        *,
        authorization: AdmissionEpochAuthorization,
        admission_epoch_key: str,
        expected_current_fence: AdmissionEpochFence | None = None,
        created_at_ms: int | None = None,
    ) -> AdmissionEpochRecord:
        if type(authorization) is not AdmissionEpochAuthorization:
            raise TypeError("Epoch creation requires AdmissionEpochAuthorization.")
        if expected_current_fence is not None and type(expected_current_fence) is not AdmissionEpochFence:
            raise TypeError("expected_current_fence requires AdmissionEpochFence.")
        timestamp = _now_ms() if created_at_ms is None else created_at_ms
        _nonnegative(timestamp, "created_at_ms")
        fingerprint = fingerprint_admission_epoch_key(admission_epoch_key)

        with immediate_transaction(self.connection):
            existing_row = self.connection.execute(
                """
                SELECT * FROM mind_evidence_admission_epochs
                WHERE epoch_key_fingerprint_contract_version = ?
                  AND epoch_key_fingerprint = ?
                """,
                (
                    ADMISSION_EPOCH_KEY_FINGERPRINT_CONTRACT_VERSION,
                    fingerprint.to_database(),
                ),
            ).fetchone()
            if existing_row is not None:
                existing = self._epoch_from_row(existing_row)
                if not self._epoch_binding_matches(existing, authorization):
                    raise EvidenceAdmissionConflictError(
                        "Admission epoch key is bound to different authority material."
                    )
                if existing.lifecycle is not AdmissionEpochLifecycle.CURRENT or self.is_epoch_disabled(existing.id):
                    raise EvidenceAdmissionStaleFenceError(
                        "A superseded admission epoch key cannot be reactivated."
                    )
                self._require_epoch_subject_authority(existing)
                return existing

            self._require_authorized_subject(authorization.subject_id)
            watermark = self._capture_validated_watermark(
                authorization.covered_session_id
            )
            current = self._current_epoch(
                authorization.subject_id,
                authorization.source_scope,
                authorization.covered_session_id,
            )
            if current is None:
                if expected_current_fence is not None:
                    raise EvidenceAdmissionStaleFenceError(
                        "No current epoch matches the supplied fence."
                    )
            else:
                if expected_current_fence is None:
                    raise EvidenceAdmissionStaleFenceError(
                        "Replacing a current epoch requires its exact fence."
                    )
                self._require_current_epoch_fence(current, expected_current_fence, replacing=True)

            epoch_id = AdmissionEpochId.new()
            if current is not None:
                updated = self.connection.execute(
                    """
                    UPDATE mind_evidence_admission_epochs
                    SET lifecycle = 'superseded', owner_version = 2,
                        superseded_at_ms = ?, superseded_by_epoch_id = ?
                    WHERE id = ? AND lifecycle = 'current' AND owner_version = 1
                    """,
                    (
                        timestamp,
                        epoch_id.to_database(),
                        current.id.to_database(),
                    ),
                )
                if updated.rowcount != 1:
                    raise EvidenceAdmissionStaleFenceError(
                        "Current epoch changed before supersession."
                    )
            self.connection.execute(
                """
                INSERT INTO mind_evidence_admission_epochs (
                    id, record_contract_version, subject_id, source_scope,
                    covered_session_id,
                    epoch_key_fingerprint_contract_version,
                    epoch_key_fingerprint,
                    runtime_configuration_generation_contract_version,
                    runtime_configuration_generation,
                    start_watermark_created_at_ms,
                    start_watermark_message_id,
                    lifecycle, owner_version, created_at_ms
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'current', 1, ?)
                """,
                (
                    epoch_id.to_database(),
                    ADMISSION_EPOCH_RECORD_CONTRACT_VERSION,
                    authorization.subject_id.to_database(),
                    authorization.source_scope.value,
                    authorization.covered_session_id.to_database(),
                    ADMISSION_EPOCH_KEY_FINGERPRINT_CONTRACT_VERSION,
                    fingerprint.to_database(),
                    RUNTIME_CONFIGURATION_GENERATION_REF_CONTRACT_VERSION,
                    authorization.runtime_configuration_generation.to_database(),
                    None if watermark is None else watermark[0],
                    None if watermark is None else watermark[1],
                    timestamp,
                ),
            )
            return self.get_epoch(epoch_id)

    def create_or_replay_obligation(
        self,
        *,
        epoch_fence: AdmissionEpochFence,
        client_turn_id: uuid.UUID,
        request_hash: str,
        expected_mori_message_count: int,
        created_at_ms: int | None = None,
    ) -> AdmissionObligationReplay:
        if type(epoch_fence) is not AdmissionEpochFence:
            raise TypeError("Obligation creation requires AdmissionEpochFence.")
        if type(client_turn_id) is not uuid.UUID:
            raise TypeError("client_turn_id must be UUID.")
        request_hash = require_request_hash(request_hash)
        if (
            type(expected_mori_message_count) is not int
            or not 1 <= expected_mori_message_count <= 16
        ):
            raise ValueError("expected_mori_message_count must be between 1 and 16.")
        timestamp = _now_ms() if created_at_ms is None else created_at_ms
        _nonnegative(timestamp, "created_at_ms")

        with immediate_transaction(self.connection):
            relevant = self._validated_obligations_for_client_turn(client_turn_id)
            matching = tuple(
                record
                for record in relevant
                if record.epoch_id == epoch_fence.epoch_id
                and record.covered_session_id == epoch_fence.covered_session_id
            )
            if len(matching) > 1:
                raise EvidenceAdmissionInvariantError(
                    "Multiple obligations claim the same logical identity."
                )
            if matching:
                existing = matching[0]
                if existing.request_hash != request_hash:
                    raise EvidenceAdmissionRequestConflictError(
                        "Admission obligation request payload differs."
                    )
                if (
                    existing.subject_id != epoch_fence.subject_id
                    or existing.source_scope is not epoch_fence.source_scope
                    or existing.request_hash != request_hash
                    or existing.expected_mori_message_count
                    != expected_mori_message_count
                ):
                    raise EvidenceAdmissionConflictError(
                        "Admission obligation replay conflicts with immutable state."
                    )
                epoch = self.get_epoch(existing.epoch_id)
                self._require_obligation_epoch_binding(existing, epoch)
                return AdmissionObligationReplay(existing)

            if any(
                record.state is AdmissionObligationState.SETTLED
                for record in relevant
            ):
                raise EvidenceAdmissionConflictError(
                    "A settled historical admission prevents a new obligation."
                )

            epoch = self.get_epoch(epoch_fence.epoch_id)
            self._require_epoch_subject_authority(epoch)
            self._require_current_epoch_fence(epoch, epoch_fence)
            self._capture_validated_watermark(epoch.covered_session_id)
            home_row = self.connection.execute(
                """
                SELECT id, request_hash
                FROM turns
                WHERE session_id = ? AND client_turn_id = ?
                """,
                (
                    epoch.covered_session_id.to_database(),
                    str(client_turn_id),
                ),
            ).fetchone()
            if home_row is not None:
                if home_row["request_hash"] != request_hash:
                    raise EvidenceAdmissionRequestConflictError(
                        "Existing Home turn has a different request hash."
                    )
                raise EvidenceAdmissionOutOfScopeError(
                    "An existing Home turn cannot receive a retroactive obligation."
                )

            obligation_id = AdmissionObligationId.new()
            self.connection.execute(
                """
                INSERT INTO mind_evidence_admission_obligations (
                    id, record_contract_version, epoch_id, subject_id,
                    source_scope, covered_session_id, client_turn_id,
                    request_hash_contract_version, request_hash,
                    expected_mori_message_count, state, current_version,
                    created_at_ms, head_updated_at_ms
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'prepared', 1, ?, ?)
                """,
                (
                    obligation_id.to_database(),
                    ADMISSION_OBLIGATION_RECORD_CONTRACT_VERSION,
                    epoch.id.to_database(),
                    epoch.subject_id.to_database(),
                    epoch.source_scope.value,
                    epoch.covered_session_id.to_database(),
                    str(client_turn_id),
                    HOME_SUBMIT_REQUEST_HASH_CONTRACT_VERSION,
                    request_hash,
                    expected_mori_message_count,
                    timestamp,
                    timestamp,
                ),
            )
            return AdmissionObligationReplay(self.get_obligation(obligation_id))

    def has_home_acceptance(self, obligation_id: AdmissionObligationId) -> bool:
        return self.connection.execute(
            "SELECT 1 FROM mind_evidence_admission_home_acceptances WHERE obligation_id = ?",
            (obligation_id.to_database(),),
        ).fetchone() is not None

    def require_home_acceptance(self, obligation_id: AdmissionObligationId) -> None:
        row = self.connection.execute(
            "SELECT * FROM mind_evidence_admission_home_acceptances WHERE obligation_id = ?",
            (obligation_id.to_database(),),
        ).fetchone()
        obligation = self.get_obligation(obligation_id)
        epoch = self.get_epoch(obligation.epoch_id)
        result = self._home_reader.resolve(obligation, epoch)
        if (
            row is None
            or row["record_contract_version"] != "whole-mind-home-admission-acceptance-v1"
            or result.batch is None
            or row["home_turn_id"] != result.batch.turn_id
            or row["home_turn_created_at_ms"] != result.batch.turn_created_at_ms
        ):
            raise EvidenceAdmissionConflictError("No matching fenced Home acceptance is recorded.")

    def record_home_acceptance(
        self,
        obligation_id: AdmissionObligationId,
        authority: AdmissionSettlementAuthority,
        *,
        home_turn_id: str,
    ) -> None:
        if not self.connection.in_transaction:
            raise EvidenceAdmissionOuterTransactionRequiredError(
                "Home acceptance binding requires the Home begin transaction."
            )
        self.require_current_prepared_continuation(obligation_id, authority)
        result = self.reconcile(obligation_id)
        if result.batch is None or result.batch.turn_id != home_turn_id:
            raise EvidenceAdmissionConflictError("Home begin does not match the obligation.")
        self.connection.execute(
            """
            INSERT INTO mind_evidence_admission_home_acceptances (
                obligation_id, record_contract_version, home_turn_id, home_turn_created_at_ms
            ) VALUES (?, 'whole-mind-home-admission-acceptance-v1', ?, ?)
            ON CONFLICT(obligation_id) DO NOTHING
            """,
            (obligation_id.to_database(), home_turn_id, result.batch.turn_created_at_ms),
        )
        self.require_home_acceptance(obligation_id)

    def require_current_prepared_continuation(
        self,
        obligation_id: AdmissionObligationId,
        authority: AdmissionSettlementAuthority,
    ) -> CurrentPreparedObligation:
        if type(authority) is not AdmissionSettlementAuthority:
            raise TypeError("Continuation requires AdmissionSettlementAuthority.")
        with immediate_transaction(self.connection):
            record = self.get_obligation(obligation_id)
            if record.state is not AdmissionObligationState.PREPARED:
                raise EvidenceAdmissionConflictError(
                    "Only a prepared obligation can authorize continuation."
                )
            epoch = self.get_epoch(record.epoch_id)
            self._require_obligation_epoch_binding(record, epoch)
            self._require_epoch_subject_authority(epoch)
            self._require_current_epoch_fence(epoch, authority.epoch_fence)
            self._capture_validated_watermark(epoch.covered_session_id)
            if (
                record.subject_id != epoch.subject_id
                or record.source_scope is not epoch.source_scope
                or record.covered_session_id != epoch.covered_session_id
            ):
                raise EvidenceAdmissionInvariantError(
                    "Obligation and epoch authority bindings disagree."
                )
            return CurrentPreparedObligation(record, epoch)

    def reconcile(
        self,
        obligation_id: AdmissionObligationId,
    ) -> HomeReconciliationResult:
        record = self.get_obligation(obligation_id)
        epoch = self.get_epoch(record.epoch_id)
        self._require_obligation_epoch_binding(record, epoch)
        result = self._home_reader.resolve(record, epoch)
        if (
            record.state is AdmissionObligationState.PREPARED
            and (epoch.lifecycle is AdmissionEpochLifecycle.SUPERSEDED or self.is_epoch_disabled(epoch.id))
            and result.classification
            is HomeReconciliationClassification.MATCHING_ACCEPTED_BATCH
        ):
            return HomeReconciliationResult(
                HomeReconciliationClassification.STALE_EPOCH_UNRESOLVED_HISTORY
            )
        return result

    def settle_prepared(
        self,
        prepared: CurrentPreparedObligation,
        *,
        authority: AdmissionSettlementAuthority,
        evidence_records: Sequence[RawEvidenceRecord],
        settled_at_ms: int | None = None,
    ) -> AdmissionObligationRecord:
        if type(prepared) is not CurrentPreparedObligation:
            raise TypeError("Settlement requires CurrentPreparedObligation.")
        if type(authority) is not AdmissionSettlementAuthority:
            raise TypeError("Settlement requires AdmissionSettlementAuthority.")
        if not self.connection.in_transaction:
            raise EvidenceAdmissionOuterTransactionRequiredError(
                "A new Evidence settlement requires an active outer transaction."
            )
        timestamp = _now_ms() if settled_at_ms is None else settled_at_ms
        _nonnegative(timestamp, "settled_at_ms")
        with immediate_transaction(self.connection):
            current = self.get_obligation(prepared.record.id)
            epoch = self.get_epoch(current.epoch_id)
            self._require_obligation_epoch_binding(current, epoch)
            if current.state is AdmissionObligationState.PREPARED:
                self._require_epoch_subject_authority(epoch)
                self._require_current_epoch_fence(epoch, authority.epoch_fence)
                self._capture_validated_watermark(epoch.covered_session_id)
                if prepared.epoch != epoch:
                    raise EvidenceAdmissionStaleFenceError(
                        "Prepared continuation epoch changed before settlement."
                    )
                if current.current_version != prepared.record.current_version:
                    raise EvidenceAdmissionStaleFenceError(
                        "Obligation version changed before settlement."
                    )
            batch_result = self._home_reader.resolve(current, epoch)
            if batch_result.classification is not HomeReconciliationClassification.MATCHING_ACCEPTED_BATCH or batch_result.batch is None:
                raise EvidenceAdmissionConflictError(
                    "Home authority cannot prove a matching accepted batch."
                )
            material = self._settlement_material(
                current,
                batch_result.batch,
                evidence_records,
            )
            if current.state is AdmissionObligationState.SETTLED:
                return self._require_matching_settlement(current, material)
            head_time = max(current.head_updated_at_ms, timestamp)
            updated = self.connection.execute(
                """
                UPDATE mind_evidence_admission_obligations
                SET state = 'settled', current_version = 2,
                    head_updated_at_ms = ?, settled_home_turn_id = ?,
                    settled_home_turn_created_at_ms = ?,
                    settlement_manifest_contract_version = ?,
                    settlement_manifest_digest = ?, settled_message_count = ?,
                    settled_at_ms = ?
                WHERE id = ? AND state = 'prepared' AND current_version = ?
                """,
                (
                    head_time,
                    material.home_turn_id,
                    material.home_turn_created_at_ms,
                    ADMISSION_SETTLEMENT_MANIFEST_CONTRACT_VERSION,
                    material.digest,
                    material.message_count,
                    timestamp,
                    current.id.to_database(),
                    prepared.record.current_version,
                ),
            )
            if updated.rowcount != 1:
                replay = self.get_obligation(current.id)
                return self._require_matching_settlement(replay, material)
            return self.get_obligation(current.id)

    def replay_settlement(
        self,
        obligation_id: AdmissionObligationId,
        *,
        evidence_records: Sequence[RawEvidenceRecord],
    ) -> AdmissionObligationRecord:
        with immediate_transaction(self.connection):
            record = self.get_obligation(obligation_id)
            if record.state is not AdmissionObligationState.SETTLED:
                raise EvidenceAdmissionConflictError(
                    "The obligation has no canonical settlement to replay."
                )
            epoch = self.get_epoch(record.epoch_id)
            self._require_obligation_epoch_binding(record, epoch)
            result = self._home_reader.resolve(record, epoch)
            if result.batch is None:
                raise EvidenceAdmissionConflictError(
                    "The settled Home batch no longer validates."
                )
            material = self._settlement_material(
                record,
                result.batch,
                evidence_records,
            )
            return self._require_matching_settlement(record, material)

    def list_prepared(
        self,
        *,
        limit: int = 100,
    ) -> tuple[AdmissionObligationRecord, ...]:
        if type(limit) is not int or not 1 <= limit <= 1_000:
            raise ValueError("limit must be between 1 and 1000.")
        rows = self.connection.execute(
            """
            SELECT * FROM mind_evidence_admission_obligations
            WHERE state = 'prepared'
            ORDER BY created_at_ms ASC, id ASC
            LIMIT ?
            """,
            (limit,),
        ).fetchall()
        return tuple(self._obligation_from_row(row) for row in rows)

    def prepared_recovery_candidates(
        self,
        *,
        limit: int = 100,
        after: PreparedObligationCursor | None = None,
    ) -> tuple[PreparedObligationCursor, ...]:
        if type(limit) is not int or not 1 <= limit <= 100:
            raise ValueError("Recovery limit must be between 1 and 100.")
        if after is not None and type(after) is not PreparedObligationCursor:
            raise TypeError("Recovery requires a typed continuation cursor.")
        rows = self.connection.execute(
            """
            SELECT rowid AS scan_rowid FROM mind_evidence_admission_obligations
            WHERE state = 'prepared' AND (? IS NULL OR rowid > ?)
            ORDER BY rowid ASC LIMIT ?
            """,
            (
                None if after is None else after.rowid,
                None if after is None else after.rowid,
                limit,
            ),
        ).fetchall()
        # Do not decode canonical fields while constructing the page: a bad
        # UUID/time must not prevent reaching later rows. This cursor lives only
        # within local sweeps; it is not a durable checkpoint or an owner ID.
        try:
            return tuple(PreparedObligationCursor(row["scan_rowid"]) for row in rows)
        except (TypeError, ValueError) as error:
            raise EvidenceAdmissionInvariantError("Recovery scan position is invalid.") from error

    def prepared_recovery_obligation(
        self, cursor: PreparedObligationCursor,
    ) -> AdmissionObligationRecord | None:
        if type(cursor) is not PreparedObligationCursor:
            raise TypeError("Recovery requires a typed scan position.")
        row = self.connection.execute(
            "SELECT * FROM mind_evidence_admission_obligations WHERE rowid = ? AND state = 'prepared'",
            (cursor.rowid,),
        ).fetchone()
        # A concurrent settlement may have removed this row from the pending set.
        # All canonical identity/version/time checks still run before authority.
        return None if row is None else self._obligation_from_row(row)

    def _capture_validated_watermark(
        self,
        session_id: HomeSessionId,
    ) -> tuple[int, str] | None:
        if session_id != CANONICAL_DEFAULT_HOME_SESSION_ID:
            raise EvidenceAdmissionOutOfScopeError(
                "The v1 scope only covers the canonical Home session."
            )
        session = self.connection.execute(
            """
            SELECT id, last_message_at_ms, archived_at_ms
            FROM sessions WHERE id = ?
            """,
            (session_id.to_database(),),
        ).fetchone()
        if session is None:
            raise EvidenceAdmissionInvariantError(
                "The covered Home session does not exist."
            )
        if session["archived_at_ms"] is not None:
            raise EvidenceAdmissionOutOfScopeError(
                "The covered Home session is archived."
            )
        highest = self.connection.execute(
            """
            SELECT id, created_at_ms
            FROM messages
            WHERE session_id = ?
            ORDER BY created_at_ms DESC, id DESC
            LIMIT 1
            """,
            (session_id.to_database(),),
        ).fetchone()
        last_message_at_ms = session["last_message_at_ms"]
        if highest is None:
            if last_message_at_ms is not None:
                raise EvidenceAdmissionInvariantError(
                    "Home session timestamp claims a missing message."
                )
            return None
        created_at_ms = highest["created_at_ms"]
        if type(created_at_ms) is not int or created_at_ms < 0:
            raise EvidenceAdmissionInvariantError(
                "Home message watermark timestamp is invalid."
            )
        if last_message_at_ms != created_at_ms:
            raise EvidenceAdmissionInvariantError(
                "Home session timestamp disagrees with its message timeline."
            )
        return created_at_ms, _canonical_uuid(highest["id"], "watermark message id")

    def _current_epoch(
        self,
        subject_id: SubjectId,
        source_scope: AdmissionSourceScope,
        session_id: HomeSessionId,
    ) -> AdmissionEpochRecord | None:
        rows = self.connection.execute(
            """
            SELECT * FROM mind_evidence_admission_epochs
            WHERE subject_id = ? AND source_scope = ?
              AND covered_session_id = ? AND lifecycle = 'current'
            """,
            (
                subject_id.to_database(),
                source_scope.value,
                session_id.to_database(),
            ),
        ).fetchall()
        if len(rows) > 1:
            raise EvidenceAdmissionInvariantError(
                "Multiple current admission epochs exist."
            )
        return None if not rows else self._epoch_from_row(rows[0])

    def _validated_obligations_for_client_turn(
        self,
        client_turn_id: uuid.UUID,
    ) -> tuple[AdmissionObligationRecord, ...]:
        rows = self.connection.execute(
            """
            SELECT * FROM mind_evidence_admission_obligations
            WHERE client_turn_id = ?
            ORDER BY created_at_ms ASC, id ASC
            """,
            (str(client_turn_id),),
        ).fetchall()
        records: list[AdmissionObligationRecord] = []
        for row in rows:
            record = self._obligation_from_row(row)
            epoch = self.get_epoch(record.epoch_id)
            self._require_obligation_epoch_binding(record, epoch)
            self._require_epoch_subject_authority(epoch)
            records.append(record)
        return tuple(records)

    def _require_authorized_subject(self, subject_id: SubjectId) -> None:
        try:
            canonical = SubjectIdentityRepository(self.connection).resolve_silas()
        except SubjectIdentityError as error:
            raise EvidenceAdmissionInvariantError(
                "Canonical Subject authority is unavailable."
            ) from error
        if canonical.id != subject_id:
            raise EvidenceAdmissionOutOfScopeError(
                "The admission scope is not authorized for this Subject."
            )

    def _require_epoch_subject_authority(
        self,
        epoch: AdmissionEpochRecord,
    ) -> None:
        try:
            canonical = SubjectIdentityRepository(self.connection).resolve_silas()
        except SubjectIdentityError as error:
            raise EvidenceAdmissionInvariantError(
                "Canonical Subject authority is unavailable."
            ) from error
        if canonical.id != epoch.subject_id:
            raise EvidenceAdmissionInvariantError(
                "Admission epoch Subject disagrees with canonical authority."
            )

    @staticmethod
    def _require_obligation_epoch_binding(
        obligation: AdmissionObligationRecord,
        epoch: AdmissionEpochRecord,
    ) -> None:
        if (
            obligation.epoch_id != epoch.id
            or obligation.subject_id != epoch.subject_id
            or obligation.source_scope is not epoch.source_scope
            or obligation.covered_session_id != epoch.covered_session_id
        ):
            raise EvidenceAdmissionInvariantError(
                "Admission obligation and epoch bindings disagree."
            )

    @staticmethod
    def _epoch_binding_matches(
        epoch: AdmissionEpochRecord,
        authorization: AdmissionEpochAuthorization,
    ) -> bool:
        return (
            epoch.subject_id == authorization.subject_id
            and epoch.source_scope is authorization.source_scope
            and epoch.covered_session_id == authorization.covered_session_id
            and epoch.runtime_configuration_generation
            == authorization.runtime_configuration_generation
        )

    def _require_current_epoch_fence(
        self,
        epoch: AdmissionEpochRecord,
        fence: AdmissionEpochFence,
        *,
        replacing: bool = False,
    ) -> None:
        if (
            epoch.lifecycle is not AdmissionEpochLifecycle.CURRENT
            or epoch.owner_version != 1
            or epoch.id != fence.epoch_id
            or epoch.owner_version != fence.expected_owner_version
            or epoch.epoch_key_fingerprint != fence.epoch_key_fingerprint
            or epoch.subject_id != fence.subject_id
            or epoch.source_scope is not fence.source_scope
            or epoch.covered_session_id != fence.covered_session_id
            or epoch.runtime_configuration_generation
            != fence.runtime_configuration_generation
        ):
            raise EvidenceAdmissionStaleFenceError(
                "Admission epoch fence is stale or mismatched."
            )
        if self.is_epoch_disabled(epoch.id) and not replacing:
            raise EvidenceAdmissionStaleFenceError("Admission epoch was disabled.")

    def _settlement_material(
        self,
        obligation: AdmissionObligationRecord,
        batch: ValidatedHomeSubmitBatch,
        evidence_records: Sequence[RawEvidenceRecord],
    ) -> _SettlementMaterial:
        records = tuple(evidence_records)
        if len(records) != obligation.expected_mori_message_count or len(records) != len(batch.sources):
            raise EvidenceAdmissionConflictError(
                "Evidence settlement count does not match the Home batch."
            )
        evidence_ids: set[str] = set()
        entries: list[dict[str, str]] = []
        evidence_owner = RawEvidenceRepository(self.connection)
        for source, supplied_evidence in zip(batch.sources, records, strict=True):
            if type(supplied_evidence) is not RawEvidenceRecord:
                raise TypeError("Settlement requires RawEvidenceRecord results.")
            evidence = evidence_owner.get_by_id(supplied_evidence.id)
            if evidence != supplied_evidence:
                raise EvidenceAdmissionConflictError(
                    "Supplied Evidence result is not the canonical owner record."
                )
            evidence_id = evidence.id.to_database()
            if evidence_id in evidence_ids:
                raise EvidenceAdmissionConflictError(
                    "Evidence settlement contains a duplicate Evidence ID."
                )
            evidence_ids.add(evidence_id)
            if (
                evidence.subject_id != obligation.subject_id
                or evidence.source_owner is not EvidenceSourceOwner.HOME_MESSAGE_AUTHORITY
                or evidence.source_kind
                is not EvidenceSourceKind.HOME_TURN_SUBMIT_MORI_TEXT_LINK_V1
                or evidence.source_ref.to_database()
                != source.reference.to_database()
                or evidence.source_session_id
                != obligation.covered_session_id.to_database()
                or evidence.source_turn_id != batch.turn_id
                or evidence.source_turn_request_hash != obligation.request_hash
                or evidence.source_fingerprint != source.fingerprint
                or evidence.historical_existence != "occurred"
            ):
                raise EvidenceAdmissionConflictError(
                    "Evidence result does not correspond to its Home source."
                )
            entries.append(
                {
                    "message_id": source.reference.to_database(),
                    "raw_evidence_id": evidence_id,
                    "source_fingerprint": source.fingerprint,
                }
            )
        digest = hashlib.sha256(
            canonical_json_bytes(
                {
                    "contract_version": ADMISSION_SETTLEMENT_MANIFEST_CONTRACT_VERSION,
                    "epoch_id": obligation.epoch_id.to_database(),
                    "obligation_id": obligation.id.to_database(),
                    "request_hash": obligation.request_hash,
                    "request_hash_contract_version": HOME_SUBMIT_REQUEST_HASH_CONTRACT_VERSION,
                    "home_turn_id": batch.turn_id,
                    "entries": entries,
                }
            )
        ).hexdigest()
        return _SettlementMaterial(
            digest=digest,
            message_count=len(records),
            home_turn_id=batch.turn_id,
            home_turn_created_at_ms=batch.turn_created_at_ms,
        )

    @staticmethod
    def _require_matching_settlement(
        record: AdmissionObligationRecord,
        material: _SettlementMaterial,
    ) -> AdmissionObligationRecord:
        if (
            record.state is not AdmissionObligationState.SETTLED
            or record.settlement_manifest_digest != material.digest
            or record.settled_home_turn_id != material.home_turn_id
            or record.settled_home_turn_created_at_ms
            != material.home_turn_created_at_ms
            or record.settled_message_count != material.message_count
        ):
            raise EvidenceAdmissionConflictError(
                "Settlement replay differs from the canonical result."
            )
        return record

    @staticmethod
    def _epoch_from_row(row: sqlite3.Row) -> AdmissionEpochRecord:
        try:
            epoch_id = AdmissionEpochId.from_database(row["id"])
            subject_id = SubjectId.from_database(row["subject_id"])
            scope = AdmissionSourceScope(row["source_scope"])
            session_id = HomeSessionId.from_database(row["covered_session_id"])
            fingerprint = AdmissionEpochKeyFingerprint.from_database(
                row["epoch_key_fingerprint"]
            )
            generation = RuntimeConfigurationGenerationRef.from_database(
                row["runtime_configuration_generation"]
            )
            lifecycle = AdmissionEpochLifecycle(row["lifecycle"])
            successor = (
                None
                if row["superseded_by_epoch_id"] is None
                else AdmissionEpochId.from_database(row["superseded_by_epoch_id"])
            )
        except (TypeError, ValueError) as error:
            raise EvidenceAdmissionInvariantError(
                "Persisted admission epoch is invalid."
            ) from error
        if (
            row["record_contract_version"] != ADMISSION_EPOCH_RECORD_CONTRACT_VERSION
            or row["epoch_key_fingerprint_contract_version"]
            != ADMISSION_EPOCH_KEY_FINGERPRINT_CONTRACT_VERSION
            or row["runtime_configuration_generation_contract_version"]
            != RUNTIME_CONFIGURATION_GENERATION_REF_CONTRACT_VERSION
            or session_id != CANONICAL_DEFAULT_HOME_SESSION_ID
        ):
            raise EvidenceAdmissionInvariantError(
                "Persisted admission epoch contract is invalid."
            )
        created_at_ms = row["created_at_ms"]
        owner_version = row["owner_version"]
        watermark_time = row["start_watermark_created_at_ms"]
        watermark_id = row["start_watermark_message_id"]
        superseded_at_ms = row["superseded_at_ms"]
        if type(created_at_ms) is not int or created_at_ms < 0 or type(owner_version) is not int:
            raise EvidenceAdmissionInvariantError(
                "Persisted admission epoch version/time is invalid."
            )
        if (watermark_time is None) != (watermark_id is None):
            raise EvidenceAdmissionInvariantError(
                "Persisted admission watermark is incomplete."
            )
        if watermark_time is not None:
            if type(watermark_time) is not int or watermark_time < 0:
                raise EvidenceAdmissionInvariantError(
                    "Persisted admission watermark time is invalid."
                )
            watermark_id = _canonical_uuid(watermark_id, "watermark message id")
        if lifecycle is AdmissionEpochLifecycle.CURRENT:
            if owner_version != 1 or successor is not None or superseded_at_ms is not None:
                raise EvidenceAdmissionInvariantError(
                    "Persisted current admission epoch is inconsistent."
                )
        elif (
            owner_version != 2
            or successor is None
            or type(superseded_at_ms) is not int
            or superseded_at_ms < created_at_ms
        ):
            raise EvidenceAdmissionInvariantError(
                "Persisted superseded admission epoch is inconsistent."
            )
        return AdmissionEpochRecord(
            id=epoch_id,
            subject_id=subject_id,
            source_scope=scope,
            covered_session_id=session_id,
            epoch_key_fingerprint=fingerprint,
            runtime_configuration_generation=generation,
            start_watermark_created_at_ms=watermark_time,
            start_watermark_message_id=watermark_id,
            lifecycle=lifecycle,
            owner_version=owner_version,
            created_at_ms=created_at_ms,
            superseded_at_ms=superseded_at_ms,
            superseded_by_epoch_id=successor,
        )

    @staticmethod
    def _obligation_from_row(row: sqlite3.Row) -> AdmissionObligationRecord:
        try:
            obligation_id = AdmissionObligationId.from_database(row["id"])
            epoch_id = AdmissionEpochId.from_database(row["epoch_id"])
            subject_id = SubjectId.from_database(row["subject_id"])
            scope = AdmissionSourceScope(row["source_scope"])
            session_id = HomeSessionId.from_database(row["covered_session_id"])
            client_turn_id = uuid.UUID(
                _canonical_uuid(row["client_turn_id"], "client_turn_id")
            )
            request_hash = require_request_hash(row["request_hash"])
            state = AdmissionObligationState(row["state"])
        except (TypeError, ValueError) as error:
            raise EvidenceAdmissionInvariantError(
                "Persisted admission obligation is invalid."
            ) from error
        if (
            row["record_contract_version"]
            != ADMISSION_OBLIGATION_RECORD_CONTRACT_VERSION
            or row["request_hash_contract_version"]
            != HOME_SUBMIT_REQUEST_HASH_CONTRACT_VERSION
            or session_id != CANONICAL_DEFAULT_HOME_SESSION_ID
        ):
            raise EvidenceAdmissionInvariantError(
                "Persisted admission obligation contract is invalid."
            )
        count = row["expected_mori_message_count"]
        version = row["current_version"]
        created = row["created_at_ms"]
        updated = row["head_updated_at_ms"]
        if (
            type(count) is not int
            or not 1 <= count <= 16
            or type(version) is not int
            or type(created) is not int
            or type(updated) is not int
            or created < 0
            or updated < created
        ):
            raise EvidenceAdmissionInvariantError(
                "Persisted obligation version/count/time is invalid."
            )
        settlement_digest = row["settlement_manifest_digest"]
        if settlement_digest is not None:
            try:
                require_request_hash(settlement_digest)
            except ValueError as error:
                raise EvidenceAdmissionInvariantError(
                    "Persisted settlement digest is invalid."
                ) from error
        if state is AdmissionObligationState.PREPARED:
            if version != 1 or any(
                row[name] is not None
                for name in (
                    "settled_home_turn_id",
                    "settled_home_turn_created_at_ms",
                    "settlement_manifest_contract_version",
                    "settlement_manifest_digest",
                    "settled_message_count",
                    "settled_at_ms",
                )
            ):
                raise EvidenceAdmissionInvariantError(
                    "Persisted prepared obligation is inconsistent."
                )
        else:
            settled_home_turn_created_at_ms = row[
                "settled_home_turn_created_at_ms"
            ]
            settled_message_count = row["settled_message_count"]
            if (
                version != 2
                or row["settlement_manifest_contract_version"]
                != ADMISSION_SETTLEMENT_MANIFEST_CONTRACT_VERSION
                or settlement_digest is None
                or type(settled_home_turn_created_at_ms) is not int
                or settled_home_turn_created_at_ms < 0
                or type(settled_message_count) is not int
                or settled_message_count != count
                or type(row["settled_at_ms"]) is not int
                or row["settled_at_ms"] < created
                or updated < row["settled_at_ms"]
            ):
                raise EvidenceAdmissionInvariantError(
                    "Persisted settled obligation is inconsistent."
                )
            _canonical_uuid(row["settled_home_turn_id"], "settled Home turn id")
        return AdmissionObligationRecord(
            id=obligation_id,
            epoch_id=epoch_id,
            subject_id=subject_id,
            source_scope=scope,
            covered_session_id=session_id,
            client_turn_id=client_turn_id,
            request_hash=request_hash,
            expected_mori_message_count=count,
            state=state,
            current_version=version,
            created_at_ms=created,
            head_updated_at_ms=updated,
            settled_home_turn_id=row["settled_home_turn_id"],
            settled_home_turn_created_at_ms=row["settled_home_turn_created_at_ms"],
            settlement_manifest_digest=settlement_digest,
            settled_message_count=row["settled_message_count"],
            settled_at_ms=row["settled_at_ms"],
        )
