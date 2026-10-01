"""Recall-only views over existing admitted Evidence / accepted Home replies."""
import time
from dataclasses import dataclass

from ..db.repositories import MessageRepository
from ..db.reply_acceptance import read_completion, message_value, digest as acceptance_digest
from .identity import CANONICAL_SILAS_SUBJECT_ID, SubjectId
from .scene import canonical, digest, require
from .recall import signals, METHOD, rank
from .source_lineage import EvidenceUse, EvidenceUsePurpose, EvidenceVersionPin
from .raw_evidence import RawEvidenceId
from .raw_evidence_repository import RawEvidenceRepository
from .reply_source import _producer, ReplySourceRepository, ReplyReference
from .dependency import pin_value


@dataclass(frozen=True)
class ChatMatch:
    reference: str
    source_digest: str


def reply_version_witness(connection,subject,row,version,witness=None):
    """Exact initial acceptance, observed current version, or existing capture.

    The immutable Recall acceptance may retain its actual observed version;
    numeric membership between 1 and today's version is never a witness.
    """
    require(type(version) is int and 1<=version<=row['version'],'Invalid reply version')
    if witness is None:
        if version==1: return dict(basis='home-initial',observed=1)
        if version==row['version']: return dict(basis='recall-observed',observed=version)
        ReplySourceRepository(connection).reference(subject,ReplyReference(row['turn_id'],row['id'],version))
        return dict(basis='existing-capture',observed=version)
    require(type(witness) is dict and set(witness)=={'basis','observed'}
            and type(witness['observed']) is int and witness['observed']==version,'Invalid reply version witness')
    if witness['basis']=='home-initial': require(version==1,'Not initial Home acceptance')
    elif witness['basis']=='existing-capture':
        ReplySourceRepository(connection).reference(subject,ReplyReference(row['turn_id'],row['id'],version))
    else: require(witness['basis']=='recall-observed','Unknown reply version witness')
    return witness


class ChatReadView:
    def __init__(self,connection,subject,session,query,guard,work):
        require(type(subject) is SubjectId and subject==CANONICAL_SILAS_SUBJECT_ID
                and query.source in ('mori_evidence','accepted_silas_reply')
                and callable(guard) and guard() is True and type(session) is str,
                'Recall chat source scope not issued')
        self.connection,self.subject,self.session,self.query=connection,subject,session,query
        self.guard,self.work=guard,work
        from .recall_scan import SearchReadConnection
        self.reader=SearchReadConnection(work)
        self.home=MessageRepository(self.reader)

    @staticmethod
    def lifecycle(row,purpose):
        return (row['status']=='sent' and row['recalled_at_ms'] is None and
                (row['deleted_at_ms'] is None or (purpose=='historical_only' and row['delete_reason']=='regenerated')))

    def read(self,identity,*,current=False):
        from .recall_scan import SearchByteLimit
        try:
            return self._read(identity,current=current)
        except SearchByteLimit:
            return None,'recall_byte_limit'

    def _read(self,identity,*,current=False):
        require(self.guard() is True,'Recall source authority lost')
        q=self.query
        if q.source=='mori_evidence':
            record=RawEvidenceRepository(self.reader).get_by_id(RawEvidenceId.from_database(identity))
            require(record.subject_id==self.subject and record.source_session_id==self.session,'Foreign Recall Evidence')
            message_id=record.source_ref.to_database()
        else:
            message_id=identity
        # Header authorization precedes reading body/producer provenance.
        row=self.connection.execute('SELECT id,session_id,turn_id,role,type,version,status,recalled_at_ms,'
            'deleted_at_ms,delete_reason FROM messages WHERE id=?',(message_id,)).fetchone()
        require(row is not None and row['session_id']==self.session and row['type'] in ('text','link')
                and row['role']==('mori' if q.source=='mori_evidence' else 'silas'),'Foreign Recall Home reference')
        if not self.lifecycle(row,q.purpose):
            return None,'source_disclosure_denied'
        actual_version=record.current_head_version if q.source=='mori_evidence' else row['version']
        old_expression=(q.source=='accepted_silas_reply' and q.purpose=='historical_only'
                        and q.exact_version is not None and 1<=q.exact_version<=actual_version)
        if q.exact_version is not None and q.exact_version!=actual_version and not old_expression:
            return None,'source_version_unavailable'
        if q.source=='mori_evidence':
            before=EvidenceVersionPin.of(record)
            if current and q.purpose=='current_use':
                require(self.connection.in_transaction,'Current Evidence supply needs accepting transaction')
                decision=RawEvidenceRepository(self.reader).check_current_use(record.id,
                    EvidenceUse(EvidenceUsePurpose.SEMANTIC_CONTENT,time.time_ns()//1000000))
                if not decision.allowed or EvidenceVersionPin.of(decision.record)!=before:
                    return None,'evidence_pin_restricted'
            source=self.home.get(message_id)
            require(source is not None and source.client_id==record.source_client_id
                    and source.turn_id==record.source_turn_id,'Changed admitted Recall source')
            value=dict(kind=q.source,id=identity,version=record.current_head_version,
                lineage=record.source_lineage_version,pin=pin_value(before),content=source.content,
                provenance=dict(turn=record.source_turn_id,message=message_id),
                support=dict(kind='existing-evidence-root',ref=identity),accepted_at=record.ingested_at_ms)
        else:
            if self.connection.execute('SELECT 1 FROM home_reply_acceptances WHERE turn_id=?',(row['turn_id'],)).fetchone() is None:
                return None,'accepted_reply_witness_missing'
            acceptance,batch=read_completion(self.reader,row['turn_id'])
            source=next((r for r in batch if r['id']==identity),None)
            require(source is not None and source['version']==row['version'],'Changed accepted Recall reply')
            producer=_producer(self.reader,self.subject,acceptance)
            selected=q.exact_version if old_expression else source['version']
            try:
                witness=reply_version_witness(self.reader,self.subject,source,selected)
            except ValueError:
                return None,'source_version_unavailable'
            # Existing producer lineage is a reference, never a newly admitted
            # independent root. This view has expression authority only.
            value=dict(kind=q.source,id=identity,version=q.exact_version if old_expression else source['version'],accepted_version=1,
                content=message_value(source)['content'],
                provenance=dict(turn=source['turn_id'],message=identity,acceptance=acceptance_digest(acceptance)),
                support=dict(kind='expression-occurrence-only',producer=producer['status'],
                             scene=producer['scene'],snapshot=producer['snapshot'],
                             commit=producer['commit']['id'] if producer['commit'] else None,version_witness=witness),
                accepted_at=acceptance['completed_at_ms'])
        require(q.exact_version is None or value['version']==q.exact_version,'Source exact version changed')
        return value,'eligible' if q.purpose=='current_use' else 'historical_only'

    def scan(self,after=None):
        require(self.guard() is True and not self.connection.in_transaction,'Unissued Recall scan')
        w=self.work; matches=[]; checked=[]; rejected=[]; cursor=after; exhausted=False; reason='row_limit'
        if self.query.time_field=='occurred_at_ms' and (self.query.start is not None or self.query.end is not None):
            return dict(matches=[],checked=[],rejected=[],cursor=None,exhausted=False,reason='source_time_unknown')
        with w.snapshot(), w.sql():
            while w.rows<w.limits.rows:
                require(self.guard() is True,'Recall scan authority lost')
                count=min(w.limits.batch,w.limits.rows-w.rows)
                headers=self.home.recall_source_rows(self.subject,self.session,self.query,cursor,count)
                for row in headers:
                    # One maximum Home body allowance before fetching content.
                    # Limits are finite across batches, not per result matches.
                    if w.bytes+458752>w.limits.bytes:
                        return dict(matches=matches,checked=checked,rejected=rejected,cursor=cursor,
                                    exhausted=False,reason='byte_limit')
                    w.rows+=1
                    value,denial=self.read(row['source_id'])
                    if denial=='recall_byte_limit':
                        # Incomplete row: do not advance past it as a denial.
                        return dict(matches=matches,checked=checked,rejected=rejected,cursor=cursor,
                                    exhausted=False,reason='byte_limit')
                    if value is None:
                        rejected.append(dict(id=row['source_id'],version=row['source_version'],reason=denial))
                        checked.append([row['source_id'],row['source_version'],None])
                    else:
                        # Home permits 65536 characters, not 65536 UTF-8 bytes.
                        # Sixfold JSON escaping plus bounded provenance fits this
                        # source shape; the cumulative 8MiB allowance is unchanged.
                        raw=canonical(value).encode(); require(len(raw)<=458752,'Home source exceeds supported Recall shape')
                        checked.append([value['id'],value['version'],digest(value)])
                        stamp=value['accepted_at'] if self.query.time_field=='accepted_at_ms' else None
                        if signals(self.query,value['id'],value['content'],stamp) is not None:
                            matches.append(ChatMatch(value['id'],digest(value)))
                    cursor=(row['created_at_ms'],row['id'])
                if len(headers)<count:
                    exhausted,reason=True,'range_end'; break
        return dict(matches=matches,checked=checked,rejected=rejected,cursor=cursor,exhausted=exhausted,reason=reason)

    def candidates(self,scan,request):
        require(self.connection.in_transaction and self.guard() is True,'Recall final source transaction required')
        candidates=[]; denials=list(scan.get('rejected',[])); processed=0
        with self.work.sql():
            for match in scan['matches']:
                if self.work.gates>=self.work.limits.gates: break
                self.work.gate(); processed+=1
                value,denial=self.read(match.reference,current=True)
                if value is None:
                    denials.append(dict(id=match.reference,version=None,reason=denial)); continue
                require(digest(value)==match.source_digest,'Recall source changed between scan and supply')
                s=signals(self.query,value['id'],value['content'],value['accepted_at'] if self.query.time_field=='accepted_at_ms' else None)
                require(s is not None,'Recall matching source changed')
                candidates.append(dict(id=digest([request,value['kind'],value['id'],value['version']]),
                    source=dict(kind=value['kind'],id=value['id'],version=value['version']),
                    provenance=value['provenance'],support=value['support'],
                    exact_pin=value.get('pin'),signals=s,content=value['content'],content_digest=digest(value['content']),
                    method=METHOD,eligibility=self.query.purpose,competing=[]))
        return rank(candidates),denials,len(scan['matches'])-processed
