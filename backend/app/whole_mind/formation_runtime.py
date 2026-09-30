"""Actual formation input/output wiring; controlled responder is not cognition."""
import uuid

from ..db.connection import immediate_transaction
from ..db.repositories import MessageRepository
from . import formation as protocol, memory
from .scene import require, canonical, digest
from .scene_runtime import SceneExecution
from .dependency import DependencyInput, InputManifest, OwnerPin, FORMATION_DEPENDENCY, decode_pin
from .dependency_gate import DependencyGate
from .source_lineage import EvidenceVersionPin, EvidenceUsePurpose
from .memory_runtime import MemoryComposition, MemoryCoordinator
from .memory_repository import MemoryRepository
from .formation_input import FormationSourceGrant, FormationInputReader, build
from .formation_repository import FormationRepository
from .formation_material import FormationMaterialRepository
from .reply_source import ReplyReference, ReplyReadScope, ReplySourceReader, ReplySourceRepository
from .read_boundary import MAX_READ_LIFETIME_MS
from .decision_scope import DecisionScopeRepository


class FormationAdapter:
    """Controlled bounded responder port, not a real provider/token guarantee.

    Responder must enforce its stated byte bound itself. The final request is
    supplied to the actual call, not ignored in favor of a prefilled candidate.
    A lying/violating responder leaves unknown consumption; never clips output.
    """
    capability = protocol.CAPABILITY

    def __init__(self,responder):
        require(callable(getattr(responder,'respond',None)) and type(responder.max_output_bytes) is int
                and 1<=responder.max_output_bytes<=memory.MAX_RECORD_BYTES,'Unbounded/unknown responder contract')
        self.responder,self.calls=responder,0

    def prepare(self,context,kind,policy):
        from .budget_dispatch import FrozenRequest
        from .budget import UNIT, canonical as wire_canonical
        from .scene import decode
        from .memory_input import MemoryMaterial
        require((type(context) is protocol.FormationMaterial and kind in ('submit','formation_review')
                 or type(context) is MemoryMaterial and kind=='memory_continuation')
                and self.responder.max_output_bytes<=policy.output_limit,
                'Responder cannot enforce approved output bound')
        field='memory_input' if type(context) is MemoryMaterial else 'formation_input'
        return FrozenRequest(wire_canonical(dict(**{field:decode(context.value)},kind=kind,tools=[],
            output_limit=policy.output_limit,configuration=policy.configuration,capability=self.capability,unit=UNIT)).encode())

    def validate(self,request,policy):
        from .budget import decode
        body=decode(request.wire.decode(),1048576)
        require(body['capability']==self.capability and body['configuration']==policy.configuration
                and body['tools']==[] and body['output_limit']==policy.output_limit
                and self.responder.max_output_bytes<=policy.output_limit,'Changed formation dispatch contract')

    def dispatch(self,request):
        from .budget import decode
        from .budget_dispatch import UsageEvidence
        body=decode(request.wire.decode(),1048576)
        require(self.responder.max_output_bytes<=body['output_limit'],'Responder bound changed')
        self.calls+=1
        raw=self.responder.respond(request.wire,body['output_limit'])
        require(type(raw) is bytes and len(raw)<=self.responder.max_output_bytes,'Unverifiable bounded response')
        # Parsing/schema rejection remains a spent invocation, not a refund.
        return UsageEvidence(request.fingerprint,raw,(1,len(request.wire),len(raw)),
                             'controlled-formation-response:'+request.fingerprint)


class FormationMemoryComposition(MemoryComposition):
    def permits(self,execution,operation,target):
        return (self.enabled is True and execution.access.capability==protocol.CAPABILITY and execution.authority()
                and self.authorize(execution.connection,execution.access.subject,operation,target) is True)


class FormationComposition:
    def __init__(self,authorize,source_authority,*,enabled=False,home_sources=None,review_authority=None,work_authority=None):
        require(callable(authorize) and callable(source_authority),'Named formation scopes required')
        self.enabled,self.source_authority=enabled,source_authority
        self.home_sources=home_sources or (lambda c,s,t: ())
        self.review_authority=review_authority
        self.work_authority=work_authority
        self.memory=FormationMemoryComposition(authorize,enabled=enabled)

    def permits_sources(self,execution,grant):
        return (self.enabled is True and type(grant) is FormationSourceGrant and grant.subject==execution.access.subject
                and grant.work==execution.access.work and grant.configuration==execution.access.configuration
                and grant.issued_at<=execution.composition.clock()<grant.expires_at and execution.authority()
                and self.source_authority(execution.connection,grant) is True)


class FormationExecution(SceneExecution):
    def __init__(self,*args,**kwargs):
        super().__init__(*args,**kwargs)
        self.reply_reader=None
        self.source_grant=None
        self.gate=DependencyGate(self.connection,owners={'scene':self.owner},formation=True,reply_authority=self.reply_authority)

    def reply_authority(self,connection,pin):
        return self.reply_reader is not None and self.reply_reader.permits_pin(connection,pin)

    def restore_read_scope(self,snapshot):
        sources=[]
        for item in snapshot['packet']['sources']:
            pin=decode_pin(item['source'])
            if type(pin) is EvidenceVersionPin: sources.append(pin)
            else:
                _,row=ReplySourceRepository(self.connection).read(str(pin.identity),self.access.subject)
                sources.append(ReplyReference(row['turn_id'],row['id'],row['version']))
        self.source_grant=FormationSourceGrant.for_execution(self,tuple(sources))
        require(self.composition.formation.permits_sources(self,self.source_grant),'Current formation source scope denied')
        replies=tuple(p for p in sources if type(p) is ReplyReference)
        if replies:
            now=self.composition.clock()
            scope=ReplyReadScope(self.access.subject,self.access.work,self.access.configuration,'historical-expression',
                                 replies,now,now+MAX_READ_LIFETIME_MS)
            self.reply_reader=ReplySourceReader(self.connection,scope,enabled=True,clock=self.composition.clock,
                guard=lambda c,s:c is self.connection and self.composition.formation.permits_sources(self,self.source_grant))

    def validate_sources(self,snapshot):
        require(self.source_grant is not None and self.composition.formation.permits_sources(self,self.source_grant),
                'Formation current read scope lost')
        from .formation_input import batch_coverage
        require(canonical(batch_coverage(self.connection,[s['slice'] for s in snapshot['packet']['sources']]))
                ==canonical(snapshot['packet']['batch_coverage']),'Changed accepted formation batch')
        for source in snapshot['packet']['sources']:
            value=source['slice']; pin=decode_pin(source['source'])
            if type(pin) is EvidenceVersionPin:
                from .formation_input import source_member
                require(canonical(source_member(self.connection,pin))==canonical(value),'Changed accepted Mori formation slice')
            else:
                actual=self.reply_reader.read(self.reply_reader.scope,str(pin.identity))
                require(canonical(actual)==canonical(value),'Changed accepted expression slice')
        material=FormationMaterialRepository(self.connection).read(decode_pin(snapshot['packet']['material']))
        require(material is not None and digest(material)==snapshot['packet']['material_digest'],'Changed formation material')

    def accepting(self,action):
        if not self.composition.memory.permits(self,'generate',None): return False
        if action in ('admit','cancel'): return super().accepting(action)
        snapshot=self.repo.snapshot(self.permit.scene)
        if snapshot is not None:
            self.validate_sources(snapshot)
        return super().accepting(action)

    def seal(self,chain,messages,evidence):
        old=self.repo.snapshot(self.permit.scene)
        if old is not None:
            require(old['chain']==chain['id'],'Formation retry changed BudgetChain')
            self.restore_read_scope(old)
        else:
            if self.home:
                require(len(messages)==len(evidence) and 1<=len(messages)<=protocol.MAX_SOURCES,'Incomplete current Home batch')
                by_id={r.source_ref.to_database():r for r in evidence}
                pins=[]
                for message in messages:
                    record=by_id.get(message.id)
                    require(record is not None and record.subject_id==self.access.subject and record.source_turn_id==self.home.id
                            and record.source_client_id==message.client_id,'Foreign admitted formation batch')
                    pins.append(EvidenceVersionPin.of(record))
                extra=self.composition.formation.home_sources(self.connection,self.access.subject,self.home.id)
                require(type(extra) is tuple,'Typed supplementary source scope required')
                self.source_grant=FormationSourceGrant.for_execution(self,tuple(pins)+extra)
            require(self.source_grant is not None,'Missing exact targetless source scope')
            with immediate_transaction(self.connection):
                packet,inputs=build(self,self.source_grant)
                mode='expression-only' if any(type(i.pin) is not EvidenceVersionPin for i in inputs) else 'semantic-content'
                manifest=InputManifest(self.owner.operation,self.pin,inputs,uuid.uuid4(),self.access.configuration,
                                       profile=FORMATION_DEPENDENCY,interpretation=mode)
                self.owner.candidate=dict(contract=protocol.SNAPSHOT,scene=self.permit.scene.encode(),subject=self.access.subject.to_database(),
                    chain=chain['id'],manifest=manifest.encode(),messages=[s['slice'] for s in packet['sources'] if s['slice']['role']=='mori'],
                    configuration=self.access.configuration,capability=protocol.CAPABILITY,packet=packet,
                    opportunity=None if self.home else self.opportunity['id'],
                    recovery='same-scene-owner-readback-v1',escalation='original-chain-explicit-authority-only',
                    declarations=dict(required=['formation_packet'],optional={'recall':'not_installed'},
                        authority_critical=['current_scene','current_sources','current_memory_scope','budget']))
                decision=self.gate._capture_in_transaction('scene',self.owner.operation)
                require(decision.allowed,'Formation Scene inputs refused: '+decision.reason)
            self.composition.phase_hook('sealed')
        if self.home:
            from .subjective_runtime import prepare
            prepare(self)
        return self.read_material()

    def read_material(self):
        self.read_boundary=FormationInputReader(self)
        return self.read_boundary.read()

    def generate(self,messages=(),evidence=()):
        if self.home: return super().generate(messages,evidence)
        from .budget_dispatch import BudgetExecution
        from .scene import attempt_id
        binding=BudgetExecution(self.permit.scene.value,self.access.subject,self.access.work,'controlled-scene-v1',
            self.permit.attempt.encode(),'formation_review',self.authority,background=True,
            accepting_guard=self.accepting,request_validator=lambda request:self.read_boundary.validate_request(request),
            prior_scene_attempts=tuple(attempt_id(self.permit.scene.encode(),n).encode() for n in range(1,self.permit.fence)),
            request_scope=lambda:dict(scene=self.permit.scene.encode(),attempt=self.permit.attempt.encode(),
                fence=self.permit.fence,snapshot=self.repo.read(self.permit.scene)['sealed'],configuration=self.access.configuration))
        return self.dispatcher.dispatch((),binding,on_admitted=lambda chain:self.seal(chain,(),()))


def configure_memory_proposal(coordinator):
    c=coordinator
    source=InputManifest.decode(c.execution.repo.snapshot(c.execution.permit.scene)['manifest'])
    effect=c.output['effects'][0]
    selected={p['index'] for p in effect['premises']}
    require(selected | set(effect['excluded']) == set(range(len(source.inputs))), 'Every actual formation input needs explicit disposition')
    inputs=tuple(DependencyInput(source.inputs[p['index']].pin,EvidenceUsePurpose(p['role'])) for p in effect['premises'])
    c.candidate=None
    owner='memory-candidate' if effect['operation']=='defer' else 'memory'
    if owner=='memory-candidate':
        count=c.connection.execute("SELECT COUNT(*) FROM mind_memory_candidate_heads WHERE subject_id=? AND status='pending'",
                                   (c.execution.access.subject.to_database(),)).fetchone()[0]
        require(count<memory.MAX_PENDING,'Deferred capacity reached')
    c.pin=OwnerPin(owner,uuid.UUID(memory.identity(c.scene,'candidate' if owner=='memory-candidate' else 'memory')),1,
                   memory.CANDIDATE if owner=='memory-candidate' else memory.CONTRACT,c.execution.access.subject)
    c.manifest=InputManifest(c.operation,c.pin,inputs,uuid.UUID(memory.identity(c.scene,'capture')),c.execution.access.configuration,
        excluded=tuple(source.inputs[n] for n in effect['excluded']),profile=FORMATION_DEPENDENCY,
        interpretation=c.output['recognition']['interpretation'])


def accepted(execution):
    value=FormationRepository(execution.connection).result(execution.permit.scene)
    if value is not None:
        execution.restore_read_scope(execution.repo.snapshot(execution.permit.scene))
        if execution.home:
            from .subjective_runtime import prepare
            prepare(execution)
    return value


def accept_output(execution,output):
    protocol.validate_output(output)
    if execution.home: require(bool(output['reply']),'Home formation still requires a reply batch')
    else: require(not output['reply'],'Targetless review must be silent')
    with immediate_transaction(execution.connection):
        require(execution.accepting('recognition_accept'),'Formation accepting authority lost')
        from .scene import SceneError
        from .dependency import DependencyError
        coordinator=MemoryCoordinator(execution)
        try:
            with coordinator.gate._atomic('formation_optional_memory'):
                commit=coordinator.accept(output)
        except (SceneError,DependencyError):
            if output['reply_basis']!='independent': raise
            commit=None
        require(execution.connection.in_transaction,'Formation transaction was aborted')
        require(output['reply_basis']=='independent' or commit is not None,'Dependent confirmation lacks accepted effect')
        # Preserve the rejected proposal and exact typed outcome. It is not
        # relabelled as a freely chosen no-proposal or a successful Memory.
        result=FormationRepository(execution.connection).append(execution,output,commit)
        execution.composition.phase_hook('formation_result_accepted')
        return output,result


def complete(execution,home,output,result,messages):
    e=execution
    repository=FormationRepository(e.connection)
    with immediate_transaction(e.connection):
        def guard(connection,row,operation):
            if not e.accepting('reply'): return False
            require(repository.result(e.permit.scene)==result,'Changed formation result')
            if not DecisionScopeRepository(connection).current(e.access.subject,e.home.id,result['scope_pins']): return False
            if output['reply_basis']!='independent':
                commit=MemoryRepository(connection).commit_for_scene(e.permit.scene)
                return commit is not None and MemoryCoordinator(e).may_use(commit)
            return True
        completed=home.complete(e.home.id,e.home.attempt_no,messages,_scene_guard=guard)
        if completed.applied:
            if output['reply_basis']!='independent':
                commit=MemoryRepository(e.connection).commit_for_scene(e.permit.scene)
                MemoryRepository(e.connection).record_use(e,commit,completed.snapshot.silas_messages)
            repository.record_use(e,result,completed.snapshot.silas_messages)
            e.repo.advance(e.access,e.permit,'finish',dict(reason='formation_home_reply_accepted'))
        return completed
