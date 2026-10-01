"""App-owned explicit active-search work. Not a scheduler or a public grant API."""
from contextlib import closing
from dataclasses import dataclass
import uuid

from ..db.connection import connect_existing_database, immediate_transaction
from ..db.repositories import MessageRepository
from . import recall
from .identity import SubjectId, SubjectIdentityRepository
from .raw_evidence_repository import RawEvidenceRepository
from .source_lineage import EvidenceVersionPin
from .dependency import pin_value
from .scene import canonical, require, scene_id
from .scene_repository import SceneAccess
from .scene_recovery import inspect_effects
from .recall_runtime import RecallExecution, accept_output, deliver
from .recall_repository import RecallRepository
from .runtime_gate import CHAT_TYPED_INGRESS_GATE, WholeMindMode
from .durable_activation import DurableActivationState
from .evidence_admission_repository import EvidenceAdmissionRepository
from .budget import BudgetError


@dataclass(frozen=True)
class RecallInvocation:
    identity: uuid.UUID
    subject: SubjectId
    sources: tuple[EvidenceVersionPin, ...]


class RecallIngress:
    def __init__(self,app):
        self.app=app

    def current(self,c):
        s=self.app.state; scene=s.whole_mind_scene
        if (scene is None or scene.recall is None or scene.recall.enabled is not True or scene.enabled is not True
                or not s.whole_mind_scene_admitted or not s.whole_mind_budget_admitted
                or scene.capability!=recall.CAPABILITY
                or s.whole_mind_runtime_gate.decide(CHAT_TYPED_INGRESS_GATE).mode is not WholeMindMode.ACTIVE
                or s.whole_mind_durable_activation.state is not DurableActivationState.READY):
            return False
        fence=s.whole_mind_epoch_fence
        if fence is None: return False
        owner=EvidenceAdmissionRepository(c)
        return not owner.is_epoch_disabled(fence.epoch_id) and owner.get_epoch(fence.epoch_id).fence()==fence

    def run(self,request):
        require(type(request) is RecallInvocation and type(request.identity) is uuid.UUID
                and type(request.subject) is SubjectId and type(request.sources) is tuple
                and 1<=len(request.sources)<=16 and all(type(p) is EvidenceVersionPin for p in request.sources),
                'Invalid explicit Recall proposal')
        require(len(set(request.sources))==len(request.sources),'Duplicate Recall input')
        with closing(connect_existing_database(self.app.state.database_path)) as c:
            require(self.current(c),'Recall entry deployment blocked')
            scene=self.app.state.whole_mind_scene; authority=scene.recall.entry_authority
            def approved(connection):
                return self.current(connection) and callable(authority) and authority(connection,request) is True
            require(approved(c),'Exact Recall work not issued by app authority')
            require(SubjectIdentityRepository(c).resolve_silas().id==request.subject,'Foreign Recall Subject')
            evidence=[]; messages=[]
            # All associations are verified before claim, writes, or gate sync.
            for pin in request.sources:
                source=RawEvidenceRepository(c).get_by_id(pin.evidence_id)
                require(source.subject_id==request.subject and EvidenceVersionPin.of(source)==pin,'Foreign/stale Recall input')
                message=MessageRepository(c).get(source.source_ref.to_database())
                require(message is not None and message.client_id==source.source_client_id,'Missing accepted Recall trigger')
                evidence.append(source); messages.append(message)
            key='active-recall:'+str(request.identity)
            access=SceneAccess(request.subject,'controlled_nonchat',key,key,scene.budget.policy.configuration,
                recall.CAPABILITY,scene.budget.epoch,str(uuid.uuid4()),approved,enabled=True)
            dispatcher=scene.budget.bind(c,execution_guard=lambda:approved(c))
            e=RecallExecution(c,scene,dispatcher,access)
            identity=scene_id(request.subject,access.entry,key)
            old=e.repo.read(identity); assessment=None
            if old:
                frozen=e.repo.snapshot(identity)
                if frozen is not None:
                    require(sorted(canonical(pin_value(p)) for p in request.sources)==
                            sorted(canonical(v['evidence']) for v in frozen['messages']), 'Recall retry changed frozen input')
                report=inspect_effects(c,identity)
                require(not report.blockers and report.stage not in ('unknown','result_missing'),
                        'Unaccepted generation cannot be blindly replayed')
                if old['status']=='completed':
                    result=RecallRepository(c).for_scene(identity)
                    require(result is not None,'Completed Recall request missing')
                    return dict(scene=identity.encode(),request=result['id'],phase='accepted_history',replayed=True)
                assessment=report.stage
            e.claim(assessment)
            try:
                with e.pulse:
                    scene.phase_hook('claimed')
                    result=RecallRepository(c).for_scene(identity)
                    if result is None:
                        raw=e.generate(messages,evidence)
                        _,result=accept_output(e,raw)
                        scene.phase_hook('recall_accepted')
                    if result['output']['query'] is not None:
                        deliver(e,result)
                    with immediate_transaction(c):
                        allowed=e.accepting('complete')
                        if allowed:
                            e.repo.advance(access,e.permit,'finish',dict(reason='recall_handoff_completed'))
                    require(allowed,'Recall final authority lost')
                    return dict(scene=identity.encode(),request=result['id'],phase='accepted',replayed=False)
            except Exception as error:
                try: e.suspend('recall_recovery_required')
                except Exception: pass
                if type(error) is BudgetError and str(error)=='Budget exhausted':
                    # No scheduler, invented zero result, or new chain. An
                    # explicit later invocation may resume under then-current
                    # pool windows; the original chain's total never resets.
                    result=RecallRepository(c).for_scene(identity)
                    return dict(scene=identity.encode(),request=result['id'] if result else None,
                                phase='budget_exhausted',replayed=False)
                raise
