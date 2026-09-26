"""Controlled fixtures only. Never imported by application runtime."""
import asyncio
import uuid

from app.db.connection import connect_database
from app.db.migrator import initialize_database
from app.db.repositories import DEFAULT_SESSION_ID
from app.main import create_app
from app.whole_mind.durable_activation import (
    DURABLE_ACTIVATION_SCHEMA_VERSION, DurableActivationSnapshot,
    DurableActivationState, DurableActivationValidity, _generation_for,
)
from app.whole_mind.raw_evidence import RawEvidenceId
from app.whole_mind.raw_evidence_repository import RawEvidenceRepository
from app.whole_mind.runtime_gate import CHAT_INGRESS_MODE_ENV, build_runtime_gate_snapshot
from app.whole_mind.source_lineage import (
    AuthorizedSourceChange, SourceChangeOrigin, SourceChangeRequest,
    SourceChangeKind, SourceChangeScope, EvidenceVersionPin,
)
from tests.asgi import request


class ControlledSourceChangeAuthority:
    """Explicit exact approvals, not a caller role or production editor."""
    def __init__(self, *approvals, mode="active"):
        self.approvals = {item.request.operation_id: item for item in approvals}
        self.mode = mode

    def resolve(self, operation_id):
        return self.approvals.get(operation_id) if self.mode == "active" else None


def approval(change):
    return AuthorizedSourceChange(change, SourceChangeOrigin.CONTROLLED_TEST,
                                  uuid.uuid5(change.operation_id, "controlled-source-event"),
                                  "source-lineage-test-generation")


def change_for(original, replacement=None, *, operation_id=None,
               kind=SourceChangeKind.REVISION, scope=None):
    return SourceChangeRequest(operation_id or uuid.uuid4(), original.subject_id, kind,
                               EvidenceVersionPin.of(original),
                               EvidenceVersionPin.of(replacement) if replacement else None,
                               scope or SourceChangeScope(None))


def create_pair(path, *, same_content=False):
    """Actual /turns + A2 accepted binding + A1 settlement, disposable READY only."""
    initialize_database(path)
    runtime = build_runtime_gate_snapshot({CHAT_INGRESS_MODE_ENV: "active"})
    durable = DurableActivationSnapshot(
        schema_version=DURABLE_ACTIVATION_SCHEMA_VERSION,
        state=DurableActivationState.READY, validity=DurableActivationValidity.VALID,
        generation=_generation_for(schema_version=DURABLE_ACTIVATION_SCHEMA_VERSION,
                                  state=DurableActivationState.READY,
                                  validity=DurableActivationValidity.VALID),
    )
    app = create_app(path, whole_mind_runtime_gate=runtime, whole_mind_durable_activation=durable)
    body = dict(client_turn_id=str(uuid.uuid4()), kind="submit", mori_messages=[
        dict(client_id="lineage-old", type="text", content="controlled old statement",
             reply_to_id=None, group_id=None, metadata={}),
        dict(client_id="lineage-new", type="text", content="controlled old statement" if same_content else "controlled new statement",
             reply_to_id=None, group_id=None, metadata={}),
    ])
    status, response = asyncio.run(request(app, "POST", f"/api/sessions/{DEFAULT_SESSION_ID}/turns", body))
    if status != 201:
        raise AssertionError((status, response))
    connection = connect_database(path)
    try:
        rows = connection.execute("SELECT id FROM mind_raw_evidence ORDER BY source_client_id DESC").fetchall()
        if len(rows) != 2:
            raise AssertionError("Actual acceptance did not settle both Evidence records.")
        repository = RawEvidenceRepository(connection)
        return tuple(repository.get_by_id(RawEvidenceId.from_database(row["id"])) for row in rows)
    finally:
        connection.close()
