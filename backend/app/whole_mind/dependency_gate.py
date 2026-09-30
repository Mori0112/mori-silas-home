"""Final short-transaction structural gate, composed only with trusted owners.

There is no production owner/route/default activation. Snapshot decisions cannot
be submitted for acceptance. Each accepting call traverses pinned premises anew.
"""
from __future__ import annotations

import sqlite3
import time
import uuid
from contextlib import contextmanager
from dataclasses import replace
from types import MappingProxyType

from ..db.connection import immediate_transaction
from .dependency import (DependencyDecision, DependencyError, DependencyOwner, GateLimits,
                         InputManifest, OwnerHeader, OwnerPin, ROLE_IMPACT, ReplyExpressionPin, FORMATION_DEPENDENCY)
from .dependency_repository import DependencyRepository
from .raw_evidence import RawEvidenceError
from .raw_evidence_repository import RawEvidenceRepository
from .source_lineage import EvidenceUse, EvidenceVersionPin


class _Denied(DependencyError):
    pass


class _OperationRefused(_Denied):
    """This invocation ran out of resources; no dependency invalidity inferred."""


class _Traversal:
    def __init__(self, gate, subject, now):
        self.gate, self.subject, self.now = gate, subject, now
        self.nodes = self.edges = self.work = 0
        # Completed subtree height, not merely a visited bit. A shared subtree
        # revisited along a longer path still consumes the depth allowance.
        self.seen = {}
        self.stack = set()
        self.roots = {}
        self.anchors = {}
        self.synchronize = True
        self.historical = False

    def begin_phase(self, *, synchronize, historical=False):
        """Share counters across cause preflight/current use; never refill budget."""
        self.seen.clear()
        self.stack.clear()
        self.roots.clear()
        self.anchors.clear()
        self.synchronize, self.historical = synchronize, historical

    def spend(self, amount=1):
        self.work += amount
        if self.work > self.gate.limits.work:
            raise _OperationRefused("work_limit")

    def progress(self):
        # One work unit = at most 100 SQLite VM instructions, or a Python step.
        self.work += 1
        return int(self.work > self.gate.limits.work)

    def walk(self, item, depth):
        self.spend()
        if depth > self.gate.limits.depth:
            raise _OperationRefused("depth_limit")
        self.edges += 1
        if self.edges > self.gate.limits.edges:
            raise _OperationRefused("edge_limit")
        pin = item.pin
        key = (pin, item.role)
        if pin in self.stack:
            raise _Denied("cycle")
        if key in self.seen:
            height = self.seen[key]
            if depth + height > self.gate.limits.depth:
                raise _OperationRefused("depth_limit")
            return height
        self.nodes += 1
        if self.nodes > self.gate.limits.nodes:
            raise _OperationRefused("node_limit")
        if type(pin) is EvidenceVersionPin:
            # Existing A1/source-lineage readers are history-aware. Bound their
            # histories before invoking them; the VM budget also bounds SQL work.
            for table, column in (("mind_raw_evidence_validity_events", "evidence_id"),
                                  ("mind_evidence_source_lineage", "original_evidence_id")):
                rows = self.gate.connection.execute(
                    f"SELECT 1 FROM {table} WHERE {column}=? LIMIT ?",
                    (pin.evidence_id.to_database(), self.gate.limits.work + 1)).fetchall()
                self.spend(len(rows))
            # Read-only canonical binding BEFORE A1 synchronization can write.
            # Old pins remain historical pins, never silently repointed; they
            # still fail the exact current-version comparison after sync below.
            record = self.gate.evidence.get_by_id(pin.evidence_id)
            if record.subject_id != self.subject:
                raise _Denied("subject_mismatch")
            actual = EvidenceVersionPin.of(record)
            if (pin.validity_version > actual.validity_version
                    or pin.lineage_version > actual.lineage_version
                    or replace(pin, validity_version=actual.validity_version,
                               lineage_version=actual.lineage_version) != actual):
                raise _Denied("evidence_pin_unknown")
            # A1 appends an event before updating its head. A failing head or
            # direct-obligation trigger must not commit the preceding event.
            if self.synchronize:
                with self.gate._atomic("dependency_source_sync"):
                    decision = self.gate.evidence.check_current_use(pin.evidence_id, EvidenceUse(item.role, self.now))
                if not decision.allowed or EvidenceVersionPin.of(decision.record) != pin:
                    raise _Denied("evidence_pin_restricted")
            elif self.historical:
                event = self.gate.evidence.validity_events(pin.evidence_id)[pin.validity_version - 1]
                if event.to_use_eligibility.value != "eligible":
                    raise _Denied("historical_pin_was_not_eligible")
            prior = self.roots.setdefault(pin.evidence_id, pin)
            if prior != pin:
                raise _Denied("conflicting_root_versions")
            height = 0
        elif type(pin) is ReplyExpressionPin:
            from .formation_lineage import walk_expression
            try:
                height = walk_expression(self, item, depth)
            except DependencyError:
                raise
            except (ValueError, TypeError, KeyError) as error:
                raise _Denied('expression_unverifiable_or_restricted') from error
        else:
            if pin.subject != self.subject:
                raise _Denied("subject_mismatch")
            self.stack.add(pin)
            m = self.gate.repository.get(pin)
            self.gate.require_profile(m)
            if (m.profile == FORMATION_DEPENDENCY and m.interpretation == 'expression-only'
                    and item.role.value != 'causal_history'):
                raise _Denied('expression_result_cannot_upgrade_to_fact')
            if not self.historical:
                self.gate.require_header(m, current=True)
                if self.gate.repository.is_restricted(m):
                    raise _Denied("owner_version_requires_revalidation")
            height = 1 + max(self.walk(child, depth + 1) for child in m.inputs)
            self.stack.remove(pin)
        self.seen[key] = height
        return height


class DependencyGate:
    def __init__(self, connection: sqlite3.Connection, *,
                 owners: dict[str, DependencyOwner] | None = None, limits: GateLimits | None = None,
                 cause_gate=None, formation=False, reply_authority=None):
        self.connection = connection
        self.owners = MappingProxyType(dict(owners or {}))
        self.limits = limits or GateLimits()
        self.repository = DependencyRepository(connection)
        self.evidence = RawEvidenceRepository(connection)
        # Trusted server composition only. A declaring owner fails closed if
        # this port is absent; ordinary operations need no cause receipt.
        self.cause_gate = cause_gate
        self.formation = formation is True
        self.reply_authority = reply_authority

    def require_profile(self, manifest):
        if manifest.profile == FORMATION_DEPENDENCY and not self.formation:
            raise _Denied('formation_profile_not_installed')

    def owner(self, pin):
        owner = self.owners.get(pin.owner)
        if owner is None or owner.contract != pin.contract or owner.enabled is not True:
            raise _Denied("unknown_disabled_owner_or_contract")
        return owner

    def require_header(self, m, *, current):
        self.require_profile(m)
        h = self.owner(m.target).read(self.connection, m.target)
        if (type(h) is not OwnerHeader or h.pin != m.target or h.manifest_digest != m.digest
                or type(h.current) is not bool or (current and not h.current)):
            raise _Denied("owner_version_or_manifest_mismatch")

    @contextmanager
    def _budget(self, traversal):
        # This connection must be dedicated to the short dependency operation;
        # no pre-existing progress handler or outer transaction is supported.
        self.connection.set_progress_handler(traversal.progress, 100)
        try:
            yield
        finally:
            self.connection.set_progress_handler(None, 0)

    @contextmanager
    def _atomic(self, name):
        """Rollback an entire owner unit on execution error, not normal denial.

        An interrupt can auto-rollback SQLite's whole transaction. Never invent
        a replacement transaction or keep accepting after that event. Cleanup
        itself must not be interrupted by an already exhausted work budget.
        """
        self.connection.execute("SAVEPOINT " + name)
        try:
            yield
            self.connection.execute("RELEASE " + name)
        except Exception:
            self.connection.set_progress_handler(None, 0)
            if self.connection.in_transaction:
                self.connection.execute("ROLLBACK TO " + name)
                self.connection.execute("RELEASE " + name)
            raise

    def _inputs(self, m, now, traversal=None):
        """Return a denial's edge ordinal only when it warrants restriction.

        Resource exhaustion / SQL execution failure denies this operation, not
        the premise's validity. Confirmed A1 changes still commit their own
        complete restrictions, even if a later edge cannot be checked.
        """
        self.require_profile(m)
        traversal = traversal or _Traversal(self, m.target.subject, now)
        traversal.stack.add(m.target)
        for n, item in enumerate(m.inputs):
            try:
                with self._budget(traversal):
                    traversal.walk(item, 1)
            except (DependencyError, RawEvidenceError, sqlite3.DatabaseError) as error:
                # Expected denials commit any A1 validity synchronization. SQL
                # interruption may abort the transaction; never resume acceptance.
                reason = str(error) if isinstance(error, _Denied) else "corrupt_or_unverifiable_dependency"
                ordinal = None if isinstance(error, (_OperationRefused, sqlite3.DatabaseError)) else n
                return DependencyDecision(False, reason, (ROLE_IMPACT[item.role],),
                                          revalidation="undetermined" if ordinal is None else "required"), ordinal
        return DependencyDecision(True, "checked", revalidation="not_required"), None

    def _require_standalone(self):
        if self.connection.in_transaction:
            raise DependencyError("Final gate owns BEGIN IMMEDIATE; cached/outer transaction forbidden.")

    def capture_and_commit(self, owner_name: str, operation: uuid.UUID) -> DependencyDecision:
        self._require_standalone()
        return self._capture(owner_name, operation)

    def _capture_in_transaction(self, owner_name, operation):
        """Trusted coordinator only; caller owns normal-denial commit/rollback."""
        if not self.connection.in_transaction:
            raise DependencyError("Accepting transaction required")
        return self._capture(owner_name, operation, preflight=True)

    def _capture(self, owner_name: str, operation: uuid.UUID, *, preflight=False) -> DependencyDecision:
        """Resolve the owner's exact approved capture, compare head, gate, commit.

        Caller cannot supply or edit a manifest, authorize itself, or choose a
        replacement. Domain decision/new content stays within owner.commit.
        """
        if type(operation) is not uuid.UUID:
            raise TypeError("Typed operation id required.")
        owner = self.owners.get(owner_name)
        if owner is None or owner.enabled is not True:
            return DependencyDecision(False, "capability_blocked")
        with immediate_transaction(self.connection):
            m = owner.capture(self.connection, operation)
            if (type(m) is not InputManifest or m.operation != operation or m.target.owner != owner_name
                    or m.target.contract != owner.contract or owner.enabled is not True):
                return DependencyDecision(False, "capture_not_authorized")
            now = int(time.time() * 1000)
            traversal = _Traversal(self, m.target.subject, now)
            try:
                exists = self.connection.execute("SELECT 1 FROM mind_dependency_manifests WHERE operation_id=?",
                                                 (str(operation),)).fetchone()
                if exists:
                    if self.repository.by_operation(str(operation)) != m:
                        raise _Denied("operation_conflict")
                    self.require_header(m, current=False)
                    return DependencyDecision(True, "historical_commit_replay_not_use_authority")
                if m.previous:
                    old = self.repository.get(m.previous)
                    self.repository.validate_disposition(old, m)
                    self.require_header(old, current=True)
                elif owner.read(self.connection, m.target) is not None:
                    raise _Denied("target_already_exists")
                # Check excluded pins exist as history, without demanding their
                # current eligibility or reintroducing them into the new graph.
                for item in m.excluded:
                    with self._budget(traversal):
                        traversal.spend()
                        if type(item.pin) is OwnerPin:
                            if item.pin.subject != m.target.subject:
                                raise _Denied("subject_mismatch")
                            self.require_header(self.repository.get(item.pin), current=False)
                        elif type(item.pin) is ReplyExpressionPin:
                            from .reply_source import ReplySourceRepository
                            if item.pin.subject != m.target.subject:
                                raise _Denied('subject_mismatch')
                            ReplySourceRepository(self.connection).read(str(item.pin.identity),item.pin.subject)
                        else:
                            record = self.evidence.get_by_id(item.pin.evidence_id)
                            actual = EvidenceVersionPin.of(record)
                            if (record.subject_id != m.target.subject or item.pin.validity_version > actual.validity_version
                                    or item.pin.lineage_version > actual.lineage_version
                                    or replace(item.pin, validity_version=actual.validity_version,
                                               lineage_version=actual.lineage_version) != actual):
                                raise _Denied("excluded_pin_unknown")
                if preflight:
                    traversal.begin_phase(synchronize=False)
                    decision, _ = self._inputs(m, now, traversal)
                    if not decision.allowed:
                        return decision
                    traversal.begin_phase(synchronize=True)
                decision, _ = self._inputs(m, now, traversal)
                if not decision.allowed:
                    return decision
                # Roll back only owner acceptance if its compare-and-commit or
                # readback fails; don't erase previously synchronized restrictions.
                with self._budget(traversal), self._atomic("dependency_accept"):
                    traversal.spend()
                    self.repository.append(m, now)
                    owner.commit(self.connection, m)
                    self.require_header(m, current=True)
                return DependencyDecision(True, "owner_version_committed", revalidation="not_required")
            except (DependencyError, RawEvidenceError, sqlite3.DatabaseError):
                return DependencyDecision(False, "capture_conflict_or_corruption")

    def check(self, operation: uuid.UUID, pin: OwnerPin) -> DependencyDecision:
        return self._use(operation, pin, accept=False)

    def use(self, operation: uuid.UUID, pin: OwnerPin) -> DependencyDecision:
        """Final authority boundary: recheck, then invoke this owner in SAME txn."""
        return self._use(operation, pin, accept=True)

    def _use(self, operation, pin, *, accept):
        self._require_standalone()
        if type(operation) is not uuid.UUID or type(pin) is not OwnerPin:
            raise TypeError("Typed use operation and target pin required.")
        try:
            owner = self.owner(pin)
            if owner.permits_use(operation, pin) is not True:
                raise _Denied("use_not_authorized")
        except DependencyError as error:
            return DependencyDecision(False, str(error))
        with immediate_transaction(self.connection):
            return self._use_in_transaction(operation, pin, accept=accept)

    def _use_in_transaction(self, operation, pin, *, accept=False, preflight=False):
        """Internal owner composition on the final accepting connection.

        No transaction is opened, no prior allowed result is consumed. The
        accepting owner must commit normal denials to retain source restrictions.
        """
        if not self.connection.in_transaction:
            raise DependencyError("Accepting write transaction required")
        if type(operation) is not uuid.UUID or type(pin) is not OwnerPin:
            raise TypeError("Typed operation and pin required")
        try:
            owner = self.owner(pin)
            if owner.permits_use(operation, pin) is not True:
                raise _Denied("use_not_authorized")
        except DependencyError as error:
            return DependencyDecision(False, str(error))
        try:
            m = self.repository.get(pin)
            self.require_header(m, current=True)
            if self.repository.is_restricted(m):
                return DependencyDecision(False, "owner_version_requires_revalidation",
                                          self.repository.restricted_impacts(m))
            traversal = _Traversal(self, m.target.subject, int(time.time() * 1000))
            if preflight:
                # A composed Scene validates the entire input scope before any
                # source synchronization. Both phases share engineering limits.
                traversal.begin_phase(synchronize=False)
                decision, _ = self._inputs(m, traversal.now, traversal)
                if not decision.allowed:
                    return decision
                traversal.begin_phase(synchronize=True)
            resolve_cause = getattr(owner, "cause_requirement", None)
            requirement = resolve_cause(operation, pin) if resolve_cause is not None else None
            if requirement is not None:
                if self.cause_gate is None:
                    raise _Denied("required_cause_gate_missing")
                with self._budget(traversal):
                    self.cause_gate.prepare(self, m, traversal, requirement)
                traversal.begin_phase(synchronize=True)
            decision, ordinal = self._inputs(m, traversal.now, traversal)
            if not decision.allowed:
                if ordinal is not None and self.connection.in_transaction:
                    self.repository.restrict(m, ordinal, "gate:" + decision.reason, int(time.time() * 1000))
                return decision
            if requirement is not None:
                with self._budget(traversal):
                    self.cause_gate.finish(self, m, traversal, requirement)
            if accept:
                with self._budget(traversal), self._atomic("dependency_use"):
                    traversal.spend()
                    owner.use(self.connection, operation, pin)
                    self.require_header(m, current=True)
            return decision
        except (DependencyError, RawEvidenceError, sqlite3.DatabaseError) as error:
            return DependencyDecision(False, str(error) if type(error) is _Denied else "corrupt_or_unverifiable_target")
