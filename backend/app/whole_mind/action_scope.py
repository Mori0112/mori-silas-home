"""Narrow Capability Scope owner and its sole Provisional Constraint registry.

Only controlled-inbox/publish_note is governed here. No consent or life promise.
"""
import uuid
from .scene import canonical, decode, digest, require, keys
from .action import identity, target


def stored(connection, table, identifier):
    row = connection.execute(f"SELECT * FROM {table} WHERE id=?", (identifier,)).fetchone()
    if row is None:
        return None
    v = decode(row["data_json"], 131072)
    require(v["id"] == row["id"] and digest(v) == row["digest"], "Corrupt immutable owner record")
    return v


def insert(connection, table, value, binding):
    require(connection.in_transaction, "Owner acceptance transaction required")
    connection.execute(f"INSERT INTO {table} VALUES(?,?,?,?,?)",
        (value["id"], value["subject"], binding, canonical(value), digest(value)))


class ConstraintRegistry:
    def __init__(self, connection):
        self.connection = connection

    def pending(self, effect):
        v = dict(contract="provisional-publish-constraint-v1", id=identity(effect["scene"], "constraint"),
            subject=effect["subject"], effect=effect["id"], action=effect["action"], target=effect["target"],
            operation="publish_note", source_owner="controlled-capability-scope-v1")
        insert(self.connection, "mind_provisional_constraints", v, effect["id"])
        return v

    def active(self, subject, destination):
        # Foreground bound applies to simultaneous reasons, not historical pages.
        rows = self.connection.execute("SELECT c.* FROM mind_provisional_constraints c WHERE subject_id=? "
            "AND json_extract(data_json,'$.target')=? AND NOT EXISTS(SELECT 1 FROM mind_constraint_resolutions r "
            "WHERE r.constraint_id=c.id) ORDER BY c.id LIMIT 5", (subject, destination)).fetchall()
        require(len(rows) <= 4, "Active constraint work bound")
        return [stored(self.connection, "mind_provisional_constraints", r["id"]) for r in rows]

    def resolve(self, effect, outcome, disposition):
        require(self.connection.in_transaction and disposition in ("activated", "terminal_nonoccurrence"), "Scope owner resolution required")
        cid = identity(effect["scene"], "constraint")
        v = dict(contract="scope-constraint-resolution-v1", id=identity(effect["scene"], "resolution"),
            subject=effect["subject"], constraint=cid, effect=effect["id"], outcome=outcome["id"], disposition=disposition)
        old = stored(self.connection, "mind_constraint_resolutions", v["id"])
        if old is not None:
            require(old == v, "Conflicting constraint resolution")
            return
        insert(self.connection, "mind_constraint_resolutions", v, cid)


class CapabilityScopeRepository:
    def __init__(self, connection):
        self.connection = connection
        self.registry = ConstraintRegistry(connection)

    @staticmethod
    def event(row):
        v = decode(row["data_json"], 16384)
        keys(v, "contract subject target generation blocked reason effect event")
        require(v["contract"] == "controlled-capability-scope-v1" and type(v["blocked"]) is bool
                and (v["subject"], v["target"], v["generation"], v["event"]) ==
                    (row["subject_id"], row["target"], row["generation"], row["event_id"])
                and digest(v) == row["digest"], "Corrupt capability scope")
        scope, destination = v["target"].split(":",1)
        require(scope in ("publish", "notice"), "Unknown capability scope")
        if scope == "publish": target(destination)
        else: require(str(uuid.UUID(destination)) == destination, "Invalid notice scope")
        require(v["reason"] in ("accepted", "pending", "delivered", "nonoccurrence", "boundary_restriction", "notice_accept", "notice_cancel"), "Unknown scope transition")
        return v

    def read(self, subject, destination, *, scope="publish"):
        row = self.connection.execute("SELECT * FROM mind_capability_scope_events WHERE subject_id=? AND target=? "
            "ORDER BY generation DESC LIMIT 1", (subject, scope+":"+destination)).fetchone()
        return self.event(row) if row else None

    def append(self, subject, destination, reason, effect=None, *, scope="publish"):
        require(self.connection.in_transaction, "Scope owner accepting transaction required")
        prior = self.read(subject, destination, scope=scope)
        blocked = bool(prior and prior["blocked"]) or reason in ("delivered", "boundary_restriction", "notice_cancel")
        v = dict(contract="controlled-capability-scope-v1", subject=subject, target=scope+":"+destination,
            generation=prior["generation"]+1 if prior else 1, blocked=blocked,
            reason=reason, effect=effect, event=str(uuid.uuid4()))
        self.connection.execute("INSERT INTO mind_capability_scope_events VALUES(?,?,?,?,?,?)",
            (subject, v["target"], v["generation"], v["event"], canonical(v), digest(v)))
        return v

    def accept(self, action):
        """T1 only, after current Scene and exact output have been accepted."""
        s, t = action["subject"], action["target"]
        previous = self.read(s, t)
        require(not previous or not previous["blocked"], "Named publish scope restricted")
        require(not self.registry.active(s, t), "Named scope has pending restriction")
        action["prior_scope_generation"] = previous["generation"] if previous else 0
        action["delivery_generation"] = None
        if action["operation"] == "announce_scope_restriction":
            effect = dict(contract="pending-publish-restriction-v1", id=identity(action["scene"], "scope-effect"),
                subject=s, scene=action["scene"], action=action["id"], target=t, operation="publish_note")
            insert(self.connection, "mind_pending_scope_effects", effect, action["id"])
            self.registry.pending(effect)
            current = self.append(s, t, "pending", effect["id"])
            notice = self.append(s, action["id"], "notice_accept", effect["id"], scope="notice")
            action["delivery_generation"] = notice["generation"]
        else:
            current = previous or self.append(s, t, "accepted")
        return current["generation"]

    def permits(self, action):
        current = self.read(action["subject"], action["target"])
        constraints = self.registry.active(action["subject"], action["target"])
        if action["operation"] == "publish_note":
            return (current is not None and not current["blocked"]
                    and current["generation"] == action["scope_generation"] and not constraints)
        # Only this exact notice may deliver its own accepted restriction.
        notice = self.read(action["subject"], action["id"], scope="notice")
        return (notice is not None and not notice["blocked"] and notice["generation"] == action["delivery_generation"]
                and len(constraints) == 1 and constraints[0]["action"] == action["id"])

    def observe(self, action, outcome):
        if action["operation"] != "announce_scope_restriction" or outcome["fact"] not in ("delivered", "terminal_absent"):
            return
        effect = stored(self.connection, "mind_pending_scope_effects", identity(action["scene"], "scope-effect"))
        require(effect is not None, "Missing pending scope owner effect")
        old = stored(self.connection, "mind_constraint_resolutions", identity(action["scene"], "resolution"))
        disposition = "activated" if outcome["fact"] == "delivered" else "terminal_nonoccurrence"
        if old:
            require(old["disposition"] == disposition, "Conflicting scope fact")
            return
        self.append(action["subject"], action["target"], "delivered" if disposition == "activated" else "nonoccurrence", effect["id"])
        self.registry.resolve(effect, outcome, disposition)
