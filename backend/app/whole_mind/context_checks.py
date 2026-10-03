"""Controlled C1 only: bounded postorder validation, never a read/dispatch grant.

All objects here are app-owned. Public request JSON cannot construct a service.
The old recursive SourceCheck and GateLimits remain unchanged. Proofs retain
actual graph height; a completed child is an explicitly versioned premise.
"""
import json
import sqlite3
import tempfile
import threading
import time
import uuid
from functools import lru_cache
from pathlib import Path

from ..db.connection import immediate_transaction, connect_existing_database
from ..db.reply_acceptance import read_completion, digest as home_digest
from .context_input import SourceCheck, model_message
from .context_repository import ContextRepository
from .dependency import InputManifest, pin_value
from .identity import SubjectIdentityRepository
from .scene import canonical, digest, require, scene_id
from .scene_repository import SceneRepository
from .source_lineage import EvidenceUsePurpose

PROFILE = 'c1-g0-evidence-v1'
MAX_FRAMES = 256
MAX_STEPS = 2048
MAX_STEP_BYTES = 1048576
MAX_SERVICE_SECONDS = 30


@lru_cache(maxsize=1)
def reference_schema():
    # Once per runtime. Only canonical migrations and a disposable empty file;
    # not a source of grants, and not a private Home database.
    from ..db.migrator import initialize_database
    with tempfile.TemporaryDirectory(prefix='c1-schema-') as temp:
        path = Path(temp) / 'empty.sqlite3'
        initialize_database(path)
        c = connect_existing_database(path, read_only=True)
        try:
            return tuple(tuple(r) for r in c.execute(
                "SELECT type,name,tbl_name,sql FROM sqlite_schema WHERE name NOT GLOB 'sqlite_*' ORDER BY name"))
        finally:
            c.close()


class CheckRuntime:
    def __init__(self):
        self.incarnation = str(uuid.uuid4())
        self.last_time = None
        self.schema = None
        self.lock = threading.Lock()

    def scope(self, c, subject, configuration, now):
        require(c.in_transaction, 'C1 requires accepting transaction')
        with self.lock:
            if self.last_time is not None and now < self.last_time:
                self.incarnation = str(uuid.uuid4())
                self.last_time = now
                raise ValueError('C1 clock discontinuity; old proofs invalidated')
            self.last_time = now
            schema = c.execute('PRAGMA schema_version').fetchone()[0]
            if self.schema is None:
                actual = tuple(tuple(r) for r in c.execute(
                    "SELECT type,name,tbl_name,sql FROM sqlite_schema WHERE name NOT GLOB 'sqlite_*' ORDER BY name"))
                require(actual == reference_schema(), 'C1 schema coverage mismatch')
                self.schema = schema
            require(self.schema == schema, 'C1 schema changed; reattestation required')
            require(c.execute('PRAGMA foreign_keys').fetchone()[0] == 1, 'C1 foreign keys disabled')
            home = c.execute('SELECT revision FROM home_history_revision WHERE singleton=1').fetchone()
            mind = c.execute('SELECT revision,coverage FROM mind_context_revision WHERE singleton=1').fetchone()
            require(home is not None and mind is not None and mind[1] == PROFILE, 'Missing C1 barrier/reader')
            require(SubjectIdentityRepository(c).resolve_silas().id == subject, 'Foreign C1 Subject')
            return dict(profile=PROFILE,home=home[0],mind=mind[0],runtime=self.incarnation,
                        subject=subject.to_database(),configuration=configuration)


class Meter:
    """Counts every result fetched by the nested owner readers on this wrapper."""
    def __init__(self, c):
        self.c=c; self.bytes=0; self.sql=0; self.vm=0; self.rows=0

    def __getattr__(self, name):
        return getattr(self.c,name)

    def execute(self, *args):
        self.sql += 1
        return MeterCursor(self.c.execute(*args), self)

    def progress(self):
        self.vm += 100
        return int(self.vm > 409600)

    def row(self, row):
        if row is not None:
            self.rows += 1
            self.bytes += sum(len(v.encode('utf-8')) if isinstance(v,str) else len(v) if isinstance(v,bytes) else 8
                              for v in row)
            require(self.bytes <= MAX_STEP_BYTES, 'C1 step byte limit')
        return row


class MeterCursor:
    def __init__(self, cursor, meter): self.cursor,self.meter=cursor,meter
    def __getattr__(self, name): return getattr(self.cursor,name)
    def fetchone(self): return self.meter.row(self.cursor.fetchone())
    def fetchall(self): return list(self)
    def fetchmany(self, size=None):
        result=[]
        for _ in range(self.cursor.arraysize if size is None else size):
            row=self.fetchone()
            if row is None: break
            result.append(row)
        return result
    def __iter__(self): return (self.meter.row(r) for r in self.cursor)


def descriptor(ref, subject):
    require(ref['role']=='silas', 'C1 producer needs accepted reply')
    producer=ref['producer']
    return dict(scene=producer['scene'] if producer else scene_id(subject,'chat',ref['turn']).encode(),
                turn=ref['turn'],use=producer['digest'] if producer else None,
                acceptance=ref['acceptance'],kind='context' if producer else 'provider')


def load_call(c, subject, desc):
    acceptance,_=read_completion(c,desc['turn'])
    require(home_digest(acceptance)==desc['acceptance'], 'Changed C1 producing acceptance')
    if desc['kind']=='context':
        repo=ContextRepository(c)
        use=repo.use(desc['scene'])
        require(use is not None and digest(use)==desc['use'] and use['subject']==subject.to_database()
                and len(use['phases'])==1 and use['phases'][0][0]=='g0','C1 accepts only G0 producing use')
        phase,attempt=use['phases'][0]
        call=repo.call(desc['scene'],phase,attempt)
        require(call['subject']==subject.to_database() and call['turn']==desc['turn'], 'Foreign C1 call')
        return call['refs'], digest(call)
    require(desc['kind']=='provider' and desc['use'] is None,'Unknown C1 profile')
    state=SceneRepository(c).read(scene_id(subject,'chat',desc['turn']))
    require(state is not None and state['capability']=='controlled-provider-v1','C1 legacy profile not installed')
    from .reply_source import _producer
    known=_producer(c,subject,acceptance)
    require(known['status']=='complete' and known['scene']==desc['scene'],'Missing C1 legacy manifest')
    manifest=InputManifest.decode(known['manifest'])
    return list(manifest.inputs),digest(known)


def proof_row(row):
    require(type(row['data_json']) is str and len(row['data_json'].encode())<=65536,'Oversized C1 proof')
    v=json.loads(row['data_json'])
    require(set(v)=={'contract','id','scope','node','subject','barrier','producer','call_digest','inputs','checked','until','height'}
            and set(v['barrier'])=={'profile','home','mind','runtime','subject','configuration'}
            and set(v['producer'])=={'scene','turn','use','acceptance','kind'}
            and v['id']==digest(dict(v,id=''))
            and canonical(v)==row['data_json'] and digest(v)==row['digest'] and v['contract']=='c1-check-v1'
            and v['id']==row['id'] and v['scope']==row['scope'] and v['node']==row['node']
            and v['subject']==row['subject_id'] and digest(v['barrier'])==v['scope']
            and digest(v['producer'])==v['node'] and 1<=len(v['inputs'])<=32
            and type(v['height']) is int and 1<=v['height']<=MAX_FRAMES
            and type(v['checked']) is int and v['checked']>=0
            and (v['until'] is None or type(v['until']) is int and v['until']>v['checked']), 'Corrupt C1 proof')
    return v


class ProofReader:
    def __init__(self, c, subject, barrier, now):
        self.c,self.subject,self.barrier,self.now=c,subject,barrier,now
        self.scope=digest(barrier); self.reads=0; self.memo={}

    def get(self, desc):
        node=digest(desc)
        if node in self.memo: return self.memo[node]
        rows=self.c.execute('SELECT * FROM mind_context_checks WHERE scope=? AND node=? '
                            "ORDER BY json_extract(data_json,'$.checked') DESC,id DESC LIMIT 1",
                            (self.scope,node)).fetchall()
        self.reads+=1
        valid=[]
        for row in rows:
            p=proof_row(row)
            require(p['producer']==desc and p['subject']==self.subject.to_database(),'Foreign C1 proof')
            if p['checked']<=self.now and (p['until'] is None or self.now<p['until']):
                edges=self.c.execute('SELECT ordinal,source_json,child_id FROM mind_context_check_edges WHERE check_id=? ORDER BY ordinal',
                                     (p['id'],)).fetchall()
                require([tuple(e) for e in edges]==[(i,canonical(v['source']),v['child']) for i,v in enumerate(p['inputs'])],
                        'Incomplete C1 direct capture')
                valid.append(p)
        result=max(valid,key=lambda p:p['checked']) if valid else None
        self.memo[node]=result
        return result


class ComposedSourceCheck(SourceCheck):
    """Only an installed C1 proof cuts recursion. The default checker is intact."""
    def __init__(self,c,subject,proofs,*,now):
        super().__init__(c,subject,now=now)
        self.proofs=proofs; self.until=None

    def horizon(self, value):
        if value is not None: self.until=value if self.until is None else min(self.until,value)

    def _evidence(self,pin,purpose):
        record=super()._evidence(pin,purpose)
        for item in record.lineage_restrictions:
            scope=item.authorization.request.scope
            if scope.purpose is None or scope.purpose==purpose:
                for bound in (scope.from_ms,scope.until_ms):
                    if bound is not None and bound>self.now: self.horizon(bound)
        return record

    def check(self,ref,depth=1):
        if ref['role']=='mori': return super().check(ref,depth)
        require(ref['role']=='silas','Unknown C1 source')
        key=canonical({k:v for k,v in ref.items() if k!='captured_at'})
        self._spend(depth)
        require(depth==1,'C1 composition is not an expanded recursive subtree')
        if key in self.seen: return self.seen[key][1],self.seen[key][0]
        self.nodes+=1
        require(self.nodes<=self.limits.nodes,'C1 node limit')
        # Disclosure of the actual message is checked now, even for a proof hit.
        row=self.connection.execute('SELECT * FROM messages WHERE id=?',(ref['id'],)).fetchone()
        require(row is not None and row['session_id']==ref['session'] and row['turn_id']==ref['turn']
                and row['role']=='silas' and row['type'] in ('text','link') and row['version']==ref['version']
                and row['status']=='sent' and row['deleted_at_ms'] is None and row['recalled_at_ms'] is None,
                'Context exact source is unavailable')
        acceptance,_=read_completion(self.connection,ref['turn'])
        require(home_digest(acceptance)==ref['acceptance'],'Changed Home acceptance')
        proof=self.proofs.get(descriptor(ref,self.subject))
        require(proof is not None,'C1 recheck_pending')
        value=model_message(row)
        require(digest(value)==ref['digest'],'Changed Context body')
        self.bytes+=len(canonical(value).encode())
        require(self.bytes<=MAX_STEP_BYTES,'C1 body byte limit')
        height=proof['height']; self.horizon(proof['until'])
        self.graph_depth=max(self.graph_depth,depth+height)
        self.seen[key]=height,value
        return value,height


class CheckService:
    def __init__(self, reader):
        self.reader=reader; self.e=reader.e
        self.runtime=self.e.composition.context.checks
        self.metrics=[]

    def authority(self):
        self.reader.authority()
        require(self.e.composition.context.permits(self.e,'recheck'),'C1 recheck authority lost')

    def barrier(self,c,now):
        self.authority()
        return self.runtime.scope(c,self.e.access.subject,self.e.access.configuration,now)

    def prepare(self, refs):
        """Before dispatch, not inside a consuming/long transaction. Durable frontier.

        Discovery and completion are sliced; both have measured finite work.
        New requests may reuse completed same-epoch proofs but never an old grant.
        """
        c=self.e.connection
        require(not c.in_transaction,'C1 preparation cannot nest a long transaction')
        roots=[descriptor(r,self.e.access.subject) for r in refs if r['role']=='silas']
        job=str(uuid.uuid4()); stack=[]; root=0; barrier=None
        deadline=time.monotonic()+MAX_SERVICE_SECONDS
        for sequence in range(1,MAX_STEPS+1):
            require(time.monotonic()<deadline,'C1 bounded preparation deadline')
            denied=None; done=False; started=time.perf_counter()
            meter=Meter(c); nodes=edges=proof_reads=height=0
            with immediate_transaction(c):
                now=self.e.composition.clock()
                current=self.barrier(meter,now)
                if barrier is None: barrier=current
                require(current==barrier,'C1 barrier changed during recheck; no mixed progress')
                if sequence>1:
                    # Persisted cursor, not local RAM, is the next slice's index.
                    previous=meter.execute('SELECT * FROM mind_context_rechecks WHERE id=? AND sequence=?',
                                           (job,sequence-1)).fetchone()
                    require(previous is not None,'Missing C1 continuation')
                    state=json.loads(previous['data_json'])
                    require(digest(state)==previous['digest'] and canonical(state)==previous['data_json']
                            and state['barrier']==barrier and state['roots']==roots
                            and state['scene']==self.e.permit.scene.encode()
                            and state['attempt']==self.e.permit.attempt.encode()
                            and state['fence']==self.e.permit.fence and state['status']=='pending',
                            'Stale/corrupt C1 continuation')
                    root,stack=state['root'],state['frontier']
                proofs=ProofReader(meter,self.e.access.subject,barrier,now)
                # Traversal-local only: immutable producer readback is shared
                # across child discovery in this one transaction, never a grant.
                calls={}
                meter.set_progress_handler(meter.progress,100)
                try:
                    for _ in range(8):
                        if time.perf_counter()-started>0.1:
                            break  # yield the writer to the existing heartbeat
                        self.authority()
                        if not stack:
                            if root==len(roots): done=True; break
                            stack.append([roots[root],0]); root+=1
                        desc,index=stack[-1]
                        if proofs.get(desc) is not None:
                            stack.pop(); continue
                        key=digest(desc)
                        if key not in calls:
                            calls[key]=load_call(meter,self.e.access.subject,desc)
                        inputs,call_digest=calls[key]
                        children=[descriptor(r,self.e.access.subject) for r in inputs
                                  if desc['kind']=='context' and r['role']=='silas']
                        if index<len(children):
                            child=children[index]; stack[-1][1]+=1
                            require(all(f[0]!=child for f in stack),'Cyclic C1 producing call')
                            if proofs.get(child) is None:
                                require(len(stack)<MAX_FRAMES,'C1 frontier limit')
                                stack.append([child,0])
                            continue
                        check=ComposedSourceCheck(meter,self.e.access.subject,proofs,now=now)
                        captured=[]
                        for item in inputs:
                            if desc['kind']=='context':
                                check.check(item)
                                child=proofs.get(descriptor(item,self.e.access.subject)) if item['role']=='silas' else None
                                source=dict(kind='home',ref=item)
                            else:
                                check.check_input(item,1); child=None
                                source=dict(kind='evidence',pin=pin_value(item.pin),role=item.role.value)
                            captured.append(dict(source=source,child=child['id'] if child else None))
                        require(self.barrier(meter,now)==barrier,'C1 source synchronization invalidated proof')
                        value=dict(contract='c1-check-v1',id='',scope=digest(barrier),node=digest(desc),
                            subject=self.e.access.subject.to_database(),barrier=barrier,producer=desc,
                            call_digest=call_digest,inputs=captured,checked=now,until=check.until,
                            height=check.graph_depth)
                        value['id']=digest(value)
                        require(value['height']<=MAX_FRAMES,'C1 supported history height limit')
                        meter.execute('INSERT INTO mind_context_checks VALUES(?,?,?,?,?,?)',
                            (value['id'],value['scope'],value['node'],value['subject'],canonical(value),digest(value)))
                        for i,item in enumerate(captured):
                            meter.execute('INSERT INTO mind_context_check_edges VALUES(?,?,?,?)',
                                          (value['id'],i,canonical(item['source']),item['child']))
                        proofs.memo[value['node']]=value
                        nodes+=check.nodes; edges+=check.edges; height=max(height,check.graph_depth)
                        stack.pop()
                        if nodes>=32: break
                except (ValueError,RuntimeError) as error:
                    # Real restrictions accepted by leaf owners are not rolled back.
                    denied=str(error)
                finally:
                    meter.set_progress_handler(None,0)
                proof_reads=proofs.reads
                state=dict(contract='c1-recheck-v1',id=job,sequence=sequence,subject=self.e.access.subject.to_database(),
                    scene=self.e.permit.scene.encode(),attempt=self.e.permit.attempt.encode(),fence=self.e.permit.fence,
                    barrier=barrier,roots=roots,root=root,frontier=stack,status='denied' if denied else 'done' if done else 'pending',
                    reason=denied)
                require(len(canonical(state).encode())<=131072,'C1 progress byte limit')
                c.execute('INSERT INTO mind_context_rechecks VALUES(?,?,?,?,?)',
                          (job,sequence,state['subject'],canonical(state),digest(state)))
            self.metrics.append(dict(nodes=nodes,edges=edges,proof_reads=proof_reads,graph_depth=height,
                sql=meter.sql,vm=meter.vm,rows=meter.rows,bytes=meter.bytes,milliseconds=(time.perf_counter()-started)*1000))
            self.e.composition.phase_hook('context_recheck_step')
            if denied: raise ValueError(denied)
            if done: return
            time.sleep(0.001)  # no lease extension here; let its actual owner run
        raise ValueError('C1 bounded preparation steps exhausted')

    def validate(self,refs):
        self.authority(); c=self.e.connection
        require(c.in_transaction,'C1 final use must share accepting transaction')
        now=self.e.composition.clock(); meter=Meter(c)
        barrier=self.barrier(meter,now)
        proofs=ProofReader(meter,self.e.access.subject,barrier,now)
        check=ComposedSourceCheck(meter,self.e.access.subject,proofs,now=now)
        require(1<=len(refs)<=32,'C1 unbounded actual input')
        meter.set_progress_handler(meter.progress,100)
        try:
            result=[check.check(r)[0] for r in refs]
            require(self.barrier(meter,now)==barrier,'C1 barrier moved in accepting transaction')
            return result,dict(check.value(),proof_reads=proofs.reads,sql=meter.sql,vm=meter.vm,
                               owner_bytes=meter.bytes,owner_rows=meter.rows,recheck_steps=len(self.metrics))
        finally:
            meter.set_progress_handler(None,0)
            self.e.read_stats=dict(check.value(),proof_reads=proofs.reads,sql=meter.sql,vm=meter.vm,
                                  owner_bytes=meter.bytes,owner_rows=meter.rows,recheck_steps=len(self.metrics))
