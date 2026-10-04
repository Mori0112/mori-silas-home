"""Bounded Scene lifecycle protocol; no psychological or Action authority."""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
import uuid

from .identity import SubjectId
from .dependency import InputManifest

CONTRACT = "home-scene-v1"
CONTEXT_ENTRY_CONTRACT = "home-context-scene-v2"
NAMESPACE = uuid.uuid5(uuid.NAMESPACE_URL, "https://mori-silas.invalid/scene/v1")
MAX_SNAPSHOT_BYTES = 1048576
MAX_EVENT_BYTES = 2 * MAX_SNAPSHOT_BYTES + 131072
MAX_CHECKPOINT_BYTES = 32768
MAX_ATTEMPTS = 129
ACTIVE = ("preparing", "running")


class SceneError(ValueError):
    pass


def require(condition, reason):
    if not condition:
        raise SceneError(reason)


def integer(value):
    require(type(value) is int and 0 <= value <= 2**53 - 1, "Invalid Scene integer")
    return value


def text(value):
    require(type(value) is str and 0 < len(value.encode("utf-8")) <= 1024, "Invalid Scene text")
    return value


def canonical(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False, allow_nan=False, separators=(",", ":"))


def decode(raw, maximum=MAX_EVENT_BYTES):
    require(type(raw) is str and len(raw.encode("utf-8")) <= maximum, "Scene record exceeds bound")
    try:
        value = json.loads(raw)
        require(canonical(value) == raw, "Unsupported/noncanonical Scene encoding")
        return value
    except (TypeError, ValueError, RecursionError) as error:
        raise SceneError("Malformed Scene record") from error


def digest(value):
    return hashlib.sha256(canonical(value).encode("utf-8")).hexdigest()


def keys(value, expected):
    require(type(value) is dict and set(value) == set(expected.split()), "Unknown/missing Scene fields")


@dataclass(frozen=True)
class SceneId:
    value: uuid.UUID

    def __post_init__(self):
        require(type(self.value) is uuid.UUID, "Typed Scene identity required")

    def encode(self):
        return str(self.value)


@dataclass(frozen=True)
class AttemptId:
    value: uuid.UUID

    def __post_init__(self):
        require(type(self.value) is uuid.UUID, "Typed Attempt identity required")

    def encode(self):
        return str(self.value)


def scene_id(subject, entry, key):
    require(type(subject) is SubjectId, "Typed Subject required")
    return SceneId(uuid.uuid5(NAMESPACE, canonical([subject.to_database(), text(entry), text(key)])))


def attempt_id(scene, fence):
    return AttemptId(uuid.uuid5(uuid.UUID(scene), "attempt:" + str(integer(fence))))


@dataclass(frozen=True)
class ScenePermit:
    subject: SubjectId
    scene: SceneId
    attempt: AttemptId
    fence: int
    epoch: int
    holder: str

    @classmethod
    def of(cls, state):
        return cls(SubjectId.from_database(state["subject"]), SceneId(uuid.UUID(state["id"])),
                   AttemptId(uuid.UUID(state["attempt"])), state["fence"], state["epoch"], state["holder"])


@dataclass(frozen=True)
class ContextEntry:
    """Closed app-issued identity, not a permission or a caller-decoded grant."""
    def profile(self):
        return dict(contract='context-call-profile-v1',
                    read='recent-conversation-disclosure-v1',purpose='recent-conversation')

    def bind(self, subject, identity, home_turn, work, configuration):
        return dict(contract='context-entry-v1',subject=subject,scene=identity,
                    home_turn=home_turn,work=work,configuration=configuration,profile=self.profile())


def context_entry(state):
    if 'entry_protocol' not in state:
        return None  # Preserve the exact old state, not a default current binding.
    value=state['entry_protocol']
    keys(value,'contract subject scene home_turn work configuration profile')
    require(state['entry']=='chat' and state['capability']=='controlled-context-v1',
            'Foreign Context entry capability')
    expected=ContextEntry().bind(state['subject'],state['id'],state['home_turn'],
                                 state['work'],state['configuration'])
    require(value==expected,'Unknown/foreign Context entry protocol')
    return value


def context_declarations(capability):
    critical = ["current_scene", "current_sources", "current_capability", "budget"]
    if capability == 'controlled-context-v1':
        return {'required':['accepted_batch'], 'optional':{'recent':'named-current-grant','recall':'query-only'},
                'authority_critical':critical}
    if capability == "controlled-action-v1":
        critical += ["current_action_grant", "named_scope_constraints", "decision_freshness", "exact_delivery_delegation"]
    return {"required": ["accepted_batch"], "optional": {"history": "not_installed"}, "authority_critical": critical}


def validate_snapshot(value, state):
    context_entry(state)
    if value.get('contract') == 'formation-scene-input-v1':
        from .formation_input import validate_snapshot as validate_formation_snapshot
        return validate_formation_snapshot(value,state)
    if value.get('contract') in ('memory-scene-input-v1','formation-memory-review-v1'):
        from .memory_input import validate_snapshot as validate_memory_snapshot
        return validate_memory_snapshot(value, state)
    keys(value, "contract scene subject chain manifest messages declarations configuration capability recovery escalation")
    require(value["contract"] == CONTRACT and value["scene"] == state["id"]
            and value["subject"] == state["subject"] and value["configuration"] == state["configuration"]
            and value["capability"] == state["capability"], "Foreign Snapshot binding")
    text(value["chain"])
    require(value["declarations"] == context_declarations(state["capability"]),
            "Unsupported Context declaration")
    require(value["recovery"] == "same-scene-owner-readback-v1"
            and value["escalation"] == "original-chain-explicit-authority-only", "Unknown Scene policies")
    messages = value["messages"]
    require(type(messages) is list and 1 <= len(messages) <= 16, "Incomplete/unbounded Scene batch")
    require(len(canonical(messages).encode("utf-8")) <= MAX_SNAPSHOT_BYTES, "Snapshot body exceeds bound")
    manifest = InputManifest.decode(value["manifest"])
    require(manifest.target.owner == "scene" and manifest.target.contract == CONTRACT
            and str(manifest.target.identity) == state["id"] and manifest.target.version == 1
            and manifest.target.subject.to_database() == state["subject"], "Foreign Scene manifest")
    require(len(manifest.inputs) == len(messages), "Incomplete Scene input manifest")
    ids = set()
    for message, item in zip(messages, manifest.inputs):
        keys(message, "id client_id version role type content metadata created_at_ms evidence")
        text(message["id"]); text(message["client_id"]); integer(message["version"]); integer(message["created_at_ms"])
        require(message["id"] not in ids and message["role"] == "mori" and message["type"] in ("text", "link")
                and type(message["content"]) is str and type(message["metadata"]) is dict, "Invalid Snapshot member")
        ids.add(message["id"])
        from .dependency import pin_value
        require(message["evidence"] == pin_value(item.pin) and item.role.value == "semantic_content", "Changed evidence pin")
    return manifest


def transition(command, old):
    """Pure reducer used both at acceptance and by independent history replay."""
    keys(command, "contract scene subject action now expected args")
    require(command["contract"] in (CONTRACT,CONTEXT_ENTRY_CONTRACT), "Unknown Scene contract")
    bound=command["contract"]==CONTEXT_ENTRY_CONTRACT
    if old is not None:
        require(bound==('entry_protocol' in old),'Scene entry protocol cannot change')
        context_entry(old)
    now = integer(command["now"]); expected = integer(command["expected"])
    action, args = command["action"], command["args"]
    if old is None:
        require(action == "claim" and expected == 0, "Scene does not exist")
        keys(args, "entry key work configuration capability home_turn home_attempt holder epoch lease_ms"
             + (" entry_protocol" if bound else ""))
        for name in ("entry", "key", "work", "configuration", "capability", "holder"):
            text(args[name])
        require(args["entry"] in ("chat", "controlled_nonchat"), "Unsupported Scene ingress")
        require(args["capability"] in ("controlled-provider-v1", "controlled-subjective-v1", "controlled-action-v1", "controlled-memory-v1", "controlled-formation-v1", "controlled-recall-v1", "controlled-context-v1"), "Missing effect readers for unsupported capability")
        require(command["scene"] == scene_id(SubjectId.from_database(command["subject"]), args["entry"], args["key"]).encode(), "Invalid Scene issuance")
        if args["entry"] == "chat":
            require(str(uuid.UUID(args["home_turn"])) == args["home_turn"] and 0 < integer(args["home_attempt"]) <= MAX_ATTEMPTS,
                    "Missing Home association")
            require(args["work"] == "home-turn:" + args["home_turn"], "Wrong Home work")
        else:
            require(args["home_turn"] is None and args["home_attempt"] is None, "Non-chat cannot invent a Home turn")
        state = dict(id=command["scene"], subject=command["subject"], version=1, status="preparing",
                     created=now, updated=now, fence=1, sealed=None, checkpoint=None, reason=None, **args)
        context_entry(state)
    else:
        require(old["id"] == command["scene"] and old["subject"] == command["subject"]
                and old["version"] == expected and now >= old["updated"], "Scene CAS/time mismatch")
        state = dict(old, version=expected + 1, updated=now)
        if action == "resume":
            keys(args, "holder epoch lease_ms home_attempt assessment")
            require(old["status"] != "completed" and (old["status"] not in ACTIVE or now >= old["deadline"]
                    or args["epoch"] > old["epoch"]), "Scene is still owned")
            require(args["assessment"] in ("prepare", "sealed", "reserved", "explicit_retry", "committed"), "Recovery requires verified continuation")
            require(args["assessment"] != "committed" or old["capability"] in ("controlled-subjective-v1", "controlled-action-v1", "controlled-memory-v1", "controlled-formation-v1", "controlled-recall-v1", "controlled-context-v1"), "Wrong continuation capability")
            require(integer(args["epoch"]) >= old["epoch"], "Old deployment epoch")
            if old["home_turn"] is not None:
                require(old["home_attempt"] < integer(args["home_attempt"]) <= MAX_ATTEMPTS, "Home/Scene attempts cannot diverge")
            else:
                require(args["home_attempt"] is None, "Foreign Home attempt")
            state.update(holder=text(args["holder"]), epoch=args["epoch"], lease_ms=args["lease_ms"],
                         home_attempt=args["home_attempt"], fence=integer(old["fence"] + 1),
                         status="running" if old["sealed"] else "preparing", reason=None)
        elif action == "reconcile_completed":
            keys(args, "reply_refs")
            require(old["sealed"] is not None and old["home_turn"] is not None and old["status"] != "completed",
                    "No recoverable Home completion")
            require(type(args["reply_refs"]) is list and 0 < len(args["reply_refs"]) <= 64,"Missing/bounded reply proof")
            for ref in args["reply_refs"]:
                text(ref)
            state.update(status="completed",reason="home_reply_readback")
        elif action == "expire":
            keys(args, "epoch")
            require(old["status"] in ACTIVE and (now >= old["deadline"] or args["epoch"] > old["epoch"]), "Live Scene cannot expire")
            state.update(status="suspended", reason="lease_or_epoch_lost")
        else:
            require(old["status"] in ACTIVE and now < old["deadline"], "Expired Scene authority")
            if action == "seal":
                validate_snapshot(args, old)
                require(old["sealed"] is None and old["status"] == "preparing", "Input already sealed")
                state.update(sealed=digest(args), status="running")
            elif action == "renew":
                keys(args, "lease_ms")
                require(args["lease_ms"] == old["lease_ms"], "Renew cannot change policy")
            elif action in ("finish", "suspend"):
                keys(args, "reason")
                require(action != "finish" or old["sealed"] is not None, "Unsealed Scene cannot complete")
                state.update(status="completed" if action == "finish" else "suspended", reason=text(args["reason"]))
            elif action == "checkpoint":
                keys(args, "next_step refs")
                require(args["next_step"] in ("prepare", "dispatch", "accept_reply", "reconcile", "close"), "Unknown checkpoint step")
                require(type(args["refs"]) is list and len(args["refs"]) <= 32, "Unbounded checkpoint references")
                for ref in args["refs"]:
                    keys(ref, "owner identity version"); text(ref["owner"]); text(ref["identity"]); integer(ref["version"])
                require(len(canonical(args).encode()) <= MAX_CHECKPOINT_BYTES, "Checkpoint exceeds bound")
                state["checkpoint"] = args
            else:
                raise SceneError("Unknown Scene transition")
    require(0 < state["fence"] <= MAX_ATTEMPTS, "Scene attempt lookup bound exceeded")
    require(integer(state["epoch"]) > 0 and 10 <= integer(state["lease_ms"]) <= 300000, "Invalid lease/epoch")
    if action in ("claim", "resume", "renew"):
        state["deadline"] = integer(now + state["lease_ms"])
    state["attempt"] = attempt_id(state["id"], state["fence"]).encode()
    return state
