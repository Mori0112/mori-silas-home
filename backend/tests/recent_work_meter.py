"""Test-only SQLite observation. Keeps installed engineering progress guards.

Counts returned rows/value bytes, not disk I/O or provider tokens. VM samples
cover all observed connections including triggers and owner callbacks; error
budgets and original callback intervals remain unchanged. No SQL text retained.
"""
import math
import sqlite3


class Work:
    active = False
    counts = {}
    reads = {}

    @classmethod
    def start(cls):
        cls.counts = dict(sql_vm_sampled=0, sql_trace_invocations=0, rows=0, value_bytes=0)
        cls.reads = {}
        cls.active = True

    @classmethod
    def add(cls, key, n):
        if cls.active:
            cls.counts[key] += n


def observe_row(row, statement='unknown'):
    if row is not None:
        size=sum(len(v.encode('utf-8')) if isinstance(v, str)
            else len(v) if isinstance(v, bytes) else 1 if v is None else 8 for v in row)
        Work.add('rows', 1)
        Work.add('value_bytes',size)
        if Work.active:
            bucket=Work.reads.setdefault(statement,[0,0])
            bucket[0]+=1; bucket[1]+=size
    return row


class Cursor(sqlite3.Cursor):
    statement='unknown'

    def execute(self, sql, parameters=()):
        # Only query templates; never parameter values or expanded trace SQL.
        self.statement=' '.join(sql.split())
        return super().execute(sql,parameters)

    def fetchone(self):
        return observe_row(super().fetchone(),self.statement)

    def fetchall(self):
        return [observe_row(r,self.statement) for r in super().fetchall()]

    def fetchmany(self, size=None):
        return [observe_row(r,self.statement) for r in (super().fetchmany() if size is None else super().fetchmany(size))]

    def __next__(self):
        return observe_row(super().__next__(),self.statement)


class Connection(sqlite3.Connection):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.set_progress_handler(None, 0)
        self.set_trace_callback(lambda statement: Work.add('sql_trace_invocations', 1))

    def cursor(self, factory=Cursor):
        return super().cursor(factory)

    def execute(self, sql, parameters=()):
        return self.cursor().execute(sql, parameters)

    def executemany(self, sql, parameters):
        return self.cursor().executemany(sql, parameters)

    def set_progress_handler(self, callback, n):
        step = math.gcd(100, n) if callback is not None and n else 100
        elapsed = 0
        def sample():
            nonlocal elapsed
            Work.add('sql_vm_sampled', step)
            elapsed += step
            if callback is not None and n and elapsed >= n:
                elapsed = 0
                return callback()
            return 0
        super().set_progress_handler(sample, step)
