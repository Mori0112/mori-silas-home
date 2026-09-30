"""Closed target-specific continuation on a formation-origin Budget root.

Uses the original Memory owner/target rights; never a targetless review grant.
"""
from . import memory
from .scene import canonical, require

CAPABILITY='controlled-formation-v1'
OUTPUT='controlled-formation-continuation-output-v1'
COMMIT='formation-continuation-commit-v1'
SNAPSHOT='formation-memory-review-v1'


def validate_output(value):
    require(type(value) is dict and value.get('contract')==OUTPUT
            and value.get('interpretation') in ('expression-only','semantic-content'),'Unsupported formation continuation')
    old={k:v for k,v in value.items() if k!='interpretation'}
    old['contract']=memory.OUTPUT
    memory.validate_output(old)
    require(len(old['effects'])==1 and old['effects'][0]['operation'] in ('adopt','revise','retire-deferred'),
            'Target continuation cannot create new unrelated work')
    return value


def interpretation(output):
    return output['interpretation'] if output['contract']==OUTPUT else output['recognition']['interpretation']


def captured_inputs(source, output):
    """Retain all current material actually exposed, not just chosen content.

    The accepted output keeps explicit selection/roles. Its initial `excluded`
    is a content disposition, not a dependency waiver. Continuation `excluded`
    still names old revision premises; historical review targets are not in
    source.inputs and are not implicitly made current by this function.
    """
    from .dependency import DependencyInput, FORMATION_DEPENDENCY
    from .source_lineage import EvidenceUsePurpose
    require(source.profile==FORMATION_DEPENDENCY, 'Missing formation input profile')
    effect=output['effects'][0]
    selected={p['index'] for p in effect['premises']}
    require(selected <= set(range(len(source.inputs))), 'Unadmitted formation selection')
    for p in effect['premises']:
        # A content declaration cannot relabel an occurrence as factual support.
        DependencyInput(source.inputs[p['index']].pin,EvidenceUsePurpose(p['role']))
    if output['contract'] != OUTPUT:
        require(selected | set(effect['excluded']) == set(range(len(source.inputs))),
                'Every actual formation input needs explicit disposition')
    require(source.interpretation!='expression-only' or interpretation(output)=='expression-only',
            'Formation input scope cannot upgrade to semantic content')
    return source.inputs


def output_protocol(contract):
    if contract==COMMIT:
        import sys
        return sys.modules[__name__]
    if contract=='formation-memory-commit-v1':
        from . import formation
        return formation
    require(contract==memory.COMMIT,'Unknown canonical Memory Commit version')
    return memory


def install_source_scope(execution,request):
    """Bounded exact source closure read permission, distinct from target review.

    Current input Memory pins imply no automatic authority to read their reply
    ancestors. The existing app source issuer must approve those exact refs.
    """
    from .dependency import OwnerPin, ReplyExpressionPin
    from .dependency_repository import DependencyRepository
    from .reply_source import ReplySourceRepository,ReplyReference,ReplyReadScope,ReplySourceReader
    from .formation_input import FormationSourceGrant
    from .read_boundary import MAX_READ_LIFETIME_MS
    e=execution
    pending=list(request.sources);seen=set();replies=[]
    while pending:
        require(len(seen)<64 and len(pending)<=64,'Continuation source closure exceeds support bound')
        pin=pending.pop()
        if pin in seen: continue
        seen.add(pin)
        if type(pin) is OwnerPin:
            manifest=DependencyRepository(e.connection).get(pin)
            require(manifest is not None,'Missing current owner dependency manifest')
            pending.extend(i.pin for i in manifest.inputs)
        elif type(pin) is ReplyExpressionPin:
            _,row=ReplySourceRepository(e.connection).read(str(pin.identity),e.access.subject)
            replies.append(ReplyReference(row['turn_id'],row['id'],row['version']))
    e.reply_reader=None
    if replies:
        refs=tuple({r.message:r for r in replies}.values())
        grant=FormationSourceGrant.for_execution(e,refs)
        require(e.composition.formation.permits_sources(e,grant),'Unissued continuation ancestor source scope')
        now=e.composition.clock()
        scope=ReplyReadScope(e.access.subject,e.access.work,e.access.configuration,'historical-expression',refs,now,now+MAX_READ_LIFETIME_MS)
        e.reply_reader=ReplySourceReader(e.connection,scope,enabled=True,clock=e.composition.clock,
            guard=lambda c,s:c is e.connection and e.composition.formation.permits_sources(e,grant))
