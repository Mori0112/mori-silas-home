"""Bounded local owner-read work; not provider tokens or a permission cache."""
from .recall_scan import SearchWork,SearchByteLimit
from .scene import require


class OwnerReadConnection:
    """Preflight stored payload bytes before materializing Python owner rows.

    Includes duplicate-named payload columns by their positions, and nested
    owner callbacks on this wrapper. SQLite's own cell/VM allocation is NOT
    measured peak RAM; canonical schema bounds and the VM guard remain needed.
    No global connection policy changes. No grant or history is cached here.
    """
    PAYLOADS=frozenset(('data_json','state_json','snapshot_json','content','original_content',
        'metadata_json','request_json','response_json','manifest_json','roots_json','pin_json',
        'source_json','reference_json','profile_json'))

    def __init__(self,work): self.work=work
    def __getattr__(self,name): return getattr(self.work.connection,name)

    def execute(self,sql,parameters=()):
        c=self.work.connection
        cursor=c.execute(sql,parameters)
        columns=[d[0] for d in cursor.description or ()]
        payload=[i for i,name in enumerate(columns) if name in self.PAYLOADS]
        if payload:
            require(c.in_transaction,'Owner read meter requires fixed snapshot')
            names=','.join('v'+str(i) for i in range(len(columns)))
            expression='+'.join('coalesce(length(CAST(v'+str(i)+' AS BLOB)),0)' for i in payload)
            size=c.execute('WITH measured('+names+') AS ('+sql.rstrip().rstrip(';')+') '
                'SELECT coalesce(sum('+expression+'),0) FROM measured',parameters).fetchone()[0]
            if self.work.bytes+size>self.work.limits.bytes:
                cursor.close()
                raise SearchByteLimit('context_owner_payload_limit')
            self.work.bytes+=size
        return cursor


def work(connection):
    # Existing finite Recall engineering limits, not increased Scene/GateLimits,
    # changed spend quotas, or a claim that every lifecycle audit is a dispatch.
    return SearchWork(connection)
