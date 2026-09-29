"""Closed, controlled Memory protocol. Not Recall, consolidation or cognition."""
from dataclasses import dataclass
import uuid

from .scene import canonical, integer, keys, require

CAPABILITY = 'controlled-memory-v1'
CONTRACT = 'memory-experience-v1'
CANDIDATE = 'memory-deferred-candidate-v1'
DISPOSITION = 'memory-candidate-disposition-v1'
OUTPUT = 'controlled-memory-output-v1'
COMMIT = 'memory-commit-v1'
SNAPSHOT = 'memory-scene-input-v1'
MAX_RECORD_BYTES = 65536
MAX_PENDING = 128
PAGE = 64
OPERATIONS = ('create', 'defer', 'adopt', 'revise', 'retire-deferred')


@dataclass(frozen=True)
class MemoryId:
    value: uuid.UUID

    def __post_init__(self):
        require(type(self.value) is uuid.UUID, 'Typed Memory identity required')

    def encode(self):
        return str(self.value)


@dataclass(frozen=True)
class CandidateId:
    value: uuid.UUID

    def __post_init__(self):
        require(type(self.value) is uuid.UUID, 'Typed Candidate identity required')

    def encode(self):
        return str(self.value)


def identity(scene, kind):
    return str(uuid.uuid5(uuid.UUID(scene), 'memory-v1:' + kind))


def validate_output(value):
    from ..turn_service import _normalize_provider_output
    keys(value, 'contract reply effects reply_basis speech')
    require(value['contract'] == OUTPUT and value['speech'] == 'ordinary'
            and value['reply_basis'] in ('independent', 'memory', 'operation'), 'Unsupported Memory output')
    require(len(canonical(value).encode()) <= MAX_RECORD_BYTES, 'Memory output exceeds bound')
    _normalize_provider_output(value['reply'])
    effects = value['effects']
    require(type(effects) is list and len(effects) <= 1, 'One or zero named Memory operations only')
    if not effects:
        require(value['reply_basis'] == 'independent', 'Dependent reply lacks an operation')
        return value
    effect = effects[0]
    keys(effect, 'type operation target expected content occurred_at_ms premises excluded')
    require(effect['type'] == 'memory-operation-v1' and effect['operation'] in OPERATIONS,
            'Unknown Memory operation')
    op = effect['operation']
    if op in ('create', 'defer'):
        require(effect['target'] is None and effect['expected'] is None, 'New record cannot rebind identity')
    else:
        require(type(effect['target']) is str and str(uuid.UUID(effect['target'])) == effect['target']
                and 1 <= integer(effect['expected']) <= 2**53-1, 'Exact target/version required')
    if op == 'retire-deferred':
        require(effect['content'] is None and effect['occurred_at_ms'] is None, 'Retirement is not content adoption')
    else:
        require(type(effect['content']) is str and bool(effect['content']), 'Missing explicit experience/proposal')
        require(effect['occurred_at_ms'] is None or 0 <= integer(effect['occurred_at_ms']) <= 2**53-1,
                'Unknown event time must stay null')
    require(type(effect['premises']) is list and 1 <= len(effect['premises']) <= 32,
            'Actual premises required')
    for item in effect['premises']:
        keys(item, 'index role')
        require(0 <= integer(item['index']) < 32, 'Invalid input index')
        from .source_lineage import EvidenceUsePurpose
        EvidenceUsePurpose(item['role'])
    require(len({x['index'] for x in effect['premises']}) == len(effect['premises']), 'Repeated premise')
    excluded = effect['excluded']
    require(type(excluded) is list and len(excluded) <= 32
            and all(type(n) is int and 0 <= n < 32 for n in excluded)
            and len(set(excluded)) == len(excluded), 'Invalid excluded-premise indexes')
    require(op == 'revise' or not excluded, 'Only revision excludes previous premises')
    require(value['reply_basis'] != 'memory' or op in ('create', 'adopt', 'revise'),
            'Candidate operation cannot claim an accepted Memory')
    require(op not in ('defer','retire-deferred') or value['reply_basis']=='operation',
            'Candidate persistence/disposal acknowledgment requires operation result')
    # Explicit persistence confirmations are typed as operation-dependent.
    # Independent replies are ordinary, not storage acknowledgements; no NLP
    # classifier or reply rewriting is introduced by this controlled protocol.
    return value
