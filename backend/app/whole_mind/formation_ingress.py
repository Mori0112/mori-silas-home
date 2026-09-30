"""App-owned finite neutral work and silent targetless recognition, not Wake."""
from contextlib import closing
from types import SimpleNamespace
import uuid

from ..db.connection import connect_existing_database, immediate_transaction
from . import formation as protocol
from .scene import require, scene_id
from .scene_repository import SceneAccess
from .identity import SubjectIdentityRepository
from .memory_ingress import MemoryIngress
from .formation_runtime import FormationExecution, accept_output
from .formation_input import FormationSourceGrant, build
from .formation_work import FormationWork, FormationWorkRepository, source_read
from .formation_repository import FormationRepository
from .memory_repository import MemoryRepository
from .memory_runtime import MemoryCoordinator


class _NeutralRead:
    """No Scene/Attempt/subjective authority; only scoped source processing."""
    def __init__(self,connection,composition,access,guard):
        self.connection,self.composition,self.access=connection,composition,access
        self.authority=guard
        self.reply_reader=None

    def reply_authority(self,connection,pin):
        return self.reply_reader is not None and self.reply_reader.permits_pin(connection,pin)


class FormationIngress:
    capability=protocol.CAPABILITY

    def __init__(self,app): self.app=app

    def current(self,connection):
        return (MemoryIngress.current(self,connection) and self.app.state.whole_mind_scene.formation is not None
                and self.app.state.whole_mind_scene.formation.enabled is True)

    def continue_target(self,request):
        # The original exact target/version issuer and parent/child path remain
        # authoritative. This is not the targetless opportunity authority.
        return MemoryIngress.run(self,request)

    def process_page(self,request,*,cursor=0):
        require(type(request) is FormationWork and type(cursor) is int and 0<=cursor<protocol.MAX_WORK_SOURCES,
                'Malformed finite processing request')
        with closing(connect_existing_database(self.app.state.database_path)) as c:
            scene=self.app.state.whole_mind_scene
            require(self.current(c),'Formation processing deployment blocked')
            require(SubjectIdentityRepository(c).resolve_silas().id==request.subject,'Foreign formation Subject')
            authority=scene.formation.work_authority if scene and scene.formation else None
            def approved():
                return self.current(c) and callable(authority) and authority(c,request) is True
            require(approved(),'Unissued formation work')
            if not request.sources:
                return dict(work=None,material=None,opportunity=None,continuation=None,
                            phase='no_admitted_material',semantic_model_calls=0)
            with immediate_transaction(c):
                require(approved(),'Work authority lost')
                # Check every source's Subject before even recording work. Body
                # reads remain bounded by the actual page and exact read scope.
                from .source_lineage import EvidenceVersionPin
                from .raw_evidence_repository import RawEvidenceRepository
                from ..db.reply_acceptance import read_completion
                from .formation_input import bounded_source_read
                with bounded_source_read(c):
                    for p in request.sources:
                        if type(p) is EvidenceVersionPin:
                            record=RawEvidenceRepository(c).get_by_id(p.evidence_id)
                            require(record.subject_id==request.subject and EvidenceVersionPin.of(record)==p,'Foreign/stale work Evidence')
                        else:
                            _,rows=read_completion(c,p.turn)
                            require(any(r['id']==p.message and r['version']==p.version for r in rows),'Forged work reply')
                repository=FormationWorkRepository(c)
                work=repository.accept(request,scene.budget.policy.configuration,scene.clock())
                scene.phase_hook('formation_work_registered')
                pages,current=repository.pages(work['id'])
                if cursor<current:
                    page=next((p for p in pages if p['cursor']==cursor),None)
                    require(page is not None,'Not a real prior page cursor')
                else:
                    require(cursor==current<len(request.sources),'Stale/gapped work cursor')
                    access=SimpleNamespace(subject=request.subject,work='formation-work:'+work['id'],
                                           configuration=scene.budget.policy.configuration)
                    context=_NeutralRead(c,scene,access,approved)
                    grant=FormationSourceGrant.for_execution(context,request.sources[cursor:cursor+protocol.MAX_SOURCES])
                    packet,_=build(context,grant)
                    page=repository.append_page(work,cursor,packet)
                    scene.phase_hook('formation_page_written')
                opportunity=repository.offer(work,page,scene.clock())
                return dict(work=work['id'],material=page['material'],opportunity=opportunity['id'] if opportunity else None,
                            continuation=page['end'] if page['end']<len(request.sources) else None,
                            phase='neutral_material_available' if opportunity else 'already_offered_coverage',semantic_model_calls=0)

    def run(self,opportunity_id):
        require(type(opportunity_id) is str and str(uuid.UUID(opportunity_id))==opportunity_id,'Typed opportunity reference required')
        with closing(connect_existing_database(self.app.state.database_path)) as c:
            require(self.current(c),'Formation review deployment blocked')
            scene=self.app.state.whole_mind_scene
            opportunity=FormationWorkRepository(c).opportunity(opportunity_id)
            authority=scene.formation.review_authority
            def approved(connection):
                return self.current(connection) and callable(authority) and authority(connection,opportunity) is True
            require(approved(c),'Unissued recognition opportunity')
            subject=SubjectIdentityRepository(c).resolve_silas().id
            require(subject.to_database()==opportunity['subject'],'Foreign recognition Subject')
            key='formation-review:'+opportunity_id
            access=SceneAccess(subject,'controlled_nonchat',key,key,scene.budget.policy.configuration,
                              protocol.CAPABILITY,scene.budget.epoch,str(uuid.uuid4()),approved,enabled=True)
            execution=FormationExecution(c,scene,scene.budget.bind(c,execution_guard=lambda:approved(c)),access)
            execution.opportunity=opportunity
            work=FormationWorkRepository(c).read(opportunity['work'])
            start=opportunity['cursor']
            execution.source_grant=FormationSourceGrant.for_execution(execution,tuple(source_read(s) for s in work['sources'][start:start+protocol.MAX_SOURCES]))
            identity=scene_id(subject,access.entry,key)
            old=execution.repo.read(identity)
            assessment=None
            if old is not None:
                from .scene_recovery import inspect_effects
                report=inspect_effects(c,identity)
                require(not report.blockers and report.stage not in ('unknown','result_missing'),'Unresolved recognition cannot be rerun')
                if old['status']=='completed':
                    result=FormationRepository(c).result(identity)
                    require(result is not None,'Completed review lacks processing result')
                    return dict(scene=identity.encode(),result=result,phase='accepted_history',replayed=True)
                assessment=report.stage
            execution.claim(assessment)
            try:
                with execution.pulse:
                    scene.phase_hook('claimed')
                    result=FormationRepository(c).result(identity)
                    if result is None:
                        output=execution.generate()
                        _,result=accept_output(execution,output)
                        scene.phase_hook('recognition_accepted')
                    else:
                        execution.restore_read_scope(execution.repo.snapshot(identity))
                    with immediate_transaction(c):
                        require(execution.accepting('complete'),'Review completion authority lost')
                        commit=MemoryRepository(c).commit_for_scene(identity)
                        if result['output']['reply_basis']!='independent':
                            require(commit is not None and MemoryCoordinator(execution).may_use(commit),'Review result cannot be confirmed')
                            MemoryRepository(c).record_use(execution,commit,())
                        FormationRepository(c).record_use(execution,result,())
                        execution.repo.advance(access,execution.permit,'finish',dict(reason='silent_recognition_accepted'))
                    return dict(scene=identity.encode(),result=result,phase='accepted',replayed=False)
            except Exception:
                try: execution.suspend('formation_review_recovery_required')
                except Exception: pass
                raise
