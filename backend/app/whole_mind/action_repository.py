"""Action/Outbox and Outcome owners, with immutable Intent accepted in T1.

Current-use checks are separate from historical readback. Outbox is a delivery
obligation, never blanket or perpetual permission to execute it.
"""
import uuid
from .action import (ActionId, IntentId, CAPABILITY, CONTRACT, DECISION, identity, transition,
                     validate_effect, MAX_EVIDENCE)
from .action_scope import stored, insert, CapabilityScopeRepository
from .scene import canonical, decode, digest, require, keys
from .budget_repository import BudgetRepository
from .dependency import InputManifest, DependencyInput, OwnerPin
from .dependency_repository import DependencyRepository
from .identity import SubjectId
from .source_lineage import EvidenceUsePurpose


def owner_pin(value, owner):
    return OwnerPin(owner, uuid.UUID(value["id"]), 1, value["contract"], SubjectId.from_database(value["subject"]))


def capture_direct(connection, value, owner, premise, configuration, now):
    """Internal T1 continuation of the already checked Decision acceptance.

    No new premise is inferred: Intent adopts Decision; Action adopts Intent.
    Scope/config version pins are separately validated by their accepting owner.
    """
    require(connection.in_transaction, "Capture needs T1")
    manifest = InputManifest(uuid.UUID(identity(value["scene"], owner+":manifest")), owner_pin(value, owner),
        (DependencyInput(premise, EvidenceUsePurpose.AUTHORIZATION_PREREQUISITE),),
        uuid.UUID(identity(value["scene"], owner+":capture")), configuration)
    DependencyRepository(connection).append(manifest, now)
    value["manifest"] = manifest.digest


def verify_direct(connection, value, owner, premise):
    manifest = DependencyRepository(connection).get(owner_pin(value, owner))
    require(manifest.digest == value["manifest"] and manifest.inputs ==
            (DependencyInput(premise, EvidenceUsePurpose.AUTHORIZATION_PREREQUISITE),), "Incomplete/repointed direct manifest")


def authority_inputs(value):
    """Closed owner-specific pins; not a universal graph or empty independence."""
    notice = value["operation"] == "announce_scope_restriction"
    pins = [dict(owner="capability_scope",contract="controlled-capability-scope-v1",subject=value["subject"],
        identity="publish:"+value["target"],version=value["scope_generation"],
        role="causal_history" if notice else "authorization_prerequisite"),
        dict(owner="action_gate",contract="action-gate-v1",subject=value["subject"],identity=CAPABILITY,
             version=value["gate_generation"],role="authorization_prerequisite"),
        dict(owner="budget",contract="home-budget-v1",subject=value["subject"],identity=value["chain"],
             version=value["configuration"],role="authorization_prerequisite")]
    if notice:
        pins.append(dict(owner="capability_scope",contract="controlled-capability-scope-v1",subject=value["subject"],
            identity="notice:"+value["id"],version=value["delivery_generation"],role="authorization_prerequisite"))
    return pins


class IntentRepository:
    def __init__(self, connection):
        self.connection = connection

    def accept(self, commit, execution):
        value = dict(contract="controlled-intent-v1", id=identity(commit["scene"], "intent"),
            subject=commit["subject"], scene=commit["scene"], decision=commit["decision"], decision_version=1,
            capability=CAPABILITY, version=1, effect=commit["output"]["effects"][0], commit=commit["id"])
        from .subjective_commit import DecisionRepository, DecisionId
        decision = DecisionRepository(self.connection).read(DecisionId(uuid.UUID(value["decision"])))
        capture_direct(self.connection, value, "intent", DecisionRepository.pin(decision),
                       execution.access.configuration, execution.composition.clock())
        insert(self.connection, "mind_intents", value, value["decision"])
        return value

    def read(self, identifier):
        require(type(identifier) is IntentId, "Typed Intent required")
        value = stored(self.connection, "mind_intents", identifier.encode())
        require(value is not None, "Missing Intent")
        keys(value, "contract id subject scene decision decision_version capability version effect commit manifest")
        require(value["contract"] == "controlled-intent-v1" and value["capability"] == CAPABILITY
                and type(value["version"]) is int and value["version"] == value["decision_version"] == 1
                and value["id"] == identity(value["scene"], "intent"), "Corrupt Intent identity/version")
        validate_effect(value["effect"])
        row = self.connection.execute("SELECT * FROM mind_intents WHERE id=?", (identifier.encode(),)).fetchone()
        require(row["subject_id"] == value["subject"] and row["decision_id"] == value["decision"], "Intent index mismatch")
        decision = stored(self.connection, "mind_decisions", value["decision"])
        require(decision is not None and decision["contract"] == DECISION
                and decision["subject"] == value["subject"] and decision["commit"] == value["commit"]
                and decision["scene"] == value["scene"] and decision["effect"] == value["effect"], "Intent/Decision mismatch")
        from .subjective_commit import DecisionRepository
        verify_direct(self.connection, value, "intent", DecisionRepository.pin(decision))
        return value


class ActionRepository:
    def __init__(self, connection):
        self.connection = connection

    def accept(self, execution, commit):
        require(self.connection.in_transaction, "T1 accepting transaction required")
        composition = execution.composition.action
        require(composition is not None and composition.enabled is True and execution.authority()
                and execution.dispatcher.execution_guard(), "Action acceptance unavailable")
        composition.validate_binding(execution.composition.budget)
        require(composition.permits(execution.access.subject, None,
                "accept:"+commit["output"]["effects"][0]["operation"])
                and commit["output"]["effects"][0]["target"] in composition.gate.targets, "Pending effect acceptance not authorized")
        intent = IntentRepository(self.connection).accept(commit, execution)
        effect = intent["effect"]
        value = dict(contract=CONTRACT, id=identity(commit["scene"], "action"), subject=commit["subject"],
            scene=commit["scene"], intent=intent["id"], intent_version=1, decision=commit["decision"], commit=commit["id"],
            outbox=identity(commit["scene"], "outbox"), operation=effect["operation"], target=effect["target"],
            content=effect["content"], chain=commit["chain"], provider=composition.provider.identity,
            provider_contract=composition.provider.contract, configuration=execution.access.configuration,
            delegation="exact-action-delivery-after-scene-v1", source_attempt=commit["attempt"], source_fence=commit["fence"],
            scope_generation=0, gate_generation=composition.gate.generation)
        value["scope_generation"] = CapabilityScopeRepository(self.connection).accept(value)
        value["authority_inputs"] = authority_inputs(value)
        capture_direct(self.connection, value, "action", owner_pin(intent,"intent"), execution.access.configuration, composition.clock())
        insert(self.connection, "mind_actions", value, intent["id"])
        self.append(ActionId(uuid.UUID(value["id"])), "prepare", {}, composition.clock())
        composition.phase_hook("t1_owner_group")
        return value

    def read(self, identifier):
        require(type(identifier) is ActionId, "Typed Action required")
        v = stored(self.connection, "mind_actions", identifier.encode())
        require(v is not None, "Missing Action")
        keys(v, "contract id subject scene intent intent_version decision commit outbox operation target content chain provider provider_contract configuration delegation source_attempt source_fence scope_generation prior_scope_generation delivery_generation manifest gate_generation authority_inputs")
        require(v["contract"] == CONTRACT and v["id"] == identity(v["scene"], "action")
                and v["outbox"] == identity(v["scene"], "outbox") and v["intent_version"] == 1
                and type(v["scope_generation"]) is int and v["scope_generation"] > 0
                and v["delegation"] == "exact-action-delivery-after-scene-v1", "Unknown Action contract/delegation")
        row = self.connection.execute("SELECT * FROM mind_actions WHERE id=?", (v["id"],)).fetchone()
        require(row["subject_id"] == v["subject"] and row["intent_id"] == v["intent"], "Action index mismatch")
        intent = IntentRepository(self.connection).read(IntentId(uuid.UUID(v["intent"])))
        require(all(v[k] == intent[k] for k in ("subject", "scene", "decision", "commit"))
                and all(v[k] == intent["effect"][k] for k in ("operation", "target", "content")), "Action/Intent mismatch")
        verify_direct(self.connection, v, "action", owner_pin(intent,"intent"))
        scope = self.connection.execute("SELECT * FROM mind_capability_scope_events WHERE subject_id=? AND target=? AND generation=?",
            (v["subject"], "publish:"+v["target"], v["scope_generation"])).fetchone()
        require(scope is not None and not CapabilityScopeRepository.event(scope)["blocked"], "Missing accepting scope history")
        require(type(v["prior_scope_generation"]) is int and 0 <= v["prior_scope_generation"] <= v["scope_generation"], "Invalid historical scope pin")
        if v["operation"] == "announce_scope_restriction":
            notice = self.connection.execute("SELECT * FROM mind_capability_scope_events WHERE subject_id=? AND target=? AND generation=?",
                (v["subject"], "notice:"+v["id"], v["delivery_generation"])).fetchone()
            require(notice is not None and CapabilityScopeRepository.event(notice)["reason"] == "notice_accept"
                    and v["scope_generation"] == v["prior_scope_generation"]+1, "Missing exact notice delivery pin")
        else:
            require(v["delivery_generation"] is None, "Ordinary action cannot acquire notice authority")
        require(v["authority_inputs"] == authority_inputs(v), "Incomplete authority input manifest")
        chain = BudgetRepository(self.connection).read(v["chain"])
        require(chain is not None and chain["subject"] == v["subject"] and chain["capability"] == CAPABILITY,
                "Foreign Action budget chain")
        return v

    def for_commit(self, commit):
        v = self.read(ActionId(uuid.UUID(identity(commit["scene"], "action"))))
        require(v["commit"] == commit["id"] and v["chain"] == commit["chain"] and v["subject"] == commit["subject"]
                and v["source_attempt"] == commit["attempt"] and v["source_fence"] == commit["fence"], "Action source acceptance mismatch")
        state = self.state(ActionId(uuid.UUID(v["id"])))
        require(state is not None, "Missing accepted Outbox")
        self.scope_group(v)
        return v

    def scope_group(self, v):
        """Exact bounded owner readback, including resolved pending protection."""
        if v["operation"] == "announce_scope_restriction":
            e = stored(self.connection, "mind_pending_scope_effects", identity(v["scene"], "scope-effect"))
            c = stored(self.connection, "mind_provisional_constraints", identity(v["scene"], "constraint"))
            require(e == dict(contract="pending-publish-restriction-v1",id=identity(v["scene"],"scope-effect"),
                subject=v["subject"],scene=v["scene"],action=v["id"],target=v["target"],operation="publish_note"), "Incomplete pending effect")
            require(c == dict(contract="provisional-publish-constraint-v1",id=identity(v["scene"],"constraint"),
                subject=v["subject"],effect=e["id"],action=v["id"],target=v["target"],operation="publish_note",
                source_owner="controlled-capability-scope-v1"),"Incomplete pending protection")
            resolution = stored(self.connection,"mind_constraint_resolutions",identity(v["scene"],"resolution"))
            if resolution:
                keys(resolution,"contract id subject constraint effect outcome disposition")
                require(resolution["contract"]=="scope-constraint-resolution-v1" and
                    all(resolution[k]==expected for k,expected in (("subject",v["subject"]),("constraint",c["id"]),("effect",e["id"])))
                    and resolution["disposition"] in ("activated","terminal_nonoccurrence"),"Foreign pending resolution")
                if resolution["outcome"] == "local-unsent:"+v["id"]:
                    require(resolution["disposition"]=="terminal_nonoccurrence" and self.connection.execute(
                        "SELECT 1 FROM mind_outbox_events WHERE action_id=? AND json_extract(command_json,'$.kind')='cancel_unsent'",
                        (v["id"],)).fetchone() is not None,"Missing proved-unsent resolution")
                else:
                    row=self.connection.execute("SELECT reservation_id FROM mind_action_outcomes WHERE id=?",(resolution["outcome"],)).fetchone()
                    outcome=self.outcome(row[0]) if row else None
                    require(outcome is not None and outcome["action"]==v["id"] and outcome["fact"]==
                        ("delivered" if resolution["disposition"]=="activated" else "terminal_absent"),"Resolution lacks external proof")
                reason="delivered" if resolution["disposition"]=="activated" else "nonoccurrence"
                row=self.connection.execute("SELECT * FROM mind_capability_scope_events WHERE subject_id=? AND target=? "
                    "AND json_extract(data_json,'$.effect')=? AND json_extract(data_json,'$.reason')=?",
                    (v["subject"],"publish:"+v["target"],e["id"],reason)).fetchone()
                require(row is not None,"Resolution lacks atomic scope transition")
                CapabilityScopeRepository.event(row)
            else:
                require(self.connection.execute("SELECT 1 FROM mind_capability_scope_events WHERE subject_id=? AND target=? "
                    "AND json_extract(data_json,'$.effect')=? AND json_extract(data_json,'$.reason') IN ('delivered','nonoccurrence')",
                    (v["subject"],"publish:"+v["target"],e["id"])).fetchone() is None,"Scope transition lacks resolution")
            return (e["id"],c["id"])+((resolution["id"],) if resolution else ())
        return ()

    @staticmethod
    def event(row):
        command, state = decode(row["command_json"], 131072), decode(row["state_json"], 131072)
        require(state["version"] == row["version"] and digest([row["action_id"], row["version"], row["event_id"], command, state]) == row["digest"],
                "Corrupt Outbox event")
        return command, state

    def state(self, action):
        require(type(action) is ActionId, "Typed Action required")
        row = self.connection.execute("SELECT * FROM mind_outbox_events WHERE action_id=? ORDER BY version DESC LIMIT 1", (action.encode(),)).fetchone()
        return self.event(row)[1] if row else None

    def append(self, action, kind, args, now):
        require(self.connection.in_transaction, "Outbox accepting transaction required")
        command = dict(kind=kind, args=args, now=now)
        state = transition(self.state(action), command)
        eid = str(uuid.uuid4())
        self.connection.execute("INSERT INTO mind_outbox_events VALUES(?,?,?,?,?,?)", (action.encode(), state["version"], eid,
            canonical(command), canonical(state), digest([action.encode(), state["version"], eid, command, state])))
        return state

    def outcome(self, reservation):
        row = self.connection.execute("SELECT * FROM mind_action_outcomes WHERE reservation_id=?", (reservation,)).fetchone()
        if row is None:
            return None
        v = decode(row["data_json"], MAX_EVIDENCE)
        keys(v, "contract id action reservation provider payload fact evidence usage")
        require(v["contract"] == "controlled-inbox-observation-v1" and (v["id"], v["action"], v["reservation"]) ==
                (row["id"], row["action_id"], row["reservation_id"]) and digest(v) == row["digest"], "Corrupt Outcome")
        require(v["fact"] in ("unknown", "accepted", "effect", "delivered", "terminal_absent"), "Unknown provider fact")
        e = v["evidence"]
        keys(e,"provider call action accepted effect delivered terminal_absent")
        require(e["provider"] == v["provider"] and e["action"] == v["action"]
                and all(type(e[k]) is bool for k in ("accepted","effect","delivered","terminal_absent"))
                and (not e["delivered"] or e["effect"]) and (not e["effect"] or e["accepted"])
                and not(e["terminal_absent"] and e["effect"]),"Corrupt external fact dimensions")
        require(v["fact"] == next((k for k in ("delivered","effect","terminal_absent","accepted") if e[k]),"unknown"),"Outcome projection differs from evidence")
        r = BudgetRepository(self.connection).read(reservation)
        require(r is not None and ((v["usage"] is None and r["state"] in ("handed_off","unknown","settled"))
                or (r["state"] == "settled" and r["usage"] == v["usage"]))
                and r["binding"]["payload"] == v["payload"], "Outcome lacks trusted consumption binding")
        accepted = self.connection.execute("SELECT * FROM mind_outbox_events WHERE action_id=? "
            "AND json_extract(command_json,'$.kind')='reserve' AND json_extract(command_json,'$.args.reservation')=?",
            (v["action"],reservation)).fetchone()
        require(accepted is not None,"Outcome lacks original request")
        command,_ = self.event(accepted)
        require(command["args"]["request"]["call"] == e["call"]
                and command["args"]["request"]["provider"] == e["provider"], "Wrong provider call evidence")
        return v

    def accept_outcome(self, action, value, now):
        old = self.outcome(value["reservation"])
        if old:
            require(old == value, "Conflicting evidence replay")
            return old
        require(len(canonical(value).encode()) <= MAX_EVIDENCE, "Outcome exceeds supported bound")
        self.connection.execute("INSERT INTO mind_action_outcomes VALUES(?,?,?,?,?)",
            (value["id"], action["id"], value["reservation"], canonical(value), digest(value)))
        aid = ActionId(uuid.UUID(action["id"]))
        state = self.state(aid)
        conflict = ((state["delivery"] in ("effect","delivered") and value["fact"] == "terminal_absent")
                    or (state["delivery"] == "terminal_absent" and value["fact"] in ("effect","delivered")))
        if conflict:
            self.append(aid,"evidence_conflict",dict(reservation=value["reservation"],evidence=value),now)
        else:
            self.append(aid, "observe", dict(delivery=value["fact"], reservation=value["reservation"]), now)
            if not state["conflict"]:
                CapabilityScopeRepository(self.connection).observe(action, value)
        return self.outcome(value["reservation"])
