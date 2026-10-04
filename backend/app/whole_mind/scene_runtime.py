"""Controlled Scene composition, including preparation liveness and Home adapter.

No environment switch installs this module. Production activation remains gated.
"""
from __future__ import annotations

from pathlib import Path
import json
import logging
import sqlite3
from threading import Event, Thread
from types import SimpleNamespace
import time
import uuid

from ..db.connection import connect_existing_database, immediate_transaction
from ..db.message_authority import TurnRepository, TurnStateNotActionableError
from .budget import issued
from .budget_dispatch import BudgetExecution, MAX_RETRY_HISTORY
from .budget_repository import BudgetRepository
from .dependency import DependencyInput, InputManifest, OwnerPin, OwnerHeader, pin_value
from .dependency_gate import DependencyGate
from .identity import SubjectIdentityRepository
from .raw_evidence_repository import RawEvidenceRepository
from .source_lineage import EvidenceUsePurpose, EvidenceVersionPin
from .scene import CONTRACT, MAX_ATTEMPTS, SceneError, SceneId, attempt_id, require, scene_id, context_declarations, ContextEntry
from .scene_repository import SceneAccess, SceneRepository


class SceneComposition:
    def __init__(self, *, enabled=False, lease_ms=60000, heartbeat_ms=5000, clock=None, phase_hook=None, action=None, memory=None, formation=None, recall=None, context=None):
        require(type(lease_ms) is int and type(heartbeat_ms) is int
                and 10 <= lease_ms <= 300000 and 1 <= heartbeat_ms <= lease_ms // 3, "Invalid Scene liveness policy")
        self.enabled, self.lease_ms, self.heartbeat_ms = enabled, lease_ms, heartbeat_ms
        self.clock = clock or (lambda: time.time_ns() // 1000000)
        self.phase_hook = phase_hook or (lambda phase: None)
        self.budget = self.path = None
        self.action = action
        self.memory = memory
        self.formation = formation
        self.recall = recall
        self.context = context

    def startup(self, connection, budget):
        require(self.enabled is True and budget.enabled is True and budget.epoch is not None, "Scene startup not admitted")
        self.path = Path(connection.execute("PRAGMA database_list").fetchone()[2]).resolve()
        require(self.path == budget.path, "Foreign Scene database")
        self.budget = budget
        self.capability = budget.adapter.capability
        if self.capability == 'controlled-context-v1':
            require(self.context is not None and self.context.enabled is True, 'Context readers not installed')
            require(self.context.profile() is not None, 'Context recent profile not installed')
        if self.capability == 'controlled-recall-v1':
            require(self.recall is not None and self.recall.enabled is True,'Recall owner/readers not installed')
        if self.capability == 'controlled-formation-v1':
            require(self.formation is not None and self.formation.enabled is True,'Formation owner/readers not installed')
            require(self.memory is None or self.memory is self.formation.memory,'Foreign formation Memory composition')
            self.memory = self.formation.memory
        if self.capability == 'controlled-memory-v1':
            require(self.memory is not None and self.memory.enabled is True,
                    'Memory capability requires its owner composition and readers')
        if self.capability == "controlled-action-v1":
            require(self.action is not None, "Action capability requires its delivery composition and readers")
            self.action.validate_binding(budget)

    def recover_page(self, connection, ingress_guard, *, after="", limit=64):
        """Startup/request-bounded lifecycle recovery; never generates a reply."""
        require(self.enabled is True and 1<=limit<=64, "Scene recovery not admitted")
        require(ingress_guard(connection),"Scene recovery ingress lost")
        control=BudgetRepository(connection).read("control")
        require(control is not None and control["epoch"]==self.budget.epoch,"Scene recovery epoch blocked")
        if control["quarantined"]:
            return None
        rows=connection.execute("SELECT id FROM turns WHERE execution_protocol='scene-v1' "
            "AND id>? ORDER BY id LIMIT ?",(after,limit+1)).fetchall()
        for row in rows[:limit]:
            with immediate_transaction(connection):
                require(ingress_guard(connection),"Recovery ingress lost")
                require(BudgetRepository(connection).read("control")["epoch"]==self.budget.epoch,"Recovery epoch lost")
                home=TurnRepository(connection)
                current=home._row_by_id(row[0])
                subject=SubjectIdentityRepository(connection).resolve_silas().id
                identity=scene_id(subject,"chat",row[0])
                repo=SceneRepository(connection,clock=self.clock,lease_ms=self.lease_ms)
                state=repo.read(identity)
                if current["status"]=="completed" and state and state["status"]!="completed":
                    from .scene_recovery import inspect_effects, SceneReadbackLimitError
                    try:
                        report=inspect_effects(connection,identity)
                    except SceneReadbackLimitError:
                        continue  # Incomplete check, not a permanent Scene failure.
                    require(report.stage=="completed" and not report.blockers,"Unverifiable Home completion")
                    refs=next(item.references for item in report.observations if item.owner=="home_reply")
                    repo._append(state,identity,subject,"reconcile_completed",dict(reply_refs=list(refs)))
                    continue
                if current["status"]!="pending": continue
                if state and state["status"] in ("preparing","running"):
                    if self.clock()<state["deadline"] and state["epoch"]>=self.budget.epoch: continue
                    from .scene_recovery import inspect_effects, SceneReadbackLimitError
                    try:
                        assessment=inspect_effects(connection,identity)
                    except SceneReadbackLimitError:
                        continue
                    require(not assessment.blockers,"Unknown required effect reader")
                    repo._append(state,identity,subject,"expire",dict(epoch=self.budget.epoch))
                elif not state and self.clock()<current["attempt_expires_at_ms"]:
                    # A pre-claim turn has no Scene epoch; respect its finite
                    # Home waiting interval instead of guessing its process.
                    continue
                home.fail(row[0],current["attempt_no"],"SCENE_RECOVERY_REQUIRED",
                    _scene_guard=lambda c,r,o:ingress_guard(c))
        return rows[limit-1][0] if len(rows)>limit else None

    def run_nonchat(self, connection, dispatcher, *, key, messages, evidence, authorization, explicit_retry=False):
        """Controlled local proposer only; no scheduled/production non-chat path."""
        require(self.enabled is True and callable(authorization) and authorization(connection) is True,
                "Non-chat proposal not authorized")
        require(dispatcher.composition is self.budget,"Foreign non-chat budget")
        subject=SubjectIdentityRepository(connection).resolve_silas().id
        access=SceneAccess(subject,"controlled_nonchat",key,"controlled-scene:"+key,self.budget.policy.configuration,
            "controlled-provider-v1",self.budget.epoch,str(uuid.uuid4()),
            lambda c:self.enabled is True and authorization(c) is True,enabled=True,retry_authorized=explicit_retry)
        execution=SceneExecution(connection,self,dispatcher,access)
        identity=scene_id(subject,access.entry,key)
        old=execution.repo.read(identity)
        assessment=None
        if old:
            from .scene_recovery import inspect_effects
            report=inspect_effects(connection,identity)
            require(not report.blockers,"Non-chat recovery reader missing")
            if report.stage in ("unknown","result_missing"):
                require(explicit_retry,"Non-chat effect requires explicit capability retry")
                assessment="explicit_retry"
            else:
                assessment=report.stage
        execution.claim(assessment)
        try:
            with execution.pulse:
                self.phase_hook("claimed")
                result=execution.generate(messages,evidence)
                with immediate_transaction(connection):
                    allowed=execution.accepting("complete")
                    if allowed:
                        execution.repo.advance(access,execution.permit,"finish",dict(reason="controlled_nonchat_dispatch_complete"))
                require(allowed,"Non-chat final authority lost")
                return result
        except Exception:
            try: execution.suspend("controlled_nonchat_recovery_required")
            except Exception: pass
            raise

    def bind(self, connection, dispatcher, admission, ingress_guard):
        require(self.enabled is True and self.budget is not None and dispatcher is not None
                and dispatcher.composition is self.budget and admission is not None, "Scene composition not admitted")
        require(Path(connection.execute("PRAGMA database_list").fetchone()[2]).resolve() == self.path, "Foreign Scene database")
        return HomeSceneRuntime(connection, self, dispatcher, admission, ingress_guard)


class _Heartbeat:
    """One bounded, joined helper per actual claim, including preparing work."""
    def __init__(self, execution):
        self.execution = execution
        self.stop = Event()
        self.lost = Event()
        self.first_failure = None
        self.thread = Thread(target=self._run, name="scene-heartbeat", daemon=True)

    def _record_failure(self, stage, error):
        """Best-effort technical observation only; never query or restore authority."""
        if self.first_failure is not None:
            return
        permit = self.execution.permit
        reasons = {
            'Scene clock discontinuity': 'clock_discontinuity',
            'Home execution no longer pending': 'home_not_pending',
            'Stale Scene author': 'stale_scene_author',
            'Scene deployment authority lost': 'deployment_lost',
            'Scene ingress authority lost': 'ingress_lost',
        }
        reason = 'exception'
        if isinstance(error, SceneError):
            reason = reasons.get(error.args[0], 'scene_rejected') if error.args and type(error.args[0]) is str else 'scene_rejected'
        code = getattr(error, 'sqlite_errorcode', None) if isinstance(error, sqlite3.Error) else None
        name = getattr(error, 'sqlite_errorname', None) if isinstance(error, sqlite3.Error) else None
        self.first_failure = dict(contract='scene-heartbeat-diagnostic-v1', stage=stage,
            exception_type=type(error).__name__[:80], reason=reason,
            sqlite_errorcode=code if type(code) is int else None,
            sqlite_errorname=name if type(name) is str and name.startswith('SQLITE_') and name.replace('_', '').isalnum() and len(name)<=80 else None,
            scene=permit.scene.encode(), attempt=permit.attempt.encode(), fence=permit.fence,
            monotonic_ns=time.monotonic_ns())
        # No exception message, locals, SQL, content, paths or traceback payload.
        logging.getLogger(__name__).warning('SCENE_HEARTBEAT_FIRST=%s', json.dumps(self.first_failure, sort_keys=True))

    def _run(self):
        e = self.execution
        interval = e.composition.heartbeat_ms / 1000
        wall, mono = e.composition.clock(), time.monotonic_ns() // 1000000
        while not self.stop.wait(interval):
            connection = None
            stage = 'clock'
            try:
                current, tick = e.composition.clock(), time.monotonic_ns() // 1000000
                require(current >= wall and abs((current-wall)-(tick-mono)) <= e.composition.lease_ms,
                        "Scene clock discontinuity")
                wall, mono = current, tick
                stage = 'connect_configure'
                connection = connect_existing_database(e.composition.path, timeout_seconds=0.25)
                repo = SceneRepository(connection,clock=e.composition.clock,lease_ms=e.composition.lease_ms)
                stage = 'begin_immediate'
                with immediate_transaction(connection):
                    stage = 'pending'
                    require(e.pending(connection), "Home execution no longer pending")
                    stage = 'renew'
                    state = repo.advance(e.access,e.permit,"renew",dict(lease_ms=e.composition.lease_ms))
                    stage = 'home_extend'
                    e.extend_home(connection,state)
                    stage = 'commit'
            except Exception as error:
                self.lost.set()
                try:
                    self._record_failure(stage, error)
                except Exception:
                    pass  # Observation cannot change the original lost/return.
                return
            finally:
                if connection is not None:
                    connection.close()

    def __enter__(self):
        if self.thread.ident is None:
            self.thread.start()
        return self

    def __exit__(self, *args):
        self.stop.set()
        self.thread.join(timeout=2)
        require(not self.thread.is_alive(), "Scene heartbeat did not stop within engineering bound")


class _SceneDependencyOwner:
    contract = CONTRACT

    def __init__(self, execution):
        self.execution = execution
        self.candidate = None
        self.operation = uuid.uuid4()

    @property
    def enabled(self):
        return self.execution.composition.enabled is True

    def capture(self, connection, operation):
        e = self.execution
        require(connection is e.connection, "Foreign Scene capture connection")
        e.repo.check(e.access,e.permit)
        if self.candidate and self.candidate.get('contract') == 'formation-scene-input-v1':
            e.validate_sources(self.candidate)
            return InputManifest.decode(self.candidate['manifest'])
        if self.candidate and self.candidate.get('contract') in ('memory-scene-input-v1','formation-memory-review-v1'):
            from .memory_runtime import MemoryCoordinator
            from .dependency import decode_pin
            for item in self.candidate['owner_inputs']:
                require(MemoryCoordinator(e).current_input(decode_pin(item['pin'])),
                        'Memory input Cause/current-use authority refused before seal')
        if self.candidate:
            for member in self.candidate["messages"]:
                current=connection.execute("SELECT * FROM messages WHERE id=?",(member["id"],)).fetchone()
                require(current is not None and current["version"]==member["version"]
                        and current["content"]==member["content"] and current["client_id"]==member["client_id"]
                        and current["role"]==member["role"] and current["type"]==member["type"]
                        and json.loads(current["metadata_json"])==member["metadata"]
                        and current["created_at_ms"]==member["created_at_ms"] and current["deleted_at_ms"] is None,
                        "Input changed before read admission")
        return InputManifest.decode(self.candidate["manifest"]) if self.candidate and operation == self.operation else None

    def read(self, connection, pin):
        e = self.execution
        if pin != e.pin:
            return None
        value = e.repo.snapshot(e.permit.scene)
        if value is None:
            return None
        return OwnerHeader(pin,InputManifest.decode(value["manifest"]).digest,True)

    def commit(self, connection, manifest):
        e = self.execution
        require(manifest == InputManifest.decode(self.candidate["manifest"]), "Scene capture changed")
        e.repo.advance(e.access,e.permit,"seal",self.candidate)

    def permits_use(self, operation, pin):
        return operation == self.operation and pin == self.execution.pin and self.execution.authority()

    def use(self, connection, operation, pin):
        raise SceneError("Scene effects require the explicit accepting owner")


class SceneExecution:
    """Per-attempt composition. Each participant writes only through its owner."""
    def __init__(self, connection, composition, dispatcher, access, *, home=None):
        self.connection, self.composition, self.dispatcher = connection, composition, dispatcher
        self.access, self.home = access, home
        self.repo = SceneRepository(connection,clock=composition.clock,lease_ms=composition.lease_ms)
        self.permit = None
        self.owner = _SceneDependencyOwner(self)
        self.gate = DependencyGate(connection,owners={"scene":self.owner})
        self.pulse = None
        self.subjective_pins = None
        self.read_boundary = None

    @property
    def pin(self):
        return OwnerPin("scene",self.permit.scene.value,1,CONTRACT,self.access.subject)

    def pending(self, connection):
        if self.home is None:
            return True
        row = connection.execute("SELECT status,attempt_no,execution_protocol FROM turns WHERE id=?",(self.home.id,)).fetchone()
        return row is not None and tuple(row) == ("pending",self.home.attempt_no,"scene-v1")

    def extend_home(self, connection, state):
        if self.home is not None:
            TurnRepository(connection).extend_scene_attempt(self.home.id,self.home.attempt_no,state["deadline"],
                _scene_guard=lambda c,r,op: self.pending(c))

    def authority(self):
        try:
            require(self.pulse is None or not self.pulse.lost.is_set(), "Scene supervisor lost liveness")
            self.repo.check(self.access,self.permit)
            return self.pending(self.connection)
        except SceneError:
            return False

    def accepting(self, action):
        require(self.connection.in_transaction, "Scene final check needs accepting transaction")
        if not self.authority():
            return False
        if self.access.capability == 'controlled-memory-v1':
            memory = self.composition.memory
            if memory is None or not memory.permits(self, 'generate', None):
                return False
        if action in ("admit","cancel"):
            return True
        self.repo.check(self.access,self.permit,sealed=True)
        return self.gate._use_in_transaction(self.owner.operation,self.pin,preflight=True).allowed

    def claim(self, assessment=None):
        with immediate_transaction(self.connection):
            require(self.pending(self.connection), "Attempt cannot claim Scene")
            self.permit = self.repo.claim(self.access,assessment=assessment)
            self.extend_home(self.connection,self.repo.read(self.permit.scene))
        self.pulse = _Heartbeat(self)

    def seal(self, chain, messages, evidence):
        old = self.repo.snapshot(self.permit.scene)
        if old is not None:
            require(old["chain"] == chain["id"], "Scene budget chain changed")
            if self.access.capability in ("controlled-subjective-v1", "controlled-action-v1", "controlled-memory-v1", "controlled-recall-v1"):
                from .subjective_runtime import prepare
                if self.home is not None or self.access.capability!='controlled-recall-v1':
                    prepare(self)
            return self.read_material()
        require(len(messages) == len(evidence) and 1 <= len(messages) <= 16, "Incomplete admitted batch")
        by_message = {r.source_ref.to_database(): r for r in evidence}
        frozen, inputs = [], []
        # All source/Subject/association checks are read-only before gate sync.
        for message in messages:
            record = by_message.get(message.id)
            require(record is not None and record.subject_id == self.access.subject
                    and record.source_client_id == message.client_id
                    and (self.home is None or record.source_turn_id == self.home.id), "Foreign Scene input")
            pin = EvidenceVersionPin.of(record)
            inputs.append(DependencyInput(pin,EvidenceUsePurpose.SEMANTIC_CONTENT))
            frozen.append(dict(id=message.id,client_id=message.client_id,version=message.version,role=message.role,
                type=message.type,content=message.content,metadata=message.metadata,created_at_ms=message.created_at_ms,
                evidence=pin_value(pin)))
        manifest = InputManifest(self.owner.operation,self.pin,tuple(inputs),uuid.uuid4(),"scene-capture-v1")
        self.owner.candidate = dict(contract=CONTRACT,scene=self.permit.scene.encode(),subject=self.access.subject.to_database(),
            chain=chain["id"],manifest=manifest.encode(),messages=frozen,configuration=self.access.configuration,
            capability=self.access.capability,declarations=context_declarations(self.access.capability),
            recovery="same-scene-owner-readback-v1",escalation="original-chain-explicit-authority-only")
        decision = self.gate.capture_and_commit("scene",self.owner.operation)
        require(decision.allowed, "Scene input not accepted: " + decision.reason)
        self.composition.phase_hook("sealed")
        if self.access.capability in ("controlled-subjective-v1", "controlled-action-v1", "controlled-memory-v1", "controlled-recall-v1"):
            from .subjective_runtime import prepare
            if self.home is not None or self.access.capability!='controlled-recall-v1':
                prepare(self)
        return self.read_material()

    def read_material(self):
        from .read_boundary import AcceptedSourceReader
        self.read_boundary = AcceptedSourceReader(self)
        return self.read_boundary.read(self.read_boundary.permission, self.read_boundary.slots)

    def generate(self, messages, evidence):
        home = self.home
        binding = BudgetExecution(uuid.UUID(home.id) if home else self.permit.scene.value,self.access.subject,
            self.access.work,"home-turn-v1" if home else "controlled-scene-v1",
            str(home.attempt_no) if home else self.permit.attempt.encode(),"submit" if home else "controlled_nonchat",
            self.authority,background=home is None,prior_home_attempts=home.attempt_no-1 if home else 0,
            prior_scene_attempts=() if home else tuple(attempt_id(self.permit.scene.encode(),n).encode()
                for n in range(1,self.permit.fence)),
            accepting_guard=self.accepting,request_validator=lambda request:self.read_boundary.validate_request(request),
            request_scope=lambda: dict(scene=self.permit.scene.encode(),
                attempt=self.permit.attempt.encode(),fence=self.permit.fence,
                snapshot=self.repo.read(self.permit.scene)["sealed"],configuration=self.access.configuration,
                **({"scope_pins":self.subjective_pins} if self.access.capability in ("controlled-subjective-v1", "controlled-action-v1", "controlled-memory-v1", "controlled-formation-v1", "controlled-recall-v1") else {})))
        return self.dispatcher.dispatch(messages,binding,on_admitted=lambda chain:self.seal(chain,messages,evidence))

    def suspend(self, reason):
        with immediate_transaction(self.connection):
            self.repo._access(self.access)
            if self.permit is not None:
                self.repo.advance(self.access,self.permit,"suspend",dict(reason=reason))
            if self.home is not None:
                TurnRepository(self.connection).fail(self.home.id,self.home.attempt_no,reason,
                    _scene_guard=lambda c,r,op:r["attempt_no"]==self.home.attempt_no and self.access.guard(c))


class HomeSceneRuntime:
    def __init__(self, connection, composition, dispatcher, admission, ingress_guard):
        self.connection, self.composition, self.dispatcher = connection, composition, dispatcher
        self.admission, self.ingress_guard = admission, ingress_guard
        self.preclaimed = None

    def access(self, turn):
        return SceneAccess(SubjectIdentityRepository(self.connection).resolve_silas().id,"chat",turn.id,
            "home-turn:"+turn.id,self.composition.budget.policy.configuration,self.composition.capability,
            self.composition.budget.epoch,str(uuid.uuid4()),
            lambda c:self.composition.enabled is True and self.ingress_guard(c),turn.id,turn.attempt_no,True,turn.attempt_no>1,
            ContextEntry() if self.composition.capability=='controlled-context-v1'
            and self.composition.context.profile() is not None else None)

    def execution(self, turn):
        implementation = SceneExecution
        if self.composition.capability == 'controlled-context-v1':
            from .context_runtime import ContextExecution
            implementation = ContextExecution
        if self.composition.capability == 'controlled-formation-v1':
            from .formation_runtime import FormationExecution
            implementation = FormationExecution
        if self.composition.capability == 'controlled-recall-v1':
            from .recall_runtime import RecallExecution
            implementation = RecallExecution
        return implementation(self.connection,self.composition,self.dispatcher,self.access(turn),home=turn)

    def run(self, begin, *, created, pre_provider_gate):
        from ..turn_service import TurnOperationResult, _normalize_provider_output
        turn = begin.snapshot.turn
        home = TurnRepository(self.connection)
        execution = self.preclaimed or self.execution(turn)
        try:
            if execution.permit is not None:
                execution.pulse.__enter__()
            require(pre_provider_gate is not None and pre_provider_gate(begin), "SCENE_ADMISSION_UNAVAILABLE")
            self.composition.phase_hook("admitted")
            identity = scene_id(execution.access.subject,"chat",turn.id)
            old = execution.repo.read(identity)
            assessment = self.inspect(turn,explicit_retry=turn.attempt_no>1) if old else None
            if execution.permit is None:
                execution.claim(assessment)
            with execution.pulse:
                self.composition.phase_hook("claimed")
                coordinator, prepared = self.admission
                evidence = coordinator.settle(prepared)
                if execution.access.capability == 'controlled-context-v1':
                    from .context_runtime import run_context
                    run_context(execution, home, begin.snapshot.mori_messages, evidence)
                    snapshot = home.snapshot(turn.session_id,turn.client_turn_id)
                    return TurnOperationResult(snapshot,False,snapshot.turn.status=='pending',created)
                subjective = execution.access.capability in ("controlled-subjective-v1", "controlled-action-v1", "controlled-memory-v1", "controlled-formation-v1", "controlled-recall-v1")
                output = commit = None
                if subjective:
                    from . import subjective_runtime
                    commit = subjective_runtime.accepted(execution)
                if commit is not None:
                    output = commit["output"]
                    messages = _normalize_provider_output(output["reply"])
                else:
                    raw = execution.generate(begin.snapshot.mori_messages,evidence)
                    if subjective:
                        output, commit = subjective_runtime.accept_output(execution, raw)
                        messages = _normalize_provider_output(output["reply"])
                        if commit is not None:
                            self.composition.phase_hook("recall_accepted" if execution.access.capability=='controlled-recall-v1'
                                                        else "subjective_committed")
                    else:
                        messages = _normalize_provider_output(raw)
                if execution.access.capability == 'controlled-recall-v1' and commit['output']['query'] is not None:
                    from .recall_runtime import deliver
                    deliver(execution,commit)
                self.composition.phase_hook("before_reply")
                if subjective:
                    completed = subjective_runtime.complete(execution,home,output,commit,messages)
                else:
                    with immediate_transaction(self.connection):
                        completed = home.complete(turn.id,turn.attempt_no,messages,
                            _scene_guard=lambda c,r,op:execution.accepting("reply"))
                        if completed.applied:
                            execution.repo.advance(execution.access,execution.permit,"finish",dict(reason="home_reply_accepted"))
                require(completed.applied,"SCENE_REPLY_REJECTED")
                self.composition.phase_hook("completed")
            if execution.access.capability == "controlled-action-v1" and commit is not None:
                # Delivery uses a new worker credential; never the finished Scene permit.
                from .action import ActionId, identity
                self.composition.action.bind(self.connection, self.composition.budget, self.ingress_guard).run(
                    ActionId(uuid.UUID(identity(commit["scene"], "action"))), mode="dispatch")
        except Exception as error:
            try:
                execution.suspend("SCENE_BUSY" if str(error)=="scene_busy" else "SCENE_RECOVERY_REQUIRED")
            except Exception:
                # A lost holder cannot write under a successor or new mode.
                # Its durable lease/epoch makes the slot recoverable later.
                pass
        finally:
            if execution.pulse is not None and execution.pulse.thread.ident is not None:
                execution.pulse.__exit__()
        snapshot = home.snapshot(turn.session_id,turn.client_turn_id)
        return TurnOperationResult(snapshot,False,snapshot.turn.status=="pending",created)

    def inspect(self, turn, *, explicit_retry=False):
        """Actual sink inspection, independent of checkpoint and live spend quota."""
        access = self.access(turn)
        repo = SceneRepository(self.connection,clock=self.composition.clock)
        repo._access(access)
        identity = scene_id(access.subject,"chat",turn.id)
        state = repo.read(identity)
        if state is None:
            return "prepare"
        repo._bound(access,state)
        from .scene_recovery import inspect_effects
        report=inspect_effects(self.connection,identity)
        require(not report.blockers,"Required recovery readers unavailable")
        if report.stage in ("unknown","result_missing"):
            require(explicit_retry and access.capability=="controlled-provider-v1", "Possible effect/result missing: explicit capability retry required")
            return "explicit_retry"
        return report.stage

    def prepare_retry(self, session_id, client_turn_id, expected):
        home = TurnRepository(self.connection)
        with immediate_transaction(self.connection):
            turn = home.snapshot(session_id,client_turn_id).turn
            if turn.attempt_no==expected+1:
                # Home owns replay, including the maximum supported attempt.
                return
            require(turn.attempt_no==expected, "Scene retry attempt mismatch")
            require(turn.attempt_no < MAX_ATTEMPTS,"Scene attempt lookup bound exceeded")
            access = self.access(turn)
            repo = SceneRepository(self.connection,clock=self.composition.clock)
            repo._access(access)
            state = repo.read(scene_id(access.subject,"chat",turn.id))
            if state is not None:
                require(state["status"] not in ("preparing","running") or self.composition.clock()>=state["deadline"]
                        or access.epoch>state["epoch"],"Scene still has a live holder")
            elif turn.status=="pending":
                require(self.composition.clock()>=turn.attempt_expires_at_ms,"Scene admission still preparing")
            self.inspect(turn,explicit_retry=True)
            if turn.status=="pending":
                home.fail(turn.id,expected,"SCENE_RECOVERY_REQUIRED",_scene_guard=lambda c,r,o:access.guard(c))

    def retry_guard(self, connection, row, operation):
        return self.composition.enabled is True and self.ingress_guard(connection) and operation=="retry"

    def claim_retry(self, begin):
        require(self.connection.in_transaction,"Home/Scene retry requires one accepting transaction")
        turn=begin.snapshot.turn
        execution=self.execution(turn)
        identity=scene_id(execution.access.subject,"chat",turn.id)
        assessment=self.inspect(turn,explicit_retry=True) if execution.repo.read(identity) else None
        execution.claim(assessment)
        self.preclaimed=execution

    def cancel(self, session_id, client_turn_id, expected):
        home=TurnRepository(self.connection)
        with immediate_transaction(self.connection):
            turn=home.snapshot(session_id,client_turn_id).turn
            access=self.access(turn)
            repo=SceneRepository(self.connection,clock=self.composition.clock)
            repo._access(access)
            state=repo.read(scene_id(access.subject,"chat",turn.id))
            result=home.cancel(session_id,client_turn_id,expected,
                _scene_guard=lambda c,r,o:self.ingress_guard(c) and r["attempt_no"]==expected)
            if state and state["capability"] == "controlled-action-v1":
                from .action import ActionId, identity
                action_id = ActionId(uuid.UUID(identity(state["id"], "action")))
                if self.connection.execute("SELECT 1 FROM mind_actions WHERE id=?", (action_id.encode(),)).fetchone():
                    self.composition.action.bind(self.connection, self.composition.budget, self.ingress_guard).cancel(
                        action_id, reason="home-cancelled")
            if state and state["status"] in ("preparing","running"):
                if self.composition.clock()>=state["deadline"] or access.epoch>state["epoch"]:
                    repo._append(state,SceneId(uuid.UUID(state["id"])),access.subject,"expire",dict(epoch=access.epoch))
                else:
                    # Cancellation is authorized by the Home request, not an
                    # attempt to acquire the worker's authorship permit.
                    repo._append(state,SceneId(uuid.UUID(state["id"])),access.subject,"suspend",dict(reason="home_cancelled"))
            return result
