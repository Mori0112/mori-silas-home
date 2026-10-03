"""Named Recall composition. No automatic adoption or second model invocation."""
import hashlib
import uuid

from ..db.connection import immediate_transaction
from . import recall
from .scene import canonical, decode, digest, keys, require
from .scene_runtime import SceneExecution
from .budget import BudgetCommand, BudgetOperationId, UNIT, issued
from .budget_repository import BudgetRepository
from .budget_dispatch import ControlledFixedAdapter, _ExactAuthority
from .decision_scope import DecisionScopeRepository
from .read_boundary import MAX_READ_LIFETIME_MS
from .recall_repository import RecallRepository
from .recall_scan import SearchWork, SearchLimits, scan_memory, final_memory_candidates
from .recall_sources import MemoryReadView
from .recall_handoff import make_handoff, context_metadata, trace_metadata, resolver_wire


class RecallAdapter(ControlledFixedAdapter):
    """Controlled query responder; this fixed fixture is not model cognition."""
    capability=recall.CAPABILITY

    def __init__(self, output):
        recall.validate_output(output)
        super().__init__(output)


def validate_scope(scope, query, state, chain):
    keys(scope,'contract subject scene work configuration chain query source purpose session issued expires')
    parsed=recall.RecallQuery.parse(query)
    require(scope['contract']=='active-recall-permission-v1' and scope['subject']==state['subject']
            and scope['scene']==state['id'] and scope['work']==state['work']
            and scope['configuration']==state['configuration'] and scope['chain']==chain
            and scope['query']==digest(query) and scope['source']==parsed.source and scope['purpose']==parsed.purpose,
            'Recall scope binding mismatch')
    require(scope['session'] is None or str(uuid.UUID(scope['session']))==scope['session'], 'Invalid Recall session')
    require(type(scope['issued']) is int and type(scope['expires']) is int
            and 0<=scope['issued']<scope['expires']<=scope['issued']+MAX_READ_LIFETIME_MS, 'Invalid Recall lifetime')


class RecallComposition:
    """Installed app authority, not HTTP fields or a model's reason string.

    authorize(connection, Subject, Scene, operation, query) must return True.
    sources are installed as a closed server scope. Ordinary defaults deny all.
    """
    def __init__(self, authorize, *, enabled=False, sources=('memory',), source_session=None, handoff=None, entry_authority=None):
        require(callable(authorize) and type(sources) is tuple and sources
                and len(set(sources))==len(sources) and all(s in recall.SOURCES for s in sources),
                'Named Recall authority required')
        self.authorize,self.enabled,self.sources=authorize,enabled,sources
        self.source_session=source_session
        require(handoff is None or callable(handoff),'Invalid typed Recall consumer')
        self.handoff=handoff
        require(entry_authority is None or callable(entry_authority),'Invalid local Recall entry authority')
        self.entry_authority=entry_authority

    def permits(self,e,operation,query=None):
        named=(e.access.capability==recall.CAPABILITY or (e.access.capability=='controlled-context-v1'
               and e.composition.context is not None and e.read_profile is not None
               and e.composition.context.permits(e,'recall:'+operation)))
        return (self.enabled is True and named and e.authority()
                and (query is None or query.source in self.sources)
                and self.authorize(e.connection,e.access.subject,e.permit.scene,operation,query) is True)

    def issue(self,e,query):
        require(self.permits(e,'issue',query),'Recall issuer refused scope')
        state=e.repo.read(e.permit.scene); snapshot=e.repo.snapshot(e.permit.scene)
        session=e.home.session_id if e.home else self.source_session
        if query.source!='memory':
            require(session is not None,'Chat source needs an exact issued session')
        now=e.composition.clock()
        scope=dict(contract='active-recall-permission-v1',subject=e.access.subject.to_database(),
            scene=e.permit.scene.encode(),work=e.access.work,configuration=e.access.configuration,
            chain=snapshot['chain'],query=digest(query.value()),source=query.source,purpose=query.purpose,
            session=session,issued=now,expires=now+MAX_READ_LIFETIME_MS)
        validate_scope(scope,query.value(),state,snapshot['chain'])
        return scope


class RecallExecution(SceneExecution):
    def accepting(self,action):
        if not self.composition.recall.permits(self,action):
            return False
        return super().accepting(action)

    def scope_current(self,request,operation,scope=None):
        query=recall.RecallQuery.parse(request['output']['query'])
        scope=request['scope'] if scope is None else scope
        state=self.repo.read(self.permit.scene)
        validate_scope(scope,query.value(),state,request['chain'])
        return (request['scene']==self.permit.scene.encode() and self.composition.recall.permits(self,operation,query)
                and scope['issued']<=self.composition.clock()<scope['expires'])


def accepted(e):
    result=RecallRepository(e.connection).for_scene(e.permit.scene)
    if result is not None and e.home:
        from .subjective_runtime import prepare
        prepare(e)
    return result


def accept_output(e,output):
    recall.validate_output(output)
    require(bool(output['reply'])==bool(e.home),'Recall Home reply/nonchat silence mismatch')
    result=None
    with immediate_transaction(e.connection):
        if e.accepting('recall_accept'):
            scope=e.composition.recall.issue(e,recall.RecallQuery.parse(output['query'])) if output['query'] else None
            result=RecallRepository(e.connection).append(e,output,scope)
    require(result is not None,'Recall proposal acceptance denied')
    return output,result


def complete(e,home,output,result,messages):
    with immediate_transaction(e.connection):
        def guard(c,row,operation):
            return (e.accepting('reply') and RecallRepository(c).for_scene(e.permit.scene)==result
                    and DecisionScopeRepository(c).current(e.access.subject,e.home.id,result['scope_pins']))
        done=home.complete(e.home.id,e.home.attempt_no,messages,_scene_guard=guard)
        if done.applied:
            e.repo.advance(e.access,e.permit,'finish',dict(reason='recall_independent_reply_accepted'))
        return done


def deliver(e,result):
    dispatcher=RecallDispatcher(e)
    existing=dispatcher.repository.events(result['id'])
    if any(item['stage']=='supplied' and item['kind']=='search' for item in existing):
        # A Home reply retry does not replay a disclosed body or run another
        # search. Already supplied pages are evidence, not a reusable permit.
        return
    wire=dispatcher.run(result)
    consumer=e.composition.recall.handoff
    if consumer is not None:
        def continuation(selection):
            # Same issued request, exact scope and live Scene. A continuation is
            # an actual paid call, not a cursor/metadata bypass or new proposal.
            if type(selection) is dict and selection.get('operation')=='search_next':
                keys(selection,'operation')
                return dispatcher.run(result)
            return dispatcher.run(result,resolve=selection)
        consumer(wire,continuation)


class RecallDispatcher:
    """One actual local call on the already admitted chain, with a final sink.

    Budget private same-connection acceptance is composed, never nested public
    BEGIN. Started records conservatively spend engineering quota even if the
    process exits before completing the page. Lost authorship is not a refund.
    """
    def __init__(self,execution):
        self.e=execution
        self.connection=execution.connection
        self.repository=RecallRepository(self.connection)
        self.budget=BudgetRepository(self.connection)

    def accounting(self):
        return self.e.dispatcher.composition.enabled is True and self.e.dispatcher.execution_guard()

    def command(self,request,attempt,action,args,stage,guard):
        op=BudgetOperationId(uuid.uuid5(uuid.NAMESPACE_URL,request['id']+':'+attempt+':'+stage))
        command=BudgetCommand(op,self.e.access.subject,action,canonical(args),'controlled-recall-budget-v1')
        return self.budget._execute_in_transaction(op,_ExactAuthority(command,guard))

    def run(self,request,*,resolve=None,expected_attempt=None):
        e=self.e; c=e.dispatcher.composition; p=c.policy
        require(request['output']['query'] is not None and request==self.repository.read(request['id']),
                'Unissued Recall invocation')
        require(not self.connection.in_transaction,'Local scan cannot hold outer write transaction')
        query=recall.RecallQuery.parse(request['output']['query'])
        # A new actual invocation obtains current authority for the EXACT old
        # scope. This does not resurrect an old permit or refill its chain.
        scope=e.composition.recall.issue(e,query)
        require({k:v for k,v in scope.items() if k not in ('issued','expires')}==
                {k:v for k,v in request['scope'].items() if k not in ('issued','expires')},
                'Recall continuation cannot expand accepted scope')
        current=lambda operation:e.scope_current(request,operation,scope)
        require(current('resolve' if resolve else 'search'),'Recall current scope refused')
        events=self.repository.events(request['id'])
        starts=[v for v in events if v['stage']=='started']
        # A finite whole-request allowance, reserved by started attempts. No
        # refill on failed/unknown attempts or changes of Scene execution fence.
        require(len(starts)<4,'Recall request engineering-attempt limit')
        number=len(starts)
        require(expected_attempt is None or expected_attempt==number,'Recall attempt CAS conflict')
        attempt='recall:'+request['id']+':'+str(number)
        prior=[v for v in events if v['stage']=='supplied' and v['kind']=='search']
        after=prior[-1]['body']['next_cursor'] if prior else None
        require(resolve is not None or not prior or after is not None,
                'Recall range already ended; no implicit restart or free replay')
        kind='resolve' if resolve else 'search'
        if e.access.capability=='controlled-context-v1':
            # Before optional/local spending preserve a conservative G1 slot on
            # every original chain pool. Real shared-pool races still resolve in
            # the authoritative reserve transaction; this is not a spend permit.
            chain=self.budget.read(request['chain'])
            for identity in chain['pools']:
                pool=self.budget.read(identity)
                need=[2,2*p.request_limit,2*p.output_limit]
                require(all(pool['used'][i]+pool['held'][i]+need[i]<=pool['cap'][i] for i in range(3)),
                        'Context search must leave room for final answer')
        body=dict(contract='recall-dispatch-v1',request=request['id'],scope=scope,query=query.value(),
            attempt=attempt,kind=kind,after=after,resolve=resolve,configuration=p.configuration,
            capability=recall.CAPABILITY,output_limit=p.output_limit,unit=UNIT,
            scene=dict(attempt=e.permit.attempt.encode(),fence=e.permit.fence))
        wire=canonical(body).encode(); fingerprint=hashlib.sha256(wire).hexdigest()
        require(p.configuration==request['scope']['configuration'] and len(wire)<=p.request_limit
                and p.output_limit>=512,'Recall final dispatch cannot fit approved bounds')
        r=None
        e.composition.phase_hook('recall_before_handoff')
        with immediate_transaction(self.connection):
            if e.accepting('recall_handoff') and current(kind):
                require(self.repository.events(request['id'])==events,'Competing Recall page accepted')
                r=self.command(request,attempt,'reserve',dict(epoch=c.epoch,chain=request['chain'],attempt=attempt,
                    payload=fingerprint,input=len(wire),output=p.output_limit,unit=UNIT,configuration=p.configuration,
                    now_ms=c.clock(),home_cap=list(p.home_cap),background_cap=list(p.background_cap),
                    request_limit=p.request_limit),'reserve',lambda:current(kind)).value
                handed=self.command(request,attempt,'handoff',dict(reservation=r['id'],expected_version=r['version'],
                    epoch=c.epoch,payload=fingerprint),'handoff',lambda:current(kind))
                require(not handed.replayed,'Recall permit already consumed')
                r=handed.value
                self.repository.append_event(request['id'],attempt,'started',kind,dict(reservation=r['id'],input=body,
                    payload=fingerprint,allowance=vars(SearchLimits()),at=e.composition.clock()))
        require(r is not None,'Recall handoff denied')
        e.composition.phase_hook('recall_handed_off')
        try:
            work=SearchWork(self.connection)
            if query.source=='memory':
                view=MemoryReadView(self.connection,e.access.subject,
                    lambda pin,purpose:current(kind) and pin.subject==e.access.subject and purpose==query.purpose,
                    enabled=True,work=work)
            else:
                from .recall_chat_sources import ChatReadView
                view=ChatReadView(self.connection,e.access.subject,request['scope']['session'],query,
                                  lambda:current(kind),work)
            if resolve is None:
                scan=(scan_memory(view,query,work,authorize_scan=lambda q:q==query and current(kind),
                                 after=tuple(after) if after else None) if query.source=='memory' else
                      view.scan(tuple(after) if after else None))
                e.composition.phase_hook('recall_scanned')
            else:
                scan=None
            encoded=None
            with immediate_transaction(self.connection):
                if e.accepting('recall_supply') and current(kind):
                    if resolve is None:
                        candidates,denials,unchecked=(final_memory_candidates(view,query,scan,request['id'],work)
                            if query.source=='memory' else view.candidates(scan,request['id']))
                        encoded=make_handoff(request['id'],len(prior),query,scan,candidates,denials,unchecked,
                                             output_limit=p.output_limit)
                        evidence=dict(metadata=self.repository.evidence_wire(decode(encoded.decode(),10000)),grant=scope,
                            checked=scan['checked'],denials=denials,unchecked=unchecked,
                            qualified=[{k:v for k,v in item.items() if k!='content'} for item in candidates],
                            next_cursor=list(scan['cursor']) if not scan['exhausted'] and scan['cursor'] else None,
                            work=work.value())
                    else:
                        encoded,evidence=self.resolve_part(request,resolve,view,query,events,p.output_limit)
                    if e.access.capability=='controlled-context-v1':
                        from .context_search import disclosure_supply
                        if encoded is not None and not disclosure_supply(e,decode(encoded.decode(),10000)):
                            encoded=None
                    require(self.connection.in_transaction,'Recall accepting transaction interrupted')
                    if encoded is not None:
                        self.repository.append_event(request['id'],attempt,'supplied',kind,dict(**evidence,
                            wire_digest=hashlib.sha256(encoded).hexdigest(),output_bytes=len(encoded),
                            at=e.composition.clock(),reservation=r['id']))
                # Known local output withheld by a final denial is zero bytes,
                # not zero dispatch/input consumption. Accounting has its own
                # current authority; no former Scene permit is resurrected.
                self.command(request,attempt,'settle',dict(reservation=r['id'],expected_version=r['version'],
                    usage=[1,len(wire),len(encoded) if encoded is not None else 0],
                    evidence='recall-local:'+fingerprint,unit=UNIT),'settle',self.accounting)
            require(encoded is not None,'Recall supply authority lost; consumption retained')
            e.composition.phase_hook('recall_supplied')
            return decode(encoded.decode(),10000)
        except Exception:
            # A local failure or process boundary is not proof of no work. A
            # settled result remains settled; conflicting late state won't be
            # overwritten. Off/Shadow cannot use this path as generic write power.
            try:
                with immediate_transaction(self.connection):
                    self.command(request,attempt,'unknown',dict(reservation=r['id'],expected_version=r['version'],
                        reason='recall-interrupted',floor=[0,0,0],evidence='recall-interruption'),
                        'unknown',self.accounting)
            except Exception:
                pass
            raise

    def resolve_part(self,request,selection,view,query,events,output_limit):
        """Finite authorized expansion, itself a real same-chain invocation."""
        keys(selection,'page section candidate offset')
        require(selection['section'] in ('context','candidate','trace','context_handoff') and type(selection['offset']) is int
                and selection['offset']>=0 and type(selection['page']) is int,'Unknown Recall resolver request')
        supplied=[v for v in events if v['stage']=='supplied' and v['kind']=='search']
        require(0<=selection['page']<len(supplied),'Missing Recall page reader')
        page=supplied[selection['page']]
        if selection['section']=='context_handoff':
            from .context_search import reacquire_page
            return reacquire_page(self,request,selection,view,query,events,output_limit)
        if selection['section']=='context':
            require(selection['candidate'] is None,'Context resolver has no candidate')
            value=context_metadata(request,page,selection['page'],query.source)
        elif selection['section']=='trace':
            value=trace_metadata(page,selection['candidate'])
        else:
            n=selection['candidate']; items=page['body']['metadata']['candidates']
            require(type(n) is int and 0<=n<len(items),'Candidate was not supplied')
            item=items[n]
            if query.source=='memory':
                from .dependency import OwnerPin
                from . import memory
                pin=OwnerPin('memory',uuid.UUID(item['source'][1]),item['source'][2],memory.CONTRACT,self.e.access.subject)
                accepted,reason=view.read(pin,query.purpose)
                if accepted is not None:
                    from .recall_sources import memory_candidate
                    value=memory_candidate(view,accepted,query,request['id'])
                else:
                    value=None
            else:
                from .recall_chat_sources import ChatMatch
                with view.work.sql():
                    current,reason=view.read(item['source'][1],current=True)
                if current is None:
                    value=None
                else:
                    require(current['version']==item['source'][2],'Resolver cannot silently repoint source version')
                    found,denials,unchecked=view.candidates(dict(matches=[ChatMatch(current['id'],digest(current))]),request['id'])
                    value=found[0] if found else None
            if value is None:
                # Caller commits owner denial, not a content read or rollback.
                raw=canonical(dict(v='recall-resolver-v1',ref=request['id'],denied='owner_denied')).encode()
                return raw,dict(selection=selection,denied='owner_denied',work=view.work.value())
            value=dict(value); value.pop('content')
            originals=[v for v in page['body']['qualified'] if
                       [v['source'][key] for key in ('kind','id','version')]==item['source']]
            require(len(originals)==1,'Resolver exact source association is missing or ambiguous')
            original=originals[0]
            value['competing']=original['competing']
            require(value==original,'Resolver exact candidate binding changed')
        encoded,evidence=resolver_wire(request['id'],selection,value,output_limit)
        return encoded,dict(selection=selection,**evidence,work=view.work.value())
