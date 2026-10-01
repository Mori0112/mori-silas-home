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
MAX_ATTEMPTS = 32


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
        require(value['contract']==recall.ACCEPTANCE and value['id']==row['id']==request_id(value['scene'])
                and value['scene']==row['scene_id'] and value['subject']==row['subject_id'], 'Recall identity mismatch')
        recall.validate_output(value['output'])
        scene=SceneId(uuid.UUID(value['scene']))
        repo=SceneRepository(self.connection)
        state,snapshot=repo.read(scene),repo.snapshot(scene)
        require(state is not None and snapshot is not None and state['capability']==recall.CAPABILITY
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
        value=dict(contract=recall.ACCEPTANCE,id=request_id(e.permit.scene.encode()),scene=e.permit.scene.encode(),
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
