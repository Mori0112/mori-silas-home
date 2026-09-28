"""Closed controlled-inbox protocol. No arbitrary URL, speech classification or DSL."""
from dataclasses import dataclass
import uuid

from .scene import canonical, digest, require, integer, keys

CAPABILITY = "controlled-action-v1"
DECISION = "home-action-decision-v1"
OUTPUT = "controlled-action-output-v1"
COMMIT = "controlled-action-commit-v1"
CONTRACT = "controlled-inbox-action-v1"
OPERATIONS = ("publish_note", "announce_scope_restriction")
MAX_WIRE = 65536
MAX_EVIDENCE = 16384
PAGE = 32
LEASE_MS = 30000
PERMISSIONS = frozenset(("accept:publish_note", "accept:announce_scope_restriction", "dispatch", "query", "retry",
    "accounting", "evidence", "boundary", "boundary:cancel_action", "boundary:restrict_publish", "pump"))


@dataclass(frozen=True)
class ActionGateSnapshot:
    operations: frozenset[str] = frozenset()
    targets: frozenset[str] = frozenset()
    generation: str = "action-off-v1"

    def __post_init__(self):
        require(type(self.operations) is frozenset and self.operations <= PERMISSIONS
                and type(self.targets) is frozenset and len(self.targets) <= 4
                and type(self.generation) is str and 0 < len(self.generation) <= 128, "Invalid Action gate snapshot")
        for item in self.targets:
            target(item)


@dataclass(frozen=True)
class ActionId:
    value: uuid.UUID

    def __post_init__(self):
        require(type(self.value) is uuid.UUID, "Typed ActionId required")

    def encode(self):
        return str(self.value)


@dataclass(frozen=True)
class IntentId:
    value: uuid.UUID

    def __post_init__(self):
        require(type(self.value) is uuid.UUID, "Typed IntentId required")

    def encode(self):
        return str(self.value)


@dataclass(frozen=True)
class DeliveryPermit:
    action: ActionId
    subject: object
    worker: str
    epoch: int
    fence: int


def identity(scene, kind):
    return str(uuid.uuid5(uuid.UUID(scene), "controlled-action-v1:" + kind))


def target(value):
    require(type(value) is str and 1 <= len(value) <= 64
            and all(c in "abcdefghijklmnopqrstuvwxyz0123456789-_" for c in value), "Invalid named inbox target")
    return value


def validate_effect(value):
    keys(value, "type operation target content reason")
    require(value["type"] == "action-decision-v1" and value["operation"] in OPERATIONS,
            "Unsupported action/speech authority")
    target(value["target"])
    require(type(value["content"]) is str and 0 < len(value["content"].encode()) <= 4096
            and type(value["reason"]) is str and 0 < len(value["reason"].encode()) <= 4096, "Unbounded action effect")
    if value["operation"] == "announce_scope_restriction":
        require(value["content"] == "停止在本命名范围发布便笺", "Restriction notice is a closed operation")
    return value


def validate_output(value):
    from ..turn_service import _normalize_provider_output
    keys(value, "contract reply effects reply_basis speech")
    require(value["contract"] == OUTPUT and value["reply_basis"] in ("decision", "independent")
            and value["speech"] == "declared-controlled-operation", "Unsupported action output protocol")
    require(len(canonical(value).encode()) <= 65536, "Unbounded action output")
    _normalize_provider_output(value["reply"])
    require(type(value["effects"]) is list and len(value["effects"]) <= 1, "At most one declared Action per step")
    if value["effects"]:
        require(value["reply_basis"] == "decision", "Action reply must retain its declared dependence")
        validate_effect(value["effects"][0])
        # Controlled v1 has one ordinary acknowledgment, not a free-form speech channel.
        require(value["reply"] == [dict(role="silas",type="text",content="受控交付已登记。",metadata={})],
                "Unsupported ordinary acknowledgment for controlled action")
    else:
        require(value["reply_basis"] == "independent", "Missing declared Action")
    return value


def transition(old, command):
    """Outbox lifecycle only; authorship and domain truth belong to their owners."""
    keys(command, "kind args now")
    now = integer(command["now"])
    kind, a = command["kind"], command["args"]
    if old is None:
        require(kind == "prepare" and a == {}, "Outbox needs accepted obligation")
        return dict(version=1, updated=now, fence=0, epoch=0, worker=None, deadline=0,
                    cancelled=False, conflict=False, delivery="prepared", attempt=0, reservation=None, request=None)
    require(now >= old["updated"], "Delivery clock rollback")
    s = dict(old, version=old["version"]+1, updated=now)
    if kind == "claim":
        keys(a, "worker epoch")
        require(type(a["worker"]) is str and len(a["worker"]) == 36 and integer(a["epoch"]) > 0,
                "Invalid delivery holder")
        require(a["epoch"] >= old["epoch"] and (old["worker"] is None or now >= old["deadline"]
                or a["epoch"] > old["epoch"]), "Delivery already held")
        s.update(worker=a["worker"], epoch=a["epoch"], fence=old["fence"]+1, deadline=now+LEASE_MS)
    elif kind == "cancel":
        keys(a, "reason")
        require(type(a["reason"]) is str and 0 < len(a["reason"]) <= 1024, "Missing cancellation reason")
        s["cancelled"] = True
    elif kind == "release":
        require(a == {}, "Malformed holder release")
        s.update(worker=None, deadline=0)
    elif kind == "cancel_unsent":
        require(a == {} and old["cancelled"] and old["delivery"] == "prepared", "Not proved unsent")
        s["delivery"] = "terminal_absent"
    elif kind == "evidence_conflict":
        keys(a, "reservation evidence")
        require(type(a["evidence"]) is dict and len(canonical(a["evidence"]).encode()) <= MAX_EVIDENCE, "Unbounded conflict evidence")
        s["conflict"] = True
    elif kind == "reserve":
        keys(a, "reservation request mode")
        require(a["mode"] in ("dispatch", "query") and type(a["request"]) is dict, "Unknown dispatch mode")
        require(len(canonical(a["request"]).encode()) <= MAX_WIRE, "Final payload too large")
        require(old["reservation"] is None, "Unfinished prior dispatch reservation")
        require(not old["cancelled"] or a["mode"] == "query", "Cancelled dispatch")
        s.update(reservation=a["reservation"], request=a["request"], attempt=old["attempt"]+1)
    elif kind == "handoff":
        keys(a, "reservation")
        require(old["worker"] is not None and now < old["deadline"], "Historical delivery holder expired")
        require(a["reservation"] == old["reservation"] and old["request"] is not None, "Unknown dispatch binding")
        require(old["delivery"] not in ("delivered", "terminal_absent") or old["request"]["mode"] == "query", "Terminal action")
        if old["delivery"] == "prepared" and old["request"]["mode"] == "dispatch":
            s["delivery"] = "unknown"
    elif kind in ("release_unsent", "retain_unknown"):
        keys(a, "reservation")
        require(a["reservation"] == old["reservation"], "Wrong unsent reservation")
        s.update(reservation=None, request=None)
    elif kind == "observe":
        keys(a, "delivery reservation")
        require(a["delivery"] in ("unknown", "accepted", "effect", "delivered", "terminal_absent"), "Unknown observation")
        require(not (old["delivery"] in ("effect","delivered") and a["delivery"] == "terminal_absent")
                and not(old["delivery"] == "terminal_absent" and a["delivery"] in ("effect", "delivered")), "Conflicting terminal fact")
        rank = {"prepared":0,"unknown":0,"accepted":1,"effect":2,"delivered":3,"terminal_absent":3}
        if rank[a["delivery"]] >= rank[old["delivery"]] and not(old["delivery"]=="prepared" and a["delivery"]=="unknown"):
            s["delivery"] = a["delivery"]
        if a["reservation"] == old["reservation"]:
            s.update(reservation=None, request=None)
    else:
        require(False, "Unknown Outbox transition")
    for name in ("version", "fence", "deadline", "attempt"):
        integer(s[name])
    return s
