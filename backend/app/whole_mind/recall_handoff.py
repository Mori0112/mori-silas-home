"""Compact, closed Recall wire. References are not content-access permits.

The context reference identifies the exact request/grant/config/chain record.
The source reference identifies original owner history; it is NOT a new fact.
Large metadata is only expanded by a separately authorized metered resolver.
"""
import hashlib

from .scene import canonical, require
from .recall import METHOD, RESULT, digest


def context_metadata(request, page, number, source):
    from .recall import SOURCES
    return dict(scope=page['body']['grant'],query=request['output']['query'],
        accepted_at=request['accepted_at'],snapshot=request['snapshot'],method=METHOD,
        request=request['id'],page=number,attempt=page['attempt'],
        trace_entries=len(page['body']['checked'])+len(page['body']['denials']),
        not_searched=[s for s in SOURCES if s!=source],
        omissions=page['body']['metadata']['omitted'],continuation='new-authorized-same-chain-call')


def trace_metadata(page, index):
    """One exact historical read/denial witness, not a source-content permit.

    A paid invocation selects one entry; listing all entries is never a free
    resolver side channel. Normal chain/request limits still apply.
    """
    checked,denials=page['body']['checked'],page['body']['denials']
    require(type(index) is int and 0<=index<len(checked)+len(denials),'Missing Recall trace entry')
    return dict(index=index,total=len(checked)+len(denials),work=page['body']['work'],
        checked=checked[index] if index<len(checked) else None,
        denial=denials[index-len(checked)] if index>=len(checked) else None,
        unchecked=page['body']['unchecked'],meaning='historical-read-not-current-content-authority')


def resolver_wire(reference, selection, value, output_limit):
    """Pure bounded encoder shared with independent historical readback."""
    raw=canonical(value).encode()
    require(len(raw)<=16384,'Resolver metadata exceeds supported bound')
    start=selection['offset']
    require(type(start) is int and 0<=start<len(raw) and
            (start==0 or (raw[start]&0xC0)!=0x80),'Invalid resolver byte cursor')
    chunk=raw[start:start+output_limit].decode('utf-8',errors='ignore')
    while chunk:
        end=start+len(chunk.encode())
        result=dict(v='recall-resolver-v1',ref=reference,page=selection['page'],section=selection['section'],
            candidate=selection['candidate'],range=[start,end],total=len(raw),digest=hashlib.sha256(raw).hexdigest(),
            data=chunk,next=end if end<len(raw) else None)
        encoded=canonical(result).encode()
        if len(encoded)<=output_limit:
            return encoded,dict(result_digest=hashlib.sha256(raw).hexdigest(),total=len(raw),range=[start,end])
        chunk=chunk[:-1]
    raise ValueError('Resolver cannot progress within output bound')


def matching_slice(candidate, maximum=72):
    """UTF-8 range around the match, without modifying canonical source text."""
    text = candidate['content']
    signal = candidate['signals']
    positions = ([signal['phrase']] if signal['phrase'] >= 0 else
                 [p for p in signal['positions'] if p >= 0])
    char_start = min(positions) if positions else 0
    # At most 8 characters of context before a hit. A very long matching phrase
    # may exceed the slice; its full matching range stays in the resolver signal.
    start = len(text[:max(0, char_start-8)].encode('utf-8'))
    raw = text.encode('utf-8')
    hit = len(text[:char_start].encode('utf-8'))
    if hit-start+len(text[char_start:char_start+1].encode('utf-8')) > maximum:
        start = hit
    fragment = raw[start:start+maximum].decode('utf-8', errors='ignore')
    end = start+len(fragment.encode('utf-8'))
    return dict(range=[start,end], text=fragment,
                digest=hashlib.sha256(fragment.encode('utf-8')).hexdigest())


def compact_candidate(candidate, *, slice_bytes=72):
    part = matching_slice(candidate, slice_bytes)
    # Positional fields are a versioned wire encoding, not a mixed score:
    # source ID/version; Commit/Scene; dependency/Cause/version/interpretation;
    # literal exact/phrase/hits/positions/span/time. Long IDs are not reissued.
    s = candidate['signals']
    is_memory=candidate['source']['kind']=='memory'
    return dict(source=[candidate['source']['kind'],candidate['source']['id'],candidate['source']['version']],
        provenance=[candidate['provenance']['commit'],candidate['provenance']['scene']] if is_memory else
                   [candidate['provenance']['turn'],candidate['provenance'].get('acceptance',candidate['provenance']['message'])],
        lineage=[candidate['dependency'],candidate['cause'],candidate['cause_version'],candidate['interpretation']] if is_memory else
                [candidate['support']['kind'],digest(dict(support=candidate['support'],pin=candidate['exact_pin']))],
        signals=[s['exact'],s['phrase'],s['terms'],s['positions'],s['span'],s['time']],
        body=[part['range'],part['text'],part['digest'],candidate['content_digest']])


def make_handoff(request_ref, page, query, scan, candidates, denials, unchecked, *, output_limit):
    """Build the actual complete bounded wire before supplying any candidates.

    Every omitted qualified result is counted; tie status includes undisclosed
    candidates. The result states live-scan scope, not global completeness.
    Full scanned-pin/denial traces belong to the referenced accepted page fact;
    expanding that reference is an authorized metered operation, never a cache.
    """
    require(type(request_ref) is str and len(request_ref) == 64 and type(page) is int
            and page >= 0 and type(output_limit) is int and output_limit >= 512,
            'Unsupported Recall handoff bound')
    cursor = list(scan['cursor']) if scan['cursor'] is not None and not scan['exhausted'] else None
    envelope = dict(v=RESULT, ref=request_ref, page=page, use=query.purpose,
        method=METHOD, source=query.source, candidates=[], ambiguity='unresolved' if len(candidates)>1 else 'not_assessed',
        omitted=[len(candidates), len(denials), unchecked],
        scan=[len(scan['checked']),digest(scan['checked']),scan['reason'],
              'live-range-continuation' if page else 'single-read-snapshot'],
        cursor=cursor, partial=page>0 or not scan['exhausted'] or bool(denials or unchecked),
        # Detailed owner reasons live in the page reference. The wire uses a
        # closed code so a normal long denial cannot overflow metadata and
        # rollback restrictions in the surrounding accepting transaction.
        failures=(['owner_denied'] if denials else [])+
                 (['source_time_unknown'] if scan['reason']=='source_time_unknown' else []))
    # Work/authority/config/lifetime/query/actual-attempt identities are in the
    # exact request and page ref, not duplicated on each candidate. Missing ref
    # or reader is an error, not permission to expand or silently ignore fields.
    require(len(canonical(envelope).encode('utf-8')) <= output_limit, 'Recall metadata cannot fit')
    for candidate in candidates:
        envelope['candidates'].append(None)
        envelope['omitted'][0] -= 1
        # Measure the final escaped JSON, not just the raw source bytes. Keep a
        # useful hit even when control characters expand sixfold on the wire.
        for size in (72,64,48,32,24,16,8,4):
            envelope['candidates'][-1] = compact_candidate(candidate,slice_bytes=size)
            if len(canonical(envelope).encode('utf-8')) <= output_limit:
                break
        else:
            envelope['candidates'].pop()
            envelope['omitted'][0] += 1
            break
    envelope['partial'] = envelope['partial'] or envelope['omitted'][0] > 0
    wire = canonical(envelope).encode('utf-8')
    require(len(wire) <= output_limit, 'Recall handoff changed bound')
    return wire
