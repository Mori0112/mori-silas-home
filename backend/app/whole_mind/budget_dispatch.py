"""Final immutable byte request -> reservation -> one-use handoff -> usage evidence.

Only trusted local composition can install this port. No production budget
activation, price calibration, Scene or Action implementation is provided.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import time
import uuid

from .budget import (BudgetCommand, BudgetError, BudgetOperationId, UNIT, canonical,
                     decode, digest, integer, issued, require, text, units)
from .budget_runtime import BudgetRuntime
from .budget_repository import BudgetRepository
from .identity import SubjectIdentityRepository
from .budget_restore import read_restore_boundary

# Maximum prior Home attempts examined by one foreground recovery operation.
# This is a lookup/work bound, not a spending allowance or a lifecycle state.
MAX_RETRY_HISTORY = 128


@dataclass(frozen=True)
class BudgetPolicy:
    configuration: str
    chain_cap: tuple[int, int, int]
    home_cap: tuple[int, int, int]
    background_cap: tuple[int, int, int]
    request_limit: int
    output_limit: int
    window_ms: int

    def __post_init__(self):
        text(self.configuration)
        for cap in (self.chain_cap, self.home_cap, self.background_cap):
            require(type(cap) is tuple, "Immutable policy caps required")
            units(list(cap))
        for value in (self.request_limit, self.output_limit, self.window_ms):
            require(integer(value) > 0, "Invalid policy bound")
        require(self.request_limit <= 1048576, "Unsupported request shape")


@dataclass(frozen=True)
class FrozenRequest:
    wire: bytes

    def __post_init__(self):
        require(type(self.wire) is bytes and len(self.wire) <= 1048576, "Immutable bounded request required")
        body = decode(self.wire.decode("utf-8"), 1048576)
        require(type(body) is dict and body.get("unit") == UNIT, "Unknown request measurement")

    @property
    def fingerprint(self):
        import hashlib
        return hashlib.sha256(self.wire).hexdigest()


@dataclass(frozen=True)
class UsageEvidence:
    request_digest: str
    output: bytes
    usage: tuple[int, int, int]
    reference: str
    unit: str = UNIT


class ControlledFixedAdapter:
    """Protocol-faithful byte fixture, not a real model/token/money guarantee.

    Output bound is known and enforced BEFORE handoff; no after-the-fact clipping.
    dispatch consumes the same bytes measured by the Budget Runtime.
    """
    capability = "controlled-provider-v1"

    def __init__(self, reply=None, tools=()):
        self.output = canonical(reply if reply is not None else [
            {"role": "silas", "type": "text", "content": "我在。", "metadata": {}}
        ]).encode("utf-8")
        self.tools = canonical(list(tools))
        self.calls = 0

    def prepare(self, context, kind, policy):
        require(len(self.output) <= policy.output_limit, "Adapter cannot enforce requested output ceiling")
        messages = [{"id": m.id, "version": m.version, "role": m.role, "type": m.type,
                     "content": m.content, "metadata": m.metadata} for m in context]
        return FrozenRequest(canonical({"messages": messages, "kind": kind,
            "tools": decode(self.tools), "output_limit": policy.output_limit,
            "configuration": policy.configuration, "capability": self.capability, "unit": UNIT}).encode("utf-8"))

    def validate(self, request, policy):
        require(type(request) is FrozenRequest, "Wrong prepared request")
        body = decode(request.wire.decode("utf-8"), 1048576)
        require(body["output_limit"] == policy.output_limit and body["configuration"] == policy.configuration
                and body["capability"] == self.capability and body["tools"] == decode(self.tools), "Changed prepared request")
        require(len(self.output) <= body["output_limit"], "Output contract changed before dispatch")

    def dispatch(self, request):
        body = decode(request.wire.decode("utf-8"), 1048576)
        require(len(self.output) <= body["output_limit"], "Output cannot fit before dispatch")
        self.calls += 1
        return UsageEvidence(request.fingerprint, self.output, (1, len(request.wire), len(self.output)),
                             "controlled-response:" + request.fingerprint)


class _ExactAuthority:
    enabled = True

    def __init__(self, command, guard):
        self.command, self.guard = command, guard

    def resolve(self, operation):
        return self.command if operation == self.command.operation and self.guard() else None


@dataclass(frozen=True)
class BudgetExecution:
    """Trusted adapter binding, not an HTTP work/role authorization envelope."""
    namespace: uuid.UUID
    subject: object
    work: str
    issuer: str
    attempt: str
    kind: str
    guard: object
    background: bool = False
    prior_home_attempts: int = 0
    accepting_guard: object = None
    request_scope: object = None
    prior_scene_attempts: tuple[str, ...] = ()
    request_validator: object = None
    parent_chain: object = None
    context_phase: str | None = None


class BudgetComposition:
    """An injected, per-capability startup composition for controlled acceptance.

    deployment_check(path) is a trusted deployment assertion of same-store
    continuity, not a caller field. Official restores leave an independently
    checked deployment receipt, overriding same-store claims. Arbitrary filesystem
    rollback with a removed receipt cannot be detected from SQLite alone. No
    production composition/environment switch installs this authority.
    """
    def __init__(self, policy, adapter, deployment_check, *, enabled=False, clock=None):
        require(adapter.capability in ("controlled-provider-v1", "controlled-subjective-v1", "controlled-action-v1", "controlled-memory-v1", "controlled-formation-v1", "controlled-recall-v1", "controlled-context-v1"), "Unsupported dispatch/retry contract")
        self.policy, self.adapter = policy, adapter
        self.deployment_check, self.enabled = deployment_check, enabled
        self.clock = clock or (lambda: time.time_ns() // 1000000)
        self.epoch = None
        self.path = None

    def startup(self, connection):
        require(self.enabled is True and self.epoch is None, "Disabled/already started budget composition")
        path = Path(connection.execute("PRAGMA database_list").fetchone()[2]).resolve()
        require(self.deployment_check(path) is True, "Deployment continuity was not admitted")
        boundary = read_restore_boundary(path)
        subject = SubjectIdentityRepository(connection).resolve_silas().id
        command = BudgetCommand(BudgetOperationId(uuid.uuid4()), subject, "start", canonical({
            "continuity": "restored" if boundary else "same_store", "backup": boundary,
            "configuration": self.policy.configuration, "window_ms": self.policy.window_ms}),
            "trusted-local-deployment-v1")
        authority = _ExactAuthority(command, lambda: self.enabled is True and self.deployment_check(path) is True)
        result = BudgetRuntime(connection, authority).execute(command.operation)
        self.epoch, self.path = result.value["epoch"], path

    def bind(self, connection, *, execution_guard=lambda: False):
        require(self.enabled is True and self.epoch is not None, "Budget runtime not admitted at startup")
        path = Path(connection.execute("PRAGMA database_list").fetchone()[2]).resolve()
        require(path == self.path, "Foreign budget datastore")
        return MeteredDispatcher(connection, self, execution_guard)


class MeteredDispatcher:
    def __init__(self, connection, composition, execution_guard):
        self.connection, self.composition = connection, composition
        self.execution_guard = execution_guard

    def generate(self, context, turn):
        subject = SubjectIdentityRepository(self.connection).resolve_silas().id
        def pending():
            row = self.connection.execute("SELECT status,attempt_no,session_id FROM turns WHERE id=?", (turn.id,)).fetchone()
            return (self.composition.enabled is True and self.execution_guard() and row is not None
                    and tuple(row) == ("pending", turn.attempt_no, turn.session_id))

        binding = BudgetExecution(uuid.UUID(turn.id), subject, "home-turn:" + turn.id, "home-turn-v1",
            str(turn.attempt_no), turn.kind, pending, prior_home_attempts=turn.attempt_no - 1)
        return self.dispatch(context, binding)

    def dispatch(self, context, binding, *, on_admitted=None):
        c, p = self.composition, self.composition.policy
        require(c.enabled is True and type(binding) is BudgetExecution, "Budget dispatch disabled/unbound")
        if c.adapter.capability in ("controlled-subjective-v1", "controlled-action-v1", "controlled-memory-v1", "controlled-formation-v1", "controlled-recall-v1", "controlled-context-v1"):
            require(binding.accepting_guard is not None and binding.request_scope is not None
                    and (binding.issuer == "home-turn-v1" or (c.adapter.capability == 'controlled-memory-v1'
                        and binding.issuer == 'controlled-scene-v1' and callable(binding.parent_chain))
                        or (c.adapter.capability == 'controlled-formation-v1' and binding.issuer == 'controlled-scene-v1'
                            and ((binding.kind == 'formation_review' and binding.work.startswith('formation-review:'))
                                 or (binding.kind=='memory_continuation' and callable(binding.parent_chain))))
                        or (c.adapter.capability=='controlled-recall-v1' and binding.issuer=='controlled-scene-v1'
                            and binding.kind=='controlled_nonchat' and binding.work.startswith('active-recall:'))),
                    "Subjective output requires Scene composition")
        require(binding.parent_chain is None or (c.adapter.capability in ('controlled-memory-v1','controlled-formation-v1')
                and binding.issuer=='controlled-scene-v1' and callable(binding.parent_chain)), 'Unapproved budget parent binding')
        subject = SubjectIdentityRepository(self.connection).resolve_silas().id
        require(binding.subject == subject and type(binding.namespace) is uuid.UUID, "Foreign dispatch binding")
        if binding.context_phase is not None:
            require(c.adapter.capability == 'controlled-context-v1' and binding.issuer == 'home-turn-v1'
                    and binding.context_phase in ('g0','g1') and binding.attempt ==
                    'context:'+binding.context_phase+':'+str(binding.prior_home_attempts+1),
                    'Unissued Context dispatch phase')
        else:
            require(c.adapter.capability != 'controlled-context-v1', 'Missing Context dispatch phase')
        pending = binding.guard

        def execute(action, args, stage, guard=pending):
            # Stable operation identities make replay inspectable, but a replayed
            # handoff is never permission to dispatch again.
            op = BudgetOperationId(uuid.uuid5(binding.namespace, binding.attempt + ":budget:" + stage))
            command = BudgetCommand(op, subject, action, canonical(args), "home-turn-controlled-budget-v1")
            authority = _ExactAuthority(command, guard)
            scene_effect = action in ("admit", "reserve", "handoff") or (
                action == "cancel" and stage.startswith("cancel-prior:"))
            # Proved-unsent cleanup uses the existing accounting authority and
            # reservation CAS, not revoked authorship. Never cancels handed_off.
            if binding.accepting_guard is not None and scene_effect:
                def accepting():
                    allowed = binding.accepting_guard(action)
                    if allowed and action in ("reserve", "handoff") and binding.request_validator is not None:
                        binding.request_validator(request)
                    return allowed
                result = BudgetRepository(self.connection)._execute_composed(op, authority,
                    accepting)
                require(not result.value.get("gate_denied"), "Scene/dependency accepting gate denied")
                return result
            return BudgetRuntime(self.connection, authority).execute(op)

        def accounting_guard():
            return c.enabled is True and self.execution_guard()

        # An intervening Home attempt may fail before entering this dispatcher.
        # Probe the bounded canonical history by exact IDs, never a global scan.
        # Every cancellation still rechecks current Home authority and the old
        # reservation's version/state inside the existing owner transaction.
        prior_attempts = binding.prior_scene_attempts
        require(type(prior_attempts) is tuple and len(prior_attempts) <= MAX_RETRY_HISTORY,
                "Scene retry history work bound exceeded")
        if prior_attempts:
            require(binding.issuer == "controlled-scene-v1" and not binding.prior_home_attempts,
                    "Mixed retry authority")
            require(len(set(prior_attempts)) == len(prior_attempts) and binding.attempt not in prior_attempts,
                    "Duplicate/current prior attempt")
            for attempt in prior_attempts:
                text(attempt)
        if binding.prior_home_attempts:
            require(binding.issuer == "home-turn-v1" and integer(binding.prior_home_attempts) <= MAX_RETRY_HISTORY, "Retry history work bound exceeded")
            prior_attempts = tuple(str(n) for n in range(1,binding.prior_home_attempts + 1))
            if binding.context_phase is not None:
                # Closed two-phase lookup; the Home history bound remains 128.
                prior_attempts = tuple('context:'+phase+':'+n for n in prior_attempts for phase in ('g0','g1'))
        if prior_attempts:
            require(pending(), "Retry recovery authority lost")
            chain_id = issued("chain", [subject.to_database(), binding.issuer, binding.work])
            repository = BudgetRepository(self.connection)
            for attempt in prior_attempts:
                prior_id = issued("reservation", [chain_id, str(attempt)])
                prior = repository.read(prior_id)
                if prior is None:
                    continue
                require(prior["kind"] == "reservation" and prior["subject"] == subject.to_database()
                        and prior["binding"]["chain"] == chain_id
                        and prior["binding"]["attempt"] == str(attempt), "Foreign retry reservation")
                require(prior["state"] in ("reserved", "handed_off", "unknown", "settled", "cancelled_unsent"),
                        "Unknown retry reservation state")
                if prior["state"] == "reserved":
                    execute("cancel", dict(reservation=prior["id"], expected_version=prior["version"],
                        reason="retry-proved-unsent"), "cancel-prior:" + str(attempt), pending)

        # Named-work authority uses the actual canonical Home turn, with retry
        # attempt excluded from the work key. New turns still share Home quotas.
        chain = execute("admit", dict(epoch=c.epoch, work=binding.work, issuer=binding.issuer,
            parent=binding.parent_chain() if binding.parent_chain else None,
            background=binding.background, capability=c.adapter.capability, cap=list(p.chain_cap)), "admit").value
        if on_admitted is not None:
            context = on_admitted(chain)
        request = c.adapter.prepare(context, binding.kind, p)
        require(type(request) is FrozenRequest, "Unknown prepared request type")
        if binding.request_scope is not None:
            body = decode(request.wire.decode("utf-8"),1048576)
            body["scene"] = binding.request_scope()
            request = FrozenRequest(canonical(body).encode("utf-8"))
        measured_wire = request.wire
        c.adapter.validate(request, p)
        reservation = execute("reserve", dict(epoch=c.epoch, chain=chain["id"], attempt=binding.attempt,
            payload=request.fingerprint, input=len(request.wire), output=p.output_limit, unit=UNIT,
            configuration=p.configuration, now_ms=integer(c.clock()), home_cap=list(p.home_cap),
            background_cap=list(p.background_cap), request_limit=p.request_limit), "reserve").value

        def handoff_guard():
            c.adapter.validate(request, p)
            require(request.wire == measured_wire, "Request changed after measurement")
            # Re-read cancellation/attempt authority within the accepting DB tx.
            return pending()

        try:
            handed = execute("handoff", dict(reservation=reservation["id"], expected_version=reservation["version"],
                epoch=c.epoch, payload=request.fingerprint), "handoff", handoff_guard)
            require(not handed.replayed, "Consumed dispatch permit cannot be replayed")
        except Exception:
            try:
                execute("cancel", dict(reservation=reservation["id"], expected_version=reservation["version"],
                    reason="failed-before-handoff"), "cancel-unsent", accounting_guard)
            except Exception:
                # Lost authority, competing handoff or unavailable DB is not
                # proof of cancellation. Retain the hold for authorized recovery.
                pass
            raise
        r = handed.value
        require(not self.connection.in_transaction, "External dispatch cannot hold a DB transaction")
        try:
            evidence = c.adapter.dispatch(request)
            require(type(evidence) is UsageEvidence and evidence.request_digest == request.fingerprint
                    and evidence.unit == UNIT, "Missing/mismatched usage evidence")
            units(list(evidence.usage)); text(evidence.reference)
            require(type(evidence.output) is bytes, "Unknown response encoding")
            # This fixture's byte contract covers the exact response; unknown
            # provider usage never falls back to measured response length.
            require(tuple(evidence.usage) == (1, len(request.wire), len(evidence.output)), "Conflicting byte evidence")
        except Exception:
            execute("unknown", dict(reservation=r["id"], expected_version=r["version"], reason="unverified-consumption",
                floor=[0, 0, 0], evidence="dispatch-interruption"), "unknown", accounting_guard)
            raise
        execute("settle", dict(reservation=r["id"], expected_version=r["version"], usage=list(evidence.usage),
            evidence=evidence.reference, unit=UNIT), "settle", accounting_guard)
        return decode(evidence.output.decode("utf-8"), 1048576)
