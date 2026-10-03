"""Recall acceptance and actual-page evidence; no copied source body store.

Independent history reads are not a current grant, a resolver, or Attention.
"""
import uuid

from . import recall
from .scene import SceneId, canonical, decode, digest, keys, require, attempt_id
from .scene_repository import SceneRepository
from .budget_repository import BudgetRepository
from .budget import issued
from .identity import SubjectId
from .dependency import OwnerPin
from .memory_repository import MemoryRepository
from .source_lineage_storage import evidence_read_snapshot

MAX_EVENTS = 96


def request_id(scene):
    return digest(['active-recall',scene])


class RecallRepository:
    def __init__(self, connection):
        self.connection = connection

    @staticmethod
    def value(row, maximum):
        require(row is not None, 'Missing Recall reader record')
        value = decode(row['data_json'],maximum)
        require(digest(value)==row['digest'], 'Corrupt Recall digest')
        return value

    @evidence_read_snapshot
    def for_scene(self, scene):
        require(type(scene) is SceneId, 'Typed Recall Scene required')
        row=self.connection.execute('SELECT * FROM mind_recall_requests WHERE scene_id=?',(scene.encode(),)).fetchone()
        return self.read(row['id']) if row else None

    @evidence_read_snapshot
    def read(self, identity):
        require(type(identity) is str and len(identity)==64, 'Invalid Recall request reference')
        row=self.connection.execute('SELECT * FROM mind_recall_requests WHERE id=?',(identity,)).fetchone()
        if row is None:
            return None
        value=self.value(row,16384)
        keys(value,'contract id scene subject attempt fence snapshot chain reservation output accepted_at scope_pins scope')
        context=value['contract']=='context-recall-acceptance-v1'
        require(value['contract'] in (recall.ACCEPTANCE,'context-recall-acceptance-v1') and value['id']==row['id']==request_id(value['scene'])
                and value['scene']==row['scene_id'] and value['subject']==row['subject_id'], 'Recall identity mismatch')
        if context:
            from .context_runtime import validate_output
            validate_output(value['output'],'g0')
            require(value['output']['branch']=='recall_proposal','Context acceptance requires query')
        else:
            recall.validate_output(value['output'])
        scene=SceneId(uuid.UUID(value['scene']))
        repo=SceneRepository(self.connection)
        state,snapshot=repo.read(scene),repo.snapshot(scene)
        require(state is not None and snapshot is not None and state['capability']==('controlled-context-v1' if context else recall.CAPABILITY)
                and state['subject']==value['subject'] and state['sealed']==value['snapshot']
                and snapshot['chain']==value['chain'], 'Recall Scene/snapshot binding missing')
        require(type(value['fence']) is int and 1<=value['fence']<=129
                and value['attempt']==attempt_id(value['scene'],value['fence']).encode(), 'Recall accepting fence corrupt')
        row=self.connection.execute("SELECT * FROM mind_scene_events WHERE scene_id=? "
            "AND json_extract(state_json,'$.attempt')=? AND json_extract(state_json,'$.fence')=? "
            "AND json_extract(state_json,'$.status')='running' AND json_extract(state_json,'$.sealed')=? LIMIT 1",
            (value['scene'],value['attempt'],value['fence'],value['snapshot'])).fetchone()
        require(row is not None, 'Missing Recall accepting Scene history')
        _,accepted=SceneRepository.event(row)
        attempt=str(accepted['home_attempt']) if accepted['home_turn'] else accepted['attempt']
        if context:
            from .context_repository import ContextRepository
            call=ContextRepository(self.connection).call(value['scene'],'g0',accepted['home_attempt'])
            require(call is not None and call['reservation']==value['reservation']
                    and ContextRepository(self.connection).profile(value['scene'],'g0',accepted['home_attempt']) is not None,
                    'Missing exact Context query input')
            attempt='context:g0:'+str(accepted['home_attempt'])
        budget=BudgetRepository(self.connection).read(value['reservation'])
        require(budget is not None and budget['state']=='settled' and budget['subject']==value['subject']
                and value['reservation']==issued('reservation',[value['chain'],attempt])
                and budget['binding']['configuration']==state['configuration']
                and budget['binding']['epoch']==accepted['epoch'], 'Missing paid Recall proposal')
        scope=value['scope']
        if value['output']['query'] is None:
            require(scope is None, 'No-proposal invented search authority')
        else:
            from .recall_runtime import validate_scope
            validate_scope(scope,value['output']['query'],state,value['chain'])
        if state['home_turn']:
            from .decision_scope import DecisionScopeRepository, required_scopes
            require(set(value['scope_pins'])==set(required_scopes(state['home_turn'])), 'Missing Recall reply scope')
            for scope,generation in value['scope_pins'].items():
                event=self.connection.execute('SELECT * FROM mind_decision_scope_events WHERE subject_id=? AND scope=? AND generation=?',
                    (value['subject'],scope,generation)).fetchone()
                require(event is not None and not DecisionScopeRepository.read_row(event)['blocked'], 'Bad accepted reply scope')
        else:
            require(value['scope_pins']=={} and not value['output']['reply'], 'Nonchat cannot fabricate reply')
        return value

    def append(self, execution, output, scope):
        e=execution
        require(self.connection.in_transaction and e.accepting('recall_accept'), 'Recall accepting authority lost')
        old=self.for_scene(e.permit.scene)
        if old is not None:
            require(old['output']==output, 'Changed accepted Recall proposal')
            return old
        snapshot=e.repo.snapshot(e.permit.scene)
        attempt=str(e.home.attempt_no) if e.home else e.permit.attempt.encode()
        context=e.access.capability=='controlled-context-v1'
        if context: attempt='context:g0:'+attempt
        value=dict(contract='context-recall-acceptance-v1' if context else recall.ACCEPTANCE,id=request_id(e.permit.scene.encode()),scene=e.permit.scene.encode(),
            subject=e.access.subject.to_database(),attempt=e.permit.attempt.encode(),fence=e.permit.fence,
            snapshot=e.repo.read(e.permit.scene)['sealed'],chain=snapshot['chain'],
            reservation=issued('reservation',[snapshot['chain'],attempt]),output=output,
            accepted_at=e.composition.clock(),scope_pins=e.subjective_pins if e.home else {},scope=scope)
        self.connection.execute('INSERT INTO mind_recall_requests VALUES(?,?,?,?,?)',
            (value['id'],value['scene'],value['subject'],canonical(value),digest(value)))
        return self.read(value['id'])

    def events(self, identity):
        require(self.read(identity) is not None, 'Missing Recall request')
        rows=self.connection.execute('SELECT * FROM mind_recall_events WHERE request_id=? ORDER BY sequence LIMIT ?',
                                    (identity,MAX_EVENTS+1)).fetchall()
        require(len(rows)<=MAX_EVENTS, 'Recall history exceeds supported limit')
        values=[]
        for n,row in enumerate(rows,1):
            value=self.value(row,131072)
            keys(value,'contract request sequence id attempt stage kind body')
            require(value['contract']=='recall-page-event-v1' and value['request']==row['request_id']==identity
                    and value['sequence']==row['sequence']==n and value['id']==row['id']
                    and value['attempt']==row['attempt'] and value['stage']==row['stage']
                    and value['kind'] in ('search','resolve'), 'Corrupt Recall event header')
            require(value['id']==str(uuid.uuid5(uuid.NAMESPACE_URL,identity+':'+value['attempt']+':'+value['stage'])),
                    'Changed Recall event issuance')
            values.append(value)
        return values

    def append_event(self, identity, attempt, stage, kind, body):
        require(self.connection.in_transaction, 'Recall event needs owner accepting transaction')
        events=self.events(identity)
        old=next((e for e in events if e['attempt']==attempt and e['stage']==stage),None)
        if old:
            require(old['body']==body and old['kind']==kind,'Changed Recall event replay')
            return old
        value=dict(contract='recall-page-event-v1',request=identity,sequence=len(events)+1,
            id=str(uuid.uuid5(uuid.NAMESPACE_URL,identity+':'+attempt+':'+stage)),attempt=attempt,
            stage=stage,kind=kind,body=body)
        self.connection.execute('INSERT INTO mind_recall_events VALUES(?,?,?,?,?,?,?)',
            (identity,value['sequence'],value['id'],attempt,stage,canonical(value),digest(value)))
        return value

    @staticmethod
    def evidence_wire(wire):
        """Persist exact metadata/ranges/digests, never a second source body."""
        value=decode(canonical(wire),10000)
        for item in value.get('candidates',[]):
            item['body'][1]=None
        return value

    def historical_wire(self, metadata, subject):
        """Owner audit only, NOT a publicly callable content resolver."""
        import hashlib
        value=decode(canonical(metadata),10000)
        require(type(subject) is SubjectId,'Typed history Subject required')
        for item in value.get('candidates',[]):
            kind,identity,version=item['source']
            if kind=='memory':
                from . import memory
                pin=OwnerPin('memory',uuid.UUID(identity),version,memory.CONTRACT,subject)
                record=MemoryRepository(self.connection).record(pin)
                require(record is not None,'Missing historical Recall Memory')
                commit=MemoryRepository(self.connection).commit_for_scene(SceneId(uuid.UUID(record['scene'])))
                require(commit is not None and item['provenance']==[commit['id'],record['scene']]
                        and item['lineage'][:3]==[record['commit'],commit['cause'],commit['cause_version']],
                        'Changed Recall source provenance')
                text=record['content']
            elif kind=='mori_evidence':
                from .raw_evidence import RawEvidenceId
                from .raw_evidence_repository import RawEvidenceRepository
                record=RawEvidenceRepository(self.connection).get_by_id(RawEvidenceId.from_database(identity))
                require(record.subject_id==subject and version<=record.current_head_version,'Foreign historical Recall Evidence')
                from ..db.repositories import MessageRepository
                row=MessageRepository(self.connection).get(record.source_ref.to_database())
                require(row is not None and item['provenance']==[record.source_turn_id,row.id], 'Changed Evidence provenance')
                text=row.original_content if row.status=='recalled' else row.content
            elif kind=='accepted_silas_reply':
                from ..db.reply_acceptance import read_completion, message_value, digest as acceptance_digest
                acceptance,batch=read_completion(self.connection,item['provenance'][0])
                row=next((r for r in batch if r['id']==identity),None)
                require(row is not None and 1<=version<=row['version']
                        and item['provenance'][1]==acceptance_digest(acceptance),'Changed historical Recall reply')
                from .reply_source import _producer
                _producer(self.connection,subject,acceptance)
                text=message_value(row)['content']
            else:
                raise ValueError('Recall historical source reader not installed')
            bounds,stored,sha,source_digest=item['body']
            require(stored is None and type(bounds) is list and len(bounds)==2
                    and all(type(n) is int for n in bounds) and 0<=bounds[0]<=bounds[1]<=len(text.encode())
                    and source_digest==recall.digest(text),'Changed Recall content range')
            raw=text.encode()[bounds[0]:bounds[1]]
            require(hashlib.sha256(raw).hexdigest()==sha,'Changed historical Recall slice')
            item['body'][1]=raw.decode('utf-8')
        return value

    def historical_candidates(self, qualified, request):
        """Rebuild metadata from canonical owners, without asserting current use."""
        from .recall_sources import render_memory_candidate
        from .dependency_repository import DependencyRepository
        from .dependency import decode_pin, pin_value
        from .source_lineage import EvidenceVersionPin
        from .raw_evidence import RawEvidenceId
        from .raw_evidence_repository import RawEvidenceRepository
        from ..db.repositories import MessageRepository
        from ..db.reply_acceptance import read_completion, message_value, digest as acceptance_digest
        from .reply_source import _producer
        subject=SubjectId.from_database(request['subject'])
        query=recall.RecallQuery.parse(request['output']['query'])
        values=[]
        for item in qualified:
            source=item['source']; identity=source['id']; version=source['version']
            require(source['kind']==query.source,'Historical candidate changed source class')
            if query.source=='memory':
                from . import memory
                pin=OwnerPin('memory',uuid.UUID(identity),version,memory.CONTRACT,subject)
                repo=MemoryRepository(self.connection); record=repo.record(pin)
                require(record is not None,'Missing qualified Recall Memory')
                commit=repo.commit_for_scene(SceneId(uuid.UUID(record['scene'])))
                require(commit is not None,'Missing qualified Memory producer')
                value=render_memory_candidate(record,commit,DependencyRepository(self.connection).get(pin),query,request['id'])
            else:
                if query.source=='mori_evidence':
                    evidence=RawEvidenceRepository(self.connection)
                    record=evidence.get_by_id(RawEvidenceId.from_database(identity))
                    pin=decode_pin(item['exact_pin']); actual=EvidenceVersionPin.of(record)
                    require(type(pin) is EvidenceVersionPin and record.subject_id==subject
                            and record.source_session_id==request['scope']['session']
                            and pin.validity_version==version<=actual.validity_version
                            and pin.lineage_version<=actual.lineage_version
                            and (pin_value(pin)|dict(version=actual.validity_version,lineage=actual.lineage_version))==pin_value(actual),
                            'Corrupt qualified Evidence pin')
                    row=MessageRepository(self.connection).get(record.source_ref.to_database())
                    require(row is not None,'Missing qualified Home source')
                    text=row.original_content if row.status=='recalled' else row.content
                    provenance=dict(turn=record.source_turn_id,message=row.id)
                    support=dict(kind='existing-evidence-root',ref=identity)
                    stamp=record.ingested_at_ms; exact_pin=pin_value(pin)
                else:
                    acceptance,batch=read_completion(self.connection,item['provenance']['turn'])
                    row=next((r for r in batch if r['id']==identity),None)
                    require(row is not None and row['session_id']==request['scope']['session']
                            and type(version) is int and 1<=version<=row['version'],'Missing qualified reply/version')
                    producer=_producer(self.connection,subject,acceptance)
                    from .recall_chat_sources import reply_version_witness
                    witness=reply_version_witness(self.connection,subject,row,version,item['support'].get('version_witness'))
                    text=message_value(row)['content']
                    provenance=dict(turn=row['turn_id'],message=identity,acceptance=acceptance_digest(acceptance))
                    support=dict(kind='expression-occurrence-only',producer=producer['status'],scene=producer['scene'],
                                 snapshot=producer['snapshot'],commit=producer['commit']['id'] if producer['commit'] else None,
                                 version_witness=witness)
                    stamp=acceptance['completed_at_ms']; exact_pin=None
                signal=recall.signals(query,identity,text,stamp if query.time_field=='accepted_at_ms' else None)
                require(signal is not None,'Historical source does not match accepted query')
                value=dict(id=digest([request['id'],query.source,identity,version]),source=source,
                    provenance=provenance,support=support,exact_pin=exact_pin,signals=signal,content=text,
                    content_digest=digest(text),method=recall.METHOD,eligibility=query.purpose,competing=[])
            values.append(value)
        values=recall.rank(values)
        require([{k:v for k,v in item.items() if k!='content'} for item in values]==qualified,
                'Qualified Recall metadata diverges from canonical owner history')
        return values

    def audit_request(self,identity):
        """Finite independent readback. No live grant or spending is required."""
        import hashlib
        from .budget import UNIT
        from .recall_scan import SearchLimits
        value=self.read(identity)
        require(value is not None,'Missing Recall audit request')
        state=SceneRepository(self.connection).read(SceneId(uuid.UUID(value['scene'])))
        events=self.events(identity)
        starts={}; supplied=set(); pages=[]
        for event in events:
            body=event['body']; attempt=event['attempt']
            if event['stage']=='started':
                keys(body,'reservation input payload allowance at')
                require(attempt not in starts and len(starts)<4 and
                        attempt=='recall:'+identity+':'+str(len(starts)),'Recall attempt sequence mismatch')
                require(body['allowance']==vars(SearchLimits()),'Unknown/changed Recall engineering allowance')
                wire=canonical(body['input']).encode()
                require(hashlib.sha256(wire).hexdigest()==body['payload'],'Recall measured input changed')
                request=body['input']
                keys(request,'contract request scope query attempt kind after resolve configuration capability output_limit unit scene')
                require(request['contract']=='recall-dispatch-v1' and request['request']==identity
                        and request['attempt']==attempt and request['kind']==event['kind']
                        and request['query']==value['output']['query'] and request['capability']==recall.CAPABILITY
                        and request['configuration']==state['configuration'] and request['unit']==UNIT,
                        'Recall invocation changed accepted request')
                from .recall_runtime import validate_scope
                validate_scope(request['scope'],request['query'],state,value['chain'])
                require({k:v for k,v in request['scope'].items() if k not in ('issued','expires')}==
                        {k:v for k,v in value['scope'].items() if k not in ('issued','expires')},
                        'Historical Recall scope expanded')
                require(request['after']==(pages[-1]['body']['next_cursor'] if pages else None),
                        'Recall continuation does not follow accepted page')
                require(event['kind']!='search' or not pages or request['after'] is not None,
                        'Recall restarted an exhausted range')
                require(request['scope']['issued']<=body['at']<request['scope']['expires'],'Recall handoff outside issued lifetime')
                reservation=BudgetRepository(self.connection).read(body['reservation'])
                require(reservation is not None and reservation['id']==issued('reservation',[value['chain'],attempt])
                        and reservation['subject']==value['subject'] and reservation['state'] in ('handed_off','unknown','settled')
                        and reservation['binding']['payload']==body['payload'] and reservation['binding']['input']==len(wire)
                        and reservation['binding']['output']==request['output_limit'],'Missing exact Recall handoff consumption')
                credential=request['scene']
                row=self.connection.execute("SELECT * FROM mind_scene_events WHERE scene_id=? "
                    "AND json_extract(state_json,'$.attempt')=? AND json_extract(state_json,'$.fence')=? "
                    "AND json_extract(state_json,'$.status')='running' LIMIT 1",
                    (value['scene'],credential['attempt'],credential['fence'])).fetchone()
                require(row is not None,'Recall handoff has no accepted live Scene credential')
                starts[attempt]=(event,reservation)
            elif event['stage']=='supplied':
                require(attempt in starts and attempt not in supplied,'Orphan/duplicate Recall supply')
                start,reservation=starts[attempt]
                require(event['kind']==start['kind'] and body['reservation']==reservation['id']
                        and reservation['state']=='settled' and reservation['usage']==[
                            1,reservation['binding']['input'],body['output_bytes']], 'Recall supply/settlement mismatch')
                require(body['output_bytes']<=reservation['binding']['output'],'Recall output exceeded declared ceiling')
                require(type(body['work']) is dict and set(body['work'])=={'rows','bytes','vm','gates'}
                        and all(type(body['work'][k]) is int and 0<=body['work'][k]<=getattr(SearchLimits(),k)+
                                (100 if k=='vm' else 0) for k in body['work']), 'Recall work counters exceed accepted bound')
                if event['kind']=='search':
                    keys(body,'metadata grant checked denials unchecked qualified next_cursor work wire_digest output_bytes at reservation')
                    require(body['grant']==start['body']['input']['scope'],'Supplied page changed invocation grant')
                    require(type(body['checked']) is list and len(body['checked'])<=512
                            and body['metadata']['scan'][0]==len(body['checked'])
                            and body['metadata']['scan'][1]==digest(body['checked']), 'Incomplete Recall checked range')
                    restored=self.historical_wire(body['metadata'],SubjectId.from_database(value['subject']))
                    raw=canonical(restored).encode()
                    require(len(raw)==body['output_bytes'] and hashlib.sha256(raw).hexdigest()==body['wire_digest'],
                            'Recall historical wire cannot be reconstructed')
                    require(restored['ref']==identity and restored['source']==value['output']['query']['source']
                            and restored['use']==value['output']['query']['purpose'],'Changed historical Recall use')
                    require(len(body['qualified'])<=8 and len(body['denials'])<=512,'Recall source evidence exceeds bound')
                    candidates=self.historical_candidates(body['qualified'],value)
                    from .recall_handoff import make_handoff
                    keys(restored,'v ref page use method source candidates ambiguity omitted scan cursor partial failures')
                    require(type(restored['scan']) is list and len(restored['scan'])==4
                            and restored['scan'][2] in ('range_end','row_limit','byte_limit','source_time_unknown')
                            and type(body['unchecked']) is int and body['unchecked']>=0,
                            'Unknown Recall scan/result shape')
                    reason=restored['scan'][2]
                    query=recall.RecallQuery.parse(value['output']['query'])
                    require(reason!='source_time_unknown' or (query.source!='memory' and
                        query.time_field=='occurred_at_ms' and (query.start is not None or query.end is not None)
                        and not body['checked'] and not candidates and body['next_cursor'] is None),
                        'Invalid unknown-time result')
                    expected=make_handoff(identity,len(pages),query,
                        dict(cursor=body['next_cursor'],exhausted=reason=='range_end',
                             checked=body['checked'],reason=reason),candidates,body['denials'],body['unchecked'],
                        output_limit=reservation['binding']['output'])
                    require(expected==raw,'Recall wire differs from independently derived closed handoff')
                    require(restored['page']==len(pages) and restored['cursor']==body['next_cursor'],
                            'Changed Recall page continuation')
                    pages.append(event)
                else:
                    selection=body['selection']; keys(selection,'page section candidate offset')
                    require(selection==start['body']['input']['resolve'] and type(selection['page']) is int
                            and 0<=selection['page']<len(pages),'Resolver lacks previously supplied page')
                    page=pages[selection['page']]
                    from .recall_handoff import context_metadata, trace_metadata, resolver_wire
                    if selection['section']=='context_handoff':
                        keys(body,'selection original_event metadata work wire_digest output_bytes at reservation')
                        require(value['contract']=='context-recall-acceptance-v1'
                                and selection==dict(page=0,section='context_handoff',candidate=None,offset=0)
                                and len(starts)==2 and body['original_event']==page['id']
                                and body['metadata']==page['body']['metadata'],
                                'Changed or repeated Context slice reacquisition')
                        raw=canonical(self.historical_wire(body['metadata'],SubjectId.from_database(value['subject']))).encode()
                        require(body['wire_digest']==page['body']['wire_digest'],'Reacquisition changed original slice')
                    elif body.get('denied'):
                        keys(body,'selection denied work wire_digest output_bytes at reservation')
                        require(body['denied']=='owner_denied' and selection['section']=='candidate','Unknown resolver denial')
                        raw=canonical(dict(v='recall-resolver-v1',ref=identity,denied=body['denied'])).encode()
                    else:
                        keys(body,'selection result_digest total range work wire_digest output_bytes at reservation')
                        if selection['section']=='context':
                            require(selection['candidate'] is None,'Context cannot select a source')
                            content=context_metadata(value,page,selection['page'],value['output']['query']['source'])
                        elif selection['section']=='trace':
                            content=trace_metadata(page,selection['candidate'])
                        else:
                            require(selection['section']=='candidate' and type(selection['candidate']) is int,
                                    'Unknown resolver selection')
                            items=page['body']['metadata']['candidates']; n=selection['candidate']
                            require(0<=n<len(items),'Resolver names an unsupplied candidate')
                            content=next((q for q in page['body']['qualified'] if
                                [q['source'][k] for k in ('kind','id','version')]==items[n]['source']),None)
                            require(content is not None,'Missing exact resolver source')
                        raw,proof=resolver_wire(identity,selection,content,reservation['binding']['output'])
                        require(all(body[k]==v for k,v in proof.items()),'Resolver metadata/range changed')
                    require(len(raw)==body['output_bytes'] and hashlib.sha256(raw).hexdigest()==body['wire_digest'],
                            'Resolver wire cannot be reconstructed')
                supplied.add(attempt)
            else:
                raise ValueError('Unsupported Recall terminal event')
        if state['status']=='completed':
            require(value['output']['query'] is None or any(e['stage']=='supplied' and e['kind']=='search' for e in events),
                    'Completed Recall Scene lacks supplied page')
            if state['home_turn'] and value['contract']=='context-recall-acceptance-v1':
                from .context_repository import ContextRepository
                use=ContextRepository(self.connection).use(value['scene'])
                require(use is not None and len(use['phases'])==2,'Missing Context search-answer acceptance')
            elif state['home_turn']:
                from ..db.reply_acceptance import read_completion, message_value
                from ..turn_service import _normalize_provider_output
                _,rows=read_completion(self.connection,state['home_turn'])
                actual=[dict(role=r['role'],type=r['type'],content=message_value(r)['content'],metadata=message_value(r)['metadata']) for r in rows]
                expected=[dict(role='silas',type=m.type,content=m.content,metadata=m.metadata)
                          for m in _normalize_provider_output(value['output']['reply'])]
                require(actual==expected,'Recall ordinary reply does not match accepted output')
        return value,events

    def audit_recovery_state(self):
        requests=events=0
        for row in self.connection.execute('SELECT id FROM mind_recall_requests ORDER BY id'):
            _,history=self.audit_request(row[0]); requests+=1; events+=len(history)
        require(events==self.connection.execute('SELECT COUNT(*) FROM mind_recall_events').fetchone()[0], 'Orphan Recall event')
        return requests,events
