"""One named G0 -> paid Recall page -> G1 composition, never a tool loop.

The page remains owned by Recall. Its exact typed pins and full manifests remain
in their owners. Home influence references are a derived disclosure index, not
a Dependency manifest, independent causal support, or a reusable Recall grant.
"""
import hashlib
import json
import uuid

from ..db.connection import immediate_transaction
from ..db.reply_acceptance import read_completion, digest as accepted_digest
from .scene import canonical, digest, require, SceneId
from .dependency import OwnerPin, ReplyExpressionPin, pin_value
from .dependency_repository import DependencyRepository
from .source_lineage import EvidenceVersionPin
from .raw_evidence_repository import RawEvidenceRepository
from .raw_evidence import RawEvidenceId
from .memory_repository import MemoryRepository
from .recall_repository import RecallRepository
from .recall_runtime import RecallDispatcher
from .recall import RecallQuery, RESULT
from .recall_sources import MemoryReadView
from .recall_scan import SearchWork, SearchReadConnection
from . import memory


def source_leaves(c, subject, metadata):
    """Bounded exact owner readback; never walk old Context conversational chains.

Only true adopted manifest.inputs are visited (not excluded/previous versions).
The typed candidate and every direct dependency remain in canonical owners.
This produces an index of Home disclosure influences; it is not a new premise.
"""
    active=set(); seen=set(); leaves=[]; edges=0
    def walk(pin,depth):
        nonlocal edges
        edges+=1
        require(depth<=16 and edges<=256 and pin not in active,'Recall influence depth/edge/cycle bound')
        if pin in seen: return
        require(len(seen)<64,'Recall influence node bound')
        seen.add(pin);active.add(pin)
        try:
            if type(pin) is EvidenceVersionPin:
                record=RawEvidenceRepository(c).get_by_id(pin.evidence_id)
                require(record.subject_id==subject and record.source_ref==pin.source_ref,'Foreign Recall influence')
                leaves.append((pin.source_ref.to_database(),pin))
            elif type(pin) is ReplyExpressionPin:
                from .reply_source import ReplySourceRepository
                value,row=ReplySourceRepository(c).read(str(pin.identity),subject)
                leaves.append((row['id'],pin))
            else:
                require(type(pin) is OwnerPin and pin.subject==subject,'Unknown Recall influence')
                if pin.owner in ('memory','memory-candidate','memory-disposition'):
                    require(MemoryRepository(c).record(pin) is not None,'Missing Memory input owner')
                elif pin.owner=='formation-material':
                    from .formation_material import FormationMaterialRepository
                    require(FormationMaterialRepository(c).read(pin) is not None,'Missing material input owner')
                else:
                    raise ValueError('Recall influence owner not installed')
                manifest=DependencyRepository(c).get(pin)
                require(manifest is not None,'Missing complete Memory inputs')
                for item in manifest.inputs: walk(item.pin,depth+1)
        finally:
            active.remove(pin)
    require(len(metadata['candidates'])<=8,'Unbounded supplied candidates')
    for item in metadata['candidates']:
        kind,identity,version=item['source']
        if kind=='memory':
            walk(OwnerPin('memory',uuid.UUID(identity),version,memory.CONTRACT,subject),0)
        elif kind=='mori_evidence':
            record=RawEvidenceRepository(c).get_by_id(RawEvidenceId.from_database(identity))
            require(record.subject_id==subject,'Foreign Recall Evidence')
            # The qualified event retains the exact Evidence pin; this index
            # locates only its canonical Home occurrence, not a new use verdict.
            leaves.append((record.source_ref.to_database(),None))
        else:
            require(kind=='accepted_silas_reply','Unknown supplied source class')
            leaves.append((identity,None))
    return leaves


def make_recall_refs(e, metadata):
    """Named current disclosure checks cover every influencing Home occurrence."""
    from .context_input import model_message
    from .context_repository import ContextRepository
    from .scene import scene_id
    c=e.connection;refs=[];seen=set();sync=[None]
    for identity,pin in source_leaves(c,e.access.subject,metadata):
        if identity in seen: continue
        seen.add(identity)
        row=c.execute('SELECT * FROM messages WHERE id=?',(identity,)).fetchone()
        require(row is not None,'Missing influencing Home occurrence')
        e.reader.check_service.header(row,synchronized=sync)
        require(row['status']=='sent' and row['deleted_at_ms'] is None and row['recalled_at_ms'] is None,
                'Recall influence disclosure is restricted')
        ref=dict(id=identity,version=row['version'],session=row['session_id'],turn=row['turn_id'],role=row['role'],
                 captured_at=e.composition.clock(),digest=digest(model_message(row)))
        if row['role']=='mori':
            from .raw_evidence import HomeTurnSubmitMoriMessageSourceRef
            record=RawEvidenceRepository(c).get_by_source(e.access.subject,HomeTurnSubmitMoriMessageSourceRef.from_database(identity))
            ref['evidence']=pin_value(pin if type(pin) is EvidenceVersionPin else EvidenceVersionPin.of(record))
        else:
            require(row['role']=='silas','Unknown source role')
            accepted,_=read_completion(c,row['turn_id'])
            scene=scene_id(e.access.subject,'chat',row['turn_id']).encode()
            use=ContextRepository(c).use(scene)
            ref.update(acceptance=accepted_digest(accepted),producer=dict(scene=scene,digest=digest(use)) if use else None)
        refs.append(ref)
    require(len(e.refs)+len(refs)<=32,'Complete Context influence exceeds supported shape')
    return refs


def page_for(c,request,wire):
    repository=RecallRepository(c)
    require(repository.read(request['id'])==request,'Changed Context query acceptance')
    pages=[v for v in repository.events(request['id']) if v['stage']=='supplied' and v['kind']=='search']
    require(len(pages)==1 and wire['page']==0,'Only one Context search page is installed')
    reacquired=[v for v in repository.events(request['id']) if v['stage']=='supplied'
                and v['kind']=='resolve' and v['body'].get('selection',{}).get('section')=='context_handoff']
    require(len(reacquired)<=1,'Repeated Context reacquisition')
    page=reacquired[0] if reacquired else pages[0];raw=canonical(wire).encode()
    require(page['body']['metadata']==repository.evidence_wire(wire)
            and page['body']['wire_digest']==hashlib.sha256(raw).hexdigest()
            and page['body']['output_bytes']==len(raw),'Changed actual Recall supply')
    return page


def historical_input_refs(c,call,subject):
    """Integrity only; not a content resolver and never revives the page grant."""
    item=call.get('recall')
    require(type(item) is dict and set(item)=={'contract','request','event','wire_digest','home_refs'}
            and item['contract']=='context-recall-input-v1','Missing G1 source reader')
    repository=RecallRepository(c); request=repository.read(item['request'])
    require(request is not None and request['scene']==call['scene'] and request['chain']==call['chain']
            and request['subject']==subject.to_database(),'Foreign G1 request')
    events=repository.events(item['request'])
    page=next((v for v in events if v['id']==item['event']),None)
    require(page is not None and page['stage']=='supplied' and (page['kind']=='search' or
            page['kind']=='resolve' and page['body'].get('selection',{}).get('section')=='context_handoff')
            and page['body']['wire_digest']==item['wire_digest'],'Missing exact G1 handoff')
    leaves=source_leaves(c,subject,page['body']['metadata'])
    ids=list(dict.fromkeys(identity for identity,pin in leaves))
    refs=item['home_refs']
    require(type(refs) is list and [r['id'] for r in refs]==ids,'Incomplete G1 source influence')
    # Check the retained exact source pins, not merely a leaf count/hash.
    for identity,pin in leaves:
        if type(pin) is EvidenceVersionPin:
            ref=next(r for r in refs if r['id']==identity)
            require(ref['evidence']==pin_value(pin),'Changed Memory source pin')
    return refs


def validate_supply(e):
    """Called anew in each final accepting transaction; no historical permit."""
    require(e.connection.in_transaction,'Recall consumption needs accepting transaction')
    request,wire=e.search_request,e.search_wire
    if not e.scope_current(request,'context_consume'): return False
    page_for(e.connection,request,wire)
    query=RecallQuery.parse(request['output']['query'])
    work=SearchWork(e.connection)
    for item in wire['candidates']:
        kind,identity,version=item['source']
        if kind=='memory':
            pin=OwnerPin('memory',uuid.UUID(identity),version,memory.CONTRACT,e.access.subject)
            view=MemoryReadView(e.connection,e.access.subject,
                lambda p,use:p==pin and use==query.purpose and e.scope_current(request,'context_consume'),enabled=True,work=work)
            accepted,reason=view.read(pin,query.purpose)
            if accepted is None: return False
            text=json.loads(accepted.record)['content']
        else:
            from .recall_chat_sources import ChatReadView
            view=ChatReadView(e.connection,e.access.subject,request['scope']['session'],query,
                              lambda:e.scope_current(request,'context_consume'),work)
            with work.sql(): current,reason=view.read(identity,current=True)
            if current is None: return False
            require(current['version']==version,'Recall source version changed')
            text=current['content']
        bounds,body,sha,whole=item['body'];raw=text.encode()[bounds[0]:bounds[1]]
        require(digest(text)==whole and raw.decode()==body and hashlib.sha256(raw).hexdigest()==sha,
                'Changed actual Recall slice')
    # Preserve normal owner denials in this caller's short transaction.
    refs=make_recall_refs(e,wire)
    if e.search_refs is not None:
        require([{k:v for k,v in r.items() if k!='captured_at'} for r in refs]==
                [{k:v for k,v in r.items() if k!='captured_at'} for r in e.search_refs],
                'Changed complete Recall influences')
    return True


def disclosure_supply(e,wire):
    """Final Context recipient checks, preserving synchronized owner denials."""
    try:
        require(e.read_profile is not None and wire.get('v')==RESULT,
                'Unsupported Context handoff')
        make_recall_refs(e,wire)
        return True
    except (ValueError,RuntimeError) as error:
        e.last_denial=str(error)
        return False


def search_then_answer(e,output,messages,evidence):
    from .context_runtime import validate_output
    from .decision_scope import DecisionScopeRepository
    require(e.read_profile is not None and e.composition.recall is not None,'Context Recall issuer not installed')
    if e.search_request is None:
        with immediate_transaction(e.connection):
            allowed=e.accepting('recall_accept')
            if allowed:
                scopes=DecisionScopeRepository(e.connection)
                scopes.initialize(e)
                e.subjective_pins=scopes.snapshot(e.access.subject,e.home.id)
                scope=e.composition.recall.issue(e,RecallQuery.parse(output['query']))
                e.search_request=RecallRepository(e.connection).append(e,output,scope)
        require(allowed,'Context query acceptance refused')
        e.composition.phase_hook('context_query_accepted')
    prior=RecallRepository(e.connection).events(e.search_request['id'])
    supplied=[v for v in prior if v['stage']=='supplied' and v['kind']=='search']
    selection=dict(page=0,section='context_handoff',candidate=None,offset=0) if supplied else None
    wire=RecallDispatcher(e).run(e.search_request,resolve=selection)
    e.search_wire=wire;e.search_refs=None
    with immediate_transaction(e.connection):
        try:
            allowed=e.accepting('context_result') and validate_supply(e)
            if allowed: e.search_refs=make_recall_refs(e,wire)
        except (ValueError,RuntimeError) as error:
            e.last_denial=str(error);allowed=False
    require(allowed,'Context Recall consumer refused')
    e.material=dict(e.material,recall=wire)
    e.phase='g1'
    e.composition.phase_hook('context_before_g1')
    return validate_output(e.generate(messages,evidence),'g1')


def restore_accepted_query(e,request):
    """Fresh current authority over exact G0 inputs, not another G0 decision.

    Only the pre-search accepted state is continued here. Previously supplied
    content is not re-exposed from historical audit or an expired page grant.
    """
    from .context_input import RecentReader
    from .context_repository import ContextRepository
    require(request['contract']=='context-recall-acceptance-v1' and e.read_profile is not None,
            'Unknown Context continuation')
    repo=ContextRepository(e.connection)
    rows=e.connection.execute("SELECT attempt FROM mind_context_calls WHERE scene_id=? AND phase='g0' "
        "AND json_extract(data_json,'$.reservation')=? LIMIT 2",(request['scene'],request['reservation'])).fetchall()
    require(len(rows)==1,'Missing exact accepted query input')
    original=rows[0][0]; call=repo.call(request['scene'],'g0',original)
    require(repo.profile(request['scene'],'g0',original)==e.read_profile,'Changed Context read purpose')
    events=RecallRepository(e.connection).events(request['id'])
    require(not events or len(events)==2 and events[0]['stage']=='started'
            and events[1]['stage']=='supplied' and all(v['kind']=='search' for v in events),
            'Only one settled search can be reacquired; unknown/repeated invocation refused')
    e.reader=RecentReader(e);e.refs=call['refs'];e.omission=call['omission']
    e.search_request=request
    e.search_scope=e.composition.recall.issue(e,RecallQuery.parse(request['output']['query']))
    require({k:v for k,v in e.search_scope.items() if k not in ('issued','expires')}==
            {k:v for k,v in request['scope'].items() if k not in ('issued','expires')},
            'Recovery cannot expand accepted search scope')
    with immediate_transaction(e.connection):
        try:
            e.reader.authority()
            values,e.read_stats=e.reader.validate(e.refs)
            e.material=dict(messages=values,omission=e.omission,recall=None)
            allowed=e.accepting('context_query_resume')
        except (ValueError,RuntimeError) as error:
            e.last_denial=str(error);allowed=False
    require(allowed,'Accepted query inputs no longer available')
    return original


def reacquire_page(dispatcher, request, selection, view, query, events, output_limit):
    """Paid exact slice read, never historical_wire or a second scan/rerank.

    Called only inside the current Recall supply transaction after one new
    budget handoff. Old metadata fixes identity/range, not current permission.
    """
    e=dispatcher.e
    require(request['contract']=='context-recall-acceptance-v1' and e.read_profile is not None
            and selection==dict(page=0,section='context_handoff',candidate=None,offset=0),
            'Context reacquisition is not a general resolver')
    pages=[v for v in events if v['stage']=='supplied' and v['kind']=='search']
    require(len(events)==2 and len(pages)==1,'Only one paid Context reacquisition installed')
    page=pages[0]
    wire=json.loads(canonical(page['body']['metadata']))
    for item in wire['candidates']:
        kind,identity,version=item['source']
        if kind=='memory':
            pin=OwnerPin('memory',uuid.UUID(identity),version,memory.CONTRACT,e.access.subject)
            accepted,reason=view.read(pin,query.purpose)
            if accepted is None: return None,None
            text=json.loads(accepted.record)['content']
        else:
            with view.work.sql(): value,reason=view.read(identity,current=True)
            if value is None: return None,None
            require(value['version']==version,'Reacquisition cannot repoint source')
            text=value['content']
        bounds,stored,sha,whole=item['body']
        require(stored is None and digest(text)==whole,'Changed reacquisition source')
        raw=text.encode()[bounds[0]:bounds[1]]
        require(hashlib.sha256(raw).hexdigest()==sha,'Changed reacquisition slice')
        item['body'][1]=raw.decode('utf-8')
    raw=canonical(wire).encode()
    require(len(raw)<=output_limit and hashlib.sha256(raw).hexdigest()==page['body']['wire_digest'],
            'Reacquisition changed original handoff')
    return raw,dict(selection=selection,original_event=page['id'],metadata=page['body']['metadata'],
                    work=view.work.value())
