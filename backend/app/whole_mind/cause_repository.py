"""Immutable Cause Admission history; never a domain-state owner."""
from __future__ import annotations

import json
import uuid

from .cause_receipt import (CauseError, CauseReceipt, CauseReceiptId, CauseRequest,
    CauseRevocation, MAX_CAUSE_BYTES, RevocationKind, digest, uuid_value, CAUSE_CONTRACT)
from .dependency import DependencyInput, GateLimits, canonical, decode_pin, pin_value
from .source_lineage import EvidenceVersionPin, integer
from .source_lineage_storage import evidence_read_snapshot


# Historical reads cover every supported accepting profile, without granting
# current use or changing live defaults. Receipts and root revocations must
# share these existing hard ceilings (including SQL progress-handler work).
_HISTORICAL_LIMITS = GateLimits(nodes=128, edges=512, depth=32, work=8192)


def ordered_roots(roots):
    return tuple(sorted(roots, key=lambda p: p.evidence_id.to_database()))


def roots_json(roots):
    return canonical([pin_value(p) for p in roots])


class CauseRepository:
    def __init__(self, connection):
        self.connection = connection

    def bound(self, identity):
        """Bounded structural read; live use ALSO traverses the actual manifest."""
        if type(identity) is not CauseReceiptId:
            raise TypeError("Typed CauseReceiptId required.")
        row = self.connection.execute("""SELECT * FROM mind_cause_receipts WHERE id=?
            AND length(CAST(request_json AS BLOB))<=? AND length(CAST(roots_json AS BLOB))<=?""",
            (str(identity), MAX_CAUSE_BYTES, MAX_CAUSE_BYTES)).fetchone()
        if row is None:
            raise CauseError("Missing/unbounded receipt.")
        try:
            request = CauseRequest.decode(row["request_json"])
            projection = json.loads(row['roots_json'])
            anchors = ()
            if request.profile == CAUSE_CONTRACT:
                roots = tuple(decode_pin(v) for v in projection)
                if not roots or roots_json(roots) != row['roots_json']:
                    raise CauseError('Incomplete/noncanonical legacy roots.')
            else:
                from .formation_lineage import profile_json, FORMATION_CAUSE
                if type(projection) is not dict or set(projection) != {'contract','roots','anchors','interpretation'}:
                    raise CauseError('Incomplete formation Cause projection.')
                roots = tuple(decode_pin(v) for v in projection['roots'])
                anchors = tuple(projection['anchors'])
                if projection['contract'] != FORMATION_CAUSE or profile_json(roots,anchors,projection['interpretation']) != row['roots_json']:
                    raise CauseError('Noncanonical formation Cause projection.')
            if (len(roots) > GateLimits().nodes
                    or any(type(p) is not EvidenceVersionPin for p in roots)
                    or roots != ordered_roots(roots) or len({p.evidence_id for p in roots}) != len(roots)
                    ):
                raise CauseError("Incomplete/noncanonical roots.")
            integer(row["sequence"], 1)
            integer(row["issued_at_ms"])
            if (str(request.operation), str(request.authorization_event), request.target.subject.to_database(),
                request.scope.key, str(request.previous) if request.previous else None,
                digest(request.encode() + row["roots_json"])) != (
                    row["operation_id"], row["authorization_event"], row["subject_id"], row["scope_key"],
                    row["previous_id"], row["payload_sha256"]):
                raise CauseError("Receipt index/payload mismatch.")
            prior = self.connection.execute("SELECT id,issued_at_ms FROM mind_cause_receipts WHERE scope_key=? AND sequence=?",
                (request.scope.key, row["sequence"] - 1)).fetchone()
            if ((row["sequence"] == 1 and request.previous is not None)
                    or (row["sequence"] > 1 and (prior is None or str(request.previous) != prior[0]
                                                          or prior[1] > row["issued_at_ms"]))):
                raise CauseError("Broken receipt lineage.")
            from .dependency_repository import DependencyRepository
            manifest = DependencyRepository(self.connection).get(request.target)
            if manifest.digest != request.manifest_digest or str(manifest.operation) != row["manifest_id"]:
                raise CauseError("Receipt manifest binding mismatch.")
            if request.profile != CAUSE_CONTRACT:
                from .formation_lineage import validate_projection
                if projection['interpretation'] != manifest.interpretation:
                    raise CauseError('Changed Cause interpretation.')
                validate_projection(request,roots,anchors,manifest)
            elif manifest.profile != 'whole-mind-dependency-v1':
                raise CauseError('Legacy receipt cannot certify a formation profile.')
            return CauseReceipt(identity, request, uuid_value(row["manifest_id"]), roots,
                                row["sequence"], row["issued_at_ms"],anchors)
        except (TypeError, ValueError, KeyError, RecursionError) as error:
            raise CauseError("Corrupt receipt.") from error

    @evidence_read_snapshot
    def get(self, identity):
        """Historical owner readback; no current-use permission is inferred."""
        from .dependency_gate import DependencyGate, _Traversal
        gate = DependencyGate(self.connection, limits=_HISTORICAL_LIMITS, formation=True)
        traversal = _Traversal(gate, None, 0)
        with gate._budget(traversal):
            receipt = self.bound(identity)
            traversal.subject = receipt.request.target.subject
            traversal.begin_phase(synchronize=False, historical=True)
            manifest = gate.repository.get(receipt.request.target)
            traversal.stack.add(manifest.target)
            for item in manifest.inputs:
                traversal.walk(item, 1)
            if ordered_roots(traversal.roots.values()) != receipt.roots:
                raise CauseError("Receipt roots do not cover actual inputs.")
            from .formation_lineage import ordered_anchors
            if ordered_anchors(traversal.anchors.values()) != receipt.anchors:
                raise CauseError('Receipt expression anchors do not cover actual inputs.')
        return receipt

    def latest(self, scope):
        return self.connection.execute("SELECT id,sequence FROM mind_cause_receipts WHERE scope_key=? ORDER BY sequence DESC LIMIT 1",
                                       (scope.key,)).fetchone()

    def append(self, request, manifest, roots, now, *, anchors=()):
        if not self.connection.in_transaction:
            raise CauseError("Cause Admission transaction required.")
        latest = self.latest(request.scope)
        if request.previous != (CauseReceiptId.parse(latest[0]) if latest else None):
            raise CauseError("Stale prior receipt; explicit re-admission lineage required.")
        identity = CauseReceiptId(uuid.uuid4())
        encoded_roots = roots_json(ordered_roots(roots))
        if request.profile != CAUSE_CONTRACT:
            from .formation_lineage import profile_json, validate_projection
            validate_projection(request,roots,anchors,manifest)
            encoded_roots = profile_json(ordered_roots(roots),anchors,manifest.interpretation)
        elif anchors:
            raise CauseError('Legacy Cause cannot inherit expression anchors.')
        if len(encoded_roots.encode()) > MAX_CAUSE_BYTES:
            raise CauseError("Root projection too large.")
        self.connection.execute("INSERT INTO mind_cause_receipts VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
            (str(identity), str(request.operation), str(request.authorization_event), request.target.subject.to_database(),
             request.scope.key, latest[1] + 1 if latest else 1, str(request.previous) if request.previous else None,
             str(manifest.operation), request.encode(), encoded_roots, digest(request.encode() + encoded_roots), now))
        return self.bound(identity)

    def revision(self, subject, key):
        row = self.connection.execute("SELECT revision FROM mind_cause_revocations WHERE subject_id=? AND target_key=? ORDER BY revision DESC LIMIT 1",
                                      (subject.to_database(), key)).fetchone()
        return row[0] if row else 0

    def revoked(self, request, roots, receipt=None):
        # Indexed existence probes, bounded by the already bounded root set.
        keys = []
        if receipt:
            keys.append(canonical(dict(kind="receipt", receipt=str(receipt), root=None, scope=None)))
        for root in roots:
            for kind, scope in (("root", None), ("root_scope", request.scope.value())):
                keys.append(canonical(dict(kind=kind, receipt=None, root=root.evidence_id.to_database(), scope=scope)))
        return any(self.revision(request.target.subject, key) for key in keys)

    def receipt_version(self, receipt):
        key = canonical(dict(kind="receipt", receipt=str(receipt.id), root=None, scope=None))
        return 1 + self.revision(receipt.request.target.subject, key)

    def read_revocation(self, operation):
        row = self.connection.execute("SELECT * FROM mind_cause_revocations WHERE operation_id=? AND length(CAST(request_json AS BLOB))<=?",
                                      (str(operation), MAX_CAUSE_BYTES)).fetchone()
        if row is None:
            raise CauseError("Missing revocation.")
        request = CauseRevocation.decode(row["request_json"])
        integer(row["recorded_at_ms"])
        if (str(request.operation), str(request.authorization_event), request.subject.to_database(), request.key,
            request.expected_revision + 1, digest(request.encode())) != (
                row["operation_id"], row["authorization_event"], row["subject_id"], row["target_key"],
                row["revision"], row["payload_sha256"]):
            raise CauseError("Corrupt revocation binding.")
        if request.expected_revision:
            prior = self.connection.execute("SELECT recorded_at_ms FROM mind_cause_revocations WHERE subject_id=? AND target_key=? AND revision=?",
                (row["subject_id"], request.key, request.expected_revision)).fetchone()
            if prior is None or prior[0] > row["recorded_at_ms"]:
                raise CauseError("Broken revocation history.")
        return request

    @evidence_read_snapshot
    def audit_recovery_state(self):
        from .dependency_gate import DependencyGate, _Traversal
        receipts = revocations = 0
        for row in self.connection.execute("SELECT id FROM mind_cause_receipts"):
            self.get(CauseReceiptId.parse(row[0]))
            receipts += 1
        gate = DependencyGate(self.connection, limits=_HISTORICAL_LIMITS)
        for row in self.connection.execute("SELECT operation_id FROM mind_cause_revocations"):
            r = self.read_revocation(row[0])
            if r.kind is RevocationKind.RECEIPT:
                if self.get(r.receipt).request.target.subject != r.subject:
                    raise CauseError("Cross-subject revocation.")
            else:
                walk = _Traversal(gate, r.subject, 0)
                walk.begin_phase(synchronize=False)
                from .source_lineage import EvidenceUsePurpose
                with gate._budget(walk):
                    walk.walk(DependencyInput(r.root, EvidenceUsePurpose.CAUSAL_HISTORY), 1)
            revocations += 1
        return receipts, revocations
