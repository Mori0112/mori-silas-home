"""Closed F2-2 expression profile inside the canonical Dependency/Cause owners.

An anchor proves occurrence. Known producing roots remain auditable; only an
explicit semantic use traverses them as current premises/independent support.
Neither an anchor nor repeated quotation creates a new independent root.
"""
import json

from .dependency import InputManifest, canonical, pin_value
from .dependency_gate import _Denied
from .reply_source import ReplySourceRepository, ReplySourceReader

FORMATION_CAUSE = 'whole-mind-formation-cause-v1'


def ordered_anchors(anchors):
    return tuple(sorted(anchors, key=lambda a: canonical(a['pin'])))


def walk_expression(walk, item, depth):
    pin, gate = item.pin, walk.gate
    if not gate.formation or pin.subject != walk.subject:
        raise _Denied('expression_profile_or_subject_not_authorized')
    if not walk.historical:
        if not callable(gate.reply_authority) or gate.reply_authority(gate.connection,pin) is not True:
            raise _Denied('current_expression_read_not_authorized')
    value, source = ReplySourceRepository(gate.connection).read(str(pin.identity),pin.subject)
    semantic = pin.use == 'semantic-reuse'
    if not walk.historical:
        ReplySourceReader._lifecycle(source,'semantic-reuse' if semantic else 'historical-expression')
    producer = value['producer']
    if semantic and producer['status'] != 'complete':
        raise _Denied('unknown_producer_cannot_be_semantic_support')
    walk.stack.add(pin)
    # Separate collection but shared depth, stack, node/edge/SQL counters. Seen
    # entries from another branch must not suppress this anchor's known roots.
    prior = walk.roots, walk.anchors, walk.seen, walk.synchronize, walk.historical
    walk.roots, walk.anchors, walk.seen = {}, {}, {}
    if not semantic:
        walk.synchronize, walk.historical = False, True
    height = 0
    try:
        if producer['status'] == 'complete':
            if 'context' in producer:
                from .context_producer import walk_producer
                height=walk_producer(walk,producer,depth,semantic)
            else:
                height = walk_legacy_producer(walk,producer,depth,semantic,prior[4])
        inherited = dict(walk.roots)
        nested = dict(walk.anchors)
    finally:
        walk.roots, walk.anchors, walk.seen, walk.synchronize, walk.historical = prior
        walk.stack.remove(pin)
    anchor = dict(pin=pin_value(pin),producer=producer['status'],acceptance=value['acceptance'],
                  known_roots=[pin_value(p) for _,p in sorted(inherited.items(),key=lambda pair: str(pair[0]))])
    key = canonical(pin_value(pin))
    if key in walk.anchors and walk.anchors[key] != anchor:
        raise _Denied('conflicting_expression_anchor')
    walk.anchors[key] = anchor
    for key, value in nested.items():
        if key in walk.anchors and walk.anchors[key] != value:
            raise _Denied('conflicting_inherited_anchor')
        walk.anchors[key] = value
    if semantic:
        for identity, root in inherited.items():
            if walk.roots.setdefault(identity,root) != root:
                raise _Denied('conflicting_root_versions')
    return height


def walk_legacy_producer(walk,producer,depth,semantic,was_historical):
    gate=walk.gate
    manifest = InputManifest.decode(producer['manifest'])
    gate.require_profile(manifest)
    if semantic and manifest.interpretation == 'expression-only':
        raise _Denied('producing_expression_scope_cannot_upgrade_to_fact')
    height = 1 + max(walk.walk(child,depth+1) for child in manifest.inputs)
    commit = producer['commit']
    if commit:
        row = gate.connection.execute('SELECT data_json,digest FROM mind_subjective_commits WHERE id=?',
                                      (commit['id'],)).fetchone()
        if row is None or row['digest'] != commit['digest']:
            raise _Denied('producing_commit_missing')
        accepted = json.loads(row['data_json'])
        if semantic and not was_historical and accepted.get('cause'):
            from .cause_receipt import CauseReceiptId
            from .cause_repository import CauseRepository
            repository = CauseRepository(gate.connection)
            receipt = repository.bound(CauseReceiptId.parse(accepted['cause']))
            if (repository.receipt_version(receipt) != accepted['cause_version']
                    or repository.revoked(receipt.request,receipt.roots,receipt.id)):
                raise _Denied('producing_cause_restricted')
    return height


def profile_json(roots, anchors, interpretation):
    return canonical(dict(contract=FORMATION_CAUSE,interpretation=interpretation,
                          roots=[pin_value(p) for p in roots],anchors=list(ordered_anchors(anchors))))


def validate_projection(request, roots, anchors, manifest):
    from .cause_receipt import CauseError
    from .dependency import FORMATION_DEPENDENCY, ReplyExpressionPin, decode_pin
    from .source_lineage import EvidenceVersionPin, EvidenceUsePurpose
    if (request.profile != FORMATION_CAUSE or manifest.profile != FORMATION_DEPENDENCY
            or len(anchors) > 128 or (not roots and not anchors)
            or (not roots and manifest.interpretation != 'expression-only')
            or (manifest.interpretation == 'expression-only' and request.purpose is not EvidenceUsePurpose.CAUSAL_HISTORY)):
        raise CauseError('Incomplete or mismatched formation Cause profile.')
    seen = set()
    for anchor in anchors:
        if type(anchor) is not dict or set(anchor) != {'pin','producer','acceptance','known_roots'}:
            raise CauseError('Unknown expression anchor shape.')
        pin = decode_pin(anchor['pin'])
        if (type(pin) is not ReplyExpressionPin or pin.subject != request.target.subject
                or canonical(pin_value(pin)) != canonical(anchor['pin'])
                or canonical(anchor['pin']) in seen or anchor['producer'] not in ('unknown','complete')
                or type(anchor['acceptance']) is not str or len(anchor['acceptance']) != 64
                or type(anchor['known_roots']) is not list or len(anchor['known_roots']) > 128):
            raise CauseError('Invalid expression anchor.')
        if anchor['producer'] == 'unknown' and (anchor['known_roots'] or pin.use != 'expression-occurrence'):
            raise CauseError('Unknown producer claimed semantic/independent support.')
        decoded = tuple(decode_pin(r) for r in anchor['known_roots'])
        if any(type(r) is not EvidenceVersionPin for r in decoded):
            raise CauseError('Self output cannot become independent root.')
        from .cause_repository import ordered_roots
        if decoded != ordered_roots(decoded) or len({r.evidence_id for r in decoded}) != len(decoded):
            raise CauseError('Noncanonical known producing roots.')
        seen.add(canonical(anchor['pin']))
    if anchors != ordered_anchors(anchors):
        raise CauseError('Noncanonical expression anchor order.')
