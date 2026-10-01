"""Bounded local retrieval, entered only after a real authorized handoff.

No model, background loop, or free dispatch. Batches are implementation details,
not Budget calls. This engine alone is not an installed Recall entry/issuer.
"""
from contextlib import contextmanager
from dataclasses import dataclass
import sqlite3

from .recall import RecallQuery, digest, signals, rank
from .scene import require
from . import memory


class SearchByteLimit(RuntimeError):
    """Recall resource signal, deliberately NOT an owner ValueError.

    It crosses corruption wrappers and edge-invalidity catch blocks intact;
    only the Recall boundary turns it into a non-poisoning operation refusal.
    """


class SearchReadConnection:
    """Recall-local owner adapter; underlying SQLite policy is unchanged.

    Before exposing source/owner payload columns to a reader, sum their stored
    UTF-8 sizes on the SAME read/acceptance snapshot. This includes repeated
    reads, recursive owner calls, complete Home batches and final/resolver reads.
    Counters measure payload bytes, not database pages, tokens or provider cost.
    Header-only SQL is covered by the separate cumulative VM bound.
    """
    PAYLOADS=frozenset(('data_json','state_json','snapshot_json','content','original_content',
                        'metadata_json','request_json','response_json','manifest_json','roots_json','pin_json'))

    def __init__(self,work): self.work=work

    def __getattr__(self,name): return getattr(self.work.connection,name)

    def execute(self,sql,parameters=()):
        c=self.work.connection
        cursor=c.execute(sql,parameters)
        names=[d[0] for d in cursor.description or () if d[0] in self.PAYLOADS]
        if names:
            require(c.in_transaction,'Metered source read requires fixed snapshot')
            expression='+'.join('coalesce(length(CAST("'+name+'" AS BLOB)),0)' for name in set(names))
            size=c.execute('SELECT coalesce(sum('+expression+'),0) FROM ('+sql.rstrip().rstrip(';')+')',parameters).fetchone()[0]
            if self.work.bytes+size>self.work.limits.bytes:
                cursor.close()
                raise SearchByteLimit('recall_byte_limit')
            self.work.bytes+=size
        return cursor


@dataclass(frozen=True)
class SearchLimits:
    rows: int = 512
    bytes: int = 8 * 1024 * 1024
    vm: int = 4000000
    gates: int = 8
    batch: int = 64

    def __post_init__(self):
        require(all(type(v) is int and v > 0 for v in
                    (self.rows, self.bytes, self.vm, self.gates, self.batch)), 'Invalid work limits')
        require(self.rows <= 512 and self.bytes <= 8*1024*1024 and self.vm <= 4000000
                and self.gates <= 8 and self.batch <= 64, 'Unsupported work limits')


class SearchWork:
    """One accumulator across every batch and final check in this invocation.

The request owner additionally reserves whole invocation allowances, including
unknown attempts. These local counters cannot replenish that durable allowance.
"""
    def __init__(self, connection, limits=SearchLimits()):
        self.connection, self.limits = connection, limits
        self.rows = self.bytes = self.vm = self.gates = 0
        self.interrupted = False
        self.active = False

    def progress(self):
        self.vm += 100
        self.interrupted = self.interrupted or self.vm > self.limits.vm
        return int(self.interrupted)

    @contextmanager
    def sql(self):
        require(not self.active, 'Nested search SQL budget')
        self.active = True
        self.connection.set_progress_handler(self.progress, 100)
        try:
            yield
        finally:
            self.connection.set_progress_handler(None, 0)
            self.active = False

    def gate(self):
        require(self.gates < self.limits.gates, 'Recall recursive-check limit')
        self.gates += 1

    def value(self):
        return dict(rows=self.rows, bytes=self.bytes, vm=self.vm, gates=self.gates)

    @contextmanager
    def snapshot(self):
        """One finite read snapshot, never a long writer lock or reuse grant."""
        require(not self.connection.in_transaction,'Search snapshot cannot nest a writer')
        self.connection.execute('BEGIN')
        try:
            yield
        finally:
            if self.connection.in_transaction:
                self.connection.rollback()


@dataclass(frozen=True)
class ScannedMemory:
    pin: object
    record_digest: str
    signal: str


def scan_memory(view, query, work, *, authorize_scan, after=None):
    """Authorize the entire Subject/query enumeration before reading content.

authorize_scan is a trusted composition port, never a request field. Exact-pin
read permission by itself does NOT authorize Subject-wide enumeration. No fixture
catalogue is accepted. Current heads/history are chosen by the explicit purpose.
Pagination is a changed/partial live scan, not a fictional global snapshot.
"""
    from .scene import canonical
    require(type(query) is RecallQuery and query.source == 'memory'
            and view.connection is work.connection and not view.connection.in_transaction
            and callable(authorize_scan) and authorize_scan(query) is True,
            'Memory search range not issued')
    require(after is None or (type(after) is tuple and len(after) == 2
            and type(after[0]) is str and type(after[1]) is int and after[1] > 0), 'Invalid scan cursor')
    found, checked, cursor, exhausted, reason = [], [], after, False, 'row_limit'
    # Reserve final owner checks within the same cumulative VM allowance. An
    # interrupted read is never called a complete page and never advances cursor.
    try:
        with work.snapshot(), work.sql():
            while work.rows < work.limits.rows:
                require(authorize_scan(query) is True, 'Search range revoked')
                count = min(work.limits.batch, work.limits.rows-work.rows,
                            (work.limits.bytes-work.bytes)//memory.MAX_RECORD_BYTES)
                if count <= 0:
                    reason = 'byte_limit'
                    break
                rows = view.repository.recall_rows(view.subject, query, cursor, count)
                # The Recall-local owner connection has already charged these
                # exact rows before exposing bodies. Do not charge them twice.
                work.rows += len(rows)
                for row in rows:
                    record = view.repository.value(row)
                    pin = view.repository.pin(record)
                    require(pin.subject == view.subject and view.permitted(pin, query.purpose),
                            'Search row outside issued range')
                    require(record['id'] == row['id'] and record['version'] == row['version']
                            and record['subject'] == row['subject_id'], 'Corrupt search identity')
                    checked.append([record['id'], record['version'], row['digest']])
                    signal = signals(query, record['id'], record['content'], record[query.time_field])
                    if signal is not None:
                        found.append(ScannedMemory(pin, row['digest'], canonical(signal)))
                if rows:
                    cursor = (rows[-1]['id'], rows[-1]['version'])
                if len(rows) < count:
                    exhausted, reason = True, 'range_end'
                    break
    except sqlite3.OperationalError:
        if not work.interrupted:
            raise
        # Previously read rows are diagnostic only. No successful page/cursor is
        # inferred after an SQL interruption, even if earlier batches completed.
        return dict(matches=[], checked=checked, cursor=after, exhausted=False,
                    reason='sql_interrupted', work=work.value())
    return dict(matches=found, checked=checked, cursor=cursor, exhausted=exhausted,
                reason=reason, work=work.value())


def final_memory_candidates(view, query, scan, request_id, work):
    """Supply only in the caller's final short accepting transaction.

Denials are values; they do not rollback A1/dependency restrictions. Retrieval
signals are recomputed from a current exact read, never treated as permission.
"""
    from .recall_sources import memory_candidate
    from .scene import decode
    require(view.connection.in_transaction and view.work is work and not work.interrupted,
            'Missing final search acceptance')
    ordered = sorted(scan['matches'], key=lambda m: (
        not decode(m.signal)['exact'], decode(m.signal)['phrase'] < 0,
        -len(decode(m.signal)['terms']), decode(m.signal)['span'], str(m.pin.identity), m.pin.version))
    candidates, denials = [], []
    for match in ordered:
        if work.gates + 2 > work.limits.gates:
            break
        accepted, reason = view.read(match.pin, query.purpose)
        if accepted is None:
            denials.append(dict(id=str(match.pin.identity), version=match.pin.version, reason=reason))
            continue
        require(digest(decode(accepted.record)) == match.record_digest, 'Scanned Memory changed')
        candidate = memory_candidate(view, accepted, query, request_id)
        if candidate is None:
            denials.append(dict(id=str(match.pin.identity), version=match.pin.version,
                                reason=view.denial_reason or 'final_use_denied'))
        else:
            candidates.append(candidate)
    require(not work.interrupted and view.connection.in_transaction,
            'Recall accepting work interrupted; no successful page')
    return rank(candidates), denials, len(ordered)-len(candidates)-len(denials)
