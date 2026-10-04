"""Scene call/use witnesses, canonical bodies remain in Home/Recall owners."""
import uuid

from .scene import canonical, digest, require, SceneId, context_entry
from .budget import issued
from .budget_repository import BudgetRepository
from .scene_repository import SceneRepository
from .source_lineage_storage import evidence_read_snapshot

CAPABILITY = 'controlled-context-v1'
PROFILE_POLICY = 'complete-recent-suffix-profile-v2'


def read_profile(row, value):
    import json
    raw=row['profile_json'] if 'profile_json' in row.keys() else None
    if value['policy']=='complete-recent-suffix-v1':
        require(raw is None,'Old Context call cannot acquire a new read profile')
        return None  # exact historical protocol; never default to current policy
    require(value['policy']==PROFILE_POLICY and raw is not None,'Unknown/missing Context profile')
    result=json.loads(raw)
    require(canonical(result)==raw and result==dict(contract='context-call-profile-v1',
        read='recent-conversation-disclosure-v1',purpose='recent-conversation'),'Unknown Context call use')
    return result


class ContextRepository:
    def __init__(self, connection):
        self.connection=connection

    @evidence_read_snapshot
    def call(self, scene, phase, attempt=1):
        row=self.connection.execute('SELECT * FROM mind_context_calls WHERE scene_id=? AND phase=? AND attempt=?',
                                    (scene,phase,attempt)).fetchone()
        if row is None: return None
        import json
        v=json.loads(row['data_json'])
        require(canonical(v)==row['data_json'] and digest(v)==row['digest'] and v['contract']=='context-call-v1'
                and v['scene']==scene and v['phase']==phase and v['home_attempt']==attempt
                and v['subject']==row['subject_id'],'Corrupt Context call')
        state=SceneRepository(self.connection).read(SceneId(uuid.UUID(scene)))
        require(state is not None and state['subject']==v['subject'] and state['capability']==CAPABILITY
                and state['home_turn']==v['turn'] and state['configuration']==v['configuration'],
                'Foreign Context call')
        require(1<=len(v['refs'])<=32 and len({r['id'] for r in v['refs']})==len(v['refs']), 'Incomplete Context sources')
        profile=read_profile(row,v)
        binding=context_entry(state)
        require(binding is None or binding['profile']==profile,'Context call/entry profile mismatch')
        return v

    @evidence_read_snapshot
    def profile(self, scene, phase, attempt=1):
        value=self.call(scene,phase,attempt)
        require(value is not None,'Missing Context call')
        row=self.connection.execute('SELECT * FROM mind_context_calls WHERE scene_id=? AND phase=? AND attempt=?',
                                    (scene,phase,attempt)).fetchone()
        return read_profile(row,value)

    @evidence_read_snapshot
    def use(self, scene):
        row=self.connection.execute('SELECT * FROM mind_context_uses WHERE scene_id=?',(scene,)).fetchone()
        if row is None: return None
        import json
        v=json.loads(row['data_json'])
        require(canonical(v)==row['data_json'] and digest(v)==row['digest'] and v['contract']=='context-use-v1'
                and v['scene']==scene and v['subject']==row['subject_id']
                and set(v)=={'contract','scene','subject','turn','acceptance','phases'},'Corrupt Context use')
        from ..db.reply_acceptance import read_completion, digest as home_digest
        acceptance,_=read_completion(self.connection,v['turn'])
        require(v['acceptance']==home_digest(acceptance) and 1<=len(v['phases'])<=2
                and [p[0] for p in v['phases']] in (['g0'],['g0','g1'])
                and v['phases'][-1][1]==acceptance['attempt'],'Missing Home Context acceptance')
        for phase,attempt in v['phases']:
            call=self.call(scene,phase,attempt)
            require(call is not None and call['subject']==v['subject'],'Missing Context call/use')
            reservation=BudgetRepository(self.connection).read(call['reservation'])
            require(reservation is not None and reservation['state']=='settled'
                    and reservation['binding']['payload']==call['wire_digest'],'Missing Context consumption')
        return v

    def bind_call(self, execution, phase, refs, omission, request, stats):
        e=execution
        require(self.connection.in_transaction and e.authority(),'Context call accepting authority lost')
        snapshot=e.repo.snapshot(e.permit.scene)
        value=dict(contract='context-call-v1',scene=e.permit.scene.encode(),subject=e.access.subject.to_database(),
            turn=e.home.id,phase=phase,home_attempt=e.home.attempt_no,attempt=e.permit.attempt.encode(),
            fence=e.permit.fence,epoch=e.permit.epoch,configuration=e.access.configuration,chain=snapshot['chain'],
            reservation=issued('reservation',[snapshot['chain'],'context:'+phase+':'+str(e.home.attempt_no)]),
            refs=refs,omission=omission,wire_digest=request.fingerprint,input_bytes=len(request.wire),
            policy='complete-recent-suffix-v1',output_limit=e.dispatcher.composition.policy.output_limit)
        profile=e.read_profile
        binding=context_entry(e.repo.read(e.permit.scene))
        require(binding is None or binding['profile']==profile,'Context call/entry profile mismatch')
        if profile is not None:
            value['policy']=PROFILE_POLICY
            import json
            require(json.loads(request.wire)['scene']['profile']==profile,'Unmeasured Context profile')
        if phase=='g1':
            from .context_search import page_for
            page=page_for(self.connection,e.search_request,e.search_wire)
            value['recall']=dict(contract='context-recall-input-v1',request=e.search_request['id'],
                event=page['id'],wire_digest=page['body']['wire_digest'],home_refs=e.search_refs)
        old=self.call(value['scene'],phase,e.home.attempt_no)
        if old is not None:
            require(old==value and self.profile(value['scene'],phase,e.home.attempt_no)==profile,
                    'Context call/profile changed after binding')
        else:
            self.connection.execute('INSERT INTO mind_context_calls VALUES(?,?,?,?,?,?,?)',
                (value['scene'],phase,e.home.attempt_no,value['subject'],canonical(value),digest(value),
                 canonical(profile) if profile is not None else None))
        return value

    def accept_reply(self,e,phases):
        from ..db.reply_acceptance import read_completion, digest as home_digest
        require(self.connection.in_transaction,'Context reply acceptance transaction required')
        accepted,_=read_completion(self.connection,e.home.id)
        value=dict(contract='context-use-v1',scene=e.permit.scene.encode(),subject=e.access.subject.to_database(),
                   turn=e.home.id,acceptance=home_digest(accepted),phases=phases)
        self.connection.execute('INSERT INTO mind_context_uses VALUES(?,?,?,?)',
            (value['scene'],value['subject'],canonical(value),digest(value)))
        if e.read_profile is not None:
            from .recent_disclosure import DisclosureRepository
            _, rows=read_completion(self.connection,e.home.id)
            for row in rows:
                DisclosureRepository(self.connection).cover(row['id'],value['subject'])
        return self.use(value['scene'])
