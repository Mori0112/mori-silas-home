from __future__ import annotations

import hashlib
import json
import logging
import sqlite3
import uuid
from dataclasses import dataclass

from ..db.connection import immediate_transaction
from .evidence_admission import (
    AdmissionEpochAuthorization,
    AdmissionEpochFence,
    AdmissionObligationId,
    AdmissionObligationState,
    AdmissionSettlementAuthority,
    AdmissionSourceScope,
    CANONICAL_DEFAULT_HOME_SESSION_ID,
    EvidenceAdmissionConflictError,
    EvidenceAdmissionRequestConflictError,
    EvidenceAdmissionStaleFenceError,
    EvidenceAdmissionError,
    EvidenceAdmissionOutOfScopeError,
    HomeReconciliationClassification,
    RuntimeConfigurationGenerationRef,
    PreparedObligationCursor,
)
from .evidence_admission_repository import EvidenceAdmissionRepository
from .identity import SubjectId, SubjectIdentityError, SubjectIdentityRepository
from .raw_evidence import RawEvidenceError, RawEvidenceRecord
from .raw_evidence_repository import RawEvidenceRepository


_COMBINED_GENERATION_CONTRACT_VERSION = "whole-mind-f1-3b-runtime-generation-v1"
_EPOCH_KEY_PREFIX = "f1-3b-active:"
logger = logging.getLogger(__name__)


class AcceptedOccurrenceAdmissionError(EvidenceAdmissionError):
    pass


@dataclass(frozen=True, slots=True)
class PreparedRecoveryPage:
    settled: tuple[AdmissionObligationId, ...]
    failed: tuple[AdmissionObligationId, ...]
    next_cursor: PreparedObligationCursor | None
    decode_failed: tuple[PreparedObligationCursor, ...] = ()


@dataclass(frozen=True, slots=True)
class PreparedAcceptedOccurrence:
    obligation_id: AdmissionObligationId
    epoch_fence: AdmissionEpochFence
    subject_id: SubjectId

    def __post_init__(self) -> None:
        if type(self.obligation_id) is not AdmissionObligationId:
            raise TypeError("Prepared occurrence requires AdmissionObligationId.")
        if type(self.epoch_fence) is not AdmissionEpochFence:
            raise TypeError("Prepared occurrence requires AdmissionEpochFence.")
        if type(self.subject_id) is not SubjectId:
            raise TypeError("Prepared occurrence requires SubjectId.")


def _combined_generation(
    runtime_gate_generation: str,
    durable_activation_generation: str,
) -> RuntimeConfigurationGenerationRef:
    if type(runtime_gate_generation) is not str or not runtime_gate_generation:
        raise TypeError("Runtime gate generation must be non-empty text.")
    if (
        type(durable_activation_generation) is not str
        or not durable_activation_generation
    ):
        raise TypeError("Durable activation generation must be non-empty text.")
    material = json.dumps(
        {
            "contract_version": _COMBINED_GENERATION_CONTRACT_VERSION,
            "durable_activation_generation": durable_activation_generation,
            "runtime_gate_generation": runtime_gate_generation,
        },
        ensure_ascii=True,
        allow_nan=False,
        separators=(",", ":"),
        sort_keys=True,
    ).encode("utf-8")
    return RuntimeConfigurationGenerationRef(
        "wmf1-3b-v1:" + hashlib.sha256(material).hexdigest()
    )


class AcceptedOccurrenceAdmissionCoordinator:
    """F1-3B bridge from accepted Home submit occurrences to canonical Evidence."""

    def __init__(
        self,
        connection: sqlite3.Connection,
        *,
        runtime_gate_generation: str,
        durable_activation_generation: str,
        epoch_fence: AdmissionEpochFence | None = None,
    ) -> None:
        self.connection = connection
        self.generation = _combined_generation(
            runtime_gate_generation,
            durable_activation_generation,
        )
        self.epoch_fence = epoch_fence

    def activate_epoch(self) -> AdmissionEpochFence:
        """Reuse a live episode on restart; mint one key per episode boundary."""
        if self.epoch_fence is not None:
            return self.epoch_fence
        try:
            subject = SubjectIdentityRepository(self.connection).resolve_silas()
        except SubjectIdentityError as error:
            raise AcceptedOccurrenceAdmissionError("Canonical Subject authority is unavailable.") from error
        authorization = AdmissionEpochAuthorization(
            subject.id,
            AdmissionSourceScope.HOME_TURN_SUBMIT_ACCEPTED_MORI_MESSAGE_V1,
            CANONICAL_DEFAULT_HOME_SESSION_ID,
            self.generation,
        )
        repository = EvidenceAdmissionRepository(self.connection)
        with immediate_transaction(self.connection):
            current = repository.current_epoch(authorization)
            if (
                current is not None
                and current.runtime_configuration_generation == self.generation
                and not repository.is_epoch_disabled(current.id)
            ):
                epoch = current
            else:
                epoch = repository.create_or_replay_epoch(
                    authorization=authorization,
                    admission_epoch_key=_EPOCH_KEY_PREFIX + str(uuid.uuid4()),
                    expected_current_fence=None if current is None else current.fence(),
                )
        self.epoch_fence = epoch.fence()
        return self.epoch_fence

    def prepare_submit(
        self,
        *,
        session_id: uuid.UUID,
        client_turn_id: uuid.UUID,
        request_hash: str,
        expected_mori_message_count: int,
    ) -> PreparedAcceptedOccurrence:
        if type(session_id) is not uuid.UUID:
            raise TypeError("F1-3B session_id must be UUID.")
        if session_id != CANONICAL_DEFAULT_HOME_SESSION_ID.value:
            raise EvidenceAdmissionOutOfScopeError(
                "F1-3B only covers the canonical default Home session."
            )
        if type(client_turn_id) is not uuid.UUID:
            raise TypeError("F1-3B client_turn_id must be UUID.")

        try:
            subject = SubjectIdentityRepository(self.connection).resolve_silas()
        except SubjectIdentityError as error:
            raise AcceptedOccurrenceAdmissionError(
                "Canonical Subject authority is unavailable."
            ) from error

        repository = EvidenceAdmissionRepository(self.connection)
        fence = self.activate_epoch()
        with immediate_transaction(self.connection):
            for historical in repository.obligations_for_client_turn(client_turn_id):
                if historical.state is AdmissionObligationState.SETTLED:
                    if historical.request_hash != request_hash:
                        raise EvidenceAdmissionRequestConflictError("Historical request payload differs.")
                    old_epoch = repository.get_epoch(historical.epoch_id)
                    return PreparedAcceptedOccurrence(historical.id, old_epoch.fence(), subject.id)
            obligation = repository.create_or_replay_obligation(
                epoch_fence=fence,
                client_turn_id=client_turn_id,
                request_hash=request_hash,
                expected_mori_message_count=expected_mori_message_count,
            ).record
            if (
                repository.reconcile(obligation.id).classification
                is HomeReconciliationClassification.MATCHING_ACCEPTED_BATCH
                and not repository.has_home_acceptance(obligation.id)
            ):
                raise EvidenceAdmissionOutOfScopeError(
                    "An unfenced Home acceptance cannot be promoted during replay."
                )
        return PreparedAcceptedOccurrence(
            obligation_id=obligation.id,
            epoch_fence=fence,
            subject_id=subject.id,
        )

    def prepare_existing_submit(
        self,
        *,
        session_id: uuid.UUID,
        client_turn_id: uuid.UUID,
    ) -> PreparedAcceptedOccurrence | None:
        if type(session_id) is not uuid.UUID:
            raise TypeError("F1-3B session_id must be UUID.")
        if session_id != CANONICAL_DEFAULT_HOME_SESSION_ID.value:
            raise EvidenceAdmissionOutOfScopeError(
                "F1-3B only covers the canonical default Home session."
            )
        row = self.connection.execute(
            """
            SELECT id, kind, request_hash
            FROM turns
            WHERE session_id = ? AND client_turn_id = ?
            """,
            (str(session_id), str(client_turn_id)),
        ).fetchone()
        if row is None or row["kind"] != "submit":
            return None
        count = self.connection.execute(
            """
            SELECT COUNT(*)
            FROM messages
            WHERE turn_id = ? AND role = 'mori'
            """,
            (row["id"],),
        ).fetchone()[0]
        if type(count) is not int or count < 1:
            raise AcceptedOccurrenceAdmissionError(
                "Existing Home submit has no accepted Mori occurrence."
            )
        return self.prepare_submit(
            session_id=session_id,
            client_turn_id=client_turn_id,
            request_hash=row["request_hash"],
            expected_mori_message_count=count,
        )

    def settle(
        self,
        prepared: PreparedAcceptedOccurrence,
    ) -> tuple[RawEvidenceRecord, ...]:
        if type(prepared) is not PreparedAcceptedOccurrence:
            raise TypeError("settle requires PreparedAcceptedOccurrence.")
        repository = EvidenceAdmissionRepository(self.connection)
        raw = RawEvidenceRepository(self.connection)
        try:
            with immediate_transaction(self.connection):
                obligation = repository.get_obligation(prepared.obligation_id)
                result = repository.reconcile(prepared.obligation_id)
                if (
                    result.classification
                    is not HomeReconciliationClassification.MATCHING_ACCEPTED_BATCH
                    or result.batch is None
                ):
                    raise EvidenceAdmissionConflictError(
                        "Home authority cannot prove the accepted occurrence batch."
                    )
                if obligation.state is AdmissionObligationState.SETTLED:
                    evidence = tuple(
                        raw.get_by_source(prepared.subject_id, source.reference)
                        for source in result.batch.sources
                    )
                    repository.replay_settlement(
                        prepared.obligation_id, evidence_records=evidence,
                    )
                    return evidence
                if self.epoch_fence is not None and prepared.epoch_fence != self.epoch_fence:
                    raise EvidenceAdmissionStaleFenceError("Recovery cannot acquire a successor episode.")
                repository.require_home_acceptance(prepared.obligation_id)
                current = repository.require_current_prepared_continuation(
                    prepared.obligation_id,
                    AdmissionSettlementAuthority(prepared.epoch_fence),
                )
                evidence = tuple(
                    raw.admit_home_turn_message(
                        subject_id=prepared.subject_id,
                        source_ref=source.reference,
                    )
                    for source in result.batch.sources
                )
                repository.settle_prepared(
                    current,
                    authority=AdmissionSettlementAuthority(
                        prepared.epoch_fence
                    ),
                    evidence_records=evidence,
                )
                return evidence
        except RawEvidenceError as error:
            raise AcceptedOccurrenceAdmissionError(
                "Raw Evidence settlement failed."
            ) from error

    def bind_home_acceptance(self, prepared: PreparedAcceptedOccurrence, begin) -> None:
        if not begin.started:
            return
        EvidenceAdmissionRepository(self.connection).record_home_acceptance(
            prepared.obligation_id,
            AdmissionSettlementAuthority(prepared.epoch_fence),
            home_turn_id=begin.snapshot.turn.id,
        )

    def require_begin_authority(self, prepared: PreparedAcceptedOccurrence) -> None:
        """Called under the same write transaction as Home begin/retry."""
        repository = EvidenceAdmissionRepository(self.connection)
        obligation = repository.get_obligation(prepared.obligation_id)
        if obligation.state is AdmissionObligationState.SETTLED:
            # Historical replay is not fresh authority and cannot create a turn.
            self.settle(prepared)
            return
        repository.require_current_prepared_continuation(
            prepared.obligation_id,
            AdmissionSettlementAuthority(prepared.epoch_fence),
        )

    def recover_matching_prepared(
        self,
        *,
        limit: int = 100,
        after: PreparedObligationCursor | None = None,
    ) -> PreparedRecoveryPage:
        repository = EvidenceAdmissionRepository(self.connection)
        fence = self.activate_epoch()
        settled: list[AdmissionObligationId] = []
        failed: list[AdmissionObligationId] = []
        decode_failed: list[PreparedObligationCursor] = []
        candidates = repository.prepared_recovery_candidates(limit=limit, after=after)
        for cursor in candidates:
            obligation = None
            try:
                obligation = repository.prepared_recovery_obligation(cursor)
                if obligation is None:
                    continue
                epoch = repository.get_epoch(obligation.epoch_id)
                if epoch.id != fence.epoch_id or epoch.runtime_configuration_generation != self.generation:
                    continue
                result = repository.reconcile(obligation.id)
                if result.classification is not HomeReconciliationClassification.MATCHING_ACCEPTED_BATCH:
                    continue
                prepared = PreparedAcceptedOccurrence(
                    obligation_id=obligation.id,
                    epoch_fence=epoch.fence(),
                    subject_id=obligation.subject_id,
                )
                self.settle(prepared)
                settled.append(obligation.id)
            except (EvidenceAdmissionError, sqlite3.DatabaseError):
                if obligation is None:
                    decode_failed.append(cursor)
                    logger.warning(
                        "Whole Mind prepared recovery candidate could not be decoded (scan_rowid=%s).",
                        cursor.rowid,
                    )
                else:
                    failed.append(obligation.id)
                    logger.warning("Whole Mind prepared recovery item remained unresolved.")
        return PreparedRecoveryPage(
            tuple(settled), tuple(failed),
            candidates[-1] if len(candidates) == limit else None,
            tuple(decode_failed),
        )
