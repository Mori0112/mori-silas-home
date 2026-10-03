"""Bounded named sink readback. Checkpoint is never evidence of absence."""
from dataclasses import dataclass
import sqlite3

from ..db.message_authority import TurnRepository
from .budget import issued
from .budget_dispatch import MAX_RETRY_HISTORY
from .budget_repository import BudgetRepository
from .dependency_repository import DependencyRepository
from .dependency import InputManifest, decode_pin
from .raw_evidence_repository import RawEvidenceRepository
from .scene import SceneError, SceneId, attempt_id, require
from .scene_repository import SceneRepository
from .evidence_admission import AdmissionObligationId
from .evidence_admission_repository import EvidenceAdmissionRepository

FOREGROUND_HISTORY_LIMIT = 512
FOREGROUND_SQL_STEPS = 25000  # callbacks of 100 SQLite VM instructions


class SceneReadbackLimitError(SceneError):
    """An incomplete local check, not invalidity or proof of non-occurrence."""


class _ReadBudget:
    def __init__(self, connection, full_history):
        self.connection, self.full_history = connection, full_history
        self.rows = self.work = 0
        self.seen = set()

    def progress(self):
        self.work += 1
        return int(self.work > FOREGROUND_SQL_STEPS)

    def evidence(self, identity):
        if self.full_history or identity in self.seen:
            return
        for table,column in (("mind_raw_evidence_validity_events","evidence_id"),
                             ("mind_evidence_source_lineage","original_evidence_id")):
            rows=self.connection.execute(f"SELECT 1 FROM {table} WHERE {column}=? LIMIT ?",
                (identity.to_database(),FOREGROUND_HISTORY_LIMIT-self.rows+1)).fetchall()
            self.rows += len(rows)
            if self.rows > FOREGROUND_HISTORY_LIMIT:
                raise SceneReadbackLimitError("Scene history readback bound exceeded")
        self.seen.add(identity)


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
    delivery_stage: str | None = None
    delivery_continuation: str | None = None


def inspect_effects(connection, identity, *, required_readers=(), readers=None, _full_history=False):
    budget=_ReadBudget(connection,_full_history)
    owns = not connection.in_transaction
    if owns:
        connection.execute("BEGIN")
    if not _full_history:
        connection.set_progress_handler(budget.progress,100)
    try:
        return _inspect_effects(connection,identity,required_readers=required_readers,readers=readers,budget=budget)
    except sqlite3.OperationalError as error:
        if error.sqlite_errorcode == sqlite3.SQLITE_INTERRUPT:
            raise SceneReadbackLimitError("Scene history SQL work bound exceeded") from error
        raise
    finally:
        if not _full_history:
            connection.set_progress_handler(None,0)
        if owns:
            connection.rollback()


def _inspect_effects(connection, identity, *, required_readers, readers, budget):
    require(type(identity) is SceneId, "Typed recovery Scene required")
    repo = SceneRepository(connection)
    state = repo.read(identity)
    require(state is not None, "Missing recovery Scene")
    snapshot = repo.snapshot(identity)
    observations = [EffectReadback("scene","home-scene-v1",state["id"],True,"present",(state["attempt"],))]
    require(state["capability"] in ("controlled-provider-v1","controlled-subjective-v1","controlled-action-v1","controlled-memory-v1","controlled-formation-v1","controlled-recall-v1","controlled-context-v1"),"Unknown recovery capability")
    action_capability = state["capability"] == "controlled-action-v1"
    formation_capability = state['capability'] == 'controlled-formation-v1'
    memory_capability = state['capability'] in ('controlled-memory-v1','controlled-formation-v1')
    subjective = state["capability"] in ("controlled-subjective-v1","controlled-action-v1","controlled-memory-v1","controlled-formation-v1")
    committed = None
    processing = None
    recall_result = None
    recall_events = []
    delivery = None
    if state['capability']=='controlled-context-v1':
        from .context_repository import ContextRepository
        context=ContextRepository(connection)
        uses=context.use(state['id'])
        require(state['status']!='completed' or uses is not None,'Missing completed Context use')
        calls=[]
        for row in connection.execute('SELECT phase,attempt FROM mind_context_calls WHERE scene_id=? ORDER BY phase,attempt',
                                      (state['id'],)):
            require(row['phase'] in ('g0','g1'),'Context recovery profile not installed')
            from .context_history import audit_call
            call=audit_call(connection,state['id'],*tuple(row)); calls.append(call['reservation'])
            if row['phase']=='g1':
                from .context_search import historical_input_refs
                from .identity import SubjectId
                historical_input_refs(connection,call,SubjectId.from_database(state['subject']))
        observations.append(EffectReadback('context_calls','context-call-v1',state['id'],True,
                            'present' if calls else 'verified_absent',tuple(calls)))
        observations.append(EffectReadback('context_use','context-use-v1',state['id'],True,
                            'present' if uses else 'verified_absent',(uses['scene'],) if uses else ()))
        from .recent_audit import RecentAudit
        covered=RecentAudit(connection).audit_scene(state['id'])
        observations.append(EffectReadback('recent_disclosure','recent-owner-coverage-v2',state['id'],True,
                            'present' if covered else 'verified_absent',covered))
    if state['capability'] in ('controlled-recall-v1','controlled-context-v1'):
        from .recall_repository import RecallRepository
        owner=RecallRepository(connection)
        recall_result=owner.for_scene(identity)
        if recall_result is not None:
            _,recall_events=owner.audit_request(recall_result['id'])
        require(state['capability']!='controlled-recall-v1' or state['status']!='completed' or recall_result is not None,
                'Completed Recall is missing its accepted query/result')
        observations.append(EffectReadback('recall_request','recall-acceptance-v1',state['id'],True,
            'present' if recall_result else 'verified_absent',(recall_result['id'],) if recall_result else ()))
        observations.append(EffectReadback('recall_pages','recall-page-event-v1',state['id'],True,
            'present' if recall_events else 'verified_absent',tuple(e['id'] for e in recall_events)))
    if subjective:
        from .subjective_commit import DecisionRepository
        if memory_capability:
            from .memory_repository import MemoryRepository
            committed = MemoryRepository(connection).commit_for_scene(identity)
        else:
            committed = DecisionRepository(connection).commit_for_scene(identity)
        if memory_capability and committed and state['status']=='completed' and committed['output']['reply_basis']!='independent':
            from .memory_repository import MemoryRepository
            MemoryRepository(connection).read_use(connection.execute('SELECT * FROM mind_memory_uses WHERE scene_id=?',
                                                                    (state['id'],)).fetchone())
        # Mandatory real readers come from this capability, never caller omission.
        for name in (("subjective_commit", "memory_operation") if memory_capability else ("subjective_commit", "decision")):
            ref = ((committed['result']['identity'],) if name=='memory_operation' else
                   (committed["id" if name=="subjective_commit" else "decision"],)) if committed else ()
            observations.append(EffectReadback(name,"subjective-readback-v1",state["id"],True,
                "present" if committed else "verified_absent",ref))
    if formation_capability and (snapshot is None or snapshot['contract']=='formation-scene-input-v1'):
        from .formation_repository import FormationRepository
        processing_owner = FormationRepository(connection)
        processing = processing_owner.result(identity)
        require(committed is None or processing is not None,'Orphan formation Commit without processing acceptance')
        if state['status']=='completed':
            require(processing is not None,'Completed formation lacks accepted processing result')
            processing_owner.read_use(connection.execute('SELECT * FROM mind_formation_uses WHERE scene_id=?',
                                                        (state['id'],)).fetchone())
        observations.append(EffectReadback('formation_processing','formation-processing-result-v1',state['id'],True,
            'present' if processing else 'verified_absent',(state['id'],) if processing else ()))
    # This exact capability has no domain/effect writer, enforced at claim and
    # dispatcher composition. Not a claim about other capabilities or the DB.
    for name in ("subjective_commit","action_outbox"):
        if subjective and name == "subjective_commit":
            continue
        if action_capability and name == "action_outbox":
            from .action_repository import ActionRepository
            from .action_recovery import current_readback
            action = ActionRepository(connection).for_commit(committed) if committed else None
            delivery,scope_refs,outcome_refs = current_readback(connection,action) if action else (None,(),())
            if action is None:
                from .action import identity as action_identity
                require(connection.execute("SELECT 1 FROM mind_actions WHERE id=?",(action_identity(state["id"],"action"),)).fetchone() is None,
                        "Orphan Action without Commit")
                require(connection.execute("SELECT 1 FROM mind_intents WHERE id=?",(action_identity(state["id"],"intent"),)).fetchone() is None,
                        "Orphan Intent without Commit")
            for owner,refs in (("intent",(action["intent"],) if action else ()),
                               ("action_outbox",(action["id"],action["outbox"]) if action else ()),
                               ("scope_effect_constraint",scope_refs)):
                observations.append(EffectReadback(owner,"controlled-action-readback-v1",state["id"],True,
                    "present" if refs else "verified_absent",refs))
            # Current facts are independently read; this does not certify full
            # Outcome history or infer nonoccurrence from missing receipts.
            observations.append(EffectReadback("outcome","controlled-action-readback-v1",state["id"],True,
                "present" if outcome_refs else ("unknown" if delivery and delivery["delivery"]=="unknown" else "verified_absent"),outcome_refs))
            continue
        if name not in required_readers:
            observations.append(EffectReadback(name,"controlled-provider-v1",state["id"],True,"not_applicable",()))
    records_by_id={}
    if snapshot:
        m = InputManifest.decode(snapshot["manifest"])
        require(DependencyRepository(connection).get(m.target) == m, "Missing/changed Scene dependency manifest")
        if snapshot['contract']=='formation-scene-input-v1':
            from .formation_input import audit_snapshot_sources
            references = audit_snapshot_sources(connection,snapshot)
            observations.append(EffectReadback('formation_material','formation-material-v1',state['id'],True,'present',references))
        if snapshot['contract'] in ('memory-scene-input-v1','formation-memory-review-v1'):
            from .memory_repository import MemoryRepository
            from .memory_ingress import review_value
            from .dependency import OwnerPin
            from .identity import SubjectId
            from . import memory as memory_protocol
            import uuid
            memory_repository = MemoryRepository(connection)
            for item in snapshot['owner_inputs']:
                value = memory_repository.record(decode_pin(item['pin']))
                from .scene import canonical
                require(value is not None and canonical(value)==canonical(item['record']), 'Changed accepted Memory input history')
            review = snapshot['review']
            contract = memory_protocol.CONTRACT if review['owner']=='memory' else memory_protocol.CANDIDATE
            target = memory_repository.record(OwnerPin(review['owner'],uuid.UUID(review['identity']),review['version'],
                                                      contract,SubjectId.from_database(state['subject'])))
            require(target is not None and review_value(target)==review and snapshot['parent_chain']==target['origin_chain'],
                    'Unknown Memory historical review target')
        for message in snapshot["messages"]:
            budget.evidence(decode_pin(message["evidence"]).evidence_id)
        for message in snapshot["messages"]:
            pin = decode_pin(message["evidence"])
            record = RawEvidenceRepository(connection).get_by_id(pin.evidence_id)
            records_by_id[pin.evidence_id]=record
            require(record.subject_id.to_database()==state["subject"] and record.source_ref.to_database()==message["id"],
                    "Unknown Scene evidence provenance")
        observations.append(EffectReadback("evidence","raw-evidence-v1",state["id"],True,"present",
            tuple(m["evidence"]["identity"] for m in snapshot["messages"])))
    turns = {record.source_turn_id for record in records_by_id.values()}
    if state["home_turn"]:
        turns.add(state["home_turn"])
    if turns:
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
            records=[]
            from .raw_evidence import RawEvidenceId
            for source in result.batch.sources:
                row=connection.execute("SELECT id FROM mind_raw_evidence WHERE subject_id=? AND source_message_id=? "
                    "AND source_owner='home_message_authority' AND source_kind='home_turn_submit_mori_text_link_v1'",
                    (state["subject"],source.reference.to_database())).fetchone()
                require(row is not None,"Missing admitted Evidence")
                source_id=RawEvidenceId.from_database(row[0])
                budget.evidence(source_id)
                records.append(records_by_id.get(source_id) or RawEvidenceRepository(connection).get_by_id(source_id))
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
    attempts=tuple(attempts)+tuple(v['attempt'] for v in recall_events if v['stage']=='started')
    if state['capability']=='controlled-context-v1':
        attempts=tuple('context:'+phase+':'+str(n) for n in range(1,count+1) for phase in ('g0','g1'))+tuple(
            v['attempt'] for v in recall_events if v['stage']=='started')
    for attempt in attempts:
        r = budget.read(issued("reservation",[chain_id,attempt]))
        if r is None:
            continue
        require(r["subject"]==state["subject"] and r["binding"]["chain"]==chain_id
                and r["binding"]["attempt"]==attempt,"Foreign Scene reservation")
        require(r["state"] in ("reserved","handed_off","unknown","settled","cancelled_unsent"),"Unknown budget state")
        reservations.append(r)
    observations.append(EffectReadback("budget","home-budget-v1",chain_id,True,
        "present" if chain or reservations else "verified_absent",
        ((chain_id,) if chain else ())+tuple(r["id"] for r in reservations)))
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
    elif state['status']=='completed' and (processing is not None or recall_result is not None):
        stage = 'completed'
    elif state['capability']=='controlled-context-v1' and any(r['state'] in ('handed_off','unknown') for r in reservations):
        stage = 'unknown' # query acceptance is not proof of a later call's outcome
    elif state['capability']=='controlled-context-v1' and any(
            r['state']=='settled' and r['binding']['attempt'].startswith('context:g1:') for r in reservations):
        stage = 'result_missing' # no persisted accepted reply; never regenerate blindly
    elif committed is not None or processing is not None or recall_result is not None:
        # Known accepted zero-effect processing is resumable, but is not a
        # canonical subjective Commit. The observation above keeps that split.
        stage = "committed"
    elif any(r["state"] in ("handed_off","unknown") for r in reservations):
        stage = "unknown"
    elif any(r["state"]=="settled" for r in reservations):
        stage = "result_missing"
    elif any(r["state"]=="reserved" for r in reservations):
        stage = "reserved"
    else:
        stage = "sealed" if snapshot else "prepare"
    delivery_stage = ("conflict" if delivery["conflict"] else delivery["delivery"]) if delivery else None
    return RecoveryAssessment(stage,tuple(observations),tuple(blockers),delivery_stage,
        "reconcile_action" if delivery_stage in ("unknown","accepted","effect","conflict") else
        ("run_delivery_page" if delivery_stage=="prepared" else None))
