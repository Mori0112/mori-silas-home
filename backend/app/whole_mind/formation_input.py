"""Real bounded verbatim builder and closed formation Snapshot/read boundary."""
from dataclasses import dataclass
from contextlib import contextmanager
import sqlite3
import uuid

from ..db.connection import immediate_transaction
from ..db.repositories import MessageRepository
from . import formation as protocol
from .scene import CONTRACT, MAX_SNAPSHOT_BYTES, canonical, decode, digest, keys, require
from .dependency import (DependencyInput, InputManifest, OwnerPin, ReplyExpressionPin,
    FORMATION_DEPENDENCY, pin_value, decode_pin)
from .source_lineage import EvidenceVersionPin, EvidenceUsePurpose as Purpose
from .raw_evidence_repository import RawEvidenceRepository
from .reply_source import ReplyReference, ReplyReadScope, ReplySourceReader
from .formation_material import FormationMaterialOwner, FormationMaterialRepository
from .identity import SubjectId
from .read_boundary import MAX_READ_LIFETIME_MS


@dataclass(frozen=True)
class FormationSourceGrant:
    subject: SubjectId
    work: str
    sources: tuple
    configuration: str
    purpose: str
    issued_at: int
    expires_at: int
    capability: str = protocol.CAPABILITY

    def __post_init__(self):
        from .dependency import token
        require(type(self.subject) is SubjectId and type(self.sources) is tuple
                and 1 <= len(self.sources) <= protocol.MAX_SOURCES
                and all(type(p) in (EvidenceVersionPin,ReplyReference) for p in self.sources),'Invalid formation source grant')
        token(self.work)
        token(self.configuration)
        require(self.capability==protocol.CAPABILITY and self.purpose in ('neutral-material','recognition','exact-memory-continuation')
                and type(self.issued_at) is int and type(self.expires_at) is int
                and 0<=self.issued_at<self.expires_at<=self.issued_at+MAX_READ_LIFETIME_MS,'Malformed formation read scope')

    @classmethod
    def for_execution(cls,execution,sources):
        e=execution;now=e.composition.clock()
        purpose=('exact-memory-continuation' if getattr(e,'target_continuation',False) else
                 'recognition' if hasattr(e,'repo') else 'neutral-material')
        return cls(e.access.subject,e.access.work,sources,e.access.configuration,purpose,now,now+MAX_READ_LIFETIME_MS)


def source_member(connection, pin):
    """Read exact already-admitted Mori slice; grant/current use are separate."""
    record = RawEvidenceRepository(connection).get_by_id(pin.evidence_id)
    message = MessageRepository(connection).get(record.source_ref.to_database())
    require(message is not None and message.client_id == record.source_client_id and message.role == 'mori'
            and message.type in ('text','link'), 'Missing admitted Mori source')
    return dict(id=message.id,client_id=message.client_id,version=message.version,role='mori',type=message.type,
        content=message.content,metadata=message.metadata,created_at_ms=message.created_at_ms,evidence=pin_value(pin))


@contextmanager
def bounded_source_read(connection):
    # Independent engineering allowance for source/header replay, not spending.
    # Do not wrap DependencyGate: it installs its own finite traversal budget.
    ticks=0
    def progress():
        nonlocal ticks
        ticks+=1
        return int(ticks>25000)
    connection.set_progress_handler(progress,100)
    try:
        yield
    except sqlite3.OperationalError as error:
        if error.sqlite_errorcode==sqlite3.SQLITE_INTERRUPT:
            from .scene_recovery import SceneReadbackLimitError
            raise SceneReadbackLimitError('Formation source read engineering bound; page not advanced') from error
        raise
    finally:
        connection.set_progress_handler(None,0)


def _read_members(execution,grant):
    e = execution
    require(type(grant) is FormationSourceGrant and grant.subject == e.access.subject and grant.work == e.access.work
            and e.authority() and e.composition.formation.permits_sources(e,grant),'Formation source scope denied')
    for source in grant.sources:
        if type(source) is EvidenceVersionPin:
            record=RawEvidenceRepository(e.connection).get_by_id(source.evidence_id)
            require(record.subject_id==grant.subject and EvidenceVersionPin.of(record)==source,'Foreign/stale formation source')
    replies = tuple(p for p in grant.sources if type(p) is ReplyReference)
    now = e.composition.clock()
    if replies:
        scope = ReplyReadScope(grant.subject,grant.work,e.access.configuration,'historical-expression',replies,now,now+MAX_READ_LIFETIME_MS)
        e.reply_reader = ReplySourceReader(e.connection,scope,enabled=True,clock=e.composition.clock,
            guard=lambda c,s: c is e.connection and e.authority() and e.composition.formation.permits_sources(e,grant))
        bindings = e.reply_reader.capture(scope)
    else:
        bindings = ()
        e.reply_reader = None
    members = []
    for source in grant.sources:
        if type(source) is EvidenceVersionPin:
            record = RawEvidenceRepository(e.connection).get_by_id(source.evidence_id)
            require(record.subject_id == grant.subject and EvidenceVersionPin.of(record) == source,'Foreign/stale formation Evidence')
            value = source_member(e.connection,source)
            item = DependencyInput(source,Purpose.SEMANTIC_CONTENT)
        else:
            identity = bindings[replies.index(source)]
            value = e.reply_reader.read(e.reply_reader.scope,identity)
            item = DependencyInput(ReplyExpressionPin(uuid.UUID(identity),grant.subject,'expression-occurrence'),Purpose.CAUSAL_HISTORY)
        members.append((value,item))
    require(len({v['id'] for v,_ in members})==len(members),'Duplicate source occurrence')
    members.sort(key=lambda pair:(pair[0]['created_at_ms'],pair[0]['id']))
    return members,replies


def batch_coverage(connection,members):
    batches={}
    for v in members:
        row=connection.execute('SELECT turn_id,role FROM messages WHERE id=?',(v['id'],)).fetchone()
        require(row is not None and row['role']==v['role'],'Missing accepted batch source')
        key=(row['turn_id'],row['role'])
        if key not in batches:
            count=connection.execute('SELECT COUNT(*) FROM messages WHERE turn_id=? AND role=?',key).fetchone()[0]
            require(1<=count<=16,'Unsupported accepted batch shape')
            batches[key]=dict(turn=key[0],role=key[1],accepted_count=count,covered_ids=[],complete=False)
        batches[key]['covered_ids'].append(v['id'])
    for value in batches.values(): value['complete']=len(value['covered_ids'])==value['accepted_count']
    return list(batches.values())


def build(execution, grant):
    """No model. Stable source ordering and verbatim slices, never a summary."""
    e=execution
    with bounded_source_read(e.connection):
        members,replies=_read_members(e,grant)
        batches=batch_coverage(e.connection,[v for v,_ in members])
    interpretation = 'expression-only' if replies else 'semantic-content'
    owner = FormationMaterialOwner(e.connection,subject=grant.subject,work=grant.work,configuration=e.access.configuration,
        inputs=tuple(i for _,i in members),interpretation=interpretation,clock=e.composition.clock,enabled=True,
        authorize=lambda c,m,w: c is e.connection and w == grant.work and e.authority()
            and e.composition.formation.permits_sources(e,grant),reply_authority=e.reply_authority)
    with immediate_transaction(e.connection):
        existing=owner.repository.read(owner.pin)
        if existing is not None:
            from .dependency_repository import DependencyRepository
            owner.manifest=DependencyRepository(e.connection).get(owner.pin)
        else:
            result = owner.gate._capture_in_transaction('formation-material',owner.operation)
            require(result.allowed,'Formation material inputs refused: '+result.reason)
        result=owner.gate._use_in_transaction(owner.operation,owner.pin,preflight=True)
    require(result.allowed,'Formation material inputs refused: '+result.reason)
    record = owner.repository.read(owner.pin)
    packet = dict(contract='formation-packet-v1',rule=protocol.RULE,material=pin_value(owner.pin),
        batch_coverage=batches,
        material_digest=digest(record),sources=[dict(source=pin_value(i.pin),role=i.role.value,slice=v,
            extent=dict(start=0,end=len(v['content'])),time_quality='home-acceptance-time-not-experience-time') for v,i in members],
        grouping='source-order-not-experience-boundary',omissions=dict(recall='not_installed',external_link_content='not_fetched'),
        meaning='neutral-material-not-a-subjective-summary')
    require(len(canonical(packet).encode()) <= MAX_SNAPSHOT_BYTES,'Formation packet exceeds engineering bound')
    return packet,tuple(i for _,i in members)


def validate_snapshot(value,state):
    keys(value,'contract scene subject chain manifest messages declarations configuration capability recovery escalation packet opportunity')
    require(value['contract']==protocol.SNAPSHOT and state['capability']==value['capability']==protocol.CAPABILITY
            and value['scene']==state['id'] and value['subject']==state['subject']
            and value['configuration']==state['configuration'],'Foreign formation Snapshot')
    require(value['recovery']=='same-scene-owner-readback-v1' and value['escalation']=='original-chain-explicit-authority-only'
            and value['declarations']==dict(required=['formation_packet'],optional={'recall':'not_installed'},
                authority_critical=['current_scene','current_sources','current_memory_scope','budget']), 'Changed formation declarations')
    require((state['home_turn'] is not None and value['opportunity'] is None)
            or (state['home_turn'] is None and type(value['opportunity']) is str
                and str(uuid.UUID(value['opportunity']))==value['opportunity']), 'Unbound recognition opportunity')
    manifest = InputManifest.decode(value['manifest'])
    require(manifest.profile==FORMATION_DEPENDENCY and manifest.target==OwnerPin('scene',uuid.UUID(state['id']),1,CONTRACT,
            SubjectId.from_database(state['subject'])),'Foreign formation manifest')
    packet = value['packet']
    keys(packet,'contract rule material material_digest sources grouping omissions meaning batch_coverage')
    require(packet['contract']=='formation-packet-v1' and packet['rule']==protocol.RULE
            and packet['grouping']=='source-order-not-experience-boundary'
            and packet['meaning']=='neutral-material-not-a-subjective-summary'
            and packet['omissions']==dict(recall='not_installed',external_link_content='not_fetched'), 'Changed material rules')
    require(type(packet['sources']) is list and 1<=len(packet['sources'])<=protocol.MAX_SOURCES
            and len(packet['sources'])==len(manifest.inputs),'Incomplete formation input capture')
    from .formation_material import CONTRACT as MATERIAL
    material = decode_pin(packet['material'])
    require(type(material) is OwnerPin and material.owner=='formation-material' and material.contract==MATERIAL
            and material.subject==manifest.target.subject and material.version==1,'Foreign material reference')
    ids,positions,mori = set(),[],[]
    for source,item in zip(packet['sources'],manifest.inputs):
        keys(source,'source role slice extent time_quality')
        v=source['slice']
        require(canonical(source['source'])==canonical(pin_value(item.pin)) and source['role']==item.role.value
                and source['time_quality']=='home-acceptance-time-not-experience-time'
                and type(v) is dict and v['id'] not in ids and v['type'] in ('text','link') and type(v['content']) is str
                and source['extent']==dict(start=0,end=len(v['content'])),'Changed source slice')
        ids.add(v['id']); positions.append((v['created_at_ms'],v['id']))
        if type(item.pin) is EvidenceVersionPin:
            keys(v,'id client_id version role type content metadata created_at_ms evidence')
            require(v['role']=='mori' and canonical(v['evidence'])==canonical(source['source']),'Changed Mori source')
            mori.append(v)
        else:
            keys(v,'id session turn role type content metadata created_at_ms accepted_version source_binding use producer_status')
            require(type(item.pin) is ReplyExpressionPin and item.pin.subject==manifest.target.subject
                    and item.pin.use=='expression-occurrence' and v['role']=='silas'
                    and v['source_binding']==str(item.pin.identity) and v['use']=='expression-occurrence-only',
                    'Changed expression source use')
    require(positions==sorted(positions) and canonical(mori)==canonical(value['messages']), 'Changed actual source order')
    require(type(packet['batch_coverage']) is list and 1<=len(packet['batch_coverage'])<=protocol.MAX_SOURCES,
            'Missing accepted batch coverage')
    covered=[]
    for batch in packet['batch_coverage']:
        keys(batch,'turn role accepted_count covered_ids complete')
        require(str(uuid.UUID(batch['turn']))==batch['turn'] and batch['role'] in ('mori','silas')
                and type(batch['accepted_count']) is int and 1<=batch['accepted_count']<=16
                and type(batch['covered_ids']) is list and 1<=len(batch['covered_ids'])<=batch['accepted_count']
                and type(batch['complete']) is bool and batch['complete']==(len(batch['covered_ids'])==batch['accepted_count']),
                'Partial batch falsely declared complete')
        covered.extend(batch['covered_ids'])
    require(len(covered)==len(ids) and set(covered)==ids,'Incomplete/duplicate batch coverage')
    require(len(canonical(value).encode())<=MAX_SNAPSHOT_BYTES,'Unbounded formation Snapshot')
    return manifest


class FormationInputReader:
    def __init__(self,execution):
        self.e=execution
        require(execution.authority(),'Formation read issuer lost authority')
        self.snapshot=canonical(execution.repo.snapshot(execution.permit.scene))
        self.start=execution.composition.clock()

    def read(self):
        e=self.e
        require(self.start<=e.composition.clock()<self.start+MAX_READ_LIFETIME_MS and e.authority(),'Expired formation read')
        with immediate_transaction(e.connection):
            allowed=e.accepting('context_read')
        require(allowed and canonical(e.repo.snapshot(e.permit.scene))==self.snapshot,'Formation inputs no longer usable')
        return protocol.FormationMaterial(canonical(decode(self.snapshot)['packet']))

    def validate_request(self,request):
        e=self.e
        require(e.connection.in_transaction,'Final formation read requires accepting transaction')
        material=self.read()
        from .budget import decode as wire_decode
        body=wire_decode(request.wire.decode(),1048576)
        require(set(body)=={'formation_input','kind','tools','output_limit','configuration','capability','unit','scene'}
                and body['kind']==('submit' if e.home else 'formation_review') and body['capability']==protocol.CAPABILITY
                and body['configuration']==e.access.configuration and canonical(body['formation_input'])==material.value,
                'Adapter changed actual formation input')
        expected=dict(scene=e.permit.scene.encode(),attempt=e.permit.attempt.encode(),fence=e.permit.fence,
                      snapshot=e.repo.read(e.permit.scene)['sealed'],configuration=e.access.configuration)
        if e.home: expected['scope_pins']=e.subjective_pins
        require(canonical(body['scene'])==canonical(expected),'Changed formation dispatch scope')


def audit_snapshot_sources(connection,snapshot):
    """Historical exact owner readback, not permission to reuse old premises."""
    from ..db.reply_acceptance import message_value
    from .reply_source import ReplySourceRepository
    packet=snapshot['packet']
    require(canonical(batch_coverage(connection,[s['slice'] for s in packet['sources']]))==canonical(packet['batch_coverage']),
            'Changed accepted batch history')
    if snapshot['opportunity'] is not None:
        from .formation_work import FormationWorkRepository
        opportunity=FormationWorkRepository(connection).opportunity(snapshot['opportunity'])
        require(opportunity['subject']==snapshot['subject'] and opportunity['material']==packet['material'],
                'Changed opportunity/Scene material')
    material=FormationMaterialRepository(connection).read(decode_pin(packet['material']))
    require(material is not None and digest(material)==packet['material_digest'],'Missing frozen material history')
    refs=[material['id']]
    for source in packet['sources']:
        pin=decode_pin(source['source']); saved=source['slice']
        if type(pin) is EvidenceVersionPin:
            record=RawEvidenceRepository(connection).get_by_id(pin.evidence_id)
            require(record.subject_id.to_database()==snapshot['subject'] and record.source_ref.to_database()==saved['id'],
                    'Foreign historical Evidence slice')
            row=connection.execute('SELECT * FROM messages WHERE id=?',(saved['id'],)).fetchone()
            require(row is not None,'Missing historical Mori source')
            actual=message_value(row)
            require(all(canonical(actual[k])==canonical(saved[k]) for k in ('id','role','type','content','metadata','created_at_ms')),
                    'Changed historical Mori slice')
        else:
            binding,row=ReplySourceRepository(connection).read(str(pin.identity),pin.subject)
            require(all(canonical(message_value(row)[k])==canonical(saved[k])
                        for k in ('id','session','turn','role','type','content','metadata','created_at_ms')),
                    'Changed historical expression slice')
            refs.append(binding['id'])
    return tuple(refs)
