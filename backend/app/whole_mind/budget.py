"""Closed byte/call accounting protocol. No prices, policy language or domain owner."""
from __future__ import annotations

import hashlib
import json
import uuid
from dataclasses import dataclass
from typing import Protocol

from .identity import SubjectId

CONTRACT = "home-budget-v1"
UNIT = "canonical-utf8-input-output-bytes-and-dispatch-count-v1"
MAX_INTEGER = 2**53 - 1
MAX_DEPTH = 8
MAX_POOLS = MAX_DEPTH + 2
MAX_COMMAND_BYTES = 65536
ZERO = [0, 0, 0]
NAMESPACE = uuid.uuid5(uuid.NAMESPACE_URL, "https://mori-silas.invalid/budget/v1")


class BudgetError(ValueError):
    pass


def require(condition, reason):
    if not condition:
        raise BudgetError(reason)


def integer(value):
    require(type(value) is int and 0 <= value <= MAX_INTEGER, "Invalid budget integer")
    return value


def text(value):
    require(type(value) is str and 0 < len(value.encode("utf-8")) <= 1024, "Invalid budget text")
    return value


def units(value):
    require(type(value) is list and len(value) == 3, "Invalid resource vector")
    return [integer(n) for n in value]


def add(a, b):
    return units([x + y for x, y in zip(units(a), units(b))])


def subtract(a, b):
    return units([x - y for x, y in zip(units(a), units(b))])


def fits(a, b):
    return all(x <= y for x, y in zip(units(a), units(b)))


def canonical(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False, allow_nan=False, separators=(",", ":"))


def decode(raw, maximum=MAX_COMMAND_BYTES):
    require(type(raw) is str and len(raw.encode("utf-8")) <= maximum, "Budget record too large")
    try:
        value = json.loads(raw)
        require(canonical(value) == raw, "Noncanonical budget encoding")
    except (TypeError, ValueError, RecursionError) as error:
        raise BudgetError("Invalid budget encoding") from error
    return value


def keys(value, names):
    require(type(value) is dict and set(value) == set(names.split()), "Unknown/missing budget fields")


def digest(value):
    return hashlib.sha256(canonical(value).encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class BudgetOperationId:
    value: uuid.UUID

    def __post_init__(self):
        require(type(self.value) is uuid.UUID, "Expected budget operation identity")


@dataclass(frozen=True)
class BudgetChainId:
    value: uuid.UUID

    def __post_init__(self):
        require(type(self.value) is uuid.UUID, "Expected budget chain identity")

    def encode(self):
        return "chain:" + str(self.value)


def issued(kind, material):
    return kind + ":" + str(uuid.uuid5(NAMESPACE, canonical(material)))


@dataclass(frozen=True)
class BudgetCommand:
    operation: BudgetOperationId
    subject: SubjectId
    action: str
    arguments: str
    authorization: str

    def encode(self):
        require(type(self.operation) is BudgetOperationId and type(self.subject) is SubjectId,
                "Typed budget/subject identity required")
        return {"contract": CONTRACT, "operation": str(self.operation.value),
                "subject": self.subject.to_database(), "action": text(self.action),
                "args": decode(self.arguments), "authorization": text(self.authorization)}


class WorkAdmissionAuthority(Protocol):
    """Trusted local composition, never deserialized from HTTP/provider data.

    Resolve exact, currently authorized commands including independent-work and
    retry permission. Calls are bounded local checks, including the final check
    in a short transaction. The budget runtime cannot authorize these commands.
    """
    enabled: bool

    def resolve(self, operation: BudgetOperationId) -> BudgetCommand | None: ...


def transition(command, read):
    """Deterministic bounded reducer, shared by writes and independent history replay.

    read returns a fresh snapshot. Only changed objects are returned; no DB writes
    occur here. Persisted history never needs today's quota/config/authority.
    """
    keys(command, "contract operation subject action args authorization")
    require(command["contract"] == CONTRACT, "Unknown budget contract")
    subject = SubjectId.from_database(command["subject"]).to_database()
    require(str(uuid.UUID(command["operation"])) == command["operation"], "Noncanonical operation")
    text(command["authorization"])
    a, action = command["args"], command["action"]
    changes = {}

    def get(identifier, kind=None):
        text(identifier)
        value = changes.get(identifier) or read(identifier)
        require(value is not None, "Missing budget object")
        require(value["id"] == identifier and (kind is None or value["kind"] == kind), "Wrong budget identity")
        integer(value["version"])
        return dict(value)

    def put(value):
        identifier = value["id"]
        before = read(identifier)
        value["version"] = integer((before["version"] if before else 0) + 1)
        require(len(canonical(value).encode("utf-8")) <= 16384, "Budget object too large")
        changes[identifier] = value
        return value

    def own(identifier, kind):
        value = get(identifier, kind)
        require(value["subject"] == subject, "Cross-subject budget request")
        return value

    def live(epoch, spend=True):
        c = get("control", "control")
        require(integer(epoch) == c["epoch"], "Stale execution fence")
        if spend:
            require(not c["quarantined"], "Restore requires consumption reconciliation")
        return c

    def pool(identifier, cap, window=None):
        cap = units(cap)
        previous = read(identifier)
        if previous is not None:
            p = get(identifier, "pool")
            require(p["cap"] == cap and p["window"] == window and p["unit"] == UNIT,
                    "Configuration cannot reset/reprice an existing pool")
            return p
        return {"id": identifier, "kind": "pool", "cap": cap, "held": ZERO.copy(),
                "used": ZERO.copy(), "window": window, "unit": UNIT}

    result = {}
    if action == "start":
        keys(a, "continuity backup configuration window_ms")
        require(a["continuity"] in ("same_store", "restored"), "Unknown continuity evidence")
        text(a["configuration"])
        require(integer(a["window_ms"]) > 0, "Invalid window")
        require((a["backup"] is None) == (a["continuity"] == "same_store"), "Missing restore identity")
        if a["backup"] is not None:
            text(a["backup"])
        old = read("control")
        if old:
            require(old["window_ms"] == a["window_ms"], "Window policy cannot reset accounting")
        c = {"id": "control", "kind": "control", "epoch": integer((old["epoch"] if old else 0) + 1),
             "configuration": a["configuration"], "window_ms": a["window_ms"],
             "watermark": old["watermark"] if old else 0,
             "quarantined": (a["continuity"] == "restored" and not (old and old.get("cleared_backup") == a["backup"])) or bool(old and old["quarantined"]),
             "backup": a["backup"] if a["backup"] is not None else (old["backup"] if old else None),
             "cleared_backup": old.get("cleared_backup") if old else None}
        result = put(c)
    elif action == "reconcile_restore":
        keys(a, "epoch backup proof conclusion")
        c = live(a["epoch"], False)
        require(c["quarantined"] and a["backup"] == c["backup"], "Wrong restore scope")
        text(a["proof"])
        # No external reconciler is installed. The trusted port may attest the
        # narrow no-post-snapshot-spend case; other gaps stay quarantined.
        require(a["conclusion"] == "verified_no_post_snapshot_spend", "Unreconciled restore gap")
        c["quarantined"] = False
        c["cleared_backup"] = a["backup"]
        result = put(c)
    elif action == "admit":
        keys(a, "epoch work issuer parent background capability cap")
        live(a["epoch"])
        text(a["work"]); text(a["issuer"]); text(a["capability"]); units(a["cap"])
        require(type(a["background"]) is bool, "Invalid background scope")
        identity = issued("chain", [subject, a["issuer"], a["work"]])
        parent = own(a["parent"], "chain") if a["parent"] else None
        require(parent is None or (parent["capability"] == a["capability"]
                and (not parent["background"] or a["background"])), "Child widened scope")
        inherited = parent["pools"] if parent else []
        require(len(inherited) < MAX_DEPTH and identity not in (parent["ancestors"] if parent else []), "Parent depth/cycle")
        if parent:
            require(fits(a["cap"], get("pool:" + parent["id"], "pool")["cap"]), "Child widened cap")
        chain = {"id": identity, "kind": "chain", "subject": subject, "work": a["work"],
                 "issuer": a["issuer"], "parent": a["parent"], "root": parent["root"] if parent else identity,
                 "ancestors": (parent["ancestors"] + [parent["id"]]) if parent else [],
                 "pools": inherited + ["pool:" + identity], "background": a["background"],
                 "capability": a["capability"], "initial_cap": a["cap"], "version": 1}
        old = read(identity)
        if old:
            require(old == chain, "Work admission conflict")
            result = old
        else:
            put(pool("pool:" + identity, a["cap"]))
            result = put(chain)
    elif action == "reserve":
        keys(a, "epoch chain attempt payload input output unit configuration now_ms home_cap background_cap request_limit")
        chain = own(a["chain"], "chain")
        c = live(a["epoch"])
        text(a["attempt"])
        require(a["unit"] == UNIT and a["configuration"] == c["configuration"], "Unknown unit/stale configuration")
        require(type(a["payload"]) is str and len(a["payload"]) == 64
                and all(x in "0123456789abcdef" for x in a["payload"]), "Invalid request digest")
        amount = units([1, a["input"], a["output"]])
        require(integer(a["input"] + a["output"]) <= integer(a["request_limit"]), "Aggregate request limit")
        window = max(integer(a["now_ms"]) // c["window_ms"], c["watermark"])
        identity = issued("reservation", [chain["id"], a["attempt"]])
        binding = {k: a[k] for k in ("epoch", "chain", "attempt", "payload", "input", "output", "unit", "configuration")}
        old = read(identity)
        if old:
            require(old["binding"] == binding, "Attempt payload/fence conflict")
            result = old
        else:
            pools = [get(p, "pool") for p in chain["pools"]]
            pools.append(pool("home:" + str(window), a["home_cap"], window))
            if chain["background"]:
                pools.append(pool("background:" + str(window), a["background_cap"], window))
            require(len(pools) <= MAX_POOLS and len({p["id"] for p in pools}) == len(pools), "Invalid pool set")
            for p in pools:
                total = add(add(p["used"], p["held"]), amount)
                require(fits(total, p["cap"]), "Budget exhausted")
                p["held"] = add(p["held"], amount)
                put(p)
            c["watermark"] = window
            put(c)
            result = put({"id": identity, "kind": "reservation", "subject": subject,
                "binding": binding, "window": window, "pools": [p["id"] for p in pools],
                "state": "reserved", "debit": amount, "floor": ZERO.copy(), "usage": None,
                "evidence": None, "reason": None})
    elif action in ("handoff", "cancel", "unknown", "settle"):
        common = "reservation expected_version"
        extra = {"handoff": "epoch payload", "cancel": "reason", "unknown": "reason floor evidence", "settle": "usage evidence unit"}[action]
        keys(a, common + " " + extra)
        r = own(a["reservation"], "reservation")
        require(integer(a["expected_version"]) == r["version"], "Stale reservation version")
        if action == "handoff":
            c = live(a["epoch"])
            require(r["binding"]["epoch"] == c["epoch"] and r["binding"]["configuration"] == c["configuration"], "Stale permit")
            require(a["payload"] == r["binding"]["payload"] and r["state"] == "reserved", "Permit already consumed or changed")
            for pid in r["pools"]:
                p = get(pid, "pool")
                require(fits(add(p["used"], p["held"]), p["cap"]), "Pool debt blocks unsent handoff")
            r["state"] = "handed_off"
        elif action == "cancel":
            text(a["reason"])
            require(r["state"] == "reserved", "Cancellation guarantee lost")
            for pid in r["pools"]:
                p = get(pid, "pool"); p["held"] = subtract(p["held"], r["debit"]); put(p)
            r.update(state="cancelled_unsent", reason=a["reason"])
        elif action == "unknown":
            text(a["reason"]); text(a["evidence"]); units(a["floor"])
            require(r["state"] in ("handed_off", "unknown"), "Invalid unknown transition")
            floor = [max(x, y) for x, y in zip(r["floor"], a["floor"])]
            debit = [max(x, y) for x, y in zip(r["debit"], floor)]
            for pid in r["pools"]:
                p = get(pid, "pool"); p["held"] = add(p["held"], subtract(debit, r["debit"])); put(p)
            r.update(state="unknown", reason=a["reason"], floor=floor, debit=debit, evidence=a["evidence"])
        else:
            text(a["evidence"]); units(a["usage"])
            require(a["unit"] == UNIT and r["state"] in ("handed_off", "unknown"), "Invalid settlement")
            require(fits(r["floor"], a["usage"]), "Usage conflicts with known consumption")
            for pid in r["pools"]:
                p = get(pid, "pool")
                p["held"] = subtract(p["held"], r["debit"])
                p["used"] = add(p["used"], a["usage"])
                put(p)
            r.update(state="settled", usage=a["usage"], evidence=a["evidence"])
        result = put(r)
    elif action == "escalate":
        keys(a, "epoch chain expected_version cap reason approved home_cap background_cap")
        chain = own(a["chain"], "chain")
        live(a["epoch"]); text(a["reason"]); units(a["cap"])
        require(type(a["approved"]) is bool, "Invalid approval")
        p = get("pool:" + chain["id"], "pool")
        require(integer(a["expected_version"]) == p["version"], "Stale pool version")
        ceilings = [a["home_cap"]] + ([a["background_cap"]] if chain["background"] else [])
        ceilings.extend(get(pid, "pool")["cap"] for pid in chain["pools"][:-1])
        allowed = a["approved"] and fits(p["cap"], a["cap"]) and all(fits(a["cap"], cap) for cap in ceilings)
        if allowed:
            p["cap"] = a["cap"]; put(p)
        result = {"approved": allowed, "chain": chain["id"], "old": p["cap"] if not allowed else read(p["id"])["cap"], "requested": a["cap"], "reason": a["reason"]}
    else:
        raise BudgetError("Unknown budget operation")
    require(len(changes) <= 20, "Budget mutation work bound")
    return changes, result
