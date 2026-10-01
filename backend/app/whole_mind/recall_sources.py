"""Narrow owner read views. No Memory writer and no source admission/backfill."""
from dataclasses import dataclass
from contextlib import contextmanager, nullcontext
import uuid

from . import memory
from .scene import SceneId, canonical, decode, require
from .identity import CANONICAL_SILAS_SUBJECT_ID, SubjectId
from .dependency import OwnerPin, OwnerHeader
from .dependency_repository import DependencyRepository
from .dependency_gate import DependencyGate
from .cause_admission import CauseReceiptGate
from .cause_receipt import CauseReceiptId, CauseUseRequirement
from .cause_repository import CauseRepository
from .memory_repository import MemoryRepository
from .source_lineage import EvidenceUsePurpose
from .formation_material import FormationMaterialRepository, CONTRACT as MATERIAL
from .reply_source import ReplySourceRepository, ReplySourceReader


@dataclass(frozen=True)
class MemoryRead:
    record: str
    commit: str
    purpose: str


class MemoryReadView:
    """Trusted composition grants exact top-level reads plus ancestor validation.

    authorize(pin, purpose) is installed by the Recall issuer, not parsed from a
    proposal. Ancestor validation can inspect retained lineage but never returns
    a second result body or grants a broad search of candidates/materials.
    """
    def __init__(self, connection, subject, authorize, *, enabled=False, work=None):
        require(enabled is True and type(subject) is SubjectId
                and subject == CANONICAL_SILAS_SUBJECT_ID and callable(authorize), 'Memory read view disabled/foreign')
        self.connection, self.subject, self.authorize, self.enabled = connection, subject, authorize, enabled
        from .recall_scan import SearchReadConnection
        self.read_connection = SearchReadConnection(work) if work is not None else connection
        self.repository = MemoryRepository(self.read_connection)
        self.work = work
        require(work is None or work.connection is connection, 'Foreign search work counter')
        self.operation = uuid.uuid4()
        self.target = self.saved = None
        self.result = None
        self.denial_reason = None
        owners = {name: _MemoryReadOwner(self, name, contract) for name, contract in (
            ('memory', memory.CONTRACT), ('memory-candidate', memory.CANDIDATE),
            ('memory-disposition', memory.DISPOSITION))}
        owners['formation-material'] = _MaterialReadOwner(self)
        self.gate = _RecallDependencyGate(self.read_connection, owners=owners, cause_gate=CauseReceiptGate(),
                         formation=True, reply_authority=self.reply_authority, work=work)

    def permitted(self, pin, purpose):
        return (self.enabled is True and type(pin) is OwnerPin and pin.subject == self.subject
                and self.authorize(pin, purpose) is True)

    def read(self, pin, purpose):
        from .recall_scan import SearchByteLimit
        try:
            return self._read(pin,purpose)
        except SearchByteLimit:
            self.denial_reason = 'recall_byte_limit'
            return None,'recall_byte_limit'

    def _read(self, pin, purpose):
        self.result = None
        self.denial_reason = None
        require(type(pin) is OwnerPin and pin.owner == 'memory' and self.permitted(pin, purpose),
                'Memory read not issued')
        require(self.connection.in_transaction, 'Final owner read needs accepting transaction')
        if self.work is not None:
            self.work.gate()
        with self.work.sql() if self.work is not None else nullcontext():
            record = self.repository.record(pin)
            require(record is not None, 'Missing Memory owner record')
            self.saved = self.repository.commit_for_scene(SceneId(uuid.UUID(record['scene'])))
            require(self.saved is not None, 'Missing Memory acceptance')
            self.target = pin
            if purpose == 'current_use':
                decision = self.gate._use_in_transaction(self.operation, pin, preflight=True)
                if not decision.allowed:
                    return None, decision.reason
            else:
                require(purpose == 'historical_only', 'Unknown Memory read purpose')
                if not historical_disclosure(self.read_connection,pin,self.subject):
                    return None,'historical_source_disclosure_denied'
        self.result = MemoryRead(canonical(record), canonical(self.saved), purpose)
        return self.result, 'eligible' if purpose == 'current_use' else 'historical_only'

    def reply_authority(self, connection, pin):
        require(connection is self.read_connection and pin.subject == self.subject and self.target is not None,
                'Foreign expression validation')
        if not self.permitted(self.target, 'current_use'):
            return False
        value, source = ReplySourceRepository(self.read_connection).read(str(pin.identity), self.subject)
        ReplySourceReader._lifecycle(source, 'semantic-reuse' if pin.use == 'semantic-reuse' else 'historical-expression')
        return True


class _RecallDependencyGate(DependencyGate):
    """Keep F1's local traversal limits AND Recall's aggregate VM allowance.

    The existing gate deliberately owns SQLite's single progress callback. This
    narrow composition restores our callback after each gate phase; installing
    only an outer callback would silently lose it after the first dependency.
    No change to F1 gate decisions, roles, restriction or recovery semantics.
    """
    def __init__(self, *args, work=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.work = work

    @contextmanager
    def _budget(self, traversal):
        if self.work is None:
            with super()._budget(traversal):
                yield
            return
        require(self.work.active, 'Dependency check outside aggregate search budget')
        def progress():
            local, aggregate = traversal.progress(), self.work.progress()
            return int(bool(local or aggregate))
        self.connection.set_progress_handler(progress, 100)
        try:
            yield
        finally:
            self.connection.set_progress_handler(self.work.progress, 100)


def historical_disclosure(connection,pin,subject):
    """Retained history is not permission to redisclose withdrawn chat material.

    Do not require past premises to be current truths. Traverse only the stored
    actual direct inputs, not previous/excluded revisions or a materialized
    closure. This narrow read protection neither deletes nor invalidates owners.
    """
    from .source_lineage import EvidenceVersionPin
    from .dependency import ReplyExpressionPin
    from .raw_evidence_repository import RawEvidenceRepository
    from ..db.repositories import MessageRepository
    seen,active=set(),set()
    def walk(item,depth):
        require(depth<=16 and len(seen)<64 and item not in active,'Historical disclosure traversal bound/cycle')
        if item in seen: return True
        seen.add(item); active.add(item)
        try:
            if type(item) is EvidenceVersionPin:
                record=RawEvidenceRepository(connection).get_by_id(item.evidence_id)
                require(record.subject_id==subject,'Foreign historical Evidence')
                message=MessageRepository(connection).get(record.source_ref.to_database())
                return (message is not None and message.status!='recalled'
                        and message.recalled_at_ms is None and message.deleted_at_ms is None)
            if type(item) is ReplyExpressionPin:
                _,source=ReplySourceRepository(connection).read(str(item.identity),subject)
                return source['status']=='sent' and source['recalled_at_ms'] is None and (
                    source['deleted_at_ms'] is None or source['delete_reason']=='regenerated')
            require(type(item) is OwnerPin and item.subject==subject,'Foreign historical owner')
            if item.owner in ('memory','memory-candidate','memory-disposition'):
                require(MemoryRepository(connection).record(item) is not None,'Missing historical Memory')
            elif item.owner=='formation-material':
                require(FormationMaterialRepository(connection).read(item) is not None,'Missing historical material')
            else:
                raise ValueError('Historical owner reader missing')
            manifest=DependencyRepository(connection).get(item)
            return all(walk(child.pin,depth+1) for child in manifest.inputs)
        finally:
            active.remove(item)
    return walk(pin,0)


class _MemoryReadOwner:
    def __init__(self, view, name, contract):
        self.view, self.name, self.contract = view, name, contract

    @property
    def enabled(self):
        return self.view.enabled is True

    def read(self, connection, pin):
        v = self.view
        require(connection is v.read_connection and pin.owner == self.name and pin.contract == self.contract
                and v.target is not None and v.permitted(v.target, 'current_use'), 'Unissued Memory validation')
        return v.repository.dependency_header(pin, v.subject, current_use=True)

    def permits_use(self, operation, pin):
        return operation == self.view.operation and pin == self.view.target and self.view.permitted(pin, 'current_use')

    def cause_requirement(self, operation, pin):
        commit = self.view.saved
        require(self.permits_use(operation, pin) and commit is not None, 'Unissued cause validation')
        manifest = DependencyRepository(self.view.read_connection).get(pin)
        purpose = (EvidenceUsePurpose.CAUSAL_HISTORY if manifest.interpretation == 'expression-only'
                   else EvidenceUsePurpose.SEMANTIC_CONTENT)
        return CauseUseRequirement(CauseReceiptId.parse(commit['cause']), commit['cause_version'], purpose)

    def capture(self, *args):
        raise ValueError('Read-only Memory view')

    commit = capture
    use = capture


class _MaterialReadOwner:
    contract = MATERIAL

    def __init__(self, view):
        self.view = view

    @property
    def enabled(self):
        return self.view.enabled is True

    def read(self, connection, pin):
        v = self.view
        require(connection is v.read_connection and pin.subject == v.subject and v.target is not None
                and v.permitted(v.target, 'current_use'), 'Unissued material ancestor validation')
        value = FormationMaterialRepository(v.read_connection).read(pin)
        return OwnerHeader(pin, value['manifest'], True) if value else None


def memory_candidate(view, accepted, query, request_id):
    from .recall_scan import SearchByteLimit
    try:
        return _memory_candidate(view,accepted,query,request_id)
    except SearchByteLimit:
        view.denial_reason='recall_byte_limit'
        return None


def _memory_candidate(view, accepted, query, request_id):
    """No root duplication: refer to canonical manifests/receipts, never mint one."""
    from .recall import digest, signals, METHOD
    require(type(accepted) is MemoryRead and view.result is accepted
            and query.purpose == accepted.purpose and view.connection.in_transaction,
            'Candidate must bind the same exact successful read and purpose')
    record = decode(accepted.record, memory.MAX_RECORD_BYTES)
    pin = view.repository.pin(record)
    # A read token is not reusable permission. Recheck the current owner/gates
    # before supplying; a normal denial must be committed, not thrown away.
    current, _ = view.read(pin, query.purpose)
    if current is None:
        return None
    require(current.record == accepted.record and current.commit == accepted.commit,
            'Candidate acceptance changed')
    signal = signals(query, record['id'], record['content'], record[query.time_field])
    if signal is None:
        return None
    commit = decode(current.commit, 131072)
    with view.work.sql() if view.work is not None else nullcontext():
        manifest = DependencyRepository(view.read_connection).get(pin)
        CauseRepository(view.read_connection).bound(CauseReceiptId.parse(commit['cause']))
    return render_memory_candidate(record,commit,manifest,query,request_id)


def render_memory_candidate(record,commit,manifest,query,request_id):
    """Pure encoding only. Calling this function does not authorize disclosure."""
    from .recall import digest, signals, METHOD
    signal=signals(query,record['id'],record['content'],record[query.time_field])
    require(signal is not None,'Historical candidate does not match accepted query')
    # Bounded content is explicit; it never changes the canonical owner content.
    raw = record['content'].encode('utf-8')
    source = dict(kind='memory', id=record['id'], version=record['version'], contract=record['contract'])
    return dict(id=digest([request_id, source]), source=source,
                provenance=dict(commit=commit['id'], scene=record['scene']),
                dependency=str(manifest.operation), cause=commit['cause'], cause_version=commit['cause_version'],
                interpretation=manifest.interpretation, method=METHOD, signals=signal,
                eligibility=query.purpose, content=record['content'], content_digest=digest(record['content']),
                slice=[0, len(raw)], competing=[])
