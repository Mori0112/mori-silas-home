"""Scoped, exact-operation admission and final-use composition. Default deny.

No HTTP surface or production adapter is installed. The trusted request port
authorizes a proposal; only this service commits a receipt. A receipt never
authorizes its own use or substitutes for the target owner's authority.
"""
from __future__ import annotations

import sqlite3
import time
import uuid

from ..db.connection import immediate_transaction
from .cause_receipt import (CauseError, CauseReceiptId, CauseRequest, CauseResult,
    CauseRevocation, CauseUseRequirement, REQUEST_AUTHORITY_CONTRACT, RevocationKind, digest)
from .cause_repository import CauseRepository, ordered_roots
from .dependency import DependencyError, DependencyInput
from .dependency_gate import DependencyGate, _Denied, _Traversal
from .raw_evidence import RawEvidenceError
from .source_lineage import EvidenceUsePurpose


def preflight(gate, manifest, traversal):
    """Whole input closure binding before any current-source synchronization."""
    traversal.begin_phase(synchronize=False)
    traversal.stack.add(manifest.target)
    for item in manifest.inputs:
        traversal.walk(item, 1)
    if not traversal.roots and not (gate.formation and manifest.profile == 'whole-mind-formation-dependency-v1'
            and manifest.interpretation == 'expression-only' and traversal.anchors):
        raise CauseError("No independently verifiable roots.")


def purpose_roots(traversal, roots, purpose):
    for pin in roots:
        traversal.walk(DependencyInput(pin, purpose), 1)


class CauseAdmission:
    def __init__(self, connection, *, owners=None, authority=None, limits=None, formation=False, reply_authority=None):
        self.gate = DependencyGate(connection, owners=owners, limits=limits,formation=formation,reply_authority=reply_authority)
        self.connection = connection
        self.repository = CauseRepository(connection)
        self.authority = authority

    def approved(self, operation, kind):
        if type(operation) is not uuid.UUID:
            raise TypeError("Typed operation required, not a caller request payload.")
        a = self.authority
        if a is None or a.enabled is not True or a.contract != REQUEST_AUTHORITY_CONTRACT:
            return None
        value = getattr(a, kind)(operation)
        expected = CauseRequest if kind == "admission" else CauseRevocation
        return value if type(value) is expected and value.operation == operation else None

    def admit(self, operation):
        self.gate._require_standalone()
        return self._admit(operation)

    def _admit_in_transaction(self, operation):
        if not self.connection.in_transaction:
            raise CauseError("Accepting transaction required")
        return self._admit(operation)

    def _admit(self, operation):
        request = self.approved(operation, "admission")
        if request is None:
            return CauseResult(False, "request_not_authorized")
        with immediate_transaction(self.connection):
            traversal = _Traversal(self.gate, request.target.subject, int(time.time() * 1000))
            try:
                with self.gate._budget(traversal):
                    if self.approved(operation, "admission") != request:
                        raise CauseError("Authority changed.")
                    existing = self.connection.execute("SELECT id FROM mind_cause_receipts WHERE operation_id=?", (str(operation),)).fetchone()
                    if existing:
                        receipt = self.repository.bound(CauseReceiptId.parse(existing[0]))
                        if receipt.request != request:
                            raise CauseError("Admission replay conflict.")
                        # Historical acknowledgment only, never usable authority.
                        return CauseResult(True, "historical_replay_not_use_authority", receipt)
                    manifest = self.gate.repository.get(request.target)
                    self.gate.require_header(manifest, current=True)
                    from .formation_lineage import FORMATION_CAUSE
                    if ((request.profile == FORMATION_CAUSE) != (manifest.profile == 'whole-mind-formation-dependency-v1')):
                        raise CauseError('Mismatched Cause/dependency profile.')
                    if manifest.digest != request.manifest_digest or self.gate.repository.is_restricted(manifest):
                        raise CauseError("Target manifest restricted/mismatch.")
                    preflight(self.gate, manifest, traversal)
                    roots = ordered_roots(traversal.roots.values())
                    from .formation_lineage import ordered_anchors
                    anchors = ordered_anchors(traversal.anchors.values())
                    if self.repository.revoked(request, roots):
                        raise CauseError("Root/scope revoked.")
                    latest = self.repository.latest(request.scope)
                    if request.previous != (CauseReceiptId.parse(latest[0]) if latest else None):
                        raise CauseError("Stale re-admission lineage.")
                traversal.begin_phase(synchronize=True)
                decision, _ = self.gate._inputs(manifest, traversal.now, traversal)
                if not decision.allowed:
                    return CauseResult(False, decision.reason)
                with self.gate._budget(traversal):
                    purpose_roots(traversal, roots, request.purpose)
                    with self.gate._atomic("cause_issue"):
                        if ordered_anchors(traversal.anchors.values()) != anchors:
                            raise CauseError('Expression anchors changed during admission.')
                        receipt = self.repository.append(request, manifest, roots, traversal.now,anchors=anchors)
                return CauseResult(True, "admitted_not_use_authority", receipt)
            except (DependencyError, RawEvidenceError, sqlite3.DatabaseError):
                return CauseResult(False, "cause_unverifiable_or_restricted")

    def revoke(self, operation):
        self.gate._require_standalone()
        request = self.approved(operation, "revocation")
        if request is None:
            return CauseResult(False, "request_not_authorized")
        with immediate_transaction(self.connection):
            walk = _Traversal(self.gate, request.subject, int(time.time() * 1000))
            try:
                with self.gate._budget(walk):
                    if self.approved(operation, "revocation") != request:
                        raise CauseError("Authority changed.")
                    existing = self.connection.execute("SELECT 1 FROM mind_cause_revocations WHERE operation_id=?", (str(operation),)).fetchone()
                    if existing:
                        if self.repository.read_revocation(operation) != request:
                            raise CauseError("Revocation replay conflict.")
                        return CauseResult(True, "revocation_replay")
                    if request.kind is RevocationKind.RECEIPT:
                        receipt = self.repository.bound(request.receipt)
                        if receipt.request.target.subject != request.subject:
                            raise CauseError("Cross-subject revocation.")
                    else:
                        walk.begin_phase(synchronize=False)
                        walk.walk(DependencyInput(request.root, EvidenceUsePurpose.CAUSAL_HISTORY), 1)
                    if self.repository.revision(request.subject, request.key) != request.expected_revision:
                        raise CauseError("Stale revocation revision.")
                    with self.gate._atomic("cause_revoke"):
                        self.connection.execute("INSERT INTO mind_cause_revocations VALUES (?,?,?,?,?,?,?,?)",
                            (str(operation), str(request.authorization_event), request.subject.to_database(),
                             request.key, request.expected_revision + 1, request.encode(), digest(request.encode()), walk.now))
                        self.repository.read_revocation(operation)
                return CauseResult(True, "revoked_history_retained")
            except (DependencyError, RawEvidenceError, sqlite3.DatabaseError):
                return CauseResult(False, "revocation_conflict_or_corruption")


class CauseReceiptGate:
    """Stateless final-transaction hook; never accepts cached allowed results."""
    @staticmethod
    def bound(gate, manifest, requirement):
        if type(requirement) is not CauseUseRequirement:
            raise _Denied("malformed_cause_requirement")
        repository = CauseRepository(gate.connection)
        receipt = repository.bound(requirement.receipt)
        if (receipt.request.target != manifest.target or receipt.manifest_operation != manifest.operation
                or receipt.request.manifest_digest != manifest.digest
                or receipt.request.purpose != requirement.purpose
                or repository.receipt_version(receipt) != requirement.state_version
                or repository.revoked(receipt.request, receipt.roots, receipt.id)):
            raise _Denied("cause_scope_version_or_revocation")
        return receipt

    def prepare(self, gate, manifest, traversal, requirement):
        receipt = self.bound(gate, manifest, requirement)
        preflight(gate, manifest, traversal)
        if ordered_roots(traversal.roots.values()) != receipt.roots:
            raise _Denied("incomplete_cause_roots")
        from .formation_lineage import ordered_anchors
        if ordered_anchors(traversal.anchors.values()) != receipt.anchors:
            raise _Denied('incomplete_expression_anchors')

    def finish(self, gate, manifest, traversal, requirement):
        receipt = self.bound(gate, manifest, requirement)
        if ordered_roots(traversal.roots.values()) != receipt.roots:
            raise _Denied("changed_cause_roots")
        from .formation_lineage import ordered_anchors
        if ordered_anchors(traversal.anchors.values()) != receipt.anchors:
            raise _Denied('changed_expression_anchors')
        purpose_roots(traversal, receipt.roots, requirement.purpose)
