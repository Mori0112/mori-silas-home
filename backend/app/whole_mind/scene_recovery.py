"""Bounded named sink readback. Checkpoint is never evidence of absence."""
from dataclasses import dataclass

from ..db.message_authority import TurnRepository
from .budget import issued
from .budget_dispatch import MAX_RETRY_HISTORY
from .budget_repository import BudgetRepository
from .dependency_repository import DependencyRepository
from .dependency import InputManifest, decode_pin
from .raw_evidence_repository import RawEvidenceRepository
from .scene import SceneId, attempt_id, require
from .scene_repository import SceneRepository
from .evidence_admission import AdmissionObligationId
from .evidence_admission_repository import EvidenceAdmissionRepository


@dataclass(frozen=True)
class EffectReadback:
    owner: str
    contract: str
    scope: str
    complete: bool
    state: str
    references: tuple[str, ...]


@dataclass(frozen=True)
class RecoveryAssessment:
    stage: str
    observations: tuple[EffectReadback, ...]
    blockers: tuple[str, ...] = ()


def inspect_effects(connection, identity, *, required_readers=(), readers=None):
    owns = not connection.in_transaction
    if owns:
        connection.execute("BEGIN")
    try:
        return _inspect_effects(connection,identity,required_readers=required_readers,readers=readers)
    finally:
        if owns:
            connection.rollback()


def _inspect_effects(connection, identity, *, required_readers, readers):
    require(type(identity) is SceneId, "Typed recovery Scene required")
    repo = SceneRepository(connection)
    state = repo.read(identity)
    require(state is not None, "Missing recovery Scene")
    snapshot = repo.snapshot(identity)
    observations = [EffectReadback("scene","home-scene-v1",state["id"],True,"present",(state["attempt"],))]
    require(state["capability"]=="controlled-provider-v1","Unknown recovery capability")
    # This exact capability has no domain/effect writer, enforced at claim and
    # dispatcher composition. Not a claim about other capabilities or the DB.
    for name in ("subjective_commit","action_outbox"):
        if name not in required_readers:
            observations.append(EffectReadback(name,"controlled-provider-v1",state["id"],True,"not_applicable",()))
    if snapshot:
        m = InputManifest.decode(snapshot["manifest"])
        require(DependencyRepository(connection).get(m.target) == m, "Missing/changed Scene dependency manifest")
        for message in snapshot["messages"]:
            pin = decode_pin(message["evidence"])
            record = RawEvidenceRepository(connection).get_by_id(pin.evidence_id)
            require(record.subject_id.to_database()==state["subject"] and record.source_ref.to_database()==message["id"],
                    "Unknown Scene evidence provenance")
        observations.append(EffectReadback("evidence","raw-evidence-v1",state["id"],True,"present",
            tuple(m["evidence"]["identity"] for m in snapshot["messages"])))
        turns = {RawEvidenceRepository(connection).get_by_id(decode_pin(member["evidence"]).evidence_id).source_turn_id
                 for member in snapshot["messages"]}
        admissions = EvidenceAdmissionRepository(connection)
        refs = []
        for turn_id in turns:
            rows=connection.execute("SELECT id FROM mind_evidence_admission_obligations "
                "WHERE state='settled' AND settled_home_turn_id=? LIMIT 2",(turn_id,)).fetchall()
            require(len(rows)==1,"Scene lacks unique settled A2 occurrence proof")
            obligation=AdmissionObligationId.from_database(rows[0][0])
            record=admissions.get_obligation(obligation)
            require(record.subject_id.to_database()==state["subject"],"Foreign A2 Subject")
            admissions.require_home_acceptance(obligation)
            epoch=admissions.get_epoch(record.epoch_id)
            result=admissions._home_reader.resolve(record,epoch)
            require(result.batch is not None,"Missing A2 Home batch")
            records=tuple(RawEvidenceRepository(connection).get_by_source(record.subject_id,s.reference)
                          for s in result.batch.sources)
            admissions.replay_settlement(obligation,evidence_records=records)
            refs.append(rows[0][0])
        observations.append(EffectReadback("a2_admission","whole-mind-home-admission-acceptance-v1",
            state["id"],True,"present",tuple(sorted(refs))))
    home = None
    if state["home_turn"] is not None:
        row = connection.execute("SELECT session_id,client_turn_id,execution_protocol FROM turns WHERE id=?",(state["home_turn"],)).fetchone()
        require(row is not None and row[2]=="scene-v1", "Missing Home execution delegation")
        home = TurnRepository(connection).snapshot(row[0],row[1])
        require(home.turn.attempt_no>=state["home_attempt"],"Home attempt behind Scene")
        require((home.turn.status=="completed")==bool(home.silas_messages),"Home reply/status mismatch")
        observations.append(EffectReadback("home_reply","home-turn-v1",state["home_turn"],True,
            "present" if home.silas_messages else "verified_absent",tuple(m.id for m in home.silas_messages)))
        issuer, count = "home-turn-v1", home.turn.attempt_no
        attempts = (str(n) for n in range(1,count+1))
    else:
        issuer, count = "controlled-scene-v1", state["fence"]
        attempts = (attempt_id(state["id"],n).encode() for n in range(1,count+1))
    require(count<=MAX_RETRY_HISTORY+1,"Scene effect lookup bound exceeded")
    budget = BudgetRepository(connection)
    chain_id = issued("chain",[state["subject"],issuer,state["work"]])
    chain = budget.read(chain_id)
    require(snapshot is None or (chain is not None and snapshot["chain"]==chain_id),"Missing Scene budget chain")
    reservations = []
    for attempt in attempts:
        r = budget.read(issued("reservation",[chain_id,attempt]))
        if r is None:
            continue
        require(r["subject"]==state["subject"] and r["binding"]["chain"]==chain_id
                and r["binding"]["attempt"]==attempt,"Foreign Scene reservation")
        require(r["state"] in ("reserved","handed_off","unknown","settled","cancelled_unsent"),"Unknown budget state")
        reservations.append(r)
    observations.append(EffectReadback("budget","home-budget-v1",chain_id,True,
        "present" if reservations else "verified_absent",tuple(r["id"] for r in reservations)))
    blockers = []
    for name in required_readers:
        reader = (readers or {}).get(name)
        result = reader(connection,identity) if reader else None
        if (type(result) is not EffectReadback or result.owner!=name or result.scope!=state["id"]
                or result.contract!="scene-effect-readback-v1" or not result.complete
                or result.state not in ("verified_absent","present","unknown")):
            blockers.append(name+":reader_missing_or_unverifiable")
        else:
            observations.append(result)
            if result.state != "verified_absent":
                blockers.append(name+":"+result.state)
    if home and home.silas_messages:
        stage = "completed"
    elif any(r["state"] in ("handed_off","unknown") for r in reservations):
        stage = "unknown"
    elif any(r["state"]=="settled" for r in reservations):
        stage = "result_missing"
    elif any(r["state"]=="reserved" for r in reservations):
        stage = "reserved"
    else:
        stage = "sealed" if snapshot else "prepare"
    return RecoveryAssessment(stage,tuple(observations),tuple(blockers))
