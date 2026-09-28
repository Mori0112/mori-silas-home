"""Bounded typed delivery ingress, not a daemon or Scene authorship substitute."""
from dataclasses import dataclass
import time
import uuid
import logging

from ..db.connection import immediate_transaction
from .action import (CAPABILITY, DECISION, OUTPUT, CONTRACT, PAGE, MAX_WIRE, MAX_EVIDENCE,
                     ActionId, DeliveryPermit, ActionGateSnapshot, identity)
from .action_repository import ActionRepository, IntentRepository, owner_pin
from .action import IntentId
from .action_scope import CapabilityScopeRepository
from .budget import BudgetCommand, BudgetOperationId, BudgetError, UNIT, issued, units
from .budget_dispatch import ControlledFixedAdapter, FrozenRequest, _ExactAuthority
from .budget_repository import BudgetRepository
from .cause_admission import CauseReceiptGate
from .cause_receipt import CauseReceiptId, CauseUseRequirement
from .decision_scope import DecisionScopeRepository
from .dependency import OwnerHeader
from .dependency_gate import DependencyGate
from .identity import SubjectIdentityRepository, SubjectId, CANONICAL_SILAS_SUBJECT_ID
from .scene import SceneId, SceneError, canonical, decode, digest, require
from .scene_repository import SceneRepository
from .source_lineage import EvidenceUsePurpose
from .subjective_commit import DecisionRepository, DecisionId


class ControlledActionAdapter(ControlledFixedAdapter):
    capability = CAPABILITY

    def __init__(self, output):
        super().__init__(output)


class _DeliveryItemUnavailable(SceneError):
    """Only an item-local refusal before this invocation acquires a holder."""


@dataclass(frozen=True)
class DeliveryEvidence:
    """An installed transport verifies the receipt; constructing this grants nothing."""
    request: bytes
    response: bytes
    usage: tuple[int, int, int] | None
    signature: str


@dataclass(frozen=True)
class BoundaryCommand:
    subject: SubjectId
    action: ActionId
    reason: str
    operation: str = "cancel_action"


class ActionComposition:
    def __init__(self, provider, authorize, *, enabled=False, clock=None, phase_hook=None, gate=None):
        self.provider, self.authorize, self.enabled = provider, authorize, enabled
        self.clock = clock or (lambda: time.time_ns()//1000000)
        self.phase_hook = phase_hook or (lambda phase: None)
        self.gate = gate or ActionGateSnapshot()

    def permits(self, subject, action, operation):
        return self.enabled is True and operation in self.gate.operations and self.authorize(subject,action,operation) is True

    def validate_binding(self, budget):
        require(self.enabled is True and callable(self.authorize) and budget.enabled is True
                and budget.adapter.capability == CAPABILITY, "Controlled Action composition disabled")
        require(self.provider.contract == "independent-controlled-inbox-v1"
                and type(self.provider.identity) is str and len(self.provider.identity) <= 128,
                "Unsupported external contract")

    def bind(self, connection, budget, ingress):
        self.validate_binding(budget)
        return DeliveryRuntime(connection, self, budget, ingress)


class _DeliveryLinkedOwner:
    enabled = True

    def __init__(self, runtime, action, permit, operation, owner):
        self.r, self.a, self.p, self.op, self.owner = runtime, action, permit, operation, owner
        self.contract = CONTRACT if owner == "action" else "controlled-intent-v1"

    def read(self, connection, pin):
        v = (ActionRepository(connection).read(ActionId(pin.identity)) if self.owner == "action"
             else IntentRepository(connection).read(IntentId(pin.identity)))
        return OwnerHeader(owner_pin(v,self.owner),v["manifest"],True)

    def permits_use(self, operation, pin):
        return operation == self.op and str(pin.identity) == self.a["id"] and self.r.eligible(self.a,self.p)


class _DeliveryDecisionOwner:
    contract = DECISION
    enabled = True

    def __init__(self, runtime, action, permit, operation):
        self.r, self.a, self.p, self.op = runtime, action, permit, operation
        self.commit = runtime.source(action)

    def read(self, connection, pin):
        d = DecisionRepository(connection).read(DecisionId(pin.identity))
        return OwnerHeader(DecisionRepository.pin(d), d["manifest"], True)

    def permits_use(self, operation, pin):
        return operation == self.op and str(pin.identity) == self.a["decision"] and self.r.eligible(self.a, self.p)

    def cause_requirement(self, operation, pin):
        return CauseUseRequirement(CauseReceiptId.parse(self.commit["cause"]), self.commit["cause_version"], EvidenceUsePurpose.DECISION_REASON)


class DeliveryRuntime:
    def __init__(self, connection, composition, budget, ingress):
        self.connection, self.c, self.b, self.ingress = connection, composition, budget, ingress
        self.repo = ActionRepository(connection)
        self.subject = CANONICAL_SILAS_SUBJECT_ID

    def access(self, operation, action=None, *, spending=False):
        # Trusted composition, not JSON role/independent/authorized claims.
        require(self.c.enabled is True and self.b.enabled is True and self.ingress(self.connection) is True,
                "Current delivery deployment permission missing")
        self.c.validate_binding(self.b)
        require(SubjectIdentityRepository(self.connection).resolve_silas().id == self.subject, "Unknown runtime Subject")
        require(operation in self.c.gate.operations, "Exact operation permission missing")
        control = BudgetRepository(self.connection).read("control")
        require(control is not None and control["epoch"] == self.b.epoch, "Stale delivery deployment epoch")
        if spending:
            require(not control["quarantined"], "Restored ledger quarantines dispatch and costed query")
        if action is not None:
            require(type(action) is ActionId, "Typed Action required")
            a = self.repo.read(action)
            require(a["subject"] == self.subject.to_database() and (not spending or a["configuration"] == self.b.policy.configuration)
                    and a["provider"] == self.c.provider.identity and a["provider_contract"] == self.c.provider.contract,
                    "Foreign Action deployment/transport")
            if spending:
                require(a["target"] in self.c.gate.targets and a["gate_generation"] == self.c.gate.generation, "Stale/revoked delivery scope")
            if not self.c.permits(self.subject, action, operation):
                # A missing global grant is not a skippable item denial.
                self.access(operation, spending=spending)
                raise _DeliveryItemUnavailable("operation_refused")
            return a
        require(self.c.permits(self.subject, None, operation), "Exact operation permission missing")

    def source(self, action):
        commit = DecisionRepository(self.connection).commit_for_scene(SceneId(uuid.UUID(action["scene"])))
        require(commit is not None and commit["id"] == action["commit"], "Source acceptance missing")
        return commit

    def check(self, action, permit, *, now=None):
        require(type(permit) is DeliveryPermit and permit.action.encode() == action["id"]
                and permit.subject == self.subject, "Foreign delivery permit")
        s = self.repo.state(permit.action)
        now = self.c.clock() if now is None else now
        require(s is not None and (s["worker"], s["epoch"], s["fence"]) == (permit.worker, permit.epoch, permit.fence)
                and s["updated"] <= now < s["deadline"] and permit.epoch == self.b.epoch, "Stale delivery holder")
        return s

    def eligible(self, action, permit):
        s = self.check(action, permit)
        commit = self.source(action)
        scene = SceneRepository(self.connection).read(SceneId(uuid.UUID(action["scene"])))
        # Normal completion is not revocation. Explicit Home cancellation remains a veto.
        home = self.connection.execute("SELECT status FROM turns WHERE id=?", (scene["home_turn"],)).fetchone()
        return (not s["cancelled"] and not s["conflict"] and home is not None and home[0] != "cancelled"
                and CapabilityScopeRepository(self.connection).permits(action)
                and DecisionScopeRepository(self.connection).current(self.subject, scene["home_turn"], commit["scope_pins"]))

    def gate(self, action, permit, *, mode="dispatch"):
        require(self.connection.in_transaction, "Delivery gate requires final accepting transaction")
        op = uuid.uuid5(uuid.UUID(action["id"]), "delivery-use")
        if mode == "query":
            # Independent current read/query authority may inspect historical,
            # cancelled or stale obligations. It cannot execute the old Intent.
            self.access("query",permit.action,spending=True)
            self.check(action,permit)
            self.source(action)
            return True
        owner = _DeliveryDecisionOwner(self, action, permit, op)
        d = DecisionRepository(self.connection).read(DecisionId(uuid.UUID(action["decision"])))
        owners = {"decision":owner, "intent":_DeliveryLinkedOwner(self,action,permit,op,"intent"),
                  "action":_DeliveryLinkedOwner(self,action,permit,op,"action")}
        gate = DependencyGate(self.connection, owners=owners, cause_gate=CauseReceiptGate())
        result = gate._use_in_transaction(
            op, DecisionRepository.pin(d), preflight=True)
        require(self.connection.in_transaction, "SQLite aborted delivery acceptance")
        if not result.allowed:
            return False
        result = gate._use_in_transaction(op, owner_pin(action,"action"),preflight=True)
        require(self.connection.in_transaction,"SQLite aborted delivery acceptance")
        return result.allowed

    def budget(self, action, operation, args, key):
        require(self.connection.in_transaction, "Atomic delivery/accounting transaction required")
        command = BudgetCommand(BudgetOperationId(uuid.uuid5(uuid.UUID(action["id"]), key)), self.subject,
            operation, canonical(args), "controlled-action-accounting-v1")
        authority = _ExactAuthority(command, lambda:self.c.enabled is True and self.ingress(self.connection))
        return BudgetRepository(self.connection)._execute_in_transaction(command.operation, authority)

    def claim(self, action, mode):
        self.access(mode, action, spending=True)
        with immediate_transaction(self.connection):
            self.access(mode, action, spending=True)
            previous = self.repo.state(action)
            now = self.c.clock()
            require(previous is not None and now >= previous["updated"] and self.b.epoch >= previous["epoch"],
                    "Invalid delivery claim history/clock")
            if previous["worker"] is not None and self.b.epoch == previous["epoch"] and now < previous["deadline"]:
                raise _DeliveryItemUnavailable("Delivery already held")
            state = self.repo.append(action, "claim", dict(worker=str(uuid.uuid4()), epoch=self.b.epoch), now)
            return DeliveryPermit(action, self.subject, state["worker"], state["epoch"], state["fence"])

    def cleanup_pending(self, action, permit):
        """Proof from canonical Budget state, not process/timeout inference."""
        with immediate_transaction(self.connection):
            self.access("accounting", permit.action)
            s = self.check(action, permit)
            if s["reservation"] is None:
                return
            r = BudgetRepository(self.connection).read(s["reservation"])
            require(r is not None and r["binding"]["chain"] == action["chain"], "Missing pending accounting")
            if r["state"] == "reserved":
                self.budget(action, "cancel", dict(reservation=r["id"], expected_version=r["version"], reason="proved-unsent-worker-recovery"), r["id"]+":cancel")
                kind = "release_unsent"
            else:
                if r["state"] == "handed_off":
                    self.budget(action, "unknown", dict(reservation=r["id"], expected_version=r["version"],
                        reason="interrupted-delivery", floor=[0,0,0], evidence="durable-handoff"), r["id"]+":unknown")
                require(r["state"] in ("handed_off", "unknown", "settled"), "Unexpected pending Budget state")
                kind = "retain_unknown"
            self.repo.append(permit.action, kind, dict(reservation=r["id"]), self.c.clock())

    def reserve(self, action, permit, mode, retry):
        p = self.b.policy
        require(type(retry) is bool and (mode=="dispatch" or not retry),"Invalid retry declaration")
        with immediate_transaction(self.connection):
            self.access(mode, permit.action, spending=True)
            s = self.check(action, permit)
            if mode == "dispatch":
                require(s["delivery"] == "prepared" or (retry is True and self.c.provider.idempotent is True
                        and s["delivery"] in ("unknown", "accepted", "effect")), "No blind Action retry")
                if retry:
                    self.access("retry", permit.action, spending=True)
            else:
                require(mode == "query" and self.c.provider.queryable is True, "Reconciliation query unsupported")
            allowed = self.gate(action, permit, mode=mode)
            if not allowed:
                return None
            wire = dict(contract=CONTRACT, mode=mode, provider=action["provider"], action=action["id"],
                operation=action["operation"], target=action["target"], content=action["content"],
                configuration=action["configuration"], unit=UNIT, output_limit=p.output_limit,
                call=identity(action["scene"], "dispatch:"+str(s["attempt"]+1)),retry=retry)
            frozen = FrozenRequest(canonical(wire).encode())
            require(len(frozen.wire) <= MAX_WIRE, "Aggregate Action request exceeds bound")
            self.c.provider.validate(frozen)
            attempt = "action:"+action["id"]+":"+str(s["attempt"]+1)
            result = self.budget(action, "reserve", dict(epoch=self.b.epoch, chain=action["chain"], attempt=attempt,
                payload=frozen.fingerprint, input=len(frozen.wire), output=p.output_limit, unit=UNIT,
                configuration=p.configuration, now_ms=self.b.clock(), home_cap=list(p.home_cap),
                background_cap=list(p.background_cap), request_limit=p.request_limit), attempt+":reserve")
            require(not result.replayed, "Attempt already reserved")
            self.repo.append(permit.action, "reserve", dict(reservation=result.value["id"], request=wire, mode=mode), self.c.clock())
            return result.value, frozen

    def handoff(self, action, permit, reservation, request):
        with immediate_transaction(self.connection):
            body = decode(request.wire.decode(), MAX_WIRE)
            self.access(body["mode"], permit.action, spending=True)
            s = self.check(action, permit)
            require(s["reservation"] == reservation["id"] and s["request"] == body, "Changed final payload")
            if body["retry"]:
                self.access("retry",permit.action,spending=True)
                require(self.c.provider.idempotent is True,"Current transport cannot safely retry")
            if body["mode"]=="query":
                require(self.c.provider.queryable is True,"Current query contract unavailable")
            self.c.provider.validate(request)
            if not self.gate(action, permit, mode=body["mode"]):
                return False
            # Linearization time is after the recursive gate, not its earlier
            # allowed snapshot. Use this same checked instant in owner history.
            accepted_at = self.c.clock()
            self.check(action, permit, now=accepted_at)
            handed = self.budget(action, "handoff", dict(reservation=reservation["id"], expected_version=reservation["version"],
                epoch=self.b.epoch, payload=request.fingerprint), reservation["id"]+":handoff")
            require(not handed.replayed, "Consumed delivery permit")
            self.repo.append(permit.action, "handoff", dict(reservation=reservation["id"]), accepted_at)
            self.c.phase_hook("t3_inside")
        self.c.phase_hook("t3_committed")
        return True

    def accept_evidence(self, action_id, reservation_id, evidence):
        # May be late, after lease/Scene loss. This authority cannot create Action or dispatch.
        self.access("evidence", action_id)
        require(type(evidence) is DeliveryEvidence and self.c.provider.verify(evidence) is True, "Untrusted external evidence")
        if evidence.usage is not None:
            units(list(evidence.usage))
            require(evidence.usage == (1, len(evidence.request), len(evidence.response)), "Conflicting controlled byte usage")
        request = FrozenRequest(evidence.request)
        body = decode(evidence.request.decode(), MAX_WIRE)
        result = decode(evidence.response.decode(), MAX_EVIDENCE)
        require(set(result) == {"provider", "call", "action", "accepted", "effect", "delivered", "terminal_absent"}
                and result["provider"] == self.c.provider.identity and result["action"] == action_id.encode()
                and result["call"] == body["call"] and body["action"] == action_id.encode(), "Foreign provider evidence")
        require(all(type(result[k]) is bool for k in ("accepted", "effect", "delivered", "terminal_absent"))
                and (not result["delivered"] or result["effect"]) and (not result["effect"] or result["accepted"])
                and not(result["terminal_absent"] and result["effect"]), "Contradictory external facts")
        fact = next((name for name in ("delivered", "effect", "terminal_absent", "accepted") if result[name]), "unknown")
        value = dict(contract="controlled-inbox-observation-v1", id=str(uuid.uuid5(uuid.UUID(action_id.encode()), reservation_id)),
            action=action_id.encode(), reservation=reservation_id, provider=result["provider"], payload=request.fingerprint,
            fact=fact, evidence=result, usage=list(evidence.usage) if evidence.usage is not None else None)
        with immediate_transaction(self.connection):
            action = self.access("evidence", action_id)
            self.access("accounting", action_id)
            prior = self.repo.outcome(reservation_id)
            if prior:
                if (prior | {"usage":None}) != (value | {"usage":None}) or (prior["usage"] is not None and value["usage"] not in (None,prior["usage"])):
                    self.repo.append(action_id,"evidence_conflict",dict(reservation=reservation_id,evidence=value),self.c.clock())
                    return dict(conflict=True, original=prior["id"])
            r = BudgetRepository(self.connection).read(reservation_id)
            require(r is not None and r["binding"]["chain"] == action["chain"] and r["binding"]["payload"] == request.fingerprint,
                    "Evidence consumption scope mismatch")
            handoff = self.connection.execute("SELECT 1 FROM mind_outbox_events WHERE action_id=? "
                "AND json_extract(command_json,'$.kind')='handoff' AND json_extract(command_json,'$.args.reservation')=?",
                (action["id"], reservation_id)).fetchone()
            require(handoff is not None, "Evidence lacks exact durable handoff")
            if evidence.usage is not None:
                if r["state"] == "settled":
                    require(r["usage"] == list(evidence.usage), "Conflicting settled usage")
                else:
                    self.budget(action, "settle", dict(reservation=reservation_id, expected_version=r["version"], usage=list(evidence.usage),
                        evidence=digest(result), unit=UNIT), reservation_id+":settle")
            elif r["state"] == "handed_off":
                self.budget(action,"unknown",dict(reservation=r["id"],expected_version=r["version"],reason="usage-missing",
                    floor=[0,0,0],evidence="verified-partial-outcome"),r["id"]+":unknown")
            if prior:
                return prior
            result = self.repo.accept_outcome(action, value, self.c.clock())
            self.c.phase_hook("t4_inside")
            return result

    def run(self, action_id, *, mode, retry=False):
        action = self.access(mode, action_id, spending=True)
        permit = self.claim(action_id, mode)
        return self._run_claimed(action, permit, mode=mode, retry=retry)

    def _run_claimed(self, action, permit, *, mode, retry=False):
        action_id = permit.action
        handed = False
        reservation_id = None
        def report(reason, outcome=None):
            state = self.repo.state(action_id)
            actual_handoff = handed or (reservation_id is not None and self.connection.execute(
                "SELECT 1 FROM mind_outbox_events WHERE action_id=? AND json_extract(command_json,'$.kind')='handoff' "
                "AND json_extract(command_json,'$.args.reservation')=?",(action["id"],reservation_id)).fetchone() is not None)
            result = dict(action=action_id.encode(),outbox=action["outbox"],reservation=reservation_id,
                local_stage="handed_off" if actual_handoff else "not_handed_off", reason=reason,
                evidence_scope=state["delivery"],conflict=state["conflict"],outcome=outcome,
                continuation="reconcile_action" if state["delivery"] in ("unknown","accepted","effect") else
                    ("run_delivery_page" if state["delivery"]=="prepared" else None))
            logging.getLogger(__name__).info("controlled delivery action=%s stage=%s result=%s fact=%s continuation=%s",
                result["action"],result["local_stage"],reason,result["evidence_scope"],result["continuation"])
            return result
        try:
            self.cleanup_pending(action, permit)
            reserved = self.reserve(action, permit, mode, retry)
            if reserved is None:
                return report("policy_refused")
            r, request = reserved
            reservation_id = r["id"]
            self.c.phase_hook("reserved")
            if not self.handoff(action, permit, r, request):
                self.cleanup_pending(action, permit)
                return report("policy_refused")
            handed = True
            require(not self.connection.in_transaction, "External call cannot hold Home transaction")
            try:
                evidence = self.c.provider.invoke(request)
            except Exception:
                self.cleanup_pending(action,permit)
                return report("transport_uncertain")
            self.c.phase_hook("external_returned")
            try:
                outcome = self.accept_evidence(action_id, r["id"], evidence)
            except (SceneError, ValueError, TypeError, KeyError):
                self.cleanup_pending(action,permit)
                return report("evidence_unusable")
            self.c.phase_hook("t4_committed")
            return report("evidence_accepted",outcome)
        except (SceneError,BudgetError):
            if not handed:
                self.cleanup_pending(action,permit)
                return report("policy_or_resource_refused")
            raise
        finally:
            # A dead process leaves the claim to expire. Lost workers never release a successor.
            try:
                with immediate_transaction(self.connection):
                    self.access("accounting", action_id)
                    self.check(action, permit)
                    self.repo.append(action_id, "release", {}, self.c.clock())
            except SceneError:
                pass  # An expired/revoked worker cannot release its successor.

    def cancel(self, action_id, *, reason):
        with immediate_transaction(self.connection):
            action = self.access("boundary", action_id)
            state = self.repo.append(action_id, "cancel", dict(reason=reason), self.c.clock())
            scopes = CapabilityScopeRepository(self.connection)
            if action["operation"] == "announce_scope_restriction":
                scopes.append(action["subject"],action["id"],"notice_cancel",scope="notice")
            if state["reservation"] is not None:
                r = BudgetRepository(self.connection).read(state["reservation"])
                if r["state"] == "reserved":
                    self.access("accounting",action_id)
                    self.budget(action,"cancel",dict(reservation=r["id"],expected_version=r["version"],reason="cancel-proved-unsent"),r["id"]+":cancel")
                    state = self.repo.append(action_id,"release_unsent",dict(reservation=r["id"]),self.c.clock())
            sent = self.connection.execute("SELECT 1 FROM mind_outbox_events WHERE action_id=? "
                "AND json_extract(command_json,'$.kind')='handoff' AND json_extract(state_json,'$.request.mode')='dispatch' LIMIT 1",(action_id.encode(),)).fetchone()
            if sent is None and state["delivery"]=="prepared":
                state = self.repo.append(action_id,"cancel_unsent",{},self.c.clock())
                scopes.observe(action,dict(id="local-unsent:"+action["id"],fact="terminal_absent"))
            return state

    def accept_boundary_event(self, command):
        require(type(command) is BoundaryCommand and type(command.subject) is SubjectId
                and command.subject == self.subject and type(command.action) is ActionId, "Foreign boundary command")
        require(command.operation in ("cancel_action", "restrict_publish"), "Unsupported boundary operation")
        with immediate_transaction(self.connection):
            action = self.access("boundary:"+command.operation, command.action)
            if command.operation == "restrict_publish":
                CapabilityScopeRepository(self.connection).append(action["subject"], action["target"], "boundary_restriction")
            return self.cancel(command.action, reason=command.reason)

    def reconcile_action(self, action_id):
        return self.run(action_id, mode="query")

    def run_delivery_page(self, *, after=""):
        self.access("pump")
        self.access("dispatch", spending=True)
        require(type(after) is str and len(after) <= 36, "Invalid delivery cursor")
        rows = self.connection.execute("SELECT id FROM mind_actions WHERE id>? ORDER BY id LIMIT ?", (after, PAGE+1)).fetchall()
        reports = []
        # One external call maximum per invocation; cursor advances over every inspected record.
        cursor = after
        for row in rows[:PAGE]:
            cursor = row[0]
            aid = ActionId(uuid.UUID(row[0])); state = self.repo.state(aid)
            require(state is not None, "Missing accepted Outbox")
            if state["delivery"] == "prepared" and not state["cancelled"]:
                try:
                    action = self.access("dispatch", aid, spending=True)
                    permit = self.claim(aid, "dispatch")
                except _DeliveryItemUnavailable as refusal:
                    # Only the pre-claim phase is classified. SQL, owner damage,
                    # global revocation and all post-claim errors still propagate.
                    self.access("dispatch", spending=True)
                    from .action_recovery import current_readback
                    action = self.repo.read(aid)
                    current_readback(self.connection, action)
                    self.source(action)
                    state = self.repo.state(aid)
                    result = dict(action=cursor, outbox=action["outbox"], reservation=None,
                        local_stage="not_handed_off", reason="busy" if str(refusal)=="Delivery already held" else "operation_refused",
                        evidence_scope=state["delivery"], conflict=state["conflict"], outcome=None,
                        continuation="run_delivery_page")
                else:
                    result = self._run_claimed(action, permit, mode="dispatch")
                reports.append((cursor, result))
                return dict(reports=reports, next_cursor=cursor)
        return dict(reports=reports, next_cursor=cursor if len(rows)>PAGE else None)
