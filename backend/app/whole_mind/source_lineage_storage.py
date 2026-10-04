"""Internal persistence/validation methods of RawEvidenceRepository, not an owner.

Canonical JSON is a closed typed command encoding, not arbitrary metadata. The
relational keys and sequence head are independently checked on every readback.
"""
from __future__ import annotations

import hashlib
import json
import time
import uuid
from dataclasses import replace
from functools import wraps

from ..db.connection import immediate_transaction
from .identity import SubjectId, SubjectIdentityRepository
from .raw_evidence import (
    CurrentUseEligibility, EvidenceSourceKind, EvidenceSourceOwner,
    HomeTurnSubmitMoriMessageSourceRef, RawEvidenceHeadInvariantError,
    RawEvidenceId, RawEvidenceStaleHeadError,
)
from .source_lineage import (
    AuthorizedSourceChange, EvidenceUsePurpose, EvidenceVersionPin,
    SourceChangeConflict, SourceChangeKind, SourceChangeOrigin,
    SourceChangeRejected, SourceChangeRequest, SourceChangeScope,
    SourceLineageRecord, integer,
)


def evidence_read_snapshot(method):
    """One owner read, one SQLite snapshot; never commit a caller's transaction.

    Deferred BEGIN is deliberately read-only here: WAL writers may commit while
    history is read. Accepting operations still acquire their IMMEDIATE lock.
    """
    @wraps(method)
    def read(self, *args, **kwargs):
        if self.connection.in_transaction:
            return method(self, *args, **kwargs)
        self.connection.execute("BEGIN")
        try:
            result = method(self, *args, **kwargs)
            self.connection.commit()
            return result
        except BaseException:
            self.connection.rollback()
            raise
    return read


def _pin_value(pin):
    if pin is None:
        return None
    return dict(evidence_id=pin.evidence_id.to_database(),
                source_ref=pin.source_ref.to_database(),
                source_owner=pin.source_owner.value, source_kind=pin.source_kind.value,
                fingerprint_version=pin.fingerprint_version, fingerprint=pin.fingerprint,
                validity_version=pin.validity_version, lineage_version=pin.lineage_version)


def encode_request(request: SourceChangeRequest) -> str:
    return json.dumps(dict(
        contract_version=request.contract_version, operation_id=str(request.operation_id),
        subject_id=request.subject_id.to_database(), kind=request.kind.value,
        original=_pin_value(request.original), replacement=_pin_value(request.replacement),
        scope=dict(purpose=request.scope.purpose.value if request.scope.purpose else None,
                   from_ms=request.scope.from_ms, until_ms=request.scope.until_ms),
    ), sort_keys=True, separators=(",", ":"), allow_nan=False)


def _decode_pin(value):
    if value is None:
        return None
    return EvidenceVersionPin(
        RawEvidenceId.from_database(value["evidence_id"]),
        HomeTurnSubmitMoriMessageSourceRef.from_database(value["source_ref"]),
        EvidenceSourceOwner(value["source_owner"]), EvidenceSourceKind(value["source_kind"]),
        value["fingerprint_version"], value["fingerprint"],
        value["validity_version"], value["lineage_version"],
    )


def _uuid(value):
    parsed = uuid.UUID(value)
    if str(parsed) != value:
        raise ValueError("Noncanonical UUID.")
    return parsed


def _decode_row(row) -> SourceLineageRecord:
    try:
        raw = row["request_json"]
        if type(raw) is not str or len(raw) > 8192:
            raise ValueError("Invalid lineage size/type.")
        value = json.loads(raw)
        scope = value["scope"]
        request = SourceChangeRequest(
            _uuid(value["operation_id"]), SubjectId.from_database(value["subject_id"]),
            SourceChangeKind(value["kind"]), _decode_pin(value["original"]),
            _decode_pin(value["replacement"]), SourceChangeScope(
                EvidenceUsePurpose(scope["purpose"]) if scope["purpose"] is not None else None,
                scope["from_ms"], scope["until_ms"],
            ), value["contract_version"],
        )
        if (encode_request(request) != raw
                or hashlib.sha256(raw.encode()).hexdigest() != row["request_sha256"]
                or row["operation_id"] != str(request.operation_id)
                or row["subject_id"] != request.subject_id.to_database()
                or row["original_evidence_id"] != request.original.evidence_id.to_database()
                or row["replacement_evidence_id"] != (
                    request.replacement.evidence_id.to_database() if request.replacement else None)):
            raise ValueError("Lineage bindings/encoding disagree.")
        authorization = AuthorizedSourceChange(
            request, SourceChangeOrigin(row["origin"]), _uuid(row["source_event_id"]),
            row["configuration_generation"],
        )
        integer(row["lineage_version"], 1)
        integer(row["recorded_at_ms"])
        if row["lineage_version"] != request.original.lineage_version + 1:
            raise ValueError("Lineage sequence disagrees with pinned version.")
        return SourceLineageRecord(authorization, row["lineage_version"], row["recorded_at_ms"])
    except (TypeError, ValueError, KeyError, AttributeError, RecursionError) as error:
        raise RawEvidenceHeadInvariantError("Invalid persisted source lineage.") from error


class SourceLineageStorage:
    """Mixin owned only by RawEvidenceRepository; no independent authority/store."""

    def _validate_lineage_pin(self, pin, subject_id, *, current=False):
        base = self._lineage_base_record(pin.evidence_id)
        if (base.subject_id != subject_id or base.source_ref != pin.source_ref
                or base.source_owner is not pin.source_owner or base.source_kind is not pin.source_kind
                or base.fingerprint_contract_version != pin.fingerprint_version
                or base.source_fingerprint != pin.fingerprint):
            raise SourceChangeRejected("Source pin identity/owner/content mismatch.")
        if pin.validity_version > base.current_head_version or pin.lineage_version > base.source_lineage_version:
            raise RawEvidenceHeadInvariantError("Lineage names an unknown owner version.")
        event = self.validity_events(base.id)[pin.validity_version - 1]
        if event.to_use_eligibility is not CurrentUseEligibility.ELIGIBLE:
            raise SourceChangeRejected("Pinned source version was not eligible.")
        if current and (pin.validity_version != base.current_head_version
                        or pin.lineage_version != base.source_lineage_version):
            raise RawEvidenceStaleHeadError("Source change version is stale.")
        return base

    @evidence_read_snapshot
    def source_lineage_history(self, evidence_id) -> tuple[SourceLineageRecord, ...]:
        base = self._lineage_base_record(evidence_id)
        rows = self.connection.execute(
            "SELECT * FROM mind_evidence_source_lineage WHERE original_evidence_id = ? ORDER BY lineage_version",
            (evidence_id.to_database(),),
        ).fetchall()
        records = tuple(_decode_row(row) for row in rows)
        if len(records) != base.source_lineage_version:
            raise RawEvidenceHeadInvariantError("Source lineage inventory/head mismatch.")
        last_time = base.ingested_at_ms
        for sequence, record in enumerate(records, 1):
            request = record.authorization.request
            if record.lineage_version != sequence or record.recorded_at_ms < last_time:
                raise RawEvidenceHeadInvariantError("Source lineage sequence/time mismatch.")
            original = self._validate_lineage_pin(request.original, request.subject_id)
            if self.validity_events(original.id)[request.original.validity_version - 1].recorded_at_ms > record.recorded_at_ms:
                raise RawEvidenceHeadInvariantError("Pinned validity postdates lineage.")
            if request.replacement:
                replacement = self._validate_lineage_pin(request.replacement, request.subject_id)
                if request.replacement.lineage_version != 0:
                    raise RawEvidenceHeadInvariantError("Replacement was already restricted.")
                if replacement.ingested_at_ms > record.recorded_at_ms:
                    raise RawEvidenceHeadInvariantError("Replacement postdates lineage.")
                if self.validity_events(replacement.id)[request.replacement.validity_version - 1].recorded_at_ms > record.recorded_at_ms:
                    raise RawEvidenceHeadInvariantError("Replacement validity postdates lineage.")
            if original.id != evidence_id:
                raise RawEvidenceHeadInvariantError("Wrong lineage owner.")
            last_time = record.recorded_at_ms
        return records

    def _with_source_lineage(self, record):
        return replace(record, lineage_restrictions=self.source_lineage_history(record.id))

    @evidence_read_snapshot
    def audit_source_lineage(self) -> tuple[SourceLineageRecord, ...]:
        records = []
        for row in self.connection.execute("SELECT id FROM mind_raw_evidence ORDER BY id"):
            records.extend(self.source_lineage_history(RawEvidenceId.from_database(row["id"])))
        count = self.connection.execute("SELECT COUNT(*) FROM mind_evidence_source_lineage").fetchone()[0]
        if count != len(records):
            raise RawEvidenceHeadInvariantError("Unowned lineage records.")
        return tuple(records)

    def record_source_change(self, request: SourceChangeRequest) -> SourceLineageRecord:
        return self._record_source_change(request, basis_only=False)

    def record_basis_correction(self, request: SourceChangeRequest) -> SourceLineageRecord:
        """Named controlled source protocol; never inferred from revision/text.

        The same source authority must separately approve disclosure semantics.
        Old changes cannot be relabelled; formal source restrictions are unchanged.
        """
        return self._record_source_change(request, basis_only=True)

    def _record_source_change(self, request, *, basis_only):
        """Own a short transaction. Reject *after* committing source quarantine.

        No current-use permission is returned, including on historical replay.
        This boundary does not admit Evidence or write a subjective target.
        """
        if self.connection.in_transaction:
            raise SourceChangeRejected("Source change requires its own short transaction.")
        if type(request) is not SourceChangeRequest:
            raise TypeError("A typed source change request is required.")
        if self._source_change_authority is None:
            raise SourceChangeRejected("No server-composed source change authority.")
        rejected = None
        result = None
        with immediate_transaction(self.connection):
            authorization = self._source_change_authority.resolve(request.operation_id)
            if type(authorization) is not AuthorizedSourceChange:
                raise SourceChangeRejected("No exact source operation authorization.")
            if basis_only:
                from .recent_source_change import require_basis_authority
                require_basis_authority(self, request, authorization)
            SubjectIdentityRepository(self.connection).get_by_id(request.subject_id)
            existing = self.connection.execute(
                "SELECT * FROM mind_evidence_source_lineage WHERE operation_id = ?",
                (str(request.operation_id),),
            ).fetchone()
            if existing is not None:
                result = _decode_row(existing)
                if result.authorization != authorization or result.authorization.request != request:
                    raise SourceChangeConflict("Operation replay payload/authority differs.")
                self.source_lineage_history(request.original.evidence_id)
                if basis_only:
                    from .recent_source_change import read_basis
                    if not read_basis(self.connection, existing):
                        raise SourceChangeRejected('An old ambiguous change cannot become basis-only')
            else:
                if authorization.request != request:
                    raise SourceChangeRejected("No exact source operation authorization.")
                event = self.connection.execute(
                    "SELECT 1 FROM mind_evidence_source_lineage WHERE origin = ? AND source_event_id = ?",
                    (authorization.origin.value, str(authorization.source_event_id)),
                ).fetchone()
                if event:
                    raise SourceChangeConflict("Source event already has a logical operation.")
                # Validate identities before doing any source synchronization. A
                # request cannot cause writes to another Subject's Evidence.
                self._validate_lineage_pin(request.original, request.subject_id, current=True)
                if request.replacement:
                    self._validate_lineage_pin(request.replacement, request.subject_id, current=True)
                # Decode both histories before source synchronization: malformed
                # unrelated history must not throw after a new quarantine write.
                self.get_by_id(request.original.evidence_id)
                if request.replacement:
                    self.get_by_id(request.replacement.evidence_id)
                original = self.check_current_use(request.original.evidence_id)
                replacement = self.check_current_use(request.replacement.evidence_id) if request.replacement else None
                # Existing scoped restrictions need not prohibit additional
                # restrictions. They never become permissions or get removed.
                if original.record.current_use_eligibility is not CurrentUseEligibility.ELIGIBLE:
                    rejected = SourceChangeRejected("Original source is not current; quarantine retained.")
                elif replacement and not replacement.allowed:
                    rejected = SourceChangeRejected("Replacement is not unrestricted/current; restrictions retained.")
                else:
                    for decision, pin in ((original, request.original), (replacement, request.replacement)):
                        if decision and (decision.record.current_head_version != pin.validity_version
                                         or decision.record.source_lineage_version != pin.lineage_version):
                            rejected = RawEvidenceStaleHeadError("Source changed at final acceptance.")
                    if rejected is None:
                        result = self._append_source_lineage(authorization, original.record,
                                                             replacement.record if replacement else None)
                        if basis_only:
                            from .recent_source_change import accept_basis
                            accept_basis(self, request, authorization)
        if rejected is not None:
            raise rejected
        return result

    def _append_source_lineage(self, authorization, original, replacement):
        request = authorization.request
        raw = encode_request(request)
        timestamp = max(int(time.time() * 1000), original.head_updated_at_ms,
                        replacement.head_updated_at_ms if replacement else 0,
                        original.lineage_restrictions[-1].recorded_at_ms if original.lineage_restrictions else 0)
        version = request.original.lineage_version + 1
        self.connection.execute(
            """INSERT INTO mind_evidence_source_lineage (
                operation_id, subject_id, original_evidence_id, replacement_evidence_id,
                origin, source_event_id, configuration_generation, request_json,
                request_sha256, lineage_version, recorded_at_ms
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (str(request.operation_id), request.subject_id.to_database(), original.id.to_database(),
             replacement.id.to_database() if replacement else None, authorization.origin.value,
             str(authorization.source_event_id), authorization.configuration_generation,
             raw, hashlib.sha256(raw.encode()).hexdigest(), version, timestamp),
        )
        changed = self.connection.execute(
            """UPDATE mind_raw_evidence SET source_lineage_version = ?
               WHERE id = ? AND source_lineage_version = ? AND current_head_version = ?""",
            (version, original.id.to_database(), request.original.lineage_version,
             request.original.validity_version),
        ).rowcount
        if changed != 1:
            raise RawEvidenceStaleHeadError("Lineage compare-and-commit failed.")
        return self.source_lineage_history(original.id)[-1]
