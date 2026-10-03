"""Historical C1 readback. Does not revive a proof, Scene, grant or permit."""
import json

from .context_checks import PROFILE, MAX_FRAMES, proof_row, load_call, descriptor
from .context_repository import ContextRepository
from .dependency import pin_value
from .identity import SubjectIdentityRepository
from .scene import canonical, digest, require, SceneId
from .scene_repository import SceneRepository
from .source_lineage_storage import evidence_read_snapshot
from .context_history import audit_call


class ContextCheckAudit:
    def __init__(self,c): self.connection=c

    def check(self,row,subject):
        c=self.connection; p=proof_row(row)
        require(p['id']==digest(dict(p,id='')) and p['subject']==subject.to_database()
                and p['barrier']['subject']==p['subject'] and p['barrier']['profile']==PROFILE,
                'Invalid C1 issuance identity/coverage')
        inputs,call_digest=load_call(c,subject,p['producer'])
        require(call_digest==p['call_digest'],'C1 producing call changed')
        expected=[]; heights=[]
        for i,item in enumerate(inputs):
            source=(dict(kind='home',ref=item) if p['producer']['kind']=='context'
                    else dict(kind='evidence',pin=pin_value(item.pin),role=item.role.value))
            child_id=p['inputs'][i]['child'] if i<len(p['inputs']) else None
            if p['producer']['kind']=='context' and item['role']=='silas':
                child=c.execute('SELECT * FROM mind_context_checks WHERE id=?',(child_id,)).fetchone()
                require(child is not None,'Missing C1 child proof')
                child=proof_row(child)
                require(child['producer']==descriptor(item,subject) and child['scope']==p['scope']
                        and child['subject']==p['subject'] and child['checked']<=p['checked']
                        and (child['until'] is None or p['until'] is not None and p['until']<=child['until']),
                        'Foreign/mixed/time-invalid C1 child')
                heights.append(child['height'])
            else:
                require(child_id is None,'Invented C1 child')
                heights.append(0)
            expected.append(dict(source=source,child=child_id))
        require(expected==p['inputs'] and p['height']==1+max(heights,default=0),'Incomplete C1 capture/height')
        edges=c.execute('SELECT ordinal,source_json,child_id FROM mind_context_check_edges WHERE check_id=? ORDER BY ordinal',
                        (p['id'],)).fetchall()
        require([tuple(r) for r in edges]==[(i,canonical(v['source']),v['child']) for i,v in enumerate(expected)],
                'Missing C1 direct edges')
        return p

    def progress(self,row,subject):
        require(type(row['data_json']) is str and len(row['data_json'].encode())<=131072,'Oversized C1 progress')
        v=json.loads(row['data_json'])
        require(type(v) is dict and set(v)=={'contract','id','sequence','subject','scene','attempt','fence',
                    'barrier','roots','root','frontier','status','reason'}
                and set(v['barrier'])=={'profile','home','mind','runtime','subject','configuration'}
                and canonical(v)==row['data_json'] and digest(v)==row['digest'] and v['contract']=='c1-recheck-v1'
                and v['id']==row['id'] and v['sequence']==row['sequence'] and v['subject']==row['subject_id']==subject.to_database()
                and v['barrier']['profile']==PROFILE and v['barrier']['subject']==v['subject']
                and v['status'] in ('pending','denied','done') and type(v['root']) is int
                and type(v['roots']) is list and type(v['frontier']) is list
                and 0<=v['root']<=len(v['roots'])<=32
                and len(v['frontier'])<=MAX_FRAMES,'Corrupt C1 progress')
        import uuid
        state=SceneRepository(self.connection).read(SceneId(uuid.UUID(v['scene'])))
        require(state is not None and state['subject']==v['subject'] and state['capability']=='controlled-context-v1'
                and state['configuration']==v['barrier']['configuration'] and type(v['fence']) is int
                and 1<=v['fence']<=state['fence'],
                'Foreign C1 progress owner')
        require(self.connection.execute("SELECT 1 FROM mind_scene_events WHERE scene_id=? "
            "AND json_extract(state_json,'$.attempt')=? AND json_extract(state_json,'$.fence')=? "
            "AND json_extract(state_json,'$.status')='running' LIMIT 1",
            (v['scene'],v['attempt'],v['fence'])).fetchone() is not None,'Unissued C1 progress attempt')
        require(all(type(v['barrier'][k]) is int and v['barrier'][k]>=0 for k in ('home','mind')),
                'Invalid C1 history watermarks')
        for desc in v['roots']: load_call(self.connection,subject,desc)
        seen=set()
        for desc,index in v['frontier']:
            require(type(index) is int and 0<=index<=32 and digest(desc) not in seen,'Cyclic C1 frontier')
            seen.add(digest(desc)); load_call(self.connection,subject,desc)
        if v['status']=='done':
            require(v['root']==len(v['roots']) and not v['frontier'],'Incomplete C1 done cursor')
            for desc in v['roots']:
                proofs=self.connection.execute('SELECT * FROM mind_context_checks WHERE scope=? AND node=?',
                    (digest(v['barrier']),digest(desc)))
                found=False
                for proof in proofs:
                    checked=self.check(proof,subject)
                    require(checked['producer']==desc,'Changed completed C1 root')
                    found=True
                require(found,'Completed C1 job has no exact historical root proof')
        return v

    @evidence_read_snapshot
    def audit_recovery_state(self):
        c=self.connection; subject=SubjectIdentityRepository(c).resolve_silas().id
        for table in ('home_history_revision','mind_context_revision'):
            rows=c.execute('SELECT * FROM '+table).fetchall()
            require(len(rows)==1 and rows[0]['singleton']==1 and type(rows[0]['revision']) is int
                    and rows[0]['revision']>=0,'Missing/invalid C1 revision')
        require(c.execute('SELECT coverage FROM mind_context_revision').fetchone()[0]==PROFILE,'Unknown C1 coverage')
        repo=ContextRepository(c); counts=[0,0,0,0,0]
        for row in c.execute('SELECT scene_id,phase,attempt FROM mind_context_calls ORDER BY scene_id,phase,attempt'):
            call=audit_call(c,*tuple(row))
            require(call is not None and call['phase'] in ('g0','g1'),'Uninstalled Context recovery phase')
            counts[0]+=1
        for row in c.execute('SELECT scene_id FROM mind_context_uses ORDER BY scene_id'):
            require(repo.use(row[0]) is not None,'Missing Context use'); counts[1]+=1
        # Local row bounds apply, not a total-history limit. Historical pins
        # need not be currently eligible, and old runtime cohorts stay historical.
        for row in c.execute('SELECT * FROM mind_context_checks ORDER BY id'):
            p=self.check(row,subject); counts[2]+=1; counts[3]+=len(p['inputs'])
        require(counts[3]==c.execute('SELECT COUNT(*) FROM mind_context_check_edges').fetchone()[0],'Unowned C1 edge')
        last=None; sequence=0; previous=None
        for row in c.execute('SELECT * FROM mind_context_rechecks ORDER BY id,sequence'):
            if row['id']!=last: last=row['id']; sequence=0; previous=None
            sequence+=1
            require(sequence==row['sequence'],'Missing C1 progress page')
            value=self.progress(row,subject)
            if previous is not None:
                require(previous['status']=='pending' and previous['root']<=value['root']
                    and all(previous[k]==value[k] for k in
                        ('contract','id','subject','scene','attempt','fence','barrier','roots')),
                    'Changed C1 job or continuation after terminal state')
            previous=value; counts[4]+=1
        return tuple(counts)
