"""Limited G0 disclosure owner composition; not factual revalidation or C1.

Canonical inputs remain in Context/Home. SQL derives complete edges and exact
bounded propagation pages. A self-described done/hash is never read authority.
"""
from dataclasses import dataclass, replace
from contextlib import contextmanager
from functools import lru_cache
import json
from pathlib import Path
import sqlite3
import tempfile
import time
import uuid

from ..db.connection import immediate_transaction, connect_existing_database
from ..db.migrator import initialize_database
from ..db.reply_acceptance import read_completion, digest as home_digest
from .context_repository import ContextRepository
from .context_input import model_message, MAX_READ_BYTES
from .identity import SubjectIdentityRepository, SubjectId
from .raw_evidence import HomeTurnSubmitMoriMessageSourceRef
from .raw_evidence_repository import RawEvidenceRepository
from .scene import digest, require
from .dependency import decode_pin, InputManifest
from .source_lineage import EvidenceVersionPin

PROFILE = 'recent-conversation-disclosure-v1'
MAX_PAGE = 64
MAX_MAINTENANCE_PAGES = 256
MAX_EVENTS = 128


@lru_cache(maxsize=1)
def schema_reference():
    with tempfile.TemporaryDirectory(prefix='recent-schema-') as temporary:
        path = Path(temporary) / 'empty.sqlite3'
        initialize_database(path)
        c = connect_existing_database(path, read_only=True)
        try:
            return tuple(tuple(r) for r in c.execute(
                "SELECT type,name,tbl_name,sql FROM sqlite_schema WHERE name NOT GLOB 'sqlite_*' ORDER BY name"))
        finally:
            c.close()


@dataclass(frozen=True)
class DisclosureChange:
    operation: str
    subject: str
    source: str
    starts: int
    ends: int | None = None


def install_owner_verifier(connection, repository):
    """Internal trusted composition, not a request or persisted callback name."""
    connection.create_function('recent_owner_verify', 5, repository._verify_insert)


class DisclosureRepository:
    def __init__(self, connection, authorize=None):
        self.c = connection
        self.authorize = authorize
        self._read_depth = 0
        self._reads = {}
        self._read_changes = connection.total_changes
        # Trusted application code installs a read-only, same-connection verifier.
        # No data/request boolean is accepted. Missing/raising callbacks abort SQL.
        # This does not defend against an attacker controlling connection code.
        install_owner_verifier(self.c, self)

    @contextmanager
    def input_reads(self):
        """Immutable owner preimages within one explicit checking transaction.

        Never memoizes disclosure/authority/time decisions or crosses a scope.
        Any same-connection mutation invalidates reads, including quarantine.
        """
        require(self.c.in_transaction, 'Owner read scope needs transaction')
        if self._read_depth == 0:
            self._reads.clear()
        self._read_depth += 1
        try:
            yield
        finally:
            self._read_depth -= 1
            if self._read_depth == 0:
                self._reads.clear()

    def _read_once(self, key, read):
        if not self._read_depth:
            return read()
        require(self.c.in_transaction, 'Owner read scope lost transaction')
        if self._read_changes != self.c.total_changes:
            self._reads.clear()
        self._read_changes = self.c.total_changes
        if key in self._reads:
            value = self._reads.pop(key)
            self._reads[key] = value  # least recently used within each class
            return value
        before = self.c.total_changes
        value = read()
        # A nested callback may itself admit values or observe a write. Its
        # updated _read_changes must not hide a mutation from this parent.
        if before != self.c.total_changes:
            self._reads.clear()
            return value
        if len(self._reads) >= 128:
            def expensive(item):
                return isinstance(item, tuple) and item[0] in ('producer', 'historical-wire')
            victim = next((item for item in self._reads if not expensive(item)), None)
            if victim is None:
                if not expensive(key):
                    return value  # auxiliary miss still performed a real read
                victim = next(iter(self._reads))
            del self._reads[victim]  # one capacity eviction, never invalidation
        self._reads[key] = value
        return value

    def restrict(self, change):
        require(type(change) is DisclosureChange and callable(self.authorize), 'Named source authority required')
        uuid.UUID(change.operation)
        require(type(change.starts) is int and change.starts >= 0 and
                (change.ends is None or type(change.ends) is int and change.ends > change.starts), 'Invalid interval')
        with immediate_transaction(self.c):
            require(self.authorize(self.c, change) is True, 'Source change refused before writes')
            require(SubjectIdentityRepository(self.c).resolve_silas().id.to_database() == change.subject,
                    'Foreign disclosure Subject')
            source = self.c.execute('SELECT id FROM messages WHERE id=?', (change.source,)).fetchone()
            require(source is not None, 'Unknown disclosure source')
            return self._event('controlled', change.operation, change.subject, change.source, change.starts, change.ends)

    def _event(self, origin, key, subject, source, starts=0, ends=None):
        require(self.c.in_transaction, 'Source acceptance transaction required')
        identity = origin + ':' + key
        old = self.c.execute('SELECT * FROM mind_recent_restrictions WHERE id=?', (identity,)).fetchone()
        if old is not None:
            require((old['subject_id'], old['source'], old['starts'], old['ends']) ==
                    (subject, source, starts, ends), 'Changed disclosure operation replay')
            return identity
        boundary = self.c.execute('SELECT coalesce(max(rowid),0) FROM messages').fetchone()[0]
        self.c.execute('INSERT INTO mind_recent_restrictions VALUES(?,?,?,?,?,?,?,?)',
                       (identity, subject, source, origin, key, starts, ends, boundary))
        return identity

    def _owner_inputs(self, target, subject):
        return self._read_once(('producer',target,subject),lambda:self._read_owner_inputs(target,subject))

    def completion(self, turn):
        return self._read_once(('completion',turn),lambda:read_completion(self.c,turn))

    def message(self, identity):
        # Keep the finite memo for decoded multi-owner preimages. Filling it
        # with cheap message rows evicts the expensive producers/evidence and
        # increases repeated body reads; do not solve that by raising its bound.
        return self.c.execute('SELECT * FROM messages WHERE id=?',(identity,)).fetchone()

    def _read_owner_inputs(self, target, subject):
        require(self.c.in_transaction, 'Coverage needs accepting transaction')
        require(SubjectIdentityRepository(self.c).resolve_silas().id.to_database()==subject,'Foreign coverage Subject')
        target_row=self.message(target)
        require(target_row is not None and target_row['role']=='silas','Missing accepted target')
        acceptance,batch=self.completion(target_row['turn_id'])
        require(target in {r['id'] for r in batch},'Target outside acceptance')
        expected = self.c.execute('SELECT * FROM mind_recent_expected_edges WHERE target=? ORDER BY ordinal LIMIT 33',
                                  (target,)).fetchall()
        require(1 <= len(expected) <= 32 and all(r['subject_id'] == subject for r in expected),
                'Missing or foreign actual input coverage')
        repo = ContextRepository(self.c)
        use = repo.use(expected[0]['scene_id'])
        if use is not None:
            require(use['phases'][0][0]=='g0' and (len(use['phases'])==1 or
                    len(use['phases'])==2 and use['phases'][1][0]=='g1'), 'Unsupported producer')
            from .context_history import audit_call
            scene=expected[0]['scene_id']
            phase,attempt=use['phases'][0]
            call=self._read_once(('historical-wire',scene,phase,attempt),
                                lambda:audit_call(self.c,scene,phase,attempt,evidence_reader=self._historical_evidence))
            inputs = list(call['refs'])
            if len(use['phases'])==2:
                from .context_search import historical_input_refs
                phase,attempt=use['phases'][1]
                last=self._read_once(('historical-wire',scene,phase,attempt),
                                    lambda:audit_call(self.c,scene,phase,attempt,evidence_reader=self._historical_evidence))
                require(last['refs']==call['refs'],'G1 lost G0 influence')
                inputs+=historical_input_refs(self.c,last,SubjectId.from_database(subject))
            require(call['turn']==target_row['turn_id'] and use['turn']==target_row['turn_id'], 'Foreign producer turn')
        else:
            from .reply_source import _producer
            turn = self.c.execute('SELECT turn_id FROM messages WHERE id=?', (target,)).fetchone()
            require(turn is not None, 'Missing legacy reply')
            acceptance, _ = self.completion(turn[0])
            producer = _producer(self.c, SubjectId.from_database(subject), acceptance)
            require(producer['status'] == 'complete', 'Unknown producing input')
            inputs = json.loads(producer['manifest'])['inputs']
            InputManifest.decode(producer['manifest'])
            require(all(i['pin']['kind'] == 'evidence' for i in inputs), 'Uninstalled legacy input owner')
        require(len(inputs) == len(expected), 'Missing actual input')
        return expected,inputs,use

    def _checked_values(self, target, subject):
        expected,inputs,use=self._owner_inputs(target,subject)
        for ordinal,(r, ref) in enumerate(zip(expected, inputs)):
            require(r['ordinal']==ordinal and json.loads(r['reference_json']) == ref, 'Changed actual input')
            source = self.message(r['source'])
            require(source is not None, 'Missing influencing source')
            if use is not None:
                require(ref['id']==r['source'] and ref['role']==source['role'] and ref['session']==source['session_id']
                        and ref['turn']==source['turn_id'] and type(ref['version']) is int
                        and 1<=ref['version']<=source['version'], 'Changed source identity/version')
            if source['role'] == 'silas':
                parent=self.c.execute('SELECT * FROM mind_recent_owner_coverage WHERE target=?',(r['source'],)).fetchone()
                require(parent is not None and parent['protocol']=='recent-owner-coverage-v2', 'Unverified parent coverage')
                pe,pi,pu=self._owner_inputs(r['source'],subject)
                require(tuple(parent)[:5]==(r['source'],subject,pe[0]['scene_id'],pe[0]['call_digest'],len(pi)),
                        'Parent acceptance binding changed')
                accepted,_=self.completion(source['turn_id'])
                require(ref['acceptance']==home_digest(accepted),'Changed pinned reply acceptance')
                require(ref['producer']==(dict(scene=pe[0]['scene_id'],digest=digest(pu)) if pu else None),
                        'Changed pinned producer')
            else:
                require(source['role']=='mori','Uninstalled source owner')
                pin=decode_pin(ref['evidence'] if use is not None else ref['pin'])
                self._historical_evidence(pin,subject,source)
        values=(target,subject,expected[0]['scene_id'],expected[0]['call_digest'],len(expected))
        old=self.c.execute('SELECT * FROM mind_recent_coverage WHERE target=?',(target,)).fetchone()
        if old is not None:
            require(tuple(old)==values,'Weak coverage differs from canonical owner')
            actual=[tuple(r) for r in self.c.execute('SELECT ordinal,source,source_version FROM mind_recent_edges '
                        'WHERE target=? ORDER BY ordinal',(target,))]
            require(actual==[(r['ordinal'],r['source'],r['source_version']) for r in expected],'Incomplete weak edges')
        return values

    def _historical_evidence(self,pin,subject,source):
        return self._read_once(('evidence',pin,subject,source['id'],source['version']),
                               lambda:self._read_historical_evidence(pin,subject,source))

    def _read_historical_evidence(self,pin,subject,source):
        from .context_history import historical_evidence
        historical_evidence(self.c,pin,subject,source)

    def _verify_insert(self,target,subject,scene,call_digest,count):
        # A first INSERT always starts fresh at the SQL accepting boundary.
        self._reads.clear()
        try:
            with self.input_reads():
                return int(self._checked_values(target,subject)==(target,subject,scene,call_digest,count))
        finally:
            self._reads.clear()

    def cover(self, target, subject):
        with self.input_reads():
            return self._cover(target,subject)

    def _cover(self, target, subject):
        values=self._checked_values(target,subject)
        strict=self.c.execute('SELECT * FROM mind_recent_owner_coverage WHERE target=?',(target,)).fetchone()
        if strict is None:
            # The trigger independently performs the same owner validation;
            # direct INSERT cannot bypass it. Fill and pending removal are atomic.
            self.c.execute('INSERT INTO mind_recent_owner_coverage(target,subject_id,scene_id,call_digest,input_count) '
                           'VALUES(?,?,?,?,?)',values)
        else:
            require(tuple(strict)==values+('recent-owner-coverage-v2',),'Corrupt strict coverage')
        return values[-1]

    def ready(self):
        return self.c.execute('SELECT p.target FROM mind_recent_owner_pending p WHERE NOT EXISTS('
            'SELECT 1 FROM mind_recent_expected_edges e JOIN messages m ON m.id=e.source '
            "WHERE e.target=p.target AND m.role='silas' AND NOT EXISTS("
            'SELECT 1 FROM mind_recent_owner_coverage v WHERE v.target=e.source)) ORDER BY p.target LIMIT 1').fetchone()

    def page(self):
        require(self.c.in_transaction, 'Propagation requires short transaction')
        row = self.c.execute('SELECT * FROM mind_recent_next WHERE next_cursor IS NOT NULL '
                             'ORDER BY restriction_id,node LIMIT 1').fetchone()
        if row is not None:
            count = self.c.execute('SELECT count(DISTINCT target) FROM mind_recent_edges '
                'WHERE source=? AND target>? AND target<=?', (row['node'],row['cursor'],row['next_cursor'])).fetchone()[0]
            self.c.execute('UPDATE mind_recent_walk SET cursor=? WHERE restriction_id=? AND node=?',
                           (row['next_cursor'],row['restriction_id'],row['node']))
            return count
        for r in self.c.execute('SELECT id FROM mind_recent_restrictions WHERE id NOT IN '
                               '(SELECT restriction_id FROM mind_recent_closed) LIMIT 128').fetchall():
            self.c.execute('INSERT INTO mind_recent_closed VALUES(?)', (r[0],))
        remaining=self.c.execute('SELECT 1 FROM mind_recent_restrictions WHERE id NOT IN '
                                 '(SELECT restriction_id FROM mind_recent_closed) LIMIT 1').fetchone()
        return 0 if remaining else None


class DisclosureService:
    def __init__(self, reader):
        self.reader = reader
        self.e = reader.e
        self.metrics = []
        self.stats = dict(profile=PROFILE, owner_rows=0, direct_edges=0, propagation_edges=0,
                          maintenance_pages=0, bytes=0, sql_vm=None)
        self.last_time = None
        self.schema = None
        self.read_connection=None
        self._reply_reads=None

    @contextmanager
    def reply_reads(self):
        """One final reply transaction; decoded history only, never permission.

        The private savepoint detects loss/replacement of the containing
        transaction (including rollback to an earlier savepoint). No rollback
        or alternate transaction is opened here. Every validate still runs its
        current headers/time/authority and exact body checks.
        """
        from .context_work import work, OwnerReadConnection
        c=self.e.connection
        require(c.in_transaction and self._reply_reads is None and self.read_connection is None,
                'Reply history needs one accepting transaction')
        meter=work(c)
        repo=DisclosureRepository(OwnerReadConnection(meter))
        marker='recent_reply_'+uuid.uuid4().hex
        c.execute('SAVEPOINT '+marker)
        self._reply_reads=(meter,repo,marker)
        try:
            with repo.input_reads():
                yield
            c.execute('RELEASE SAVEPOINT '+marker)
        finally:
            repo._reads.clear()
            self._reply_reads=None

    @property
    def connection(self):
        return self.read_connection if self.read_connection is not None else self.e.connection

    def attest(self):
        c = self.e.connection
        version = c.execute('PRAGMA schema_version').fetchone()[0]
        require(c.execute('PRAGMA foreign_keys').fetchone()[0] == 1, 'Missing FK enforcement')
        if self.schema != version:
            actual = tuple(tuple(r) for r in c.execute(
                "SELECT type,name,tbl_name,sql FROM sqlite_schema WHERE name NOT GLOB 'sqlite_*' ORDER BY name"))
            require(actual == schema_reference(), 'Disclosure schema coverage mismatch')
            self.schema = version

    def sync(self):
        c = self.connection
        repo = DisclosureRepository(c)
        subject = self.e.access.subject.to_database()
        more=False
        # A1 quarantine/lifecycle history already exists in older Homes. It is
        # not a basis-only lineage correction and does not imply disclosure.
        invalid=c.execute("SELECT e.id FROM mind_raw_evidence e WHERE e.subject_id=? "
            "AND e.current_use_eligibility<>'eligible' AND NOT EXISTS("
            "SELECT 1 FROM mind_raw_evidence_validity_events v JOIN mind_recent_restrictions r "
            "ON r.origin='controlled' AND r.origin_key='a1-validity:'||v.id "
            "WHERE v.evidence_id=e.id AND v.to_head_version=e.current_head_version "
            "AND v.to_use_eligibility=e.current_use_eligibility AND r.source=e.source_message_id "
            "AND r.subject_id=e.subject_id AND r.starts=0 AND r.ends IS NULL) "
            "ORDER BY e.id LIMIT 128",(subject,)).fetchall()
        more |= len(invalid)==MAX_EVENTS
        from .raw_evidence import RawEvidenceId
        owner=RawEvidenceRepository(c)
        for entry in invalid:
            record=owner.get_by_id(RawEvidenceId.from_database(entry['id']))
            event=c.execute('SELECT id,to_use_eligibility FROM mind_raw_evidence_validity_events '
                            'WHERE evidence_id=? AND to_head_version=?',(entry['id'],record.current_head_version)).fetchone()
            require(event is not None and event['to_use_eligibility']==record.current_use_eligibility.value,
                    'Missing A1 restriction history')
            repo._event('controlled','a1-validity:'+event['id'],subject,record.source_ref.to_database())
        # A pre-existing row must not hide an unsynchronized real owner event.
        require(not c.execute("SELECT 1 FROM mind_recent_restrictions r LEFT JOIN home_recent_changes h "
            "ON r.origin_key=CAST(h.sequence AS TEXT) WHERE r.origin='home' AND "
            "(h.sequence IS NULL OR h.kind<>'restriction' OR r.source<>h.message_id OR r.starts<>0 "
            "OR r.ends IS NOT NULL OR r.subject_id<>?) LIMIT 1", (subject,)).fetchone(),
            'Corrupt Home restriction projection')
        require(not c.execute("SELECT 1 FROM mind_recent_restrictions r "
            "LEFT JOIN mind_evidence_source_lineage l ON l.operation_id=r.origin_key "
            "LEFT JOIN mind_raw_evidence e ON e.id=l.original_evidence_id WHERE r.origin='lineage' AND "
            "(l.operation_id IS NULL OR e.id IS NULL OR r.source<>e.source_message_id "
            "OR r.subject_id<>e.subject_id OR r.starts IS NOT json_extract(l.request_json,'$.scope.from_ms') "
            "OR r.ends IS NOT json_extract(l.request_json,'$.scope.until_ms')) LIMIT 1").fetchone(),
            'Corrupt lineage restriction projection')
        # Home changes are observed even before Evidence's lazy synchronization.
        rows = c.execute("SELECT h.* FROM home_recent_changes h WHERE kind='restriction' AND NOT EXISTS "
            "(SELECT 1 FROM mind_recent_restrictions r WHERE r.origin='home' AND r.origin_key=CAST(h.sequence AS TEXT)) "
            'ORDER BY sequence LIMIT 128').fetchall()
        more |= len(rows)==MAX_EVENTS
        for r in rows:
            repo._event('home', str(r['sequence']), subject, r['message_id'])
        rows = c.execute('SELECT l.* FROM mind_evidence_source_lineage l '
            "WHERE NOT EXISTS(SELECT 1 FROM mind_recent_restrictions r WHERE r.origin='lineage' AND r.origin_key=l.operation_id) "
            "AND NOT EXISTS(SELECT 1 FROM mind_recent_basis_changes b WHERE b.operation_id=l.operation_id "
            "AND b.subject_id=l.subject_id AND b.request_sha256=l.request_sha256 "
            "AND b.source_event_id=l.source_event_id AND b.configuration_generation=l.configuration_generation "
            "AND b.protocol='basis-correction-disclosure-v1') ORDER BY l.operation_id LIMIT 128").fetchall()
        more |= len(rows)==MAX_EVENTS
        for r in rows:
            from .recent_source_change import read_basis
            if read_basis(c,r):
                continue  # Explicit same-TX source protocol, never an old revision label.
            request = json.loads(r['request_json'])
            source = c.execute('SELECT source_message_id,subject_id FROM mind_raw_evidence WHERE id=?',
                               (r['original_evidence_id'],)).fetchone()
            require(source is not None and source['subject_id'] == subject, 'Foreign lineage source')
            scope = request['scope']
            repo._event('lineage', r['operation_id'], subject, source['source_message_id'],
                        scope['from_ms'], scope['until_ms'])
        return more

    def maintain(self):
        self.reader.authority()
        c = self.e.connection
        self.attest()
        started = time.perf_counter()
        for _ in range(MAX_MAINTENANCE_PAGES):
            require(time.perf_counter()-started < 30, 'Disclosure maintenance time bound')
            with immediate_transaction(c):
                self.reader.authority()
                if self.sync():
                    self.stats['maintenance_pages'] += 1
                    continue  # commit this finite page; never restart from history
                repo = DisclosureRepository(c)
                pending = repo.ready()
                if pending:
                    self.stats['direct_edges'] += repo.cover(pending[0], self.e.access.subject.to_database())
                    count = 0
                else:
                    require(not c.execute('SELECT 1 FROM mind_recent_owner_pending LIMIT 1').fetchone(),
                            'Incomplete/cyclic owner coverage; no ready parent')
                    count = repo.page()
                self.stats['maintenance_pages'] += 1
                if count is not None:
                    self.stats['propagation_edges'] += count
            if pending is None and count is None:
                return
        raise ValueError('Disclosure maintenance pending; no read grant')

    def header(self, row, *, synchronized=None):
        self.reader.authority()
        require(row is not None, 'Missing recent header')
        c = self.connection
        now = self.e.composition.clock()
        require(self.last_time is None or now >= self.last_time, 'Disclosure clock rollback')
        self.last_time = now
        # Internal scope owned by _validate, never a persisted permit. Any local
        # owner write invalidates it; external writes cannot enter this IMMEDIATE
        # accepting transaction. Time/Scene/disclosure are still checked below.
        if synchronized is None or synchronized[0] != c.total_changes:
            require(not self.sync(), 'Disclosure synchronization pending')
            require(not c.execute('SELECT 1 FROM mind_recent_owner_pending LIMIT 1').fetchone(), 'Incomplete input coverage')
            if synchronized is not None:
                synchronized[0]=c.total_changes
        # No cached grant: current interval and current closure at every supply.
        subject=self.e.access.subject.to_database()
        message = c.execute('SELECT rowid FROM messages WHERE id=?', (row['id'],)).fetchone()
        require(not c.execute('SELECT 1 FROM mind_recent_walk w JOIN mind_recent_restrictions r '
            'ON r.id=w.restriction_id WHERE w.node=? AND r.subject_id=? AND r.starts<=? '
            'AND (r.ends IS NULL OR ?<r.ends) LIMIT 1',(row['id'],subject,now,now)).fetchone(),
            'Current disclosure restricted')
        require(not c.execute('SELECT 1 FROM mind_recent_restrictions r WHERE r.subject_id=? '
            'AND r.starts<=? AND (r.ends IS NULL OR ?<r.ends) AND r.home_boundary>=? '
            'AND NOT EXISTS(SELECT 1 FROM mind_recent_closed cl WHERE cl.restriction_id=r.id) LIMIT 1',
            (subject,now,now,message[0])).fetchone(),'Disclosure propagation pending')
        if row['role'] == 'silas':
            require(c.execute('SELECT 1 FROM mind_recent_owner_coverage WHERE target=?', (row['id'],)).fetchone(),
                    'Uncovered/unsupported producing source')
        self.stats['owner_rows'] += 1

    def prepare(self, refs):
        return self.maintain()

    def validate(self, refs):
        from .context_work import work,OwnerReadConnection
        require(self.read_connection is None,'Nested Context owner budget')
        if self._reply_reads is None:
            meter=work(self.e.connection)
            repo=DisclosureRepository(OwnerReadConnection(meter))
        else:
            meter,repo,marker=self._reply_reads
            # Fail before any cached read if the original transaction ended.
            self.e.connection.execute('RELEASE SAVEPOINT '+marker)
            self.e.connection.execute('SAVEPOINT '+marker)
        self.read_connection=repo.c
        before_bytes,before_vm=meter.bytes,meter.vm
        try:
            with meter.sql(),repo.input_reads():
                values,_=self._validate(refs,repo)
            return values,dict(self.stats,owner_payload_bytes=meter.bytes-before_bytes,sql_vm=meter.vm-before_vm)
        finally:
            self.read_connection=None
            self.stats['owner_payload_bytes']=self.stats.get('owner_payload_bytes',0)+meter.bytes-before_bytes
            self.stats['sql_vm']=(self.stats['sql_vm'] or 0)+meter.vm-before_vm

    def _validate(self, refs, repo):
        c = repo.c
        require(c.in_transaction and 1 <= len(refs) <= 32, 'Bounded final disclosure transaction required')
        self.attest()
        values = []
        synchronized=[None]
        for ref in refs:
            row = c.execute('SELECT id,version,role,status,deleted_at_ms,recalled_at_ms,session_id,turn_id '
                            'FROM messages WHERE id=?', (ref['id'],)).fetchone()
            require(row is not None and row['version'] == ref['version'] and row['role'] == ref['role']
                    and row['session_id'] == ref['session'] and row['turn_id'] == ref['turn']
                    and row['status'] == 'sent' and row['deleted_at_ms'] is None and row['recalled_at_ms'] is None,
                    'Recent source identity/lifecycle changed')
            self.header(row,synchronized=synchronized)
            if row['role'] == 'silas':
                self.stats['direct_edges'] += repo.cover(row['id'], self.e.access.subject.to_database())
                accepted, _ = repo.completion(row['turn_id'])
                require(home_digest(accepted) == ref['acceptance'], 'Changed reply acceptance')
            else:
                evidence = RawEvidenceRepository(c).get_by_source(self.e.access.subject,
                    HomeTurnSubmitMoriMessageSourceRef.from_database(row['id']))
                require(evidence.source_turn_id == row['turn_id'], 'Foreign admitted source')
            row = c.execute('SELECT * FROM messages WHERE id=?', (ref['id'],)).fetchone()
            value = model_message(row)
            require(digest(value) == ref['digest'], 'Changed exact disclosed body')
            self.stats['bytes'] += len(json.dumps(value,ensure_ascii=False).encode())
            require(self.stats['bytes'] <= MAX_READ_BYTES, 'Disclosure read byte bound')
            values.append(value)
        return values, dict(self.stats)
