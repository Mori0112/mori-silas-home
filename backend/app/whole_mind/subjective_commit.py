"""One real Decision owner and a small, atomic acceptance coordinator.

No domain is inferred from reply text. One declared Decision step per Scene;
recovery returns its accepted envelope, never reruns that subjective event.
"""
from __future__ import annotations

import uuid
import json
from dataclasses import dataclass

from ..db.connection import immediate_transaction
from .scene import canonical, decode, digest, require, SceneId, SceneError, attempt_id, MAX_ATTEMPTS
from .scene_repository import SceneRepository
from .identity import SubjectId, SubjectIdentityRepository
from .dependency import InputManifest, DependencyInput, OwnerPin, OwnerHeader, DependencyError
from .dependency_gate import DependencyGate
from .dependency_repository import DependencyRepository
from .source_lineage import EvidenceUsePurpose
from .cause_admission import CauseAdmission, CauseReceiptGate
from .cause_receipt import CauseRequest, CauseReceiptId, CauseUseRequirement, REQUEST_AUTHORITY_CONTRACT
from .cause_repository import CauseRepository
from .budget import issued
from .budget_repository import BudgetRepository
from .decision_scope import DecisionScopeRepository, required_scopes

CAPABILITY = "controlled-subjective-v1"
CONTRACT = "home-decision-v1"
OUTPUT = "controlled-subjective-output-v1"
MAX_COMMIT_BYTES = 131072
from .action import CAPABILITY as ACTION_CAPABILITY, DECISION as ACTION_DECISION, OUTPUT as ACTION_OUTPUT, COMMIT as ACTION_COMMIT


def capability_for_output(value):
    return ACTION_CAPABILITY if value.get("contract") == ACTION_OUTPUT else CAPABILITY


@dataclass(frozen=True)
class DecisionId:
    value: uuid.UUID

    def __post_init__(self):
        require(type(self.value) is uuid.UUID, "Typed Decision identity required")

    def encode(self):
        return str(self.value)


@dataclass(frozen=True)
class SubjectiveCommitId:
    value: uuid.UUID

    def __post_init__(self):
        require(type(self.value) is uuid.UUID, "Typed Commit identity required")

    def encode(self):
        return str(self.value)


def logical(scene, kind):
    return str(uuid.uuid5(uuid.UUID(scene), "subjective-v1:" + kind))


def validate_output(value):
    if type(value) is dict and value.get("contract") == ACTION_OUTPUT:
        from .action import validate_output as validate_action_output
        return validate_action_output(value)
    from ..turn_service import _normalize_provider_output
    require(type(value) is dict and set(value) == {"contract", "reply", "effects", "reply_basis", "speech"}
            and value["contract"] == OUTPUT and value["speech"] == "ordinary"
            and value["reply_basis"] in ("independent", "decision"), "Unsupported subjective output/speech authority")
    require(len(canonical(value).encode()) <= 65536, "Unbounded subjective output")
    _normalize_provider_output(value["reply"])
    effects = value["effects"]
    require(type(effects) is list and len(effects) <= 1, "Only one optional Decision effect is supported")
    if effects:
        e = effects[0]
        require(type(e) is dict and set(e) == {"type", "choice", "reason"} and e["type"] == "decision-v1",
                "Unknown effect owner/type")
        require(all(type(e[k]) is str and 0 < len(e[k]) <= 4096 for k in ("choice", "reason")), "Malformed Decision")
    require(value["reply_basis"] != "decision" or len(effects) == 1, "Decision-dependent reply has no Decision")
    return value


class DecisionRepository:
    def __init__(self, connection):
        self.connection = connection

    def _row(self, table, column, identity, maximum):
        # Table/column are internal constants, never request data.
        row = self.connection.execute(f"SELECT * FROM {table} WHERE {column}=?", (identity,)).fetchone()
        if row is None:
            return None
        value = decode(row["data_json"], maximum)
        require(digest(value) == row["digest"], "Corrupt subjective record")
        return row, value

    def _attempt_history(self, commit, attempt, fence, *, completed=False):
        require(type(fence) is int and 1 <= fence <= MAX_ATTEMPTS
                and attempt == attempt_id(commit["scene"], fence).encode(), "Invalid recorded Attempt/fence")
        row = self.connection.execute("SELECT * FROM mind_scene_events WHERE scene_id=? "
            "AND json_extract(state_json,'$.attempt')=? AND json_extract(state_json,'$.fence')=? "
            "AND json_extract(state_json,'$.sealed')=? AND json_extract(state_json,'$.status')=? LIMIT 1",
            (commit["scene"], attempt, fence, commit["snapshot"], "completed" if completed else "running")).fetchone()
        require(row is not None, "Missing accepting Scene history")
        _, state = SceneRepository.event(row)
        require(state["subject"] == commit["subject"] and state["capability"] == capability_for_output(commit["output"])
                and type(state["home_attempt"]) is int and 1 <= state["home_attempt"] <= MAX_ATTEMPTS,
                "Foreign accepting Scene history")
        return state

    def _use_record(self, row, commit):
        from ..turn_service import _normalize_provider_output
        require(row is not None, "Missing final Decision use evidence")
        value = decode(row["data_json"], 16384)
        require(set(value) == {"contract", "turn", "decision", "commit", "attempt", "fence", "reply_digest", "messages"}
                and digest(value) == row["digest"] and value["contract"] == "decision-reply-use-v1"
                and value["turn"] == row["turn_id"] and value["decision"] == row["decision_id"] == commit["decision"]
                and value["commit"] == commit["id"] and value["reply_digest"] == digest(commit["output"]["reply"])
                and commit["output"]["reply_basis"] == "decision", "Corrupt Decision use binding")
        state = self._attempt_history(commit, value["attempt"], value["fence"], completed=True)
        home = self.connection.execute("SELECT status,attempt_no FROM turns WHERE id=?", (value["turn"],)).fetchone()
        require(state["home_turn"] == value["turn"] and home is not None
                and tuple(home) == ("completed", state["home_attempt"]), "Decision use/finishing Home mismatch")
        rows = self.connection.execute("SELECT * FROM messages WHERE turn_id=? AND role='silas' ORDER BY created_at_ms,id",
            (value["turn"],)).fetchall()
        expected = _normalize_provider_output(commit["output"]["reply"])
        require(type(value["messages"]) is list and [r["id"] for r in rows] == value["messages"]
                and len(rows) == len(expected), "Missing Home use sink")
        for actual, accepted in zip(rows, expected):
            recalled = actual["recalled_at_ms"] is not None
            require((actual["status"] == "recalled") == recalled, "Malformed recalled Home history")
            content = actual["original_content"] if recalled else actual["content"]
            require(content == accepted.content and actual["type"] == accepted.type
                    and json.loads(actual["metadata_json"]) == accepted.metadata, "Changed used reply history")
        return value

    def commit_for_scene(self, scene):
        require(type(scene) is SceneId, "Typed Scene required")
        result = self._row("mind_subjective_commits", "scene_id", scene.encode(), MAX_COMMIT_BYTES)
        if result is None:
            require(self.connection.execute("SELECT 1 FROM mind_decisions WHERE json_extract(data_json,'$.scene')=?",
                    (scene.encode(),)).fetchone() is None, "Orphan Decision")
            return None
        row, v = result
        if v.get('contract') in ('memory-commit-v1','formation-memory-commit-v1','formation-continuation-commit-v1'):
            from .memory_repository import MemoryRepository
            return MemoryRepository(self.connection).commit_for_scene(scene)
        require(set(v) == {"contract", "id", "scene", "subject", "attempt", "fence", "snapshot", "chain",
                "reservation", "decision", "output", "scope_pins", "manifest", "cause", "cause_version"}
                and v["contract"] == (ACTION_COMMIT if capability_for_output(v["output"]) == ACTION_CAPABILITY else "subjective-commit-v1")
                and v["id"] == row["id"] == logical(v["scene"], "commit")
                and v["scene"] == row["scene_id"] == scene.encode() and v["subject"] == row["subject_id"]
                and v["decision"] == row["decision_id"] == logical(v["scene"], "decision"), "Commit binding mismatch")
        validate_output(v["output"])
        require(len(v["output"]["effects"]) == 1, "Accepted commit lacks explicit effect")
        decision = self.read(DecisionId(uuid.UUID(v["decision"])))
        require(decision["commit"] == v["id"] and decision["subject"] == v["subject"]
                and decision["scene"] == v["scene"] and decision["scope_pins"] == v["scope_pins"]
                and decision["effect"] == v["output"]["effects"][0] and decision["manifest"] == v["manifest"],
                "Commit/Decision mismatch")
        snapshot = SceneRepository(self.connection).snapshot(scene)
        state = SceneRepository(self.connection).read(scene)
        require(snapshot is not None and state["capability"] == capability_for_output(v["output"]) and state["sealed"] == v["snapshot"]
                and state["subject"] == v["subject"] and snapshot["chain"] == v["chain"], "Commit/Scene mismatch")
        require(set(v["scope_pins"]) == set(required_scopes(state["home_turn"])), "Missing accepted scope pins")
        for scope, generation in v["scope_pins"].items():
            scope_row = self.connection.execute("SELECT * FROM mind_decision_scope_events WHERE subject_id=? AND scope=? AND generation=?",
                (v["subject"], scope, generation)).fetchone()
            require(scope_row is not None and not DecisionScopeRepository.read_row(scope_row)["blocked"], "Unverifiable accepted scope")
        accepted = self._attempt_history(v, v["attempt"], v["fence"])
        budget = BudgetRepository(self.connection).read(v["reservation"])
        require(budget is not None and budget["state"] == "settled" and budget["subject"] == v["subject"]
                and budget["binding"]["chain"] == v["chain"]
                and v["reservation"] == issued("reservation", [v["chain"], str(accepted["home_attempt"])])
                and budget["binding"]["attempt"] == str(accepted["home_attempt"])
                and budget["binding"]["epoch"] == accepted["epoch"]
                and budget["binding"]["configuration"] == accepted["configuration"], "Missing accepted consumption evidence")
        receipt = CauseRepository(self.connection).bound(CauseReceiptId.parse(v["cause"]))
        require(receipt.request.target == self.pin(decision) and receipt.request.manifest_digest == v["manifest"],
                "Missing accepted cause binding")
        # This capability issues its first receipt inside the atomic Commit.
        # Later revocation changes current use, never its initial history.
        require(type(v["cause_version"]) is int and v["cause_version"] == 1 and receipt.sequence == 1,
                "Unsupported accepted cause version")
        home = self.connection.execute("SELECT status FROM turns WHERE id=?", (state["home_turn"],)).fetchone()
        require(home is not None, "Missing committed Home association")
        if home[0] == "completed" and v["output"]["reply_basis"] == "decision":
            used = self.connection.execute("SELECT * FROM mind_decision_uses WHERE turn_id=?", (state["home_turn"],)).fetchone()
            self._use_record(used, v)
        if state["capability"] == ACTION_CAPABILITY:
            from .action_repository import ActionRepository
            ActionRepository(self.connection).for_commit(v)
        return v

    def read(self, identity):
        require(type(identity) is DecisionId, "Typed DecisionId required")
        result = self._row("mind_decisions", "id", identity.encode(), 65536)
        require(result is not None, "Missing Decision")
        row, value = result
        require(set(value) == {"contract", "id", "subject", "scene", "commit", "version", "manifest", "scope_pins", "effect"}
                and value["contract"] in (CONTRACT, ACTION_DECISION) and value["version"] == 1 and type(value["version"]) is int
                and value["id"] == row["id"] == logical(value["scene"], "decision")
                and value["subject"] == row["subject_id"] and value["commit"] == row["commit_id"], "Decision binding mismatch")
        if value["contract"] == ACTION_DECISION:
            from .action import validate_effect
            validate_effect(value["effect"])
        else:
            require(value["effect"].get("type") == "decision-v1", "Decision v1 cannot carry new effects")
        m = DependencyRepository(self.connection).get(self.pin(value))
        require(str(m.operation) == row["manifest_id"] and m.digest == value["manifest"], "Decision capture missing")
        return value

    @staticmethod
    def pin(value):
        return OwnerPin("decision", uuid.UUID(value["id"]), value["version"], value["contract"], SubjectId.from_database(value["subject"]))

    def record_use(self, execution, commit, messages):
        require(self.connection.in_transaction, "Reply use requires final transaction")
        value = dict(contract="decision-reply-use-v1", turn=execution.home.id, decision=commit["decision"],
            commit=commit["id"], attempt=execution.permit.attempt.encode(), fence=execution.permit.fence,
            reply_digest=digest(commit["output"]["reply"]), messages=[m.id for m in messages])
        self.connection.execute("INSERT INTO mind_decision_uses VALUES(?,?,?,?)",
            (execution.home.id, commit["decision"], canonical(value), digest(value)))

    def audit_recovery_state(self):
        commits = decisions = uses = memory_commits = 0
        subject = SubjectIdentityRepository(self.connection).resolve_silas().id.to_database()
        for row in self.connection.execute("SELECT scene_id FROM mind_subjective_commits ORDER BY id"):
            commit = self.commit_for_scene(SceneId(uuid.UUID(row[0])))
            require(commit["subject"] == subject, "Foreign committed Subject")
            memory_commits += int(commit['contract'] in ('memory-commit-v1','formation-memory-commit-v1','formation-continuation-commit-v1'))
            for scope, generation in commit["scope_pins"].items():
                old = self.connection.execute("SELECT * FROM mind_decision_scope_events WHERE subject_id=? AND scope=? AND generation=?",
                    (subject, scope, generation)).fetchone()
                require(old is not None and not DecisionScopeRepository.read_row(old)["blocked"], "Missing scope acceptance history")
            commits += 1
        for row in self.connection.execute("SELECT id FROM mind_decisions ORDER BY id"):
            self.read(DecisionId(uuid.UUID(row[0]))); decisions += 1
        require(commits == decisions + memory_commits, "Orphan subjective owner effect")
        for row in self.connection.execute("SELECT * FROM mind_decision_uses ORDER BY turn_id"):
            d = self.read(DecisionId(uuid.UUID(row["decision_id"]))); c = self.commit_for_scene(SceneId(uuid.UUID(d["scene"])))
            self._use_record(row, c)
            uses += 1
        return commits, decisions, uses


class _DecisionOwner:
    @property
    def contract(self):
        return self.c.pin.contract

    def __init__(self, coordinator):
        self.c = coordinator
        self.manifest = None

    @property
    def enabled(self):
        return self.c.execution.composition.enabled is True

    def capture(self, connection, operation):
        require(connection is self.c.connection and self.c.valid() and operation == self.c.operation, "Unapproved Decision capture")
        return self.manifest

    def read(self, connection, pin):
        if connection is not self.c.connection or pin.owner != "decision" or pin.contract != self.contract:
            return None
        row = connection.execute("SELECT id FROM mind_decisions WHERE id=?", (str(pin.identity),)).fetchone()
        if row is None:
            return None
        value = DecisionRepository(connection).read(DecisionId(pin.identity))
        return OwnerHeader(DecisionRepository.pin(value), value["manifest"], True)

    def commit(self, connection, manifest):
        try:
            self.c.write(manifest)
        except SceneError as error:
            raise DependencyError(str(error)) from error

    def permits_use(self, operation, pin):
        return operation == self.c.operation and pin == self.c.pin and self.c.valid()

    def cause_requirement(self, operation, pin):
        if self.c.saved is None:
            return None
        return CauseUseRequirement(CauseReceiptId.parse(self.c.saved["cause"]), self.c.saved["cause_version"],
                                   EvidenceUsePurpose.DECISION_REASON)

    def use(self, connection, operation, pin):
        raise SceneError("Decision use requires the explicit Home accepting owner")


class SubjectiveCoordinator:
    def __init__(self, execution):
        self.execution, self.connection = execution, execution.connection
        self.scene = execution.permit.scene.encode()
        self.operation = uuid.UUID(logical(self.scene, "commit"))
        self.identity = SubjectiveCommitId(self.operation)
        contract = ACTION_DECISION if execution.access.capability == ACTION_CAPABILITY else CONTRACT
        self.pin = OwnerPin("decision", uuid.UUID(logical(self.scene, "decision")), 1, contract, execution.access.subject)
        self.repository = DecisionRepository(self.connection)
        self.owner = _DecisionOwner(self)
        self.gate = DependencyGate(self.connection, owners={"decision": self.owner}, cause_gate=CauseReceiptGate())
        self.saved = None

    def valid(self):
        e = self.execution
        if e.access.capability not in (CAPABILITY, ACTION_CAPABILITY) or not e.authority():
            return False
        e.repo.check(e.access, e.permit, sealed=True)
        return True

    def accept(self, output):
        self.output = validate_output(output)
        require(capability_for_output(output) == self.execution.access.capability, "Output/capability version mismatch")
        if not output["effects"]:
            return None
        with immediate_transaction(self.connection):
            if not self.valid():
                return None
            old = self.repository.commit_for_scene(self.execution.permit.scene)
            if old:
                require(old["output"] == output, "Logical commit replay changed payload")
                return old  # Historical acknowledgment, not use authority.
            scopes = DecisionScopeRepository(self.connection)
            if not scopes.current(self.execution.access.subject, self.execution.home.id, self.execution.subjective_pins):
                return None
            snapshot = self.execution.repo.snapshot(self.execution.permit.scene)
            source = InputManifest.decode(snapshot["manifest"])
            self.owner.manifest = InputManifest(self.operation, self.pin,
                tuple(DependencyInput(i.pin, EvidenceUsePurpose.DECISION_REASON) for i in source.inputs),
                uuid.UUID(logical(self.scene, "capture")), self.execution.access.configuration)
            result = self.gate._capture_in_transaction("decision", self.operation)
            require(self.connection.in_transaction, "SQLite aborted accepting transaction")
            return self.repository.commit_for_scene(self.execution.permit.scene) if result.allowed else None

    def write(self, manifest):
        require(self.connection.in_transaction and self.valid(), "Lost author at Decision acceptance")
        e = self.execution
        snapshot = e.repo.snapshot(e.permit.scene)
        reservation_id = issued("reservation", [snapshot["chain"], str(e.home.attempt_no)])
        reservation = BudgetRepository(self.connection).read(reservation_id)
        require(reservation is not None and reservation["state"] == "settled"
                and reservation["subject"] == e.access.subject.to_database(), "Unverified generation accounting")
        d = dict(contract=self.pin.contract, id=str(self.pin.identity), subject=e.access.subject.to_database(), scene=self.scene,
            commit=str(self.operation), version=1, manifest=manifest.digest, scope_pins=e.subjective_pins, effect=self.output["effects"][0])
        self.connection.execute("INSERT INTO mind_decisions VALUES(?,?,?,?,?,?)",
            (d["id"], d["commit"], d["subject"], str(manifest.operation), canonical(d), digest(d)))
        coordinator = self
        request = CauseRequest(uuid.UUID(logical(self.scene, "cause")), self.pin, manifest.digest,
            EvidenceUsePurpose.DECISION_REASON, uuid.UUID(logical(self.scene, "cause-authorization")), e.access.configuration)
        class Authority:
            enabled = True
            contract = REQUEST_AUTHORITY_CONTRACT
            def admission(self, operation):
                return request if operation == request.operation and coordinator.valid() else None
        cause = CauseAdmission(self.connection, owners={"decision": self.owner}, authority=Authority())._admit_in_transaction(request.operation)
        require(cause.admitted, "Cause acceptance refused")
        receipt = cause.receipt
        value = dict(contract=ACTION_COMMIT if e.access.capability == ACTION_CAPABILITY else "subjective-commit-v1",
            id=str(self.operation), scene=self.scene, subject=d["subject"],
            attempt=e.permit.attempt.encode(), fence=e.permit.fence, snapshot=e.repo.read(e.permit.scene)["sealed"],
            chain=snapshot["chain"], reservation=reservation_id, decision=d["id"], output=self.output,
            scope_pins=e.subjective_pins, manifest=manifest.digest, cause=str(receipt.id),
            cause_version=CauseRepository(self.connection).receipt_version(receipt))
        require(len(canonical(value).encode()) <= MAX_COMMIT_BYTES, "Commit exceeds supported size")
        self.connection.execute("INSERT INTO mind_subjective_commits VALUES(?,?,?,?,?,?)",
            (value["id"], self.scene, value["subject"], d["id"], canonical(value), digest(value)))
        if e.access.capability == ACTION_CAPABILITY:
            from .action_repository import ActionRepository
            ActionRepository(self.connection).accept(e, value)

    def may_use(self, commit):
        require(self.connection.in_transaction, "Final Decision use needs accepting transaction")
        self.saved = self.repository.commit_for_scene(self.execution.permit.scene)
        require(self.saved == commit and self.saved is not None, "Unknown/rebound committed reply")
        if not self.valid() or not DecisionScopeRepository(self.connection).current(
                self.execution.access.subject, self.execution.home.id, commit["scope_pins"]):
            return False
        return self.gate._use_in_transaction(self.operation, self.pin, preflight=True).allowed
