"""Closed formation/read/result contracts. No model, schedule or psychology."""
from dataclasses import dataclass

from .scene import canonical, keys, require, integer
from . import memory

CAPABILITY = 'controlled-formation-v1'
OUTPUT = 'controlled-formation-output-v1'
COMMIT = 'formation-memory-commit-v1'
SNAPSHOT = 'formation-scene-input-v1'
RESULT = 'formation-processing-result-v1'
RULE = 'ordered-verbatim-slices-v1'
MAX_SOURCES = 16
MAX_WORK_SOURCES = 128
PAGE = 64
CHOICES = ('create','defer','not_now','decline','no_proposal')


@dataclass(frozen=True)
class FormationMaterial:
    value: str


def validate_output(value):
    from ..turn_service import _normalize_provider_output
    keys(value,'contract reply effects reply_basis speech recognition')
    require(value['contract'] == OUTPUT and value['speech'] == 'ordinary'
            and value['reply_basis'] in ('independent','memory','operation'), 'Unsupported formation output')
    require(len(canonical(value).encode()) <= memory.MAX_RECORD_BYTES, 'Formation output exceeds support bound')
    # A silent review has no Home reply. Home separately requires its real batch.
    require(type(value['reply']) is list, 'Typed reply batch required')
    if value['reply']: _normalize_provider_output(value['reply'])
    recognition = value['recognition']
    keys(recognition,'choice interpretation')
    require(recognition['choice'] in CHOICES and recognition['interpretation'] in ('expression-only','semantic-content'),
            'Unknown recognition choice/use')
    effects = value['effects']
    require(type(effects) is list and len(effects) <= 1, 'At most one named formation effect')
    require(bool(effects) == (recognition['choice'] in ('create','defer')), 'Choice/effect mismatch')
    if not effects:
        require(value['reply_basis'] == 'independent', 'Empty recognition cannot confirm storage')
        return value
    effect = effects[0]
    keys(effect,'type operation target expected content occurred_at_ms premises excluded')
    require(effect['type'] == 'formation-memory-operation-v1' and effect['operation'] == recognition['choice']
            and effect['target'] is None and effect['expected'] is None, 'Formation cannot modify an existing target')
    require(type(effect['content']) is str and bool(effect['content']), 'Missing freely proposed content')
    if effect['occurred_at_ms'] is not None: integer(effect['occurred_at_ms'])
    require(type(effect['premises']) is list and 1 <= len(effect['premises']) <= MAX_SOURCES, 'Missing adopted premises')
    from .source_lineage import EvidenceUsePurpose
    for p in effect['premises']:
        keys(p,'index role')
        require(integer(p['index']) < MAX_SOURCES, 'Bad selected source index')
        EvidenceUsePurpose(p['role'])
    selected = [p['index'] for p in effect['premises']]
    excluded = effect['excluded']
    require(len(set(selected)) == len(selected) and type(excluded) is list
            and all(type(n) is int and 0 <= n < MAX_SOURCES for n in excluded)
            and len(set(excluded)) == len(excluded) and not set(selected) & set(excluded), 'Invalid source disposition')
    require(value['reply_basis'] != 'memory' or effect['operation'] == 'create', 'Deferred candidate is not Memory')
    require(effect['operation'] != 'defer' or value['reply_basis'] == 'operation', 'Defer confirmation must bind accepted operation')
    return value
