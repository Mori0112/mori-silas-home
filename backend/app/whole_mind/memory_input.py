"""Exact Memory continuation inputs, not an expansion of legacy Recall grants."""
from dataclasses import dataclass, asdict
import uuid

from ..db.connection import immediate_transaction
from . import memory as protocol
from .scene import CONTRACT, MAX_SNAPSHOT_BYTES, canonical, decode, digest, integer, keys, require
from .dependency import InputManifest, OwnerPin, decode_pin, pin_value
from .read_boundary import ContextSlot, SlotRoles, MAX_READ_LIFETIME_MS
from .source_lineage import EvidenceVersionPin
from .identity import SubjectId


@dataclass(frozen=True)
class MemoryContinuation:
    subject: object
    target: OwnerPin
    operation: str
    sources: tuple


@dataclass(frozen=True)
class MemoryMaterial:
    value: str


def validate_snapshot(value, state):
    selected_protocol=protocol
    if value.get('contract')=='formation-memory-review-v1':
        from . import formation_continuation as selected_protocol
    keys(value, 'contract scene subject chain manifest messages declarations configuration capability recovery escalation owner_inputs review parent_chain operation')
    require(value['contract']==selected_protocol.SNAPSHOT and state['capability']==value['capability']==selected_protocol.CAPABILITY
            and value['scene']==state['id'] and value['subject']==state['subject']
            and value['configuration']==state['configuration'] and state['home_turn'] is None,
            'Foreign Memory input snapshot')
    require(value['recovery']=='same-scene-owner-readback-v1' and value['escalation']=='original-chain-explicit-authority-only',
            'Changed Memory continuation policy')
    require(value['declarations']==dict(required=['accepted_sources','exact_review_target'],optional={'recall':'not_installed'},
            authority_critical=['current_scene','current_sources','current_memory_scope','budget']), 'Unsupported Memory declarations')
    m = InputManifest.decode(value['manifest'])
    require(m.target==OwnerPin('scene',uuid.UUID(state['id']),1,CONTRACT,SubjectId.from_database(state['subject'])),
            'Wrong Memory Scene manifest')
    require(value['operation'] in ('adopt','revise','retire-deferred'), 'Unknown continuation operation')
    messages, owners = value['messages'], value['owner_inputs']
    require(type(messages) is list and type(owners) is list and 1<=len(messages)+len(owners)<=32
            and len(messages)<=16 and len(m.inputs)==len(messages)+len(owners), 'Incomplete continuation manifest')
    for message,item in zip(messages,m.inputs):
        keys(message,'id client_id version role type content metadata created_at_ms evidence')
        require(type(item.pin) is EvidenceVersionPin and canonical(message['evidence'])==canonical(pin_value(item.pin))
                and item.role.value=='semantic_content' and message['role']=='mori' and message['type'] in ('text','link')
                and type(message['content']) is str and type(message['metadata']) is dict
                and type(message['version']) is int, 'Changed accepted Evidence slice')
    for owner,item in zip(owners,m.inputs[len(messages):]):
        keys(owner,'pin record')
        require(type(item.pin) is OwnerPin and item.pin.owner in ('memory','memory-candidate')
                and canonical(owner['pin'])==canonical(pin_value(item.pin))
                and item.role.value in (('semantic_content','causal_history') if selected_protocol is not protocol else ('semantic_content',))
                and owner['record']['subject']==state['subject'], 'Foreign owner input')
    review = value['review']
    keys(review,'owner identity version record_digest manifest')
    require(review['owner'] in ('memory','memory-candidate') and str(uuid.UUID(review['identity']))==review['identity']
            and integer(review['version'])>0, 'Malformed historical review target')
    require((review['owner']=='memory') == (value['operation']=='revise'), 'Wrong review target type')
    require(type(value['parent_chain']) is str and bool(value['parent_chain']), 'Missing original budget parent')
    require(len(canonical(value).encode())<=MAX_SNAPSHOT_BYTES, 'Memory snapshot exceeds supported bound')
    return m


def material(snapshot):
    return dict(messages=snapshot['messages'],owner_inputs=snapshot['owner_inputs'],
                review=snapshot['review'],operation=snapshot['operation'])


@dataclass(frozen=True)
class MemoryReadPermission:
    subject: str
    scene: str
    attempt: str
    fence: int
    epoch: int
    snapshot: str
    configuration: str
    chain: str
    issued_at: int
    expires_at: int
    contract: str = 'exact-memory-input-read-v1'


class MemoryInputReader:
    def __init__(self, execution):
        self.execution = execution
        require(execution.authority(), 'Memory read issuer lost authorship')
        snapshot = execution.repo.snapshot(execution.permit.scene)
        require(snapshot['contract']==('formation-memory-review-v1' if getattr(execution,'target_continuation',False) else protocol.SNAPSHOT), 'Wrong read grant contract')
        self.snapshot = canonical(snapshot)
        now = execution.composition.clock()
        self.permission = MemoryReadPermission(execution.access.subject.to_database(),execution.permit.scene.encode(),
            execution.permit.attempt.encode(),execution.permit.fence,execution.permit.epoch,digest(snapshot),
            execution.access.configuration,snapshot['chain'],now,now+MAX_READ_LIFETIME_MS)
        self.slots = (ContextSlot('memory_continuation',SlotRoles(required=True,authority_critical=True),'memory',
            canonical(snapshot['review']),snapshot['review']['version'],snapshot['manifest'],canonical(material(snapshot)),
            None,self.permission.expires_at,contract='memory-input-slot-v1'),)

    def read(self, permission, slots, *, operation='exact_memory_input_read'):
        require(operation=='exact_memory_input_read' and type(permission) is MemoryReadPermission
                and canonical(asdict(permission))==canonical(asdict(self.permission)), 'Unissued Memory read grant')
        require(type(slots) is tuple and all(type(s) is ContextSlot for s in slots)
                and canonical([asdict(s) for s in slots])==canonical([asdict(s) for s in self.slots]), 'Changed Memory read slots')
        e = self.execution
        require(permission.issued_at<=e.composition.clock()<permission.expires_at and e.authority(), 'Expired Memory read permission')
        with immediate_transaction(e.connection):
            allowed = e.accepting('context_read')
        require(allowed and canonical(e.repo.snapshot(e.permit.scene))==self.snapshot, 'Memory read scope no longer current')
        require(len(self.slots[0].material.encode())<=MAX_SNAPSHOT_BYTES, 'Memory read engineering bound exceeded')
        return MemoryMaterial(self.slots[0].material)

    def validate_request(self, request):
        e = self.execution
        require(e.connection.in_transaction, 'Memory read use needs accepting transaction')
        actual = self.read(self.permission,self.slots)
        from .budget import decode as decode_wire
        body = decode_wire(request.wire.decode(),1048576)
        require(set(body)=={'memory_input','kind','tools','output_limit','configuration','capability','unit','scene'}
                and body['kind']=='memory_continuation' and body['capability']==e.access.capability
                and body['configuration']==self.permission.configuration
                and canonical(body['memory_input'])==actual.value, 'Adapter changed exact Memory material')
        expected = dict(scene=self.permission.scene,attempt=self.permission.attempt,fence=self.permission.fence,
                        snapshot=self.permission.snapshot,configuration=self.permission.configuration)
        require(canonical(body['scene'])==canonical(expected), 'Changed Memory dispatch binding')
