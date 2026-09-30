"""App-owned exact continuation. No public candidate API or background scheduler."""
from contextlib import closing
import uuid

from ..db.connection import connect_existing_database, immediate_transaction
from ..db.repositories import MessageRepository
from . import memory as protocol
from .memory_input import MemoryContinuation, MemoryInputReader
from .memory_repository import MemoryRepository
from .memory_runtime import MemoryCoordinator, accept_output
from .identity import SubjectIdentityRepository, SubjectId
from .scene import CONTRACT, canonical, digest, require, scene_id, attempt_id
from .scene_repository import SceneAccess
from .scene_runtime import SceneExecution
from .dependency import DependencyInput, InputManifest, OwnerPin, pin_value
from .dependency_gate import DependencyGate
from .source_lineage import EvidenceVersionPin, EvidenceUsePurpose
from .raw_evidence_repository import RawEvidenceRepository
from .budget_dispatch import BudgetExecution
from .budget_repository import BudgetRepository
from .cause_admission import CauseReceiptGate
from .evidence_admission_repository import EvidenceAdmissionRepository
from .runtime_gate import CHAT_TYPED_INGRESS_GATE, WholeMindMode
from .durable_activation import DurableActivationState


def review_value(record):
    return dict(owner=MemoryRepository.pin(record).owner,identity=record['id'],version=record['version'],
                record_digest=digest(record),manifest=record['manifest'])


class MemoryExecution(SceneExecution):
    target_continuation=False

    def setup(self, request, target):
        self.request, self.target = request, target
        if self.target_continuation:
            from .formation_continuation import install_source_scope
            install_source_scope(self,request)
        coordinator = MemoryCoordinator(self)
        self.gate = DependencyGate(self.connection,owners={'scene':self.owner,**coordinator.owners},cause_gate=CauseReceiptGate(),
                                   formation=self.target_continuation,reply_authority=self.reply_authority if self.target_continuation else None)

    def reply_authority(self,connection,pin):
        return self.target_continuation and self.reply_reader is not None and self.reply_reader.permits_pin(connection,pin)

    def accepting(self, action):
        if self.target_continuation and not self.composition.memory.permits(self,'generate',None): return False
        if not super().accepting(action):
            return False
        if action in ('admit','cancel'):
            return True
        snapshot = self.repo.snapshot(self.permit.scene)
        from .dependency import decode_pin
        # A current source slice requires its own Cause gate, not just the
        # structural transitive dependency walk. Historical review is separate.
        for item in snapshot['owner_inputs']:
            if not MemoryCoordinator(self).current_input(decode_pin(item['pin'])):
                return False
        return True

    def seal(self, chain, messages, evidence):
        old = self.repo.snapshot(self.permit.scene)
        if old is not None:
            require(old['chain']==chain['id'] and old['review']==review_value(self.target)
                    and old['operation']==self.request.operation, 'Continuation cannot replace frozen input')
            proposed = sorted(canonical(pin_value(p)) for p in self.request.sources)
            actual = sorted(canonical(pin_value(i.pin)) for i in InputManifest.decode(old['manifest']).inputs)
            require(proposed==actual, 'Retry changed accepted continuation premises')
            return self.read_material()
        frozen, owners, inputs = [], [], []
        for pin in self.request.sources:
            if type(pin) is EvidenceVersionPin:
                record = RawEvidenceRepository(self.connection).get_by_id(pin.evidence_id)
                require(record.subject_id==self.access.subject and EvidenceVersionPin.of(record)==pin,
                        'Foreign/stale accepted Evidence input')
                message = MessageRepository(self.connection).get(record.source_ref.to_database())
                require(message is not None and message.client_id==record.source_client_id
                        and message.role=='mori' and message.type in ('text','link'), 'Missing accepted source content')
                frozen.append(dict(id=message.id,client_id=message.client_id,version=message.version,role=message.role,
                    type=message.type,content=message.content,metadata=message.metadata,created_at_ms=message.created_at_ms,
                    evidence=pin_value(pin)))
                inputs.append(DependencyInput(pin,EvidenceUsePurpose.SEMANTIC_CONTENT))
        for pin in self.request.sources:
            if type(pin) is OwnerPin:
                require(pin.subject==self.access.subject and pin.owner in ('memory','memory-candidate'), 'Foreign source owner')
                value = MemoryRepository(self.connection).record(pin)
                require(value is not None, 'Missing exact owner input')
                owners.append(dict(pin=pin_value(pin),record=value))
                role=EvidenceUsePurpose.SEMANTIC_CONTENT
                if self.target_continuation:
                    from .dependency_repository import DependencyRepository
                    if DependencyRepository(self.connection).get(pin).interpretation=='expression-only':
                        role=EvidenceUsePurpose.CAUSAL_HISTORY
                inputs.append(DependencyInput(pin,role))
        manifest = InputManifest(self.owner.operation,self.pin,tuple(inputs),uuid.uuid4(),self.access.configuration)
        selected_protocol=protocol
        if self.target_continuation:
            from . import formation_continuation as selected_protocol
            from dataclasses import replace
            manifest=replace(manifest,profile='whole-mind-formation-dependency-v1',interpretation=(
                'expression-only' if any(i.role is EvidenceUsePurpose.CAUSAL_HISTORY for i in inputs) else 'semantic-content'))
        self.owner.candidate = dict(contract=selected_protocol.SNAPSHOT,scene=self.permit.scene.encode(),subject=self.access.subject.to_database(),
            chain=chain['id'],manifest=manifest.encode(),messages=frozen,owner_inputs=owners,review=review_value(self.target),
            parent_chain=self.target['origin_chain'],operation=self.request.operation,configuration=self.access.configuration,
            capability=selected_protocol.CAPABILITY,recovery='same-scene-owner-readback-v1',escalation='original-chain-explicit-authority-only',
            declarations=dict(required=['accepted_sources','exact_review_target'],optional={'recall':'not_installed'},
                authority_critical=['current_scene','current_sources','current_memory_scope','budget']))
        result = self.gate.capture_and_commit('scene',self.owner.operation)
        require(result.allowed, 'Memory continuation inputs refused: '+result.reason)
        self.composition.phase_hook('sealed')
        return self.read_material()

    def read_material(self):
        self.read_boundary = MemoryInputReader(self)
        return self.read_boundary.read(self.read_boundary.permission,self.read_boundary.slots)

    def generate(self, messages=(), evidence=()):
        binding = BudgetExecution(self.permit.scene.value,self.access.subject,self.access.work,'controlled-scene-v1',
            self.permit.attempt.encode(),'memory_continuation',self.authority,background=True,
            accepting_guard=self.accepting,request_validator=lambda request:self.read_boundary.validate_request(request),
            parent_chain=lambda:self.target['origin_chain'],
            prior_scene_attempts=tuple(attempt_id(self.permit.scene.encode(),n).encode() for n in range(1,self.permit.fence)),
            request_scope=lambda:dict(scene=self.permit.scene.encode(),attempt=self.permit.attempt.encode(),
                fence=self.permit.fence,snapshot=self.repo.read(self.permit.scene)['sealed'],configuration=self.access.configuration))
        return self.dispatcher.dispatch((),binding,on_admitted=lambda chain:self.seal(chain,(),()))


class MemoryIngress:
    capability = protocol.CAPABILITY
    def __init__(self, app):
        self.app = app

    def current(self, connection):
        s = self.app.state
        scene = s.whole_mind_scene
        if (scene is None or scene.memory is None or scene.enabled is not True or scene.memory.enabled is not True
                or not s.whole_mind_scene_admitted or not s.whole_mind_budget_admitted or scene.capability!=self.capability
                or s.whole_mind_runtime_gate.decide(CHAT_TYPED_INGRESS_GATE).mode is not WholeMindMode.ACTIVE
                or s.whole_mind_durable_activation.state is not DurableActivationState.READY):
            return False
        fence = s.whole_mind_epoch_fence
        if fence is None:
            return False
        repo = EvidenceAdmissionRepository(connection)
        return not repo.is_epoch_disabled(fence.epoch_id) and repo.get_epoch(fence.epoch_id).fence()==fence

    def run(self, request):
        require(type(request) is MemoryContinuation and type(request.subject) is SubjectId
                and type(request.target) is OwnerPin and request.target.subject==request.subject
                and request.target.owner in ('memory','memory-candidate')
                and request.operation in ('adopt','revise','retire-deferred')
                and type(request.sources) is tuple and 1<=len(request.sources)<=32
                and all(type(p) in (OwnerPin,EvidenceVersionPin) for p in request.sources), 'Malformed continuation proposal')
        require(all(type(p) is not OwnerPin or p.subject==request.subject for p in request.sources), 'Cross-Subject proposed source')
        require(len({canonical(pin_value(p)) for p in request.sources})==len(request.sources), 'Duplicate proposed source')
        with closing(connect_existing_database(self.app.state.database_path)) as connection:
            scene = self.app.state.whole_mind_scene
            require(self.current(connection), 'Memory continuation deployment blocked')
            authority = scene.memory.continuation_authority
            def approved(c):
                return self.current(c) and callable(authority) and authority(c,request) is True
            require(approved(connection), 'Exact continuation was not issued by scope authority')
            require(SubjectIdentityRepository(connection).resolve_silas().id==request.subject, 'Foreign continuation Subject')
            repo = MemoryRepository(connection)
            target = repo.record(request.target)
            require(target is not None, 'Missing continuation history target')
            key = 'memory:'+request.target.owner+':'+str(request.target.identity)+':'+str(request.target.version)+':'+request.operation
            access = SceneAccess(request.subject,'controlled_nonchat',key,'controlled-scene:'+key,scene.budget.policy.configuration,
                                 self.capability,scene.budget.epoch,str(uuid.uuid4()),approved,enabled=True)
            dispatcher = scene.budget.bind(connection,execution_guard=lambda:approved(connection))
            execution = MemoryExecution(connection,scene,dispatcher,access)
            execution.target_continuation=self.capability=='controlled-formation-v1'
            identity = scene_id(request.subject,access.entry,key)
            old = execution.repo.read(identity)
            assessment = None
            if old:
                from .scene_recovery import inspect_effects
                report = inspect_effects(connection,identity)
                require(not report.blockers and report.stage not in ('unknown','result_missing'), 'Unresolved continuation cannot be blindly retried')
                frozen = execution.repo.snapshot(identity)
                if frozen is not None:
                    require(frozen['review']==review_value(target) and frozen['operation']==request.operation
                            and sorted(canonical(pin_value(p)) for p in request.sources)==sorted(
                                canonical(pin_value(i.pin)) for i in InputManifest.decode(frozen['manifest']).inputs),
                            'Continuation replay changed frozen premises')
                if old['status']=='completed':
                    commit = repo.commit_for_scene(identity)
                    require(commit is not None, 'Completed continuation has no accepted result')
                    # A replay is history acknowledgment, never a new use grant.
                    return dict(scene=identity.encode(),commit=commit['id'],result=commit['result'],phase='accepted_history',replayed=True)
                assessment = report.stage
            execution.claim(assessment)
            try:
                execution.setup(request,target)
                with execution.pulse:
                    scene.phase_hook('claimed')
                    commit = repo.commit_for_scene(identity)
                    if commit is None:
                        raw = execution.generate()
                        require(raw['effects'] and raw['effects'][0]['operation']==request.operation
                                and raw['effects'][0]['target']==str(request.target.identity), 'Continuation output changed operation scope')
                        _, commit = accept_output(execution,raw)
                        require(commit is not None, 'Continuation operation was not accepted')
                        scene.phase_hook('subjective_committed')
                    coordinator = MemoryCoordinator(execution)
                    with immediate_transaction(connection):
                        allowed = execution.accepting('complete') and coordinator.may_use(commit)
                        if allowed:
                            if commit['output']['reply_basis']!='independent':
                                repo.record_use(execution,commit,())
                            execution.repo.advance(access,execution.permit,'finish',dict(reason='memory_operation_result_accepted'))
                    require(allowed, 'Continuation result lacks current acceptance authority')
                    return dict(scene=identity.encode(),commit=commit['id'],result=commit['result'],phase='accepted',replayed=False)
            except Exception:
                try:
                    execution.suspend('memory_continuation_recovery_required')
                except Exception:
                    pass
                raise

    def list_pending(self, *, after=''):
        require(type(after) is str and (after=='' or str(uuid.UUID(after))==after), 'Invalid candidate cursor')
        with closing(connect_existing_database(self.app.state.database_path)) as connection:
            require(self.current(connection), 'Candidate index deployment blocked')
            subject = SubjectIdentityRepository(connection).resolve_silas().id
            composition = self.app.state.whole_mind_scene.memory
            require(composition.authorize(connection,subject,'list-pending',None) is True,
                    'Candidate index read scope missing')
            rows = connection.execute("SELECT id FROM mind_memory_candidate_heads WHERE subject_id=? "
                "AND status='pending' AND id>? ORDER BY id LIMIT ?",(subject.to_database(),after,protocol.PAGE+1)).fetchall()
            # An index page is not an adoption/use grant, nor a content search.
            references = tuple(OwnerPin('memory-candidate',uuid.UUID(r[0]),1,protocol.CANDIDATE,subject)
                               for r in rows[:protocol.PAGE])
            return references, rows[protocol.PAGE-1][0] if len(rows)>protocol.PAGE else None
