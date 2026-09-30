"""Home-only final-batch witness. No Subject, Mind grant, or provider claim.

The Home completion transaction owns this record. A reply body is always read
from MessageRepository; this witness only makes its exact accepted batch auditable.
"""
import hashlib
import json


CONTRACT = 'home-accepted-reply-batch-v1'
MAX_BATCH = 8


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), allow_nan=False)


def digest(value):
    return hashlib.sha256(canonical(value).encode('utf-8')).hexdigest()


def message_value(row):
    content = row['original_content'] if row['status'] == 'recalled' else row['content']
    return dict(id=row['id'], session=row['session_id'], turn=row['turn_id'],
                role=row['role'], type=row['type'], content=content,
                metadata=json.loads(row['metadata_json']), created_at_ms=row['created_at_ms'])


def accepted_batch(connection, turn):
    rows = connection.execute("SELECT * FROM messages WHERE turn_id=? AND role='silas' "
                              'ORDER BY created_at_ms,id LIMIT ?', (turn['id'], MAX_BATCH + 1)).fetchall()
    if not 1 <= len(rows) <= MAX_BATCH:
        raise ValueError('Incomplete or oversized Home reply batch')
    return rows


def record_completion(connection, turn):
    if not connection.in_transaction or turn['status'] != 'completed':
        raise ValueError('Home accepting transaction required')
    # Old pinned-runtime compatibility fixtures have no 0017. Missing the table
    # in a registered 0017 database is corruption, never a silent no-op.
    version = connection.execute('SELECT MAX(version) FROM schema_migrations').fetchone()[0]
    if version < 17:
        return
    rows = accepted_batch(connection, turn)
    if any(r['role'] != 'silas' or r['status'] != 'sent' or r['version'] != 1
           or r['deleted_at_ms'] is not None or r['session_id'] != turn['session_id'] for r in rows):
        raise ValueError('New reply batch is not an initial Home acceptance')
    value = dict(contract=CONTRACT, turn=turn['id'], session=turn['session_id'],
                 attempt=turn['attempt_no'], protocol=turn['execution_protocol'],
                 completed_at_ms=turn['completed_at_ms'], request_hash=turn['request_hash'],
                 replaces=turn['replaces_turn_id'],
                 batch=[dict(id=r['id'], version=r['version'], digest=digest(message_value(r))) for r in rows])
    connection.execute('INSERT INTO home_reply_acceptances VALUES(?,?,?)',
                       (turn['id'], canonical(value), digest(value)))


def read_completion(connection, turn_id):
    turn = connection.execute('SELECT * FROM turns WHERE id=?', (turn_id,)).fetchone()
    saved = connection.execute('SELECT * FROM home_reply_acceptances WHERE turn_id=?', (turn_id,)).fetchone()
    if turn is None or saved is None or turn['status'] != 'completed':
        raise ValueError('Missing canonical Home acceptance witness')
    raw = saved['data_json']
    if len(raw.encode()) > 16384:
        raise ValueError('Oversized Home acceptance')
    value = json.loads(raw)
    rows = accepted_batch(connection, turn)
    expected = dict(contract=CONTRACT, turn=turn_id, session=turn['session_id'],
                    attempt=turn['attempt_no'], protocol=turn['execution_protocol'],
                    completed_at_ms=turn['completed_at_ms'], request_hash=turn['request_hash'],
                    replaces=turn['replaces_turn_id'],
                    batch=[dict(id=r['id'], version=1, digest=digest(message_value(r))) for r in rows])
    if (value != expected or canonical(value) != raw or digest(value) != saved['digest']
            or any(r['session_id'] != turn['session_id'] or r['type'] not in ('text', 'link')
                   or r['version'] < 1 or r['status'] not in ('sent', 'recalled') for r in rows)):
        raise ValueError('Home reply acceptance binding mismatch')
    return value, rows


def audit_recovery_state(connection):
    count=0
    for row in connection.execute('SELECT turn_id FROM home_reply_acceptances ORDER BY turn_id'):
        read_completion(connection,row[0])
        count+=1
    # Older pre-0017 Home completions legitimately lack this witness. They are
    # unsupported as new sources, not backfilled from a final-text string.
    return count
