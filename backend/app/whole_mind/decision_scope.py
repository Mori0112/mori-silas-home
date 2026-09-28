"""Local, named reply-use constraints. Never a Commitment/consent owner.

Only trusted composition installs a resolver; no HTTP command/role is decoded.
An empty restriction set still has a durable generation, and lifting a
restriction advances it rather than restoring a historical Decision pin.
"""
from dataclasses import dataclass
import re
import uuid

from ..db.connection import immediate_transaction
from .identity import SubjectId, SubjectIdentityRepository
from .scene import canonical, decode, digest, require, integer

SCOPE_CONTRACT = "decision-reply-scope-v1"
MAX_GENERATION = 2**53 - 1


def scope_name(value):
    require(type(value) is str and re.fullmatch(r"home-reply(?::[0-9a-f-]{36})?", value), "Unknown operation scope")
    if value != "home-reply":
        require(str(uuid.UUID(value[11:])) == value[11:], "Noncanonical scope")
    return value


def required_scopes(turn_id):
    return ("home-reply", scope_name("home-reply:" + turn_id))


@dataclass(frozen=True)
class ScopeCommand:
    subject: SubjectId
    event: uuid.UUID
    scope: str
    expected: int
    blocked: bool
    reason: str


class DecisionScopeRepository:
    def __init__(self, connection):
        self.connection = connection

    @staticmethod
    def read_row(row):
        value = decode(row["data_json"], 4096)
        require(set(value) == {"contract", "subject", "scope", "generation", "event", "blocked", "reason"}
                and value["contract"] == SCOPE_CONTRACT and digest(value) == row["digest"]
                and (value["subject"], value["scope"], value["generation"], value["event"]) ==
                    (row["subject_id"], row["scope"], row["generation"], row["event_id"]), "Corrupt scope event")
        SubjectId.from_database(value["subject"]); scope_name(value["scope"])
        require(str(uuid.UUID(value["event"])) == value["event"] and type(value["blocked"]) is bool
                and 0 < integer(value["generation"]) <= MAX_GENERATION
                and type(value["reason"]) is str and 0 < len(value["reason"]) <= 256, "Invalid scope event")
        return value

    def read(self, subject, scope):
        require(type(subject) is SubjectId, "Typed scope Subject required")
        scope_name(scope)
        row = self.connection.execute("SELECT * FROM mind_decision_scope_events WHERE subject_id=? AND scope=? "
            "ORDER BY generation DESC LIMIT 1", (subject.to_database(), scope)).fetchone()
        return self.read_row(row) if row else None

    def execute(self, operation, authority):
        """Exact trusted event resolution before any possible mutation."""
        require(type(operation) is uuid.UUID and authority is not None
                and authority.enabled is True and callable(authority.resolve), "Scope event authority missing")
        command = authority.resolve(operation)
        require(type(command) is ScopeCommand and command.event == operation
                and type(command.subject) is SubjectId, "Scope proposal not authorized")
        scope_name(command.scope)
        require(type(command.blocked) is bool and type(command.reason) is str
                and 0 < len(command.reason) <= 256 and 0 <= integer(command.expected) < MAX_GENERATION,
                "Invalid scope proposal")
        with immediate_transaction(self.connection):
            require(SubjectIdentityRepository(self.connection).resolve_silas().id == command.subject
                    and authority.enabled is True and authority.resolve(operation) == command,
                    "Foreign/stale scope authority")
            value = dict(contract=SCOPE_CONTRACT, subject=command.subject.to_database(), scope=command.scope,
                generation=command.expected+1, event=str(operation), blocked=command.blocked, reason=command.reason)
            replay = self.connection.execute("SELECT * FROM mind_decision_scope_events WHERE event_id=?", (str(operation),)).fetchone()
            if replay:
                require(self.read_row(replay) == value, "Scope replay conflict")
                return value
            prior = self.read(command.subject, command.scope)
            require(command.expected == (prior["generation"] if prior else 0), "Scope version conflict")
            self.connection.execute("INSERT INTO mind_decision_scope_events VALUES(?,?,?,?,?,?)",
                (value["subject"], value["scope"], value["generation"], value["event"], canonical(value), digest(value)))
            return value

    def initialize(self, execution):
        """Only the current Scene's exact supported operation creates defaults."""
        require(self.connection.in_transaction and execution.accepting("reply"), "Scope initialization needs current Scene")
        repository = self
        class Authority:
            enabled = True
            def resolve(self, operation):
                return self.command if self.command.event == operation and execution.authority() else None
        for scope in required_scopes(execution.home.id):
            if repository.read(execution.access.subject, scope) is None:
                authority = Authority()
                authority.command = ScopeCommand(execution.access.subject,
                    uuid.uuid5(uuid.NAMESPACE_URL, execution.access.subject.to_database()+":"+scope+":initial"),
                    scope, 0, False, "initial-empty-scope")
                repository.execute(authority.command.event, authority)

    def snapshot(self, subject, turn_id):
        values = [self.read(subject, s) for s in required_scopes(turn_id)]
        require(all(v is not None for v in values), "Missing required scope")
        return {v["scope"]: v["generation"] for v in values}

    def current(self, subject, turn_id, pins):
        require(type(pins) is dict and set(pins) == set(required_scopes(turn_id)), "Incomplete required scopes")
        return all((v := self.read(subject, s)) is not None and not v["blocked"] and v["generation"] == g
                   for s, g in pins.items())

    def audit_recovery_state(self):
        subject = SubjectIdentityRepository(self.connection).resolve_silas().id.to_database()
        last_key, generation, count = None, 0, 0
        for row in self.connection.execute("SELECT * FROM mind_decision_scope_events ORDER BY subject_id,scope,generation"):
            value = self.read_row(row); key = (value["subject"], value["scope"])
            if key != last_key:
                generation = 0; last_key = key
            require(value["subject"] == subject and value["generation"] == generation+1, "Broken scope history")
            generation += 1; count += 1
        return count
