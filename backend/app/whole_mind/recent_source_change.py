"""One named source-owner classification; not a release or a fact permission."""
from .source_lineage import AuthorizedSourceChange, SourceChangeKind, SourceChangeRejected

PROTOCOL='basis-correction-disclosure-v1'


def require_basis_authority(owner, request, authorization):
    resolve=getattr(owner._source_change_authority,'resolve_basis_disclosure',None)
    if (request.kind is not SourceChangeKind.REVISION or request.replacement is None
            or not callable(resolve) or type(authorization) is not AuthorizedSourceChange
            or resolve(request.operation_id)!=authorization or authorization.request!=request):
        raise SourceChangeRejected('No exact current basis-only source approval')


def read_basis(connection, lineage):
    row=connection.execute('SELECT * FROM mind_recent_basis_changes WHERE operation_id=?',
                           (lineage['operation_id'],)).fetchone()
    if row is None:return False
    if tuple(row)!=(lineage['operation_id'],lineage['subject_id'],lineage['request_sha256'],
                    lineage['source_event_id'],lineage['configuration_generation'],PROTOCOL):
        raise SourceChangeRejected('Corrupt basis classification/source binding')
    return True


def accept_basis(owner, request, authorization):
    c=owner.connection
    if not c.in_transaction:raise SourceChangeRejected('Basis acceptance needs the source transaction')
    def verify(operation,subject,sha,event,configuration):
        require_basis_authority(owner,request,authorization)
        history=owner.source_lineage_history(request.original.evidence_id)
        row=c.execute('SELECT * FROM mind_evidence_source_lineage WHERE operation_id=?',(operation,)).fetchone()
        return int(row is not None and history[-1].authorization==authorization
                   and operation==str(request.operation_id) and subject==request.subject_id.to_database()
                   and (sha,event,configuration)==(row['request_sha256'],str(authorization.source_event_id),
                                                   authorization.configuration_generation))
    # Only active inside the named source accepting call, not retained as a
    # cross-transaction approval. Direct SQL with no such composition fails.
    c.create_function('recent_basis_verify',5,verify)
    try:
        row=c.execute('SELECT * FROM mind_evidence_source_lineage WHERE operation_id=?',
                      (str(request.operation_id),)).fetchone()
        c.execute('INSERT INTO mind_recent_basis_changes VALUES(?,?,?,?,?,?)',
                  (row['operation_id'],row['subject_id'],row['request_sha256'],row['source_event_id'],
                   row['configuration_generation'],PROTOCOL))
    finally:c.create_function('recent_basis_verify',5,None)
