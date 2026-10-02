"""Limited G0 disclosure owner composition; not factual revalidation or C1.

Canonical inputs remain in Context/Home. SQL derives complete edges and exact
bounded propagation pages. A self-described done/hash is never read authority.
"""
from dataclasses import dataclass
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
from .identity import SubjectIdentityRepository
from .raw_evidence import HomeTurnSubmitMoriMessageSourceRef
from .raw_evidence_repository import RawEvidenceRepository
from .scene import digest, require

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


class DisclosureRepository:
    def __init__(self, connection, authorize=None):
        self.c = connection
        self.authorize = authorize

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

    def cover(self, target, subject):
        require(self.c.in_transaction, 'Coverage needs accepting transaction')
        expected = self.c.execute('SELECT * FROM mind_recent_expected_edges WHERE target=? ORDER BY ordinal LIMIT 33',
                                  (target,)).fetchall()
        require(1 <= len(expected) <= 32 and all(r['subject_id'] == subject for r in expected),
                'Missing or foreign actual input coverage')
        repo = ContextRepository(self.c)
        use = repo.use(expected[0]['scene_id'])
        if use is not None:
            require(len(use['phases']) == 1 and use['phases'][0][0] == 'g0', 'Unsupported producer')
            call = repo.call(expected[0]['scene_id'], *use['phases'][0])
            inputs = call['refs']
        else:
            from .reply_source import _producer
            from .identity import SubjectId
            turn = self.c.execute('SELECT turn_id FROM messages WHERE id=?', (target,)).fetchone()
            require(turn is not None, 'Missing legacy reply')
            acceptance, _ = read_completion(self.c, turn[0])
            producer = _producer(self.c, SubjectId.from_database(subject), acceptance)
            require(producer['status'] == 'complete', 'Unknown producing input')
            inputs = json.loads(producer['manifest'])['inputs']
            require(all(i['pin']['kind'] == 'evidence' for i in inputs), 'Uninstalled legacy input owner')
        require(len(inputs) == len(expected), 'Missing actual input')
        for r, ref in zip(expected, inputs):
            require(json.loads(r['reference_json']) == ref, 'Changed actual input')
            source = self.c.execute('SELECT role FROM messages WHERE id=?', (r['source'],)).fetchone()
            require(source is not None, 'Missing influencing source')
            if source['role'] == 'silas':
                require(self.c.execute('SELECT 1 FROM mind_recent_expected_edges WHERE target=? LIMIT 1',
                                      (r['source'],)).fetchone(), 'Uninstalled influencing producer')
        old = self.c.execute('SELECT * FROM mind_recent_coverage WHERE target=?', (target,)).fetchone()
        values = (target, subject, expected[0]['scene_id'], expected[0]['call_digest'], len(expected))
        if old is None:
            self.c.execute('INSERT INTO mind_recent_coverage VALUES(?,?,?,?,?)', values)
        else:
            require(tuple(old) == values, 'Coverage does not match actual call')
        edges = [tuple(r) for r in self.c.execute(
            'SELECT ordinal,source,source_version FROM mind_recent_edges WHERE target=? ORDER BY ordinal', (target,))]
        require(edges == [(r['ordinal'], r['source'], r['source_version']) for r in expected], 'Missing exact influence edge')
        return len(expected)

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
                               '(SELECT restriction_id FROM mind_recent_closed) LIMIT 129').fetchall():
            self.c.execute('INSERT INTO mind_recent_closed VALUES(?)', (r[0],))
        return None


class DisclosureService:
    def __init__(self, reader):
        self.reader = reader
        self.e = reader.e
        self.metrics = []
        self.stats = dict(profile=PROFILE, owner_rows=0, direct_edges=0, propagation_edges=0,
                          maintenance_pages=0, bytes=0, sql_vm=0)
        self.last_time = None
        self.schema = None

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
        c = self.e.connection
        repo = DisclosureRepository(c)
        subject = self.e.access.subject.to_database()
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
            'ORDER BY sequence LIMIT 129').fetchall()
        require(len(rows) <= MAX_EVENTS, 'Disclosure source synchronization bound')
        for r in rows:
            repo._event('home', str(r['sequence']), subject, r['message_id'])
        rows = c.execute('SELECT l.operation_id,l.original_evidence_id,l.request_json FROM mind_evidence_source_lineage l '
            "WHERE NOT EXISTS(SELECT 1 FROM mind_recent_restrictions r WHERE r.origin='lineage' AND r.origin_key=l.operation_id) "
            'ORDER BY l.operation_id LIMIT 129').fetchall()
        require(len(rows) <= MAX_EVENTS, 'Disclosure lineage synchronization bound')
        for r in rows:
            request = json.loads(r['request_json'])
            source = c.execute('SELECT source_message_id,subject_id FROM mind_raw_evidence WHERE id=?',
                               (r['original_evidence_id'],)).fetchone()
            require(source is not None and source['subject_id'] == subject, 'Foreign lineage source')
            scope = request['scope']
            repo._event('lineage', r['operation_id'], subject, source['source_message_id'],
                        scope['from_ms'], scope['until_ms'])

    def maintain(self):
        self.reader.authority()
        c = self.e.connection
        self.attest()
        started = time.perf_counter()
        for _ in range(MAX_MAINTENANCE_PAGES):
            require(time.perf_counter()-started < 30, 'Disclosure maintenance time bound')
            with immediate_transaction(c):
                self.reader.authority()
                self.sync()
                pending = c.execute('SELECT target FROM mind_recent_pending_coverage ORDER BY target LIMIT 1').fetchone()
                repo = DisclosureRepository(c)
                if pending:
                    self.stats['direct_edges'] += repo.cover(pending[0], self.e.access.subject.to_database())
                    count = 0
                else:
                    count = repo.page()
                self.stats['maintenance_pages'] += 1
                if count is not None:
                    self.stats['propagation_edges'] += count
            if pending is None and count is None:
                return
        raise ValueError('Disclosure maintenance pending; no read grant')

    def header(self, row):
        self.reader.authority()
        require(row is not None, 'Missing recent header')
        c = self.e.connection
        now = self.e.composition.clock()
        require(self.last_time is None or now >= self.last_time, 'Disclosure clock rollback')
        self.last_time = now
        self.sync()
        require(not c.execute('SELECT 1 FROM mind_recent_pending_coverage LIMIT 1').fetchone(), 'Incomplete input coverage')
        # No cached grant: current interval and current closure at every supply.
        restrictions = c.execute('SELECT r.*,cl.restriction_id AS closed FROM mind_recent_restrictions r '
            'LEFT JOIN mind_recent_closed cl ON cl.restriction_id=r.id '
            'WHERE r.subject_id=? AND r.starts<=? AND (r.ends IS NULL OR ?<r.ends) LIMIT 129',
            (self.e.access.subject.to_database(),now,now)).fetchall()
        require(len(restrictions) <= MAX_EVENTS, 'Disclosure interval bound')
        message = c.execute('SELECT rowid FROM messages WHERE id=?', (row['id'],)).fetchone()
        for event in restrictions:
            require(not c.execute('SELECT 1 FROM mind_recent_walk WHERE restriction_id=? AND node=?',
                                   (event['id'],row['id'])).fetchone(), 'Current disclosure restricted')
            require(event['closed'] is not None or message[0] > event['home_boundary'], 'Disclosure propagation pending')
        if row['role'] == 'silas':
            require(c.execute('SELECT 1 FROM mind_recent_coverage WHERE target=?', (row['id'],)).fetchone(),
                    'Uncovered/unsupported producing source')
        self.stats['owner_rows'] += 1 + len(restrictions)

    def prepare(self, refs):
        return self.maintain()

    def validate(self, refs):
        c = self.e.connection
        require(c.in_transaction and 1 <= len(refs) <= 32, 'Bounded final disclosure transaction required')
        self.attest()
        values = []
        for ref in refs:
            row = c.execute('SELECT id,version,role,status,deleted_at_ms,recalled_at_ms,session_id,turn_id '
                            'FROM messages WHERE id=?', (ref['id'],)).fetchone()
            require(row is not None and row['version'] == ref['version'] and row['role'] == ref['role']
                    and row['session_id'] == ref['session'] and row['turn_id'] == ref['turn']
                    and row['status'] == 'sent' and row['deleted_at_ms'] is None and row['recalled_at_ms'] is None,
                    'Recent source identity/lifecycle changed')
            self.header(row)
            if row['role'] == 'silas':
                self.stats['direct_edges'] += DisclosureRepository(c).cover(row['id'], self.e.access.subject.to_database())
                accepted, _ = read_completion(c, row['turn_id'])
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
