"""Ephemeral accepted-source reads, not Memory Recall or a Context owner.

The Scene issuer retains the grant and exact owner snapshot. A caller-supplied
dataclass is never a grant. Current authority is checked again in the final
accepting transaction; these read slices cannot authorize a write or search.
"""
from dataclasses import asdict, dataclass
from types import SimpleNamespace

from ..db.connection import immediate_transaction
from .budget import canonical, decode, digest
from .scene import MAX_SNAPSHOT_BYTES, require

MAX_READ_LIFETIME_MS = 300000

@dataclass(frozen=True)
class SlotRoles:
    required: bool = False
    optional: bool = False
    authority_critical: bool = False

    def __post_init__(self):
        require(all(type(v) is bool for v in (self.required, self.optional, self.authority_critical)),
                "Invalid Context roles")
        require(self.required or self.optional or self.authority_critical, "Undeclared Context role")


@dataclass(frozen=True)
class ContextSlot:
    kind: str
    roles: SlotRoles
    owner: str | None
    reference: str | None
    version: int | None
    provenance: str | None
    material: str | None
    omission: str | None
    expires_at: int
    contract: str = "accepted-context-slot-v1"
    eligibility: str = "requires-current-owner-gate"

    def require_available(self, *, privileged):
        require(type(privileged) is bool and type(self.roles) is SlotRoles, "Invalid Context use")
        present = self.material is not None and self.omission is None
        require(present or not (self.roles.required or (privileged and self.roles.authority_critical)),
                "Missing required/authority-critical Context")
        return present


@dataclass(frozen=True)
class RecallPermission:
    subject: str
    scene: str
    request: str
    fence: int
    epoch: int
    snapshot: str
    configuration: str
    capability: str
    chain: str
    sources: tuple[str, ...]
    source_classes: tuple[str, ...]
    visibility: str
    purpose: str
    max_bytes: int
    expires_at: int
    issued_at: int
    contract: str = "accepted-source-permission-v1"
    validity_minimum: str = "current-semantic-content"


class AcceptedSourceReader:
    """Issued only by the current Scene from its already accepted exact batch.

    Required current Scene/source/capability/Budget facts remain in the actual
    owner gates, not model material or a cached eligible flag. Additional Action
    scope/Decision/Cause/constraint requirements stay at their final owner gates.
    """
    def __init__(self, execution):
        self.execution = execution
        require(execution.authority(), "Read issuer has lost Scene authority")
        snapshot = execution.repo.snapshot(execution.permit.scene)
        require(snapshot is not None, "Read requires accepted input")
        self.snapshot = canonical(snapshot)
        # A heartbeat can renew the same lawful holder during preparation.
        # This bounded read grant is not a lease or a substitute for its current
        # fence check. A short heartbeat interval must not expire live input.
        now = execution.composition.clock()
        expiry = now + MAX_READ_LIFETIME_MS
        # Internal provenance-bearing material uses the existing Scene body
        # engineering bound, not the provider's spending/request allowance.
        # Budget still measures the final immutable wire plus output reserve.
        self.permission = RecallPermission(
            execution.access.subject.to_database(), execution.permit.scene.encode(), execution.permit.attempt.encode(),
            execution.permit.fence, execution.permit.epoch, digest(snapshot), execution.access.configuration,
            execution.access.capability, snapshot["chain"],
            tuple(canonical(m["evidence"]) for m in snapshot["messages"]), ("text", "link"),
            "accepted-scene-batch-only", "controlled-source-read", MAX_SNAPSHOT_BYTES, expiry, now)
        self.slots = tuple(ContextSlot("accepted_batch", SlotRoles(required=True), "raw_evidence",
            canonical(m["evidence"]), m["evidence"]["version"], snapshot["manifest"], canonical(m), None, expiry)
            for m in snapshot["messages"]) + (
                ContextSlot("history", SlotRoles(optional=True), None, None, None, None, None, "not_installed", expiry),)

    def read(self, permission, slots, *, operation="accepted_source_read"):
        # Reject foreign fields before any owner SQL. Scope does not authorize
        # search, write, attention, ranking or a future owner's missing reader.
        require(operation == "accepted_source_read", "Recall/search unsupported")
        # Python container equality aliases JSON booleans and numbers. Compare
        # the canonical typed representation, including issuer-held metadata.
        require(type(permission) is RecallPermission and canonical(asdict(permission)) == canonical(asdict(self.permission)),
                "Unissued/changed read scope")
        require(type(slots) is tuple and all(type(s) is ContextSlot for s in slots)
                and canonical([asdict(s) for s in slots]) == canonical([asdict(s) for s in self.slots]),
                "Changed Context slots")
        e = self.execution
        require(permission.issued_at <= e.composition.clock() < permission.expires_at, "Read scope expired/clock regressed")
        require(e.authority(), "Read scope no longer current")
        # Initial materialization also checks current pinned eligibility, not
        # only the later dispatch. Denied gates retain owner restrictions.
        with immediate_transaction(e.connection):
            allowed = e.accepting("context_read")
        require(allowed, "Read sources no longer eligible")
        require(canonical(e.repo.snapshot(e.permit.scene)) == self.snapshot, "Accepted input changed")
        material = []
        for slot in slots:
            if slot.require_available(privileged=True):
                require(slot.owner == "raw_evidence" and slot.reference in permission.sources
                        and slot.expires_at == permission.expires_at, "Foreign material owner")
                member = decode(slot.material, MAX_SNAPSHOT_BYTES)
                require(member["type"] in permission.source_classes, "Source class not permitted")
                material.append(SimpleNamespace(**member))
        require(len(canonical([decode(s.material, MAX_SNAPSHOT_BYTES) for s in slots if s.material is not None]).encode("utf-8"))
                <= permission.max_bytes, "Read scope byte bound exceeded")
        return tuple(material)

    def validate_request(self, request):
        """Final transaction callback, after current owner gates, before debit/handoff."""
        e = self.execution
        require(e.connection.in_transaction, "Read use requires final accepting transaction")
        messages = self.read(self.permission, self.slots)
        expected = [{key: getattr(m, key) for key in ("id", "version", "role", "type", "content", "metadata")}
                    for m in messages]
        body = decode(request.wire.decode("utf-8"), 1048576)
        require(set(body) == {"messages", "kind", "tools", "output_limit", "configuration", "capability", "unit", "scene"},
                "Unscoped adapter material")
        require(body["kind"] == ("submit" if e.home is not None else "controlled_nonchat"), "Changed read operation")
        require(canonical(body.get("messages")) == canonical(expected) and body.get("configuration") == self.permission.configuration
                and body.get("capability") == self.permission.capability, "Adapter changed accepted material")
        scope = body.get("scene", {})
        expected_keys = {"scene", "attempt", "fence", "snapshot", "configuration"}
        if e.access.capability in ("controlled-subjective-v1", "controlled-action-v1", "controlled-memory-v1", "controlled-recall-v1"):
            expected_keys.add("scope_pins")
            require(canonical(scope.get("scope_pins")) == canonical(e.subjective_pins), "Changed current scope binding")
        require(set(scope) == expected_keys and scope.get("configuration") == self.permission.configuration,
                "Unscoped Scene material")
        require(scope.get("scene") == self.permission.scene and scope.get("attempt") == self.permission.request
                and type(scope.get("fence")) is int and scope.get("fence") == self.permission.fence
                and scope.get("snapshot") == self.permission.snapshot,
                "Adapter changed read/Scene binding")
