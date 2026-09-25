from __future__ import annotations

import hashlib
import sqlite3
import time

from ..db.connection import immediate_transaction
from .source_lineage_storage import SourceLineageStorage, evidence_read_snapshot
from .source_lineage import EvidenceUse, EvidenceUseDecision, SourceChangeAuthority, SourceChangeRejected
from .home_evidence_source import (
    HomeEvidenceSourceInvariantError,
    HomeEvidenceSourceNotFoundError,
    HomeTurnMoriMessageSourceReader,
    ValidatedHomeTurnMoriMessageSource,
    canonical_json_bytes,
)
from .identity import SubjectId, SubjectIdentityRepository
from .raw_evidence import (
    HOME_MESSAGE_FINGERPRINT_CONTRACT_VERSION,
    RAW_EVIDENCE_RECORD_CONTRACT_VERSION,
    VALIDITY_EVENT_CONTRACT_VERSION,
    VALIDITY_TRANSITION_KEY_PREFIX,
    CurrentUseEligibility,
    EffectForce,
    EvidenceSourceKind,
    EvidenceSourceOwner,
    HomeTurnSubmitMoriMessageSourceRef,
    ObservedActor,
    ProvenanceKind,
    RawEvidenceAdmissionError,
    RawEvidenceConflictError,
    RawEvidenceHeadInvariantError,
    RawEvidenceId,
    RawEvidenceNotCurrentError,
    RawEvidenceNotFoundError,
    RawEvidenceRecord,
    RawEvidenceStaleHeadError,
    RevalidationState,
    SourceLifecycle,
    SourceValidationResult,
    ValidityEventId,
    ValidityEventRecord,
    ValidityTransitionKind,
)


def _now_ms() -> int:
    return int(time.time() * 1_000)


def _require_nonnegative_integer(value: int | None, name: str) -> int:
    if type(value) is not int or value < 0:
        raise ValueError(f"{name} must be a non-negative integer.")
    return value


def _enum_value(enum_type, value: object, field_name: str):
    if type(value) is not str:
        raise RawEvidenceHeadInvariantError(
            f"Persisted {field_name} is not text."
        )
    try:
        return enum_type(value)
    except ValueError as error:
        raise RawEvidenceHeadInvariantError(
            f"Persisted {field_name} is invalid."
        ) from error


def _optional_enum_value(enum_type, value: object, field_name: str):
    if value is None:
        return None
    return _enum_value(enum_type, value, field_name)


def _evidence_from_row(row: sqlite3.Row) -> RawEvidenceRecord:
    try:
        evidence_id = RawEvidenceId.from_database(row["id"])
        subject_id = SubjectId.from_database(row["subject_id"])
        source_ref = HomeTurnSubmitMoriMessageSourceRef.from_database(
            row["source_message_id"]
        )
    except (TypeError, ValueError) as error:
        raise RawEvidenceHeadInvariantError(
            "Persisted Evidence identity is invalid."
        ) from error
    if row["record_contract_version"] != RAW_EVIDENCE_RECORD_CONTRACT_VERSION:
        raise RawEvidenceHeadInvariantError(
            "Persisted Evidence record contract is invalid."
        )
    integer_fields = (
        "source_time_ms",
        "ingested_at_ms",
        "current_head_version",
        "head_updated_at_ms",
        "source_lineage_version",
    )
    if any(type(row[name]) is not int or row[name] < 0 for name in integer_fields):
        raise RawEvidenceHeadInvariantError(
            "Persisted Evidence version/time fields are invalid."
        )
    if row["current_head_version"] < 1:
        raise RawEvidenceHeadInvariantError(
            "Persisted Evidence head version is invalid."
        )
    if row["head_updated_at_ms"] < row["ingested_at_ms"]:
        raise RawEvidenceHeadInvariantError(
            "Persisted Evidence head time predates admission."
        )
    if row["fingerprint_contract_version"] != (
        HOME_MESSAGE_FINGERPRINT_CONTRACT_VERSION
    ):
        raise RawEvidenceHeadInvariantError(
            "Persisted Evidence fingerprint contract is invalid."
        )
    fingerprint = row["source_fingerprint"]
    if (
        type(fingerprint) is not str
        or len(fingerprint) != 64
        or any(character not in "0123456789abcdef" for character in fingerprint)
    ):
        raise RawEvidenceHeadInvariantError(
            "Persisted Evidence fingerprint is invalid."
        )
    if row["historical_existence"] != "occurred":
        raise RawEvidenceHeadInvariantError(
            "Persisted Evidence historical existence is invalid."
        )
    return RawEvidenceRecord(
        id=evidence_id,
        subject_id=subject_id,
        source_ref=source_ref,
        source_owner=_enum_value(
            EvidenceSourceOwner, row["source_owner"], "source owner"
        ),
        source_kind=_enum_value(
            EvidenceSourceKind, row["source_kind"], "source kind"
        ),
        source_session_id=row["source_session_id"],
        source_turn_id=row["source_turn_id"],
        source_client_id=row["source_client_id"],
        source_turn_request_hash=row["source_turn_request_hash"],
        source_message_type=row["source_message_type"],
        observed_actor=_enum_value(
            ObservedActor, row["observed_actor"], "observed actor"
        ),
        provenance_kind=_enum_value(
            ProvenanceKind, row["provenance_kind"], "provenance kind"
        ),
        source_time_ms=row["source_time_ms"],
        ingested_at_ms=row["ingested_at_ms"],
        fingerprint_contract_version=row["fingerprint_contract_version"],
        source_fingerprint=fingerprint,
        historical_existence=row["historical_existence"],
        current_source_lifecycle=_enum_value(
            SourceLifecycle,
            row["current_source_lifecycle"],
            "source lifecycle",
        ),
        current_use_eligibility=_enum_value(
            CurrentUseEligibility,
            row["current_use_eligibility"],
            "current-use eligibility",
        ),
        revalidation_state=_enum_value(
            RevalidationState,
            row["revalidation_state"],
            "revalidation state",
        ),
        effect_force=_enum_value(
            EffectForce, row["effect_force"], "effect force"
        ),
        current_head_version=row["current_head_version"],
        head_updated_at_ms=row["head_updated_at_ms"],
        source_lineage_version=row["source_lineage_version"],
    )


def _event_from_row(row: sqlite3.Row) -> ValidityEventRecord:
    try:
        event_id = ValidityEventId.from_database(row["id"])
        evidence_id = RawEvidenceId.from_database(row["evidence_id"])
    except (TypeError, ValueError) as error:
        raise RawEvidenceHeadInvariantError(
            "Persisted validity event identity is invalid."
        ) from error
    if row["event_contract_version"] != VALIDITY_EVENT_CONTRACT_VERSION:
        raise RawEvidenceHeadInvariantError(
            "Persisted validity event contract is invalid."
        )
    integer_names = ("from_head_version", "to_head_version", "recorded_at_ms")
    if any(type(row[name]) is not int or row[name] < 0 for name in integer_names):
        raise RawEvidenceHeadInvariantError(
            "Persisted validity event version/time is invalid."
        )
    source_event_at_ms = row["source_event_at_ms"]
    if source_event_at_ms is not None and (
        type(source_event_at_ms) is not int or source_event_at_ms < 0
    ):
        raise RawEvidenceHeadInvariantError(
            "Persisted source event time is invalid."
        )
    logical_transition_key = row["logical_transition_key"]
    if (
        type(logical_transition_key) is not str
        or len(logical_transition_key) != len(VALIDITY_TRANSITION_KEY_PREFIX) + 64
        or not logical_transition_key.startswith(VALIDITY_TRANSITION_KEY_PREFIX)
        or any(
            character not in "0123456789abcdef"
            for character in logical_transition_key[len(VALIDITY_TRANSITION_KEY_PREFIX) :]
        )
    ):
        raise RawEvidenceHeadInvariantError(
            "Persisted validity transition identity is invalid."
        )
    observed_fingerprint = row["observed_source_fingerprint"]
    if observed_fingerprint is not None and (
        type(observed_fingerprint) is not str
        or len(observed_fingerprint) != 64
        or any(character not in "0123456789abcdef" for character in observed_fingerprint)
    ):
        raise RawEvidenceHeadInvariantError(
            "Persisted observed source fingerprint is invalid."
        )
    source_delete_reason = row["source_delete_reason"]
    if source_delete_reason is not None and (
        type(source_delete_reason) is not str or not source_delete_reason
    ):
        raise RawEvidenceHeadInvariantError(
            "Persisted source delete reason is invalid."
        )
    event = ValidityEventRecord(
        id=event_id,
        evidence_id=evidence_id,
        logical_transition_key=logical_transition_key,
        transition_kind=_enum_value(
            ValidityTransitionKind,
            row["transition_kind"],
            "transition kind",
        ),
        source_validation_result=_enum_value(
            SourceValidationResult,
            row["source_validation_result"],
            "source validation result",
        ),
        source_event_at_ms=source_event_at_ms,
        source_delete_reason=source_delete_reason,
        observed_source_fingerprint=observed_fingerprint,
        from_head_version=row["from_head_version"],
        to_head_version=row["to_head_version"],
        from_source_lifecycle=_optional_enum_value(
            SourceLifecycle,
            row["from_source_lifecycle"],
            "prior source lifecycle",
        ),
        to_source_lifecycle=_enum_value(
            SourceLifecycle,
            row["to_source_lifecycle"],
            "target source lifecycle",
        ),
        from_use_eligibility=_optional_enum_value(
            CurrentUseEligibility,
            row["from_use_eligibility"],
            "prior current-use eligibility",
        ),
        to_use_eligibility=_enum_value(
            CurrentUseEligibility,
            row["to_use_eligibility"],
            "target current-use eligibility",
        ),
        from_revalidation_state=_optional_enum_value(
            RevalidationState,
            row["from_revalidation_state"],
            "prior revalidation state",
        ),
        to_revalidation_state=_enum_value(
            RevalidationState,
            row["to_revalidation_state"],
            "target revalidation state",
        ),
        effect_force=_enum_value(
            EffectForce, row["effect_force"], "effect force"
        ),
        recorded_at_ms=row["recorded_at_ms"],
    )
    _validate_event_semantics(event)
    return event


def _validate_event_semantics(event: ValidityEventRecord) -> None:
    common_current = (
        event.source_validation_result is SourceValidationResult.VERIFIED
        and event.source_event_at_ms is not None
        and event.observed_source_fingerprint is not None
        and event.to_revalidation_state is RevalidationState.NOT_REQUIRED
    )
    valid = False
    if event.transition_kind is ValidityTransitionKind.ADMISSION_CURRENT:
        valid = (
            common_current
            and event.from_head_version == 0
            and event.source_delete_reason is None
            and event.to_source_lifecycle is SourceLifecycle.CURRENT
            and event.to_use_eligibility is CurrentUseEligibility.ELIGIBLE
        )
    elif event.transition_kind is ValidityTransitionKind.SOURCE_RECALL_WITHDRAWAL:
        valid = (
            common_current
            and event.from_head_version > 0
            and event.source_delete_reason is None
            and event.to_source_lifecycle is SourceLifecycle.RECALLED
            and event.to_use_eligibility is CurrentUseEligibility.INELIGIBLE
        )
    elif event.transition_kind is ValidityTransitionKind.SOURCE_DELETE_CURRENT_USE_BLOCKED:
        valid = (
            common_current
            and event.from_head_version > 0
            and event.source_delete_reason is not None
            and event.to_source_lifecycle is SourceLifecycle.SOFT_DELETED
            and event.to_use_eligibility is CurrentUseEligibility.INELIGIBLE
        )
    elif event.transition_kind is ValidityTransitionKind.SOURCE_MISSING_QUARANTINED:
        valid = (
            event.source_validation_result is SourceValidationResult.MISSING
            and event.from_head_version > 0
            and event.source_event_at_ms is None
            and event.source_delete_reason is None
            and event.observed_source_fingerprint is None
            and event.to_source_lifecycle is SourceLifecycle.MISSING
            and event.to_use_eligibility is CurrentUseEligibility.QUARANTINED
            and event.to_revalidation_state is RevalidationState.PENDING
        )
    elif event.transition_kind is ValidityTransitionKind.SOURCE_FINGERPRINT_MISMATCH_QUARANTINED:
        valid = (
            event.source_validation_result
            in (
                SourceValidationResult.FINGERPRINT_MISMATCH,
                SourceValidationResult.STRUCTURE_CORRUPT,
            )
            and event.from_head_version > 0
            and event.source_event_at_ms is None
            and event.source_delete_reason is None
            and (
                (
                    event.source_validation_result
                    is SourceValidationResult.FINGERPRINT_MISMATCH
                    and event.observed_source_fingerprint is not None
                )
                or (
                    event.source_validation_result
                    is SourceValidationResult.STRUCTURE_CORRUPT
                    and event.observed_source_fingerprint is None
                )
            )
            and event.to_source_lifecycle is SourceLifecycle.FINGERPRINT_MISMATCH
            and event.to_use_eligibility is CurrentUseEligibility.QUARANTINED
            and event.to_revalidation_state is RevalidationState.PENDING
        )
    if not valid:
        raise RawEvidenceHeadInvariantError(
            "Persisted validity event violates its transition contract."
        )


class RawEvidenceRepository(SourceLineageStorage):
    """Canonical owner for Raw Evidence, validity history, and its current head."""

    def __init__(self, connection: sqlite3.Connection, *,
                 source_change_authority: SourceChangeAuthority | None = None) -> None:
        self.connection = connection
        self._source_reader = HomeTurnMoriMessageSourceReader(connection)
        # Server composition only; no route, settings or default runtime injects
        # this authority. A request's owner/role/trusted fields are not used.
        self._source_change_authority = source_change_authority

    @evidence_read_snapshot
    def audit_recovery_state(
        self,
    ) -> tuple[tuple[RawEvidenceRecord, ...], tuple[ValidityEventRecord, ...]]:
        """Validate all canonical Evidence records and append-only histories."""
        rows = self.connection.execute(
            "SELECT * FROM mind_raw_evidence ORDER BY ingested_at_ms ASC, id ASC"
        ).fetchall()
        records: list[RawEvidenceRecord] = []
        events: list[ValidityEventRecord] = []
        for row in rows:
            record = _evidence_from_row(row)
            self._validate_head(record)
            records.append(self._with_source_lineage(record))
            events.extend(self.validity_events(record.id))
        stored_event_count = self.connection.execute(
            "SELECT COUNT(*) FROM mind_raw_evidence_validity_events"
        ).fetchone()[0]
        if stored_event_count != len(events):
            raise RawEvidenceHeadInvariantError(
                "Validity event inventory is not owned by canonical Evidence history."
            )
        return tuple(records), tuple(events)

    @evidence_read_snapshot
    def get_by_id(self, evidence_id: RawEvidenceId) -> RawEvidenceRecord:
        return self._with_source_lineage(self._lineage_base_record(evidence_id))

    def _lineage_base_record(self, evidence_id: RawEvidenceId) -> RawEvidenceRecord:
        if type(evidence_id) is not RawEvidenceId:
            raise TypeError("get_by_id requires RawEvidenceId.")
        row = self.connection.execute(
            "SELECT * FROM mind_raw_evidence WHERE id = ?",
            (evidence_id.to_database(),),
        ).fetchone()
        if row is None:
            raise RawEvidenceNotFoundError("Raw Evidence was not found.")
        record = _evidence_from_row(row)
        self._validate_head(record)
        return record

    @evidence_read_snapshot
    def get_by_source(
        self,
        subject_id: SubjectId,
        source_ref: HomeTurnSubmitMoriMessageSourceRef,
    ) -> RawEvidenceRecord:
        if type(subject_id) is not SubjectId:
            raise TypeError("get_by_source requires SubjectId.")
        if type(source_ref) is not HomeTurnSubmitMoriMessageSourceRef:
            raise TypeError("get_by_source requires a typed Home source reference.")
        row = self._source_row(subject_id, source_ref)
        if row is None:
            raise RawEvidenceNotFoundError("Raw Evidence was not found.")
        record = _evidence_from_row(row)
        self._validate_head(record)
        return self._with_source_lineage(record)

    def validity_events(
        self,
        evidence_id: RawEvidenceId,
    ) -> tuple[ValidityEventRecord, ...]:
        if type(evidence_id) is not RawEvidenceId:
            raise TypeError("validity_events requires RawEvidenceId.")
        rows = self.connection.execute(
            """
            SELECT * FROM mind_raw_evidence_validity_events
            WHERE evidence_id = ?
            ORDER BY to_head_version
            """,
            (evidence_id.to_database(),),
        ).fetchall()
        return tuple(_event_from_row(row) for row in rows)

    def require_current_use(
        self,
        evidence_id: RawEvidenceId,
    ) -> RawEvidenceRecord:
        if self.connection.in_transaction:
            raise SourceChangeRejected(
                "Use check_current_use explicit result inside an accepting transaction; commit denials."
            )
        decision = self.check_current_use(evidence_id)
        if not decision.allowed:
            raise RawEvidenceNotCurrentError(
                "Evidence retained as history; source or lineage restricts current use."
            )
        return decision.record

    def check_current_use(self, evidence_id: RawEvidenceId,
                          use: EvidenceUse | None = None) -> EvidenceUseDecision:
        """Synchronize source and return a non-throwing eligibility decision.

        If nested, caller owns commit of denials and MUST NOT write its target on
        denial. Recheck here in the final transaction, not from a cached result.
        This does not confer read/presentation rights or external authorization.
        """
        if type(evidence_id) is not RawEvidenceId:
            raise TypeError("check_current_use requires RawEvidenceId.")
        if use is not None and type(use) is not EvidenceUse:
            raise TypeError("A typed evidence use is required.")
        with immediate_transaction(self.connection):
            record = self.get_by_id(evidence_id)
            timestamp = _now_ms()
            try:
                source = self._source_reader.resolve(record.source_ref)
            except HomeEvidenceSourceNotFoundError:
                record = self._quarantine_missing(record, timestamp)
            except HomeEvidenceSourceInvariantError:
                record = self._quarantine_mismatch(
                    record,
                    timestamp,
                    validation_result=SourceValidationResult.STRUCTURE_CORRUPT,
                    observed_fingerprint=None,
                )
            else:
                record = self._synchronize_validated(record, source, timestamp)
            record = self._with_source_lineage(record)
            restrictions = tuple(item for item in record.lineage_restrictions
                                 if item.authorization.request.scope.restricts(use))
            return EvidenceUseDecision(record, use,
                record.current_use_eligibility is CurrentUseEligibility.ELIGIBLE and not restrictions,
                restrictions)

    def admit_home_turn_message(
        self,
        *,
        subject_id: SubjectId,
        source_ref: HomeTurnSubmitMoriMessageSourceRef,
        ingested_at_ms: int | None = None,
    ) -> RawEvidenceRecord:
        if type(subject_id) is not SubjectId:
            raise TypeError("admit_home_turn_message requires SubjectId.")
        if type(source_ref) is not HomeTurnSubmitMoriMessageSourceRef:
            raise TypeError(
                "admit_home_turn_message requires a typed Home source reference."
            )
        timestamp = _now_ms() if ingested_at_ms is None else ingested_at_ms
        _require_nonnegative_integer(timestamp, "ingested_at_ms")

        with immediate_transaction(self.connection):
            SubjectIdentityRepository(self.connection).get_by_id(subject_id)
            existing_row = self._source_row(subject_id, source_ref)
            try:
                source = self._source_reader.resolve(source_ref)
            except HomeEvidenceSourceNotFoundError as error:
                if existing_row is None:
                    raise RawEvidenceAdmissionError(
                        "A missing source cannot create Raw Evidence."
                    ) from error
                existing = self.get_by_id(RawEvidenceId.from_database(existing_row["id"]))
                return self._quarantine_missing(existing, timestamp)
            except HomeEvidenceSourceInvariantError as error:
                if existing_row is None:
                    raise RawEvidenceAdmissionError(
                        "A corrupt source cannot create Raw Evidence."
                    ) from error
                existing = self.get_by_id(RawEvidenceId.from_database(existing_row["id"]))
                return self._quarantine_mismatch(
                    existing,
                    timestamp,
                    validation_result=SourceValidationResult.STRUCTURE_CORRUPT,
                    observed_fingerprint=None,
                )

            if existing_row is not None:
                existing = self.get_by_id(RawEvidenceId.from_database(existing_row["id"]))
                return self._synchronize_validated(existing, source, timestamp)

            evidence_id = RawEvidenceId.new()
            event_id = ValidityEventId.new()
            transition_key = self._transition_key(
                evidence_id,
                ValidityTransitionKind.ADMISSION_CURRENT,
                {
                    "source_message_id": source.reference.to_database(),
                    "source_fingerprint": source.fingerprint,
                },
            )
            material = source.material
            self.connection.execute(
                """
                INSERT INTO mind_raw_evidence (
                    id, record_contract_version, subject_id, source_owner,
                    source_kind, source_message_id, source_session_id,
                    source_turn_id, source_client_id, source_turn_request_hash,
                    source_message_type, observed_actor, provenance_kind,
                    source_time_ms, ingested_at_ms,
                    fingerprint_contract_version, source_fingerprint,
                    historical_existence, current_source_lifecycle,
                    current_use_eligibility, revalidation_state, effect_force,
                    current_head_version, head_updated_at_ms
                ) VALUES (
                    ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?,
                    'occurred', 'current', 'eligible', 'not_required',
                    'not_applicable', 1, ?
                )
                """,
                (
                    evidence_id.to_database(),
                    RAW_EVIDENCE_RECORD_CONTRACT_VERSION,
                    subject_id.to_database(),
                    EvidenceSourceOwner.HOME_MESSAGE_AUTHORITY.value,
                    EvidenceSourceKind.HOME_TURN_SUBMIT_MORI_TEXT_LINK_V1.value,
                    source.reference.to_database(),
                    material.session_id,
                    material.turn_id,
                    material.client_id,
                    material.turn_request_hash,
                    material.message_type,
                    ObservedActor.HOME_ASSERTED_MORI_ROLE.value,
                    ProvenanceKind.HOME_SERVER_ACCEPTED_MESSAGE.value,
                    material.created_at_ms,
                    timestamp,
                    HOME_MESSAGE_FINGERPRINT_CONTRACT_VERSION,
                    source.fingerprint,
                    timestamp,
                ),
            )
            self.connection.execute(
                """
                INSERT INTO mind_raw_evidence_validity_events (
                    id, event_contract_version, evidence_id,
                    logical_transition_key, transition_kind,
                    source_validation_result, source_event_at_ms,
                    source_delete_reason, observed_source_fingerprint,
                    from_head_version, to_head_version,
                    from_source_lifecycle, to_source_lifecycle,
                    from_use_eligibility, to_use_eligibility,
                    from_revalidation_state, to_revalidation_state,
                    effect_force, recorded_at_ms
                ) VALUES (
                    ?, ?, ?, ?, 'admission_current', 'verified', ?, NULL, ?,
                    0, 1, NULL, 'current', NULL, 'eligible', NULL,
                    'not_required', 'not_applicable', ?
                )
                """,
                (
                    event_id.to_database(),
                    VALIDITY_EVENT_CONTRACT_VERSION,
                    evidence_id.to_database(),
                    transition_key,
                    material.created_at_ms,
                    source.fingerprint,
                    timestamp,
                ),
            )
            admitted = self.get_by_id(evidence_id)
            return self._synchronize_validated(admitted, source, timestamp)

    def synchronize_source_validity(
        self,
        evidence_id: RawEvidenceId,
        *,
        expected_head_version: int,
        observed_at_ms: int | None = None,
    ) -> RawEvidenceRecord:
        if type(evidence_id) is not RawEvidenceId:
            raise TypeError("synchronize_source_validity requires RawEvidenceId.")
        if type(expected_head_version) is not int or expected_head_version < 1:
            raise TypeError("expected_head_version must be a positive integer.")
        timestamp = _now_ms() if observed_at_ms is None else observed_at_ms
        _require_nonnegative_integer(timestamp, "observed_at_ms")

        with immediate_transaction(self.connection):
            current = self.get_by_id(evidence_id)
            try:
                source = self._source_reader.resolve(current.source_ref)
            except HomeEvidenceSourceNotFoundError:
                required_transitions = (
                    (
                        ValidityTransitionKind.SOURCE_MISSING_QUARANTINED,
                        self._missing_transition_key(current),
                    ),
                )
                if current.current_head_version != expected_head_version:
                    return self._resolve_stale_replay(
                        current,
                        required_transitions,
                    )
                return self._quarantine_missing(current, timestamp)
            except HomeEvidenceSourceInvariantError:
                required_transitions = (
                    (
                        ValidityTransitionKind.SOURCE_FINGERPRINT_MISMATCH_QUARANTINED,
                        self._mismatch_transition_key(
                            current,
                            validation_result=SourceValidationResult.STRUCTURE_CORRUPT,
                            observed_fingerprint=None,
                        ),
                    ),
                )
                if current.current_head_version != expected_head_version:
                    return self._resolve_stale_replay(
                        current,
                        required_transitions,
                    )
                return self._quarantine_mismatch(
                    current,
                    timestamp,
                    validation_result=SourceValidationResult.STRUCTURE_CORRUPT,
                    observed_fingerprint=None,
                )
            required_transitions = self._validated_transition_keys(current, source)
            if current.current_head_version != expected_head_version:
                return self._resolve_stale_replay(
                    current,
                    required_transitions,
                )
            return self._synchronize_validated(current, source, timestamp)

    def _source_row(
        self,
        subject_id: SubjectId,
        source_ref: HomeTurnSubmitMoriMessageSourceRef,
    ) -> sqlite3.Row | None:
        rows = self.connection.execute(
            """
            SELECT * FROM mind_raw_evidence
            WHERE subject_id = ?
              AND source_message_id = ?
            ORDER BY id
            """,
            (subject_id.to_database(), source_ref.to_database()),
        ).fetchall()
        for row in rows:
            record = _evidence_from_row(row)
            self._validate_head(record)
            if (
                record.source_owner is not EvidenceSourceOwner.HOME_MESSAGE_AUTHORITY
                or record.source_kind
                is not EvidenceSourceKind.HOME_TURN_SUBMIT_MORI_TEXT_LINK_V1
            ):
                raise RawEvidenceHeadInvariantError(
                    "Persisted Evidence source discriminator is incompatible with its typed source."
                )
        if len(rows) > 1:
            raise RawEvidenceConflictError(
                "Multiple Raw Evidence records claim the same typed source occurrence."
            )
        return None if not rows else rows[0]

    def _validate_head(self, record: RawEvidenceRecord) -> None:
        events = self.validity_events(record.id)
        if len(events) != record.current_head_version or not events:
            raise RawEvidenceHeadInvariantError(
                "Evidence head version does not match event history."
            )
        prior_lifecycle = None
        prior_eligibility = None
        prior_revalidation = None
        for version, event in enumerate(events, start=1):
            if event.evidence_id != record.id:
                raise RawEvidenceHeadInvariantError(
                    "Validity event belongs to a different Evidence record."
                )
            if event.from_head_version != version - 1 or event.to_head_version != version:
                raise RawEvidenceHeadInvariantError(
                    "Validity event versions are not contiguous."
                )
            if (
                event.from_source_lifecycle != prior_lifecycle
                or event.from_use_eligibility != prior_eligibility
                or event.from_revalidation_state != prior_revalidation
            ):
                raise RawEvidenceHeadInvariantError(
                    "Validity event state chain is not contiguous."
                )
            prior_lifecycle = event.to_source_lifecycle
            prior_eligibility = event.to_use_eligibility
            prior_revalidation = event.to_revalidation_state
        if events[0].transition_kind is not ValidityTransitionKind.ADMISSION_CURRENT:
            raise RawEvidenceHeadInvariantError(
                "Validity history does not begin with canonical admission."
            )
        if (
            prior_lifecycle != record.current_source_lifecycle
            or prior_eligibility != record.current_use_eligibility
            or prior_revalidation != record.revalidation_state
        ):
            raise RawEvidenceHeadInvariantError(
                "Evidence current head disagrees with append-only history."
            )

    def _synchronize_validated(
        self,
        record: RawEvidenceRecord,
        source: ValidatedHomeTurnMoriMessageSource,
        timestamp: int,
    ) -> RawEvidenceRecord:
        if not self._immutable_source_matches(record, source):
            return self._quarantine_mismatch(
                record,
                timestamp,
                validation_result=SourceValidationResult.FINGERPRINT_MISMATCH,
                observed_fingerprint=source.fingerprint,
            )

        current = record
        if source.recalled_at_ms is not None and (
            current.current_source_lifecycle is SourceLifecycle.CURRENT
        ):
            current = self._append_transition(
                current,
                transition_kind=ValidityTransitionKind.SOURCE_RECALL_WITHDRAWAL,
                validation_result=SourceValidationResult.VERIFIED,
                source_event_at_ms=source.recalled_at_ms,
                source_delete_reason=None,
                observed_fingerprint=source.fingerprint,
                target_lifecycle=SourceLifecycle.RECALLED,
                target_eligibility=CurrentUseEligibility.INELIGIBLE,
                target_revalidation=RevalidationState.NOT_REQUIRED,
                recorded_at_ms=timestamp,
                transition_material={
                    "source_message_id": source.reference.to_database(),
                    "recalled_at_ms": source.recalled_at_ms,
                },
            )
        if source.deleted_at_ms is not None and current.current_source_lifecycle in (
            SourceLifecycle.CURRENT,
            SourceLifecycle.RECALLED,
        ):
            current = self._append_transition(
                current,
                transition_kind=(
                    ValidityTransitionKind.SOURCE_DELETE_CURRENT_USE_BLOCKED
                ),
                validation_result=SourceValidationResult.VERIFIED,
                source_event_at_ms=source.deleted_at_ms,
                source_delete_reason=source.delete_reason,
                observed_fingerprint=source.fingerprint,
                target_lifecycle=SourceLifecycle.SOFT_DELETED,
                target_eligibility=CurrentUseEligibility.INELIGIBLE,
                target_revalidation=RevalidationState.NOT_REQUIRED,
                recorded_at_ms=timestamp,
                transition_material={
                    "source_message_id": source.reference.to_database(),
                    "deleted_at_ms": source.deleted_at_ms,
                    "delete_reason": source.delete_reason,
                },
            )
        return current

    def _quarantine_missing(
        self,
        record: RawEvidenceRecord,
        timestamp: int,
    ) -> RawEvidenceRecord:
        if record.current_use_eligibility is CurrentUseEligibility.QUARANTINED:
            return record
        return self._append_transition(
            record,
            transition_kind=ValidityTransitionKind.SOURCE_MISSING_QUARANTINED,
            validation_result=SourceValidationResult.MISSING,
            source_event_at_ms=None,
            source_delete_reason=None,
            observed_fingerprint=None,
            target_lifecycle=SourceLifecycle.MISSING,
            target_eligibility=CurrentUseEligibility.QUARANTINED,
            target_revalidation=RevalidationState.PENDING,
            recorded_at_ms=timestamp,
            transition_material=self._missing_transition_material(record),
        )

    def _quarantine_mismatch(
        self,
        record: RawEvidenceRecord,
        timestamp: int,
        *,
        validation_result: SourceValidationResult,
        observed_fingerprint: str | None,
    ) -> RawEvidenceRecord:
        if record.current_use_eligibility is CurrentUseEligibility.QUARANTINED:
            return record
        return self._append_transition(
            record,
            transition_kind=(
                ValidityTransitionKind.SOURCE_FINGERPRINT_MISMATCH_QUARANTINED
            ),
            validation_result=validation_result,
            source_event_at_ms=None,
            source_delete_reason=None,
            observed_fingerprint=observed_fingerprint,
            target_lifecycle=SourceLifecycle.FINGERPRINT_MISMATCH,
            target_eligibility=CurrentUseEligibility.QUARANTINED,
            target_revalidation=RevalidationState.PENDING,
            recorded_at_ms=timestamp,
            transition_material=self._mismatch_transition_material(
                record,
                validation_result=validation_result,
                observed_fingerprint=observed_fingerprint,
            ),
        )

    def _append_transition(
        self,
        record: RawEvidenceRecord,
        *,
        transition_kind: ValidityTransitionKind,
        validation_result: SourceValidationResult,
        source_event_at_ms: int | None,
        source_delete_reason: str | None,
        observed_fingerprint: str | None,
        target_lifecycle: SourceLifecycle,
        target_eligibility: CurrentUseEligibility,
        target_revalidation: RevalidationState,
        recorded_at_ms: int,
        transition_material: dict[str, object],
    ) -> RawEvidenceRecord:
        transition_key = self._transition_key(
            record.id,
            transition_kind,
            transition_material,
        )
        if self._canonical_transition_exists(
            record.id,
            transition_kind,
            transition_key,
        ):
            return self.get_by_id(record.id)

        event_id = ValidityEventId.new()
        next_version = record.current_head_version + 1
        self.connection.execute(
            """
            INSERT INTO mind_raw_evidence_validity_events (
                id, event_contract_version, evidence_id,
                logical_transition_key, transition_kind,
                source_validation_result, source_event_at_ms,
                source_delete_reason, observed_source_fingerprint,
                from_head_version, to_head_version,
                from_source_lifecycle, to_source_lifecycle,
                from_use_eligibility, to_use_eligibility,
                from_revalidation_state, to_revalidation_state,
                effect_force, recorded_at_ms
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?,
                      'not_applicable', ?)
            """,
            (
                event_id.to_database(),
                VALIDITY_EVENT_CONTRACT_VERSION,
                record.id.to_database(),
                transition_key,
                transition_kind.value,
                validation_result.value,
                source_event_at_ms,
                source_delete_reason,
                observed_fingerprint,
                record.current_head_version,
                next_version,
                record.current_source_lifecycle.value,
                target_lifecycle.value,
                record.current_use_eligibility.value,
                target_eligibility.value,
                record.revalidation_state.value,
                target_revalidation.value,
                recorded_at_ms,
            ),
        )
        cursor = self.connection.execute(
            """
            UPDATE mind_raw_evidence
            SET current_source_lifecycle = ?,
                current_use_eligibility = ?,
                revalidation_state = ?,
                current_head_version = ?,
                head_updated_at_ms = ?
            WHERE id = ? AND current_head_version = ?
            """,
            (
                target_lifecycle.value,
                target_eligibility.value,
                target_revalidation.value,
                next_version,
                max(record.head_updated_at_ms, recorded_at_ms),
                record.id.to_database(),
                record.current_head_version,
            ),
        )
        if cursor.rowcount != 1:
            raise RawEvidenceStaleHeadError(
                "Raw Evidence head changed during compare-and-commit."
            )
        return self.get_by_id(record.id)

    @staticmethod
    def _immutable_source_matches(
        record: RawEvidenceRecord,
        source: ValidatedHomeTurnMoriMessageSource,
    ) -> bool:
        material = source.material
        return (
            record.source_ref == source.reference
            and record.source_session_id == material.session_id
            and record.source_turn_id == material.turn_id
            and record.source_client_id == material.client_id
            and record.source_turn_request_hash == material.turn_request_hash
            and record.source_message_type == material.message_type
            and record.source_time_ms == material.created_at_ms
            and record.source_fingerprint == source.fingerprint
        )

    def _validated_transition_keys(
        self,
        record: RawEvidenceRecord,
        source: ValidatedHomeTurnMoriMessageSource,
    ) -> tuple[tuple[ValidityTransitionKind, str], ...]:
        if not self._immutable_source_matches(record, source):
            return (
                (
                    ValidityTransitionKind.SOURCE_FINGERPRINT_MISMATCH_QUARANTINED,
                    self._mismatch_transition_key(
                        record,
                        validation_result=SourceValidationResult.FINGERPRINT_MISMATCH,
                        observed_fingerprint=source.fingerprint,
                    ),
                ),
            )

        transitions: list[tuple[ValidityTransitionKind, str]] = []
        if source.recalled_at_ms is not None:
            material = {
                "source_message_id": source.reference.to_database(),
                "recalled_at_ms": source.recalled_at_ms,
            }
            transitions.append(
                (
                    ValidityTransitionKind.SOURCE_RECALL_WITHDRAWAL,
                    self._transition_key(
                        record.id,
                        ValidityTransitionKind.SOURCE_RECALL_WITHDRAWAL,
                        material,
                    ),
                )
            )
        if source.deleted_at_ms is not None:
            material = {
                "source_message_id": source.reference.to_database(),
                "deleted_at_ms": source.deleted_at_ms,
                "delete_reason": source.delete_reason,
            }
            transitions.append(
                (
                    ValidityTransitionKind.SOURCE_DELETE_CURRENT_USE_BLOCKED,
                    self._transition_key(
                        record.id,
                        ValidityTransitionKind.SOURCE_DELETE_CURRENT_USE_BLOCKED,
                        material,
                    ),
                )
            )
        return tuple(transitions)

    def _resolve_stale_replay(
        self,
        record: RawEvidenceRecord,
        required_transitions: tuple[tuple[ValidityTransitionKind, str], ...],
    ) -> RawEvidenceRecord:
        if required_transitions and all(
            self._canonical_transition_exists(record.id, kind, key)
            for kind, key in required_transitions
        ):
            return record
        raise RawEvidenceStaleHeadError(
            "Raw Evidence head version changed before synchronization."
        )

    def _canonical_transition_exists(
        self,
        evidence_id: RawEvidenceId,
        transition_kind: ValidityTransitionKind,
        transition_key: str,
    ) -> bool:
        row = self.connection.execute(
            """
            SELECT * FROM mind_raw_evidence_validity_events
            WHERE logical_transition_key = ?
            """,
            (transition_key,),
        ).fetchone()
        if row is None:
            return False
        event = _event_from_row(row)
        if event.evidence_id != evidence_id:
            raise RawEvidenceConflictError(
                "Validity transition identity belongs to another Evidence record."
            )
        if event.transition_kind is not transition_kind:
            raise RawEvidenceHeadInvariantError(
                "Canonical validity transition kind disagrees with its identity."
            )
        return True

    def _missing_transition_key(self, record: RawEvidenceRecord) -> str:
        return self._transition_key(
            record.id,
            ValidityTransitionKind.SOURCE_MISSING_QUARANTINED,
            self._missing_transition_material(record),
        )

    @staticmethod
    def _missing_transition_material(
        record: RawEvidenceRecord,
    ) -> dict[str, object]:
        return {
            "source_message_id": record.source_ref.to_database(),
            "expected_fingerprint": record.source_fingerprint,
            "classification": "missing",
        }

    def _mismatch_transition_key(
        self,
        record: RawEvidenceRecord,
        *,
        validation_result: SourceValidationResult,
        observed_fingerprint: str | None,
    ) -> str:
        return self._transition_key(
            record.id,
            ValidityTransitionKind.SOURCE_FINGERPRINT_MISMATCH_QUARANTINED,
            self._mismatch_transition_material(
                record,
                validation_result=validation_result,
                observed_fingerprint=observed_fingerprint,
            ),
        )

    @staticmethod
    def _mismatch_transition_material(
        record: RawEvidenceRecord,
        *,
        validation_result: SourceValidationResult,
        observed_fingerprint: str | None,
    ) -> dict[str, object]:
        return {
            "source_message_id": record.source_ref.to_database(),
            "expected_fingerprint": record.source_fingerprint,
            "observed_fingerprint": observed_fingerprint,
            "classification": validation_result.value,
        }

    @staticmethod
    def _transition_key(
        evidence_id: RawEvidenceId,
        transition_kind: ValidityTransitionKind,
        transition_material: dict[str, object],
    ) -> str:
        digest = hashlib.sha256(
            canonical_json_bytes(
                {
                    "contract_version": "whole-mind-validity-transition-key-v1",
                    "evidence_id": evidence_id.to_database(),
                    "transition_kind": transition_kind.value,
                    "transition_material": transition_material,
                }
            )
        ).hexdigest()
        return f"{VALIDITY_TRANSITION_KEY_PREFIX}{digest}"
