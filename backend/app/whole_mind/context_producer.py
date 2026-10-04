"""Installed consumers' exact Context producer view, not a second manifest.

Recent disclosure is not factual qualification. Semantic adoption still walks
the original pinned inputs under the consumer's existing Dependency limits.
This reader neither installs expression bindings nor grants source access.
"""
import uuid

from ..db.reply_acceptance import read_completion
from .scene import require, digest
from .context_repository import ContextRepository
from .context_history import audit_call, message
from .dependency import DependencyInput, InputManifest, OwnerPin, decode_pin
from .source_lineage import EvidenceUsePurpose as Purpose
from .dependency_gate import _Denied, _OperationRefused


def calls(c, subject, scene):
    owner=ContextRepository(c); use=owner.use(scene)
    require(use is not None and use['subject']==subject.to_database(),'Missing Context producer use')
    values=[audit_call(c,scene,p,n) for p,n in use['phases']]
    require(len(values)==1 or values[1]['refs']==values[0]['refs'],'G1 lost G0 influence')
    return use,values


def producer(c,subject,scene,snapshot):
    use,values=calls(c,subject,scene)
    return dict(status='complete',scene=scene,snapshot=snapshot,manifest=None,commit=None,
        context=dict(contract='context-producer-v1',use=digest(use),
                     calls=[[v['phase'],v['home_attempt'],digest(v)] for v in values]))


def walk_producer(walk, value, depth, semantic):
    """All actual inputs, not only the trigger or displayed G1 substring."""
    c=walk.gate.connection
    if value['status']!='complete':
        if semantic: raise _Denied('unknown_producer_cannot_be_semantic_support')
        return 0
    if 'context' not in value:
        from .formation_lineage import walk_legacy_producer
        return walk_legacy_producer(walk,value,depth,semantic,walk.historical)
    use,values=calls(c,walk.subject,value['scene'])
    require(value['context']==dict(contract='context-producer-v1',use=digest(use),
        calls=[[v['phase'],v['home_attempt'],digest(v)] for v in values]),'Changed Context producer pointer')
    height=max(walk_ref(walk,r,depth+1,semantic) for r in values[0]['refs'])
    if len(values)==2:
        from .recall_repository import RecallRepository
        from . import memory
        ref=values[1]['recall'];repo=RecallRepository(c);request=repo.read(ref['request'])
        events=repo.events(ref['request'])
        event=next(v for v in events if v['id']==ref['event'])
        if event['kind']=='resolve': event=next(v for v in events if v['id']==event['body']['original_event'])
        # Reconstruct qualified metadata from the real owners before selecting
        # the actually supplied subset. Unshown qualified hits did not reach G1.
        repo.historical_candidates(event['body']['qualified'],request)
        if semantic and request['output']['query']['purpose']!='current_use':
            raise _Denied('historical_context_result_cannot_upgrade_to_fact')
        for item in event['body']['metadata']['candidates']:
            kind,identity,version=item['source']
            matches=[q for q in event['body']['qualified'] if
                     [q['source'][k] for k in ('kind','id','version')]==[kind,identity,version]]
            require(len(matches)==1,'Missing/duplicate exact supplied source')
            qualified=matches[0]
            if kind=='memory':
                pin=OwnerPin('memory',uuid.UUID(identity),version,memory.CONTRACT,walk.subject)
                h=walk.walk(DependencyInput(pin,Purpose.SEMANTIC_CONTENT if semantic else Purpose.CAUSAL_HISTORY),depth+1)
            elif kind=='mori_evidence':
                h=walk.walk(DependencyInput(decode_pin(qualified['exact_pin']),Purpose.SEMANTIC_CONTENT),depth+1)
            else:
                require(kind=='accepted_silas_reply','Unknown Context result source')
                if semantic: raise _Denied('expression_result_cannot_upgrade_to_fact')
                from .reply_source import _producer
                accepted,batch=read_completion(c,qualified['provenance']['turn'])
                source=next(r for r in batch if r['id']==identity)
                h=walk_reply(walk,source,version,depth+1,False,
                             lambda:_producer(c,walk.subject,accepted))
            height=max(height,h)
    return 1+height


def walk_ref(walk,ref,depth,semantic):
    c=walk.gate.connection
    message(c,ref,walk.subject)  # exact historical body/pin, never a grant
    if ref['role']=='mori':
        return walk.walk(DependencyInput(decode_pin(ref['evidence']),Purpose.SEMANTIC_CONTENT),depth)
    from .reply_source import _producer
    accepted,batch=read_completion(c,ref['turn'])
    source=next(r for r in batch if r['id']==ref['id'])
    return walk_reply(walk,source,ref['version'],depth,semantic,
                      lambda:_producer(c,walk.subject,accepted))


def walk_reply(walk,source,version,depth,semantic,read):
    # A real Home occurrence edge, not a fabricated/persisted ReplyExpressionPin.
    # It shares the exact caller counters and cycle stack; each parent edge
    # counts even when the completed subtree is reused in this traversal.
    walk.spend();walk.edges+=1
    if depth>walk.gate.limits.depth: raise _OperationRefused('depth_limit')
    if walk.edges>walk.gate.limits.edges: raise _OperationRefused('edge_limit')
    key=('context-home-expression',walk.subject,source['id'],version,semantic,walk.historical)
    if key in walk.stack: raise _Denied('cycle')
    if key in walk.seen:
        height=walk.seen[key]
        if depth+height>walk.gate.limits.depth: raise _OperationRefused('depth_limit')
        return height
    walk.nodes+=1
    if walk.nodes>walk.gate.limits.nodes: raise _OperationRefused('node_limit')
    if not walk.historical:
        from .reply_source import ReplySourceReader
        ReplySourceReader._lifecycle(source,'semantic-reuse' if semantic else 'historical-expression')
        require(source['version']==version,'Changed exact Context expression version')
    walk.stack.add(key)
    try: height=walk_producer(walk,read(),depth,semantic)
    finally: walk.stack.remove(key)
    walk.seen[key]=height
    return height
