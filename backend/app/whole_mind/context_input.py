"""Named recent conversation reads. No imports, search, summary or new facts.

References are frozen once, not renewed by querying latest on retry. The reader
keeps actual influence references even when a later stage displays less text.
"""
import json
import time
from dataclasses import dataclass

from ..db.connection import immediate_transaction
from ..db.reply_acceptance import read_completion, digest as home_digest
from .dependency import MAX_INPUTS, GateLimits, InputManifest, decode_pin, pin_value
from .raw_evidence import HomeTurnSubmitMoriMessageSourceRef, RawEvidenceId
from .raw_evidence_repository import RawEvidenceRepository
from .source_lineage import EvidenceVersionPin, EvidenceUse, EvidenceUsePurpose
from .scene import canonical, digest, require, scene_id

MAX_HEADERS = 128
MAX_READ_BYTES = 1048576


@dataclass(frozen=True)
class RecentGrant:
    subject: str
    scene: str
    attempt: str
    fence: int
    session: str
    turn: str
    issued: int
    expires: int
    upper: tuple
    configuration: str
    chain: str


def model_message(row):
    return dict(id=row['id'],version=row['version'],role=row['role'],type=row['type'],content=row['content'],
                metadata=json.loads(row['metadata_json']),at=row['created_at_ms'],turn=row['turn_id'])


class ContextReadLimit(ValueError):
    pass


class SourceCheck:
    """One accumulated bound, with cycle detection/dedup; not a spending ledger.

Producing calls are direct references, not a materialized transitive closure.
No persisted allowed bit can replace this last accepting-transaction check.
"""
    def __init__(self, connection, subject, *, now=None):
        self.connection, self.subject = connection, subject
        # Internal trusted composition clock, sampled anew for each traversal.
        self.now = time.time_ns() // 1000000 if now is None else now
        EvidenceUse(EvidenceUsePurpose.SEMANTIC_CONTENT, self.now)
        self.limits = GateLimits()
        self.seen = {}; self.stack = set()
        self.evidence_seen = {}
        self.graph_depth = self.evidence_reads = 0
        self.nodes = self.edges = self.work = self.bytes = self.depth = 0

    def _spend(self, depth):
        self.edges += 1; self.depth = max(self.depth, depth)
        if depth > self.limits.depth:
            raise ContextReadLimit('context_depth_limit')
        if self.edges > self.limits.edges:
            raise ContextReadLimit('context_edge_limit')

    def progress(self):
        self.work += 1
        return int(self.work > self.limits.work)

    def value(self):
        return dict(nodes=self.nodes,edges=self.edges,depth=self.depth,work=self.work,bytes=self.bytes,
                    graph_depth=self.graph_depth,evidence_reads=self.evidence_reads)

    def _begin(self, key, depth):
        self._spend(depth)
        require(key not in self.stack, 'Cyclic Context input')
        if key in self.seen:
            height, value = self.seen[key]
            self.graph_depth = max(self.graph_depth, depth+height)
            if depth+height > self.limits.depth:
                raise ContextReadLimit('context_depth_limit')
            return value, height
        self.nodes += 1
        if self.nodes > self.limits.nodes:
            raise ContextReadLimit('context_node_limit')
        self.stack.add(key)
        return None

    def _finish(self, key, depth, value, height):
        self.graph_depth = max(self.graph_depth, depth+height)
        self.stack.remove(key)
        self.seen[key] = height,value
        return value,height

    def _evidence(self, pin, purpose):
        require(type(pin) is EvidenceVersionPin, 'Producing input reader not installed')
        key = (pin, purpose)
        if key not in self.evidence_seen:
            repo = RawEvidenceRepository(self.connection)
            record = repo.get_by_id(pin.evidence_id)
            require(record.subject_id==self.subject, 'Foreign Evidence Subject')
            self.evidence_reads += 1
            decision = repo.check_current_use(pin.evidence_id, EvidenceUse(purpose,self.now))
            require(decision.allowed and EvidenceVersionPin.of(decision.record)==pin,
                    'Context Evidence restricted')
            self.evidence_seen[key] = decision.record
        return self.evidence_seen[key]

    def check_input(self, item, depth):
        # A manifest edge retains its exact typed version and its own use role.
        # It has no invented Home-message/body edge. Both node kinds share the
        # same traversal limits; permission memoization is role-specific.
        key = ('manifest-input', canonical(pin_value(item.pin)), item.role)
        cached = self._begin(key,depth)
        if cached is not None:
            return cached
        record = self._evidence(item.pin,item.role)
        return self._finish(key,depth,record,0)

    def check(self, ref, depth=1):
        # Capture time is audit provenance, not a new canonical source version.
        # Re-reading the same exact input in another round must deduplicate.
        key = canonical({k:v for k,v in ref.items() if k!='captured_at'})
        cached = self._begin(key,depth)
        if cached is not None:
            return cached
        c = self.connection
        header = c.execute('SELECT session_id,turn_id,role,type,version,status,deleted_at_ms,recalled_at_ms '
                           'FROM messages WHERE id=?', (ref['id'],)).fetchone()
        require(header is not None and header['session_id']==ref['session'] and header['turn_id']==ref['turn']
                and header['role']==ref['role'] and header['version']==ref['version']
                and header['type'] in ('text','link') and header['status']=='sent'
                and header['deleted_at_ms'] is None and header['recalled_at_ms'] is None,
                'Context exact source is unavailable')
        height = 0
        if ref['role']=='mori':
            pin = decode_pin(ref['evidence'])
            require(type(pin) is EvidenceVersionPin and pin.source_ref.to_database()==ref['id'], 'Foreign source pin')
            # Validate the exact binding before a current-use synchronization
            # can write. A previously seen permission cannot authorize a turn.
            record = RawEvidenceRepository(c).get_by_id(pin.evidence_id)
            require(record.subject_id==self.subject and record.source_turn_id==ref['turn'], 'Foreign Evidence Subject')
            self._evidence(pin,EvidenceUsePurpose.SEMANTIC_CONTENT)
        else:
            require(ref['role']=='silas', 'Unapproved recent source class')
            acceptance, _ = read_completion(c, ref['turn'])
            require(home_digest(acceptance)==ref['acceptance'],'Changed Home acceptance')
            producer = ref['producer']
            if producer is not None:
                from .context_repository import ContextRepository
                repo = ContextRepository(c)
                use = repo.use(producer['scene'])
                require(use is not None and digest(use)==producer['digest'], 'Missing producing Context use')
                children = []
                for phase,attempt in use['phases']:
                    call = repo.call(producer['scene'],phase,attempt)
                    require(call is not None and call['subject']==self.subject.to_database(), 'Missing producing call')
                    children.extend(call['refs'])
                height = 1+max((self.check(child,depth+1)[1] for child in children),default=0)
            else:
                # First-version recent reading only accepts known producing
                # Scene histories; legacy unknown input is a visible gap.
                from .reply_source import _producer
                known = _producer(c,self.subject,acceptance)
                require(known['status']=='complete','Unknown reply producing input')
                manifest = InputManifest.decode(known['manifest'])
                # This early path supports exact Mori-input producing Scenes.
                # Other owner kinds fail closed until their installed readers
                # are composed, never treated as independent text.
                height = 1+max((self.check_input(item,depth+1)[1] for item in manifest.inputs),default=0)
        row = c.execute('SELECT * FROM messages WHERE id=?',(ref['id'],)).fetchone()
        value = model_message(row)
        raw = canonical(value).encode(); self.bytes += len(raw)
        if self.bytes > MAX_READ_BYTES:
            raise ContextReadLimit('context_byte_limit')
        require(digest(value)==ref['digest'],'Context body/version changed')
        return self._finish(key,depth,value,height)


class RecentReader:
    def __init__(self, execution):
        self.e = execution
        e = execution
        require(e.home is not None and e.authority() and e.composition.context.permits(e,'read'), 'Recent issuer refused')
        snapshot = e.repo.snapshot(e.permit.scene)
        now = e.composition.clock()
        upper=max((m['created_at_ms'],m['id']) for m in snapshot['messages'])
        self.grant=RecentGrant(e.access.subject.to_database(),e.permit.scene.encode(),e.permit.attempt.encode(),
            e.permit.fence,e.home.session_id,e.home.id,now,now+300000,upper,e.access.configuration,snapshot['chain'])
        if getattr(e.composition.context, 'recent_disclosure', False) is True:
            from .recent_disclosure import DisclosureService
            self.check_service=DisclosureService(self)
            self.check_service.maintain()
        else:
            from .context_checks import CheckService
            self.check_service=CheckService(self)

    def authority(self):
        e,g=self.e,self.grant
        require(e.authority() and e.composition.context.permits(e,'read') and g.subject==e.access.subject.to_database()
                and g.scene==e.permit.scene.encode() and g.attempt==e.permit.attempt.encode()
                and g.fence==e.permit.fence and g.issued<=e.composition.clock()<g.expires,'Recent grant expired/revoked')

    def reference(self, row, *, synchronized=None):
        self.authority()
        e,g=self.e,self.grant
        if getattr(e.composition.context, 'recent_disclosure', False) is True:
            with immediate_transaction(e.connection):
                self.check_service.header(row,synchronized=synchronized)
        require(row['session_id']==g.session and (row['created_at_ms'],row['id'])<=g.upper
                and row['role'] in ('mori','silas') and row['type'] in ('text','link')
                and row['status']=='sent' and row['deleted_at_ms'] is None and row['recalled_at_ms'] is None,
                'Outside recent grant')
        ref=dict(id=row['id'],version=row['version'],session=g.session,turn=row['turn_id'],role=row['role'],
                 captured_at=g.issued)
        if row['role']=='mori':
            record=RawEvidenceRepository(e.connection).get_by_source(e.access.subject,
                HomeTurnSubmitMoriMessageSourceRef.from_database(row['id']))
            require(record.source_turn_id==row['turn_id'],'Foreign accepted input')
            ref['evidence']=pin_value(EvidenceVersionPin.of(record))
        else:
            acceptance,_=read_completion(e.connection,row['turn_id'])
            ref['acceptance']=home_digest(acceptance)
            from .context_repository import ContextRepository
            scene=scene_id(e.access.subject,'chat',row['turn_id']).encode()
            use=ContextRepository(e.connection).use(scene)
            ref['producer']=dict(scene=scene,digest=digest(use)) if use else None
        # Body is only fetched after the scope/header/accepted-source checks.
        value=model_message(e.connection.execute('SELECT * FROM messages WHERE id=?',(row['id'],)).fetchone())
        ref['digest']=digest(value)
        return ref,value

    def capture(self, fits):
        if getattr(self.e.composition.context,'recent_disclosure',False) is not True:
            return self._capture(fits)
        # One bounded header/complete-unit capture; <=32 selected inputs. No model
        # or network work. Current authority/time is still checked per source;
        # only unchanged synchronization enumeration is shared within the lock.
        error=None
        with immediate_transaction(self.e.connection):
            try:
                value=self._capture(fits,synchronized=[None])
            except (ValueError,RuntimeError) as failure:
                error=failure
        if error is not None:
            raise error  # ordinary refusal must not roll back owner restrictions
        return value

    def _capture(self, fits, *, synchronized=None):
        self.authority()
        e,g=self.e,self.grant
        fields='id,session_id,turn_id,role,type,version,status,deleted_at_ms,recalled_at_ms,created_at_ms'
        current_ids=[m['id'] for m in e.repo.snapshot(e.permit.scene)['messages']]
        current=[self.reference(e.connection.execute('SELECT '+fields+' FROM messages WHERE id=?',(i,)).fetchone(),
                                synchronized=synchronized)
                 for i in current_ids]
        require(fits([v for _,v in current]),'Current input exceeds final request capacity')
        rows=e.connection.execute('SELECT '+fields+' FROM messages WHERE session_id=? AND '
            '(created_at_ms<? OR (created_at_ms=? AND id<=?)) ORDER BY created_at_ms DESC,id DESC LIMIT ?',
            (g.session,g.upper[0],g.upper[0],g.upper[1],MAX_HEADERS+1)).fetchall()
        rows=[r for r in rows if r['id'] not in current_ids]
        units=[]; seen=set(); omission=None
        for row in rows[:MAX_HEADERS]:
            if row['turn_id'] in seen: continue
            seen.add(row['turn_id'])
            batch=e.connection.execute('SELECT '+fields+' FROM messages WHERE turn_id=? '
                'ORDER BY created_at_ms,id LIMIT 25',(row['turn_id'],)).fetchall()
            if not batch or len(batch)>24 or any((r['created_at_ms'],r['id'])>g.upper for r in batch):
                omission='recent_boundary_incomplete'; break
            try:
                unit=[self.reference(r,synchronized=synchronized) for r in batch]
            except (ValueError,RuntimeError):
                omission='recent_source_gap'; break
            trial=sorted(current+[item for group in units+[unit] for item in group],key=lambda p:(p[1]['at'],p[1]['id']))
            if len(trial)>MAX_INPUTS or not fits([v for _,v in trial]):
                omission='recent_capacity_boundary'; break
            units.append(unit)
        if len(rows)>MAX_HEADERS and omission is None: omission='recent_scan_boundary'
        selected=sorted(current+[item for group in units for item in group],key=lambda p:(p[1]['at'],p[1]['id']))
        return [r for r,_ in selected],[v for _,v in selected],omission

    def prepare(self, refs):
        return self.check_service.prepare(refs)

    def validate(self, refs):
        return self.check_service.validate(refs)

    def validate_recursive(self, refs):
        # Original T1/T2 checker remains an explicit bounded reference path.
        self.authority()
        e=self.e
        require(e.connection.in_transaction,'Final source check requires accepting transaction')
        check=SourceCheck(e.connection,e.access.subject,now=e.composition.clock())
        require(1<=len(refs)<=MAX_INPUTS,'Unbounded actual Context inputs')
        e.connection.set_progress_handler(check.progress,100)
        try:
            values=[check.check(r)[0] for r in refs]
            return values,check.value()
        finally:
            e.read_stats=check.value()
            e.connection.set_progress_handler(None,0)
