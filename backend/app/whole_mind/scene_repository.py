"""Scene-only accepting owner and independent streaming history readback."""
from __future__ import annotations

from dataclasses import dataclass
import sqlite3
import time
import uuid

from ..db.connection import immediate_transaction
from .identity import SubjectId, SubjectIdentityRepository
from .budget_repository import BudgetRepository
from .scene import (ACTIVE, CONTRACT, SceneError, SceneId, ScenePermit, canonical,
                    decode, digest, integer, require, scene_id, transition, validate_snapshot,
                    CONTEXT_ENTRY_CONTRACT, ContextEntry, context_entry)


@dataclass(frozen=True)
class SceneAccess:
    """Issued by trusted local composition; never decoded from request fields.

    The exact entry/key/work and Home association are approved before any SQL.
    guard is read-only and checks live deployment/ingress authority on this conn.
    """
    subject: SubjectId
    entry: str
    key: str
    work: str
    configuration: str
    capability: str
    epoch: int
    holder: str
    guard: object
    home_turn: str | None = None
    home_attempt: int | None = None
    enabled: bool = False
    retry_authorized: bool = False
    context_entry: ContextEntry | None = None


class SceneRepository:
    def __init__(self, connection, *, clock=None, lease_ms=60000):
        self.connection = connection
        self.clock = clock or (lambda: time.time_ns() // 1000000)
        self.lease_ms = lease_ms

    def read(self, identity):
        require(type(identity) is SceneId, "Typed SceneId required")
        row = self.connection.execute("SELECT h.data_json,e.* FROM mind_scenes h JOIN mind_scene_events e "
            "ON e.seq=h.event_seq WHERE h.id=?", (identity.encode(),)).fetchone()
        if row is None:
            return None
        command, state = self.event(row)
        require(row["data_json"] == row["state_json"] and state["id"] == identity.encode(), "Corrupt Scene projection")
        if context_entry(state) is not None:
            first=self.connection.execute('SELECT * FROM mind_scene_events WHERE scene_id=? ORDER BY seq LIMIT 1',
                                          (identity.encode(),)).fetchone()
            issued,initial=self.event(first)
            require(issued['action']=='claim' and transition(issued,None)==initial
                    and context_entry(initial)==state['entry_protocol'],'Context entry lacks first-claim acceptance')
        return state

    @staticmethod
    def event(row):
        command, state = decode(row["command_json"]), decode(row["state_json"], 65536)
        require(command["scene"] == row["scene_id"] == state["id"]
                and command["subject"] == row["subject_id"] == state["subject"]
                and digest([row["seq"], command, state]) == row["digest"], "Corrupt Scene event")
        require(command['contract'] in (CONTRACT,CONTEXT_ENTRY_CONTRACT)
                and (command['contract']==CONTEXT_ENTRY_CONTRACT)==('entry_protocol' in state),
                'Scene entry protocol/event mismatch')
        context_entry(state)
        return command, state

    def snapshot(self, identity):
        state = self.read(identity)
        require(state is not None, "Missing Scene")
        row = self.connection.execute("SELECT * FROM mind_scene_inputs WHERE scene_id=?", (identity.encode(),)).fetchone()
        if row is None:
            require(state["sealed"] is None, "Deleted Scene input")
            return None
        value = decode(row["data_json"])
        validate_snapshot(value, state)
        require(digest(value) == state["sealed"], "Changed Scene input")
        event = self.connection.execute("SELECT * FROM mind_scene_events WHERE seq=?", (row["event_seq"],)).fetchone()
        require(event is not None, "Missing input event")
        command, _ = self.event(event)
        require(command["action"] == "seal" and command["args"] == value, "Input/event mismatch")
        return value

    def _access(self, access):
        # Check supplied Subject before ANY potentially mutating synchronization.
        require(type(access) is SceneAccess and access.enabled is True, "Scene capability disabled")
        require(type(access.subject) is SubjectId and callable(access.guard), "Unapproved Scene access")
        require(SubjectIdentityRepository(self.connection).resolve_silas().id == access.subject, "Foreign Subject")
        control = BudgetRepository(self.connection).read("control")
        require(control is not None and control["epoch"] == access.epoch and not control["quarantined"], "Scene deployment authority lost")
        require(access.guard(self.connection) is True, "Scene ingress authority lost")

    def _bound(self, access, state):
        require(state is not None and all(state[key] == getattr(access, key) for key in
                ("entry", "key", "work", "configuration", "capability", "home_turn"))
                and state["subject"] == access.subject.to_database(), "Foreign Scene scope")
        binding=context_entry(state)
        if binding is not None:
            require(type(access.context_entry) is ContextEntry and binding==access.context_entry.bind(
                access.subject.to_database(),state['id'],access.home_turn,access.work,access.configuration),
                'Context entry protocol access mismatch')

    def check(self, access, permit, *, sealed=False):
        self._access(access)
        require(type(permit) is ScenePermit and permit.subject == access.subject, "Foreign Scene permit")
        state = self.read(permit.scene)
        self._bound(access, state)
        now = integer(self.clock())
        require(state["status"] in ACTIVE and state["updated"] <= now < state["deadline"]
                and ScenePermit.of(state) == permit and state["holder"] == access.holder
                and state["epoch"] == access.epoch and state["home_attempt"] == access.home_attempt,
                "Stale Scene author")
        require(not sealed or state["sealed"] is not None, "Input not sealed")
        return state

    def _append(self, old, identity, subject, action, args):
        require(self.connection.in_transaction, "Scene owner requires accepting transaction")
        protocol=CONTEXT_ENTRY_CONTRACT if 'entry_protocol' in (old if old is not None else args) else CONTRACT
        command = dict(contract=protocol, scene=identity.encode(), subject=subject.to_database(), action=action,
                       now=integer(self.clock()), expected=old["version"] if old else 0, args=args)
        state = transition(command, old)
        seq = self.connection.execute("SELECT COALESCE(MAX(seq),0)+1 FROM mind_scene_events").fetchone()[0]
        self.connection.execute("INSERT INTO mind_scene_events VALUES(?,?,?,?,?,?)", (seq, identity.encode(),
            subject.to_database(), canonical(command), canonical(state), digest([seq, command, state])))
        return state

    def claim(self, access, *, assessment=None):
        self._access(access)
        identity = scene_id(access.subject, access.entry, access.key)
        with immediate_transaction(self.connection):
            self._access(access)
            old = self.read(identity)
            if old is None and access.capability=='controlled-context-v1':
                require(type(access.context_entry) is ContextEntry,'Current Context claim requires typed entry protocol')
            if old:
                self._bound(access, old)
                if old["status"] == "completed":
                    raise SceneError("Scene already completed")
                require(assessment is not None, "Recovery readback required")
                from .scene_recovery import inspect_effects
                report=inspect_effects(self.connection,identity)
                require(not report.blockers,"Missing required recovery reader")
                if report.stage in ("unknown","result_missing"):
                    require(assessment=="explicit_retry" and access.retry_authorized
                            and access.capability=="controlled-provider-v1","Unknown effect cannot be blindly retried")
                else:
                    require(assessment==report.stage,"Recovery classification differs from sinks")
            active = self.connection.execute("SELECT id FROM mind_scenes WHERE subject_id=? "
                "AND json_extract(data_json,'$.status') IN ('preparing','running')", (access.subject.to_database(),)).fetchone()
            if active and active[0] != identity.encode():
                other_id = SceneId(uuid.UUID(active[0]))
                other = self.read(other_id)
                if integer(self.clock()) < other["deadline"] and access.epoch <= other["epoch"]:
                    raise SceneError("scene_busy")
                self._append(other, other_id, access.subject, "expire", dict(epoch=access.epoch))
            if old:
                state = self._append(old, identity, access.subject, "resume", dict(holder=access.holder,
                    epoch=access.epoch, lease_ms=self.lease_ms, home_attempt=access.home_attempt, assessment=assessment))
            else:
                args = {key: getattr(access, key) for key in ("entry", "key", "work", "configuration", "capability", "home_turn", "home_attempt", "holder", "epoch")}
                if access.context_entry is not None:
                    require(type(access.context_entry) is ContextEntry,'Typed Context entry required')
                    args['entry_protocol']=access.context_entry.bind(access.subject.to_database(),identity.encode(),
                        access.home_turn,access.work,access.configuration)
                state = self._append(None, identity, access.subject, "claim", dict(args, lease_ms=self.lease_ms))
            return ScenePermit.of(state)

    def advance(self, access, permit, action, args):
        self._access(access)
        require(action in ("seal","renew","finish","suspend","checkpoint"),"Transition belongs to recovery owner")
        with immediate_transaction(self.connection):
            old = self.check(access, permit)
            if action=="seal":
                from .dependency_repository import DependencyRepository
                manifest=validate_snapshot(args,old)
                require(DependencyRepository(self.connection).get(manifest.target)==manifest,"Scene seal lacks accepted dependencies")
                chain=BudgetRepository(self.connection).read(args["chain"])
                require(chain is not None and chain["subject"]==old["subject"]
                        and chain["work"]==old["work"] and chain["capability"]==old["capability"],"Foreign Scene budget chain")
            return self._append(old, permit.scene, access.subject, action, args)

    def audit_recovery_state(self):
        """Stream legal history, including all heartbeat pages, into scratch SQLite."""
        owns = not self.connection.in_transaction
        if owns:
            self.connection.execute("BEGIN")
        scratch = sqlite3.connect(":memory:")
        scratch.execute("CREATE TABLE heads(id TEXT PRIMARY KEY,data TEXT,seq INTEGER) WITHOUT ROWID")
        scratch.execute("CREATE UNIQUE INDEX active_subject ON heads(json_extract(data,'$.subject')) "
                        "WHERE json_extract(data,'$.status') IN ('preparing','running')")
        events = sealed = attempts = 0
        try:
            subject = SubjectIdentityRepository(self.connection).resolve_silas().id.to_database()
            for row in self.connection.execute("SELECT * FROM mind_scene_events ORDER BY seq"):
                events += 1
                require(row["seq"] == events and row["subject_id"] == subject, "Broken Scene history")
                command, state = self.event(row)
                prior = scratch.execute("SELECT data FROM heads WHERE id=?", (state["id"],)).fetchone()
                expected = transition(command, decode(prior[0],65536) if prior else None)
                require(expected == state, "Invalid Scene history transition")
                attempts += command["action"] in ("claim", "resume")
                if command["action"] == "seal":
                    sealed += 1
                    require(self.snapshot(SceneId(uuid.UUID(state["id"]))) == command["args"], "Missing sealed input")
                scratch.execute("INSERT INTO heads VALUES(?,?,?) ON CONFLICT(id) DO UPDATE SET data=excluded.data,seq=excluded.seq",
                                (state["id"],canonical(state),events))
            heads = 0
            for row in self.connection.execute("SELECT * FROM mind_scenes ORDER BY id"):
                heads += 1
                expected = scratch.execute("SELECT data,seq FROM heads WHERE id=?", (row["id"],)).fetchone()
                require(expected is not None and tuple(expected) == (row["data_json"],row["event_seq"]), "Missing/changed Scene head")
                state = decode(row["data_json"],65536)
                from .scene_recovery import inspect_effects
                inspect_effects(self.connection,SceneId(uuid.UUID(state["id"])),_full_history=True)
                if state["home_turn"]:
                    home = self.connection.execute("SELECT execution_protocol FROM turns WHERE id=?", (state["home_turn"],)).fetchone()
                    require(home is not None and home[0] == "scene-v1", "Missing Home delegation")
            require(heads == scratch.execute("SELECT COUNT(*) FROM heads").fetchone()[0], "Deleted Scene head")
            require(sealed == self.connection.execute("SELECT COUNT(*) FROM mind_scene_inputs").fetchone()[0], "Orphan Scene input")
            return events, heads, attempts, sealed
        except (KeyError, TypeError, RecursionError) as error:
            raise SceneError("Malformed Scene history") from error
        finally:
            scratch.close()
            if owns:
                self.connection.rollback()
