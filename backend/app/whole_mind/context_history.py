"""Exact historical input reconstruction, NOT a content grant or current gate.

Uses original Home bodies plus pinned observed versions and accepted Recall
slices. Reconstructs the actual measured wire independently of a self-hash.
No model, new acceptance, signature catalogue, C1 grant, or second body store.
"""
import hashlib
import json
import uuid
from dataclasses import replace

from ..db.reply_acceptance import read_completion,digest as home_digest
from .scene import SceneId,canonical,digest,require,attempt_id
from .identity import SubjectId
from .context_repository import ContextRepository,CAPABILITY,PROFILE_POLICY
from .scene_repository import SceneRepository
from .budget_repository import BudgetRepository
from .budget import UNIT,issued
from .source_lineage import EvidenceVersionPin
from .dependency import decode_pin


def historical_evidence(c,pin,subject,source):
    """Exact historical pin/eligibility; later restriction does not erase it."""
    from .raw_evidence_repository import RawEvidenceRepository
    require(type(pin) is EvidenceVersionPin,'Uninstalled historical input type')
    owner=RawEvidenceRepository(c);record=owner.get_by_id(pin.evidence_id)
    actual=EvidenceVersionPin.of(record)
    require(record.subject_id.to_database()==subject and pin.source_ref.to_database()==source['id']
        and record.source_turn_id==source['turn_id'] and record.source_session_id==source['session_id']
        and pin.validity_version<=actual.validity_version and pin.lineage_version<=actual.lineage_version
        and replace(pin,validity_version=actual.validity_version,lineage_version=actual.lineage_version)==actual,
        'Unknown historical input pin')
    events=owner.validity_events(pin.evidence_id)
    require(len(events)>=pin.validity_version and events[pin.validity_version-1].to_use_eligibility.value=='eligible',
        'Input was not eligible at acceptance')


def message(c,ref,subject,*,evidence_reader=None):
    from .context_input import model_message
    require(type(ref) is dict and set(ref)=={'id','version','session','turn','role','captured_at','digest'}|
            ({'evidence'} if ref.get('role')=='mori' else {'acceptance','producer'}),'Unknown historical Context ref')
    row=c.execute('SELECT * FROM messages WHERE id=?',(ref['id'],)).fetchone()
    require(row is not None and row['session_id']==ref['session'] and row['turn_id']==ref['turn']
            and row['role']==ref['role'] and row['type'] in ('text','link')
            and type(ref['version']) is int and 1<=ref['version']<=row['version']
            and type(ref['captured_at']) is int and ref['captured_at']>=0,'Unknown historical Context source')
    if ref['role']=='mori':
        pin=decode_pin(ref['evidence'])
        if evidence_reader is None: historical_evidence(c,pin,subject.to_database(),row)
        else: evidence_reader(pin,subject.to_database(),row)
    else:
        require(ref['role']=='silas','Unsupported Context historical role')
        accepted,_=read_completion(c,row['turn_id'])
        require(home_digest(accepted)==ref['acceptance'],'Changed historical reply acceptance')
    old=dict(row)
    old['version']=ref['version']
    if row['status']=='recalled': old['content']=row['original_content']
    value=model_message(old)
    require(digest(value)==ref['digest'],'Historical Context input does not reconstruct actual body')
    return value


def audit_call(c,scene,phase,attempt,*,evidence_reader=None):
    """Independent local wire/owner validation, without recursive old chains."""
    from .context_runtime import PREFIX
    repo=ContextRepository(c);v=repo.call(scene,phase,attempt)
    require(v is not None,'Missing historical Context call')
    expected={'contract','scene','subject','turn','phase','home_attempt','attempt','fence','epoch',
              'configuration','chain','reservation','refs','omission','wire_digest','input_bytes','policy','output_limit'}
    require(set(v)==expected|({'recall'} if phase=='g1' else set()),'Unknown Context call shape')
    subject=SubjectId.from_database(v['subject']);s=SceneId(uuid.UUID(scene))
    state=SceneRepository(c).read(s);snapshot=SceneRepository(c).snapshot(s)
    require(snapshot is not None and snapshot['chain']==v['chain']
            and type(v['fence']) is int and v['attempt']==attempt_id(scene,v['fence']).encode(),
            'Unknown Context Scene input/fence')
    history=c.execute("SELECT 1 FROM mind_scene_events WHERE scene_id=? "
        "AND json_extract(state_json,'$.attempt')=? AND json_extract(state_json,'$.fence')=? "
        "AND json_extract(state_json,'$.epoch')=? AND json_extract(state_json,'$.home_attempt')=? "
        "AND json_extract(state_json,'$.status')='running' AND json_extract(state_json,'$.sealed')=? LIMIT 1",
        (scene,v['attempt'],v['fence'],v['epoch'],attempt,state['sealed'])).fetchone()
    require(history is not None,'Missing Context accepted running history')
    values=[message(c,r,subject,evidence_reader=evidence_reader) for r in v['refs']]
    require(values==sorted(values,key=lambda m:(m['at'],m['id'])),'Historical Context order changed')
    require({m['id'] for m in snapshot['messages']} <= {m['id'] for m in values},'Missing current Scene input')
    recall=None
    if phase=='g1':
        from .context_search import historical_input_refs
        from .recall_repository import RecallRepository
        refs=historical_input_refs(c,v,subject)
        for ref in refs: message(c,ref,subject,evidence_reader=evidence_reader)
        r=RecallRepository(c)
        pages=r.events(v['recall']['request'])
        page=next(p for p in pages if p['id']==v['recall']['event'])
        recall=r.historical_wire(page['body']['metadata'],subject)
        require(hashlib.sha256(canonical(recall).encode()).hexdigest()==v['recall']['wire_digest'],
                'Historical G1 handoff digest mismatch')
    scope=dict(scene=scene,attempt=v['attempt'],fence=v['fence'],snapshot=state['sealed'],configuration=v['configuration'])
    # call() already validates the stored closed profile. Re-reading/decoding
    # the complete call twice just to obtain that one constant is unnecessary.
    profile=(dict(contract='context-call-profile-v1',read='recent-conversation-disclosure-v1',
                  purpose='recent-conversation') if v['policy']==PROFILE_POLICY else None)
    if profile is not None: scope['profile']=profile
    wire=canonical(dict(messages=values,omission=v['omission'],recall=recall,prefix=PREFIX,kind=phase,tools=[],
        output_limit=v['output_limit'],configuration=v['configuration'],capability=CAPABILITY,unit=UNIT,scene=scope)).encode()
    require(len(wire)==v['input_bytes'] and hashlib.sha256(wire).hexdigest()==v['wire_digest'],
            'Context actual wire cannot be independently reconstructed')
    reservation=BudgetRepository(c).read(v['reservation'])
    require(v['reservation']==issued('reservation',[v['chain'],'context:'+phase+':'+str(attempt)])
            and reservation is not None and reservation['subject']==v['subject']
            and reservation['binding']['chain']==v['chain'] and reservation['binding']['epoch']==v['epoch']
            and reservation['binding']['payload']==v['wire_digest'] and reservation['binding']['input']==len(wire)
            and reservation['binding']['output']==v['output_limit'],'Changed Context actual consumption binding')
    return v
