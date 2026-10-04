"""Explicitly installed bounded Context composition. Not production activation."""
import json
import uuid

from ..db.connection import immediate_transaction
from .budget_dispatch import BudgetExecution, ControlledFixedAdapter, FrozenRequest
from .budget import UNIT
from .scene import canonical, require, scene_id, context_entry, MAX_ATTEMPTS
from .scene_runtime import SceneExecution
from .context_input import RecentReader
from .context_repository import ContextRepository, CAPABILITY

OUTPUT='controlled-context-output-v1'
PREFIX='原话保留说话者和时间；旧表达不是现行事实证明。只使用获准材料，不把缺口说成不存在。'


def direct_reply(text='我在。'):
    return dict(contract=OUTPUT,branch='direct_reply',reply=[dict(role='silas',type='text',content=text,metadata={})])


def validate_output(value, phase):
    require(type(value) is dict and value.get('contract')==OUTPUT,'Unknown Context output')
    if value.get('branch')=='direct_reply':
        require(set(value)=={'contract','branch','reply'},'Mixed Context reply effect')
        from ..turn_service import _normalize_provider_output
        _normalize_provider_output(value['reply'])
    else:
        require(phase=='g0' and set(value)=={'contract','branch','query'} and value['branch']=='recall_proposal',
                'Unapproved Context branch/loop')
        from .recall import RecallQuery
        require(value['query'] is not None,'Empty search proposal')
        RecallQuery.parse(value['query'])
    return value


class ContextAdapter(ControlledFixedAdapter):
    """Fixed controlled byte responder, not a real model or fidelity claim."""
    capability=CAPABILITY

    def __init__(self, output=None):
        output=direct_reply() if output is None else output
        validate_output(output,'g0')
        super().__init__(output)
        self.received=[]

    def prepare(self, context, kind, policy):
        require(kind in ('g0','g1') and type(context) is dict,'Unknown Context dispatch')
        require(len(self.output)<=policy.output_limit,'Controlled output cannot fit before dispatch')
        return FrozenRequest(canonical(dict(messages=context['messages'],omission=context['omission'],
            recall=context.get('recall'),prefix=PREFIX,kind=kind,tools=[],output_limit=policy.output_limit,
            configuration=policy.configuration,capability=CAPABILITY,unit=UNIT)).encode())

    def dispatch(self, request):
        self.received.append(json.loads(request.wire))
        return super().dispatch(request)


class ContextComposition:
    def __init__(self, authorize, *, enabled=False):
        require(callable(authorize),'Named Context authority required')
        self.authorize,self.enabled=authorize,enabled

    def profile(self):
        # Exact app-owned installer for this single supported protocol. Missing,
        # false and arbitrary strings/dicts are not an experimental selector.
        if getattr(self,'recent_disclosure',None) is not True:
            return None
        return dict(contract='context-call-profile-v1',
            read='recent-conversation-disclosure-v1',purpose='recent-conversation')

    def permits(self,e,operation):
        return (self.enabled is True and e.access.capability==CAPABILITY and e.home is not None
                and self.authorize(e.connection,e.access.subject,e.permit.scene,operation) is True)


class ContextExecution(SceneExecution):
    def __init__(self,*args,**kwargs):
        super().__init__(*args,**kwargs)
        self.reader=None; self.material=None; self.refs=None; self.omission=None
        self.phase='g0'; self.read_stats=None; self.last_denial=None
        self.search_request=self.search_wire=None
        self.search_scope=None
        # Named application composition is sampled for this execution, not
        # inferred later from a mutable flag while reading historical calls.
        self.read_profile=self.composition.context.profile()

    def claim(self,assessment=None):
        with immediate_transaction(self.connection):
            require(self.profile_current(),'Context recent profile not installed')
            # Identity is accepted with FIRST claim, including the no-call gap.
            # Old recent calls have an explicit compatibility read; an empty
            # old Scene cannot acquire that identity from today's live flag.
            identity=scene_id(self.access.subject,'chat',self.home.id).encode()
            repo=ContextRepository(self.connection)
            calls=self.connection.execute('SELECT phase,attempt FROM mind_context_calls WHERE scene_id=? LIMIT ?',
                (identity,MAX_ATTEMPTS*2+1)).fetchall()
            old=self.repo.read(scene_id(self.access.subject,'chat',self.home.id))
            require(len(calls)<=MAX_ATTEMPTS*2,'Context call history exceeds bound')
            if old is not None:
                binding=context_entry(old)
                require(binding is not None or calls,
                        'Context unbound/legacy execution unsupported; history retained')
                require(binding is None or binding['profile']==self.read_profile,'Context entry profile mismatch')
                require(all(repo.profile(identity,*tuple(row))==self.read_profile for row in calls),
                        'Context call/entry profile mismatch')
            super().claim(assessment)

    def accepting(self,action):
        if not self.profile_current():
            return False  # no switch to C1 or a different use after capture
        if not self.composition.context.permits(self,action) or not super().accepting(action):
            return False
        if self.search_request is not None:
            from .decision_scope import DecisionScopeRepository
            if not DecisionScopeRepository(self.connection).current(self.access.subject,self.home.id,
                    self.search_request['scope_pins']): return False

        if action in ('admit','cancel') or self.refs is None: return True
        try:
            values,self.read_stats=self.reader.validate(self.refs)
            require(values==self.material['messages'],'Changed assembled sources')
            if self.phase=='g1':
                from .context_search import validate_supply
                if not validate_supply(self): return False
            return True
        except (ValueError,RuntimeError) as error:
            # Normal denial commits synchronized source restrictions. SQLite
            # errors (including an interrupted transaction) are never resumed.
            self.last_denial=str(error)
            self.composition.phase_hook('context_denied:'+str(error))
            return False

    def profile_current(self):
        return self.read_profile is not None and self.read_profile==self.composition.context.profile()

    def request_scope(self):
        return dict(scene=self.permit.scene.encode(),attempt=self.permit.attempt.encode(),fence=self.permit.fence,
                    **({'profile':dict(self.read_profile)} if self.read_profile is not None else {}),
                    snapshot=self.repo.read(self.permit.scene)['sealed'],configuration=self.access.configuration)

    def read_material(self):
        if self.phase=='g1':
            require(self.material is not None and self.search_request is not None,'Missing exact G1 inputs')
            return self.material
        self.reader=RecentReader(self)
        p=self.dispatcher.composition.policy
        def fits(messages):
            # Reserve the declared Recall result space before optional history.
            # All real wrappers and the Scene binding are measured, not guessed.
            request=self.dispatcher.composition.adapter.prepare(dict(messages=messages,omission=None,recall=None),'g0',p)
            body=json.loads(request.wire); body['scene']=self.request_scope()
            return len(canonical(body).encode())+p.output_limit+1000<=p.request_limit
        self.refs,messages,self.omission=self.reader.capture(fits)
        self.material=dict(messages=messages,omission=self.omission,recall=None)
        self.reader.prepare(self.refs)
        with immediate_transaction(self.connection):
            allowed=self.accepting('context_read')
        require(allowed,'Context initial source check refused: '+str(self.last_denial))
        return self.material

    def validate_request(self,request):
        e=self
        require(e.connection.in_transaction,'Context use outside final transaction')
        actual=json.loads(request.wire)
        expected=json.loads(e.dispatcher.composition.adapter.prepare(e.material,e.phase,e.dispatcher.composition.policy).wire)
        expected['scene']=self.request_scope()
        require(canonical(actual)==canonical(expected),'Changed final Context payload')
        ContextRepository(e.connection).bind_call(e,e.phase,e.refs,e.omission,request,e.read_stats)

    def generate(self,messages,evidence):
        binding=BudgetExecution(uuid.UUID(self.home.id),self.access.subject,self.access.work,'home-turn-v1',
            'context:'+self.phase+':'+str(self.home.attempt_no),self.phase,self.authority,
            prior_home_attempts=self.home.attempt_no-1,context_phase=self.phase,accepting_guard=self.accepting,
            request_validator=self.validate_request,request_scope=self.request_scope)
        return self.dispatcher.dispatch(messages,binding,on_admitted=lambda chain:self.seal(chain,messages,evidence))

    def scope_current(self,request,operation,scope=None):
        from .recall_runtime import RecallExecution
        return RecallExecution.scope_current(self,request,operation,scope or self.search_scope)


def run_context(e,home,messages,evidence):
    """Finite no-search or named search-answer path, never a generation loop."""
    from ..turn_service import _normalize_provider_output
    from .recall_repository import RecallRepository
    from .context_search import restore_accepted_query
    request=RecallRepository(e.connection).for_scene(e.permit.scene)
    if request is not None:
        original=restore_accepted_query(e,request)
        output=request['output']
    else:
        original=e.home.attempt_no
        output=validate_output(e.generate(messages,evidence),'g0')
    phases=[['g0',original]]
    if output['branch']=='recall_proposal':
        from .context_search import search_then_answer
        output=search_then_answer(e,output,messages,evidence)
        phases.append(['g1',e.home.attempt_no])
    final=_normalize_provider_output(output['reply'])
    e.composition.phase_hook('context_before_reply')
    with immediate_transaction(e.connection), e.reader.check_service.reply_reads():
        allowed=e.accepting('reply')
        if allowed:
            done=home.complete(e.home.id,e.home.attempt_no,final,_scene_guard=lambda c,r,op:e.accepting('reply'))
            allowed=done.applied
            if allowed:
                ContextRepository(e.connection).accept_reply(e,phases)
                e.repo.advance(e.access,e.permit,'finish',dict(reason='context_reply_accepted'))
    require(allowed,'Context final source authority refused: '+str(e.last_denial))
    e.composition.phase_hook('completed')
