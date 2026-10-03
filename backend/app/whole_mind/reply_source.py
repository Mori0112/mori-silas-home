"""Narrow accepted-expression view over Home, not another reply/body owner.

App composition issues exact ephemeral read scopes. The immutable binding is a
source identity/provenance record, never an assertion that the utterance is true.
No public history endpoint or caller-supplied message ID grants this authority.
"""
from dataclasses import dataclass
import json
import uuid

from ..db.connection import immediate_transaction
from ..db.reply_acceptance import read_completion, message_value, canonical, digest
from .identity import SubjectId, SubjectIdentityRepository
from .scene import require, scene_id
from .scene_repository import SceneRepository
from .source_lineage_storage import evidence_read_snapshot

CONTRACT = 'home-accepted-expression-v1'
CAPABILITY = 'controlled-formation-v1'
MAX_REPLIES = 16
MAX_GRANT_MS = 300000
_NAMESPACE = uuid.UUID('c7b681df-4774-5765-9377-445709bd5d1c')


@dataclass(frozen=True)
class ReplyReference:
    turn: str
    message: str
    version: int

    def __post_init__(self):
        require(all(type(v) is str and str(uuid.UUID(v)) == v for v in (self.turn, self.message)),
                'Exact canonical Home identities required')
        require(type(self.version) is int and self.version >= 1, 'Exact observed message version required')


@dataclass(frozen=True)
class ReplyReadScope:
    subject: SubjectId
    work: str
    configuration: str
    purpose: str
    references: tuple[ReplyReference, ...]
    issued_at: int
    expires_at: int
    capability: str = CAPABILITY

    def __post_init__(self):
        from .dependency import token
        require(type(self.subject) is SubjectId and self.capability == CAPABILITY, 'Unapproved source capability')
        token(self.work)
        token(self.configuration)
        require(self.purpose in ('historical-expression', 'current-expression', 'semantic-reuse'),
                'Unapproved expression purpose')
        require(type(self.references) is tuple and 1 <= len(self.references) <= MAX_REPLIES
                and all(type(r) is ReplyReference for r in self.references)
                and len({r.message for r in self.references}) == len(self.references), 'Unbounded/duplicate source scope')
        require(type(self.issued_at) is int and type(self.expires_at) is int
                and 0 <= self.issued_at < self.expires_at <= self.issued_at + MAX_GRANT_MS, 'Invalid source grant lifetime')


def binding_id(subject, message):
    return str(uuid.uuid5(_NAMESPACE, subject.to_database() + ':' + message))


def _producer(connection, subject, acceptance):
    # Ordinary legacy Home did not record the actual model input. Never infer it
    # from latest provider_context, adjacent messages, or a convenient old root.
    if acceptance['protocol'] == 'home-v1':
        return dict(status='unknown', scene=None, snapshot=None, manifest=None, commit=None)
    require(acceptance['protocol'] == 'scene-v1', 'Unknown producing Home protocol')
    identity = scene_id(subject, 'chat', acceptance['turn'])
    repo = SceneRepository(connection)
    state, snapshot = repo.read(identity), repo.snapshot(identity)
    require(state is not None and snapshot is not None and state['status'] == 'completed'
            and state['home_turn'] == acceptance['turn'] and state['home_attempt'] == acceptance['attempt']
            and state['subject'] == subject.to_database(), 'Incomplete producing Scene acceptance')
    # Do not install a nested progress handler here: callers' finite traversal
    # work budget must continue covering all owner reads on this connection.
    from .dependency import InputManifest
    from .dependency_repository import DependencyRepository
    from .budget import issued
    from .budget_repository import BudgetRepository
    manifest = InputManifest.decode(snapshot['manifest'])
    require(DependencyRepository(connection).get(manifest.target) == manifest, 'Missing producing input manifest')
    if state['capability'] == 'controlled-context-v1':
        from .context_producer import producer
        return producer(connection,subject,identity.encode(),state['sealed'])
    reservation = BudgetRepository(connection).read(issued('reservation',[snapshot['chain'],str(state['home_attempt'])]))
    require(reservation is not None and reservation['state'] == 'settled'
            and reservation['subject'] == subject.to_database(), 'Missing producing consumption record')
    if state['capability'] == 'controlled-memory-v1':
        from .memory_repository import MemoryRepository
        MemoryRepository(connection).commit_for_scene(identity)
    elif state['capability'] == 'controlled-formation-v1':
        from .formation_repository import FormationRepository
        require(FormationRepository(connection).result(identity) is not None,'Missing producing formation result')
    elif state['capability'] == 'controlled-recall-v1':
        from .recall_repository import RecallRepository
        require(RecallRepository(connection).for_scene(identity) is not None,'Missing producing Recall acceptance')
    elif state['capability'] in ('controlled-subjective-v1','controlled-action-v1'):
        from .subjective_commit import DecisionRepository
        DecisionRepository(connection).commit_for_scene(identity)
    else:
        require(state['capability'] == 'controlled-provider-v1', 'Producing capability reader is not installed')
    commit = connection.execute('SELECT id,digest FROM mind_subjective_commits WHERE scene_id=?',
                                (identity.encode(),)).fetchone()
    return dict(status='complete', scene=identity.encode(), snapshot=state['sealed'],
                manifest=snapshot['manifest'], commit=dict(commit) if commit else None)


class ReplySourceRepository:
    def __init__(self, connection):
        self.connection = connection

    @evidence_read_snapshot
    def reference(self, subject, ref, *, work=None):
        """Validate current or previously captured version, without granting use."""
        require(type(ref) is ReplyReference and type(subject) is SubjectId
                and SubjectIdentityRepository(self.connection).resolve_silas().id==subject,'Foreign reply Subject/reference')
        acceptance,batch=read_completion(self.connection,ref.turn)
        source=next((r for r in batch if r['id']==ref.message),None)
        require(source is not None,'Unaccepted reply identity')
        identity=binding_id(subject,ref.message)
        existing=self.connection.execute('SELECT id FROM mind_reply_bindings WHERE id=?',(identity,)).fetchone()
        value=self.read(identity,subject)[0] if existing else None
        supported=(source['version'],value['observed_version']) if value else (source['version'],)
        captured=False
        if value is not None and ref.version not in supported and ref.version<source['version']:
            from .formation_work import FormationWorkRepository
            captured=FormationWorkRepository(self.connection).captured_reference(subject,ref,work)
        require(ref.version in supported or captured,'Unaccepted/changed reply version')
        return acceptance,source,value

    @evidence_read_snapshot
    def read(self, identity, subject):
        """Exact historical audit, not a public content read or current-use grant."""
        require(type(subject) is SubjectId
                and SubjectIdentityRepository(self.connection).resolve_silas().id == subject, 'Foreign reply Subject')
        row = self.connection.execute('SELECT * FROM mind_reply_bindings WHERE id=?', (identity,)).fetchone()
        require(row is not None and row['subject_id'] == subject.to_database(), 'Missing/foreign accepted reply binding')
        raw = row['data_json']
        require(len(raw.encode()) <= 16384, 'Unbounded accepted reply binding')
        value = json.loads(raw)
        require(type(value) is dict and set(value) == {'contract','id','subject','turn','message','accepted_version',
                'observed_version','acceptance','producer','capture'} and value['contract'] == CONTRACT
                and value['id'] == row['id'] == binding_id(subject, row['message_id'])
                and value['subject'] == row['subject_id'] and value['message'] == row['message_id']
                and value['turn'] == row['turn_id'] and type(value['accepted_version']) is int
                and value['accepted_version'] == 1 and type(value['observed_version']) is int
                and value['observed_version'] >= 1 and canonical(value) == raw and digest(value) == row['digest'],
                'Corrupt accepted reply binding')
        acceptance, batch = read_completion(self.connection, value['turn'])
        source = next((r for r in batch if r['id'] == value['message']), None)
        require(source is not None and value['observed_version'] <= source['version']
                and value['acceptance'] == digest(acceptance)
                and canonical(value['producer']) == canonical(_producer(self.connection, subject, acceptance)),
                'Missing/changed reply acceptance or producing lineage')
        capture = value['capture']
        require(type(capture) is dict and set(capture) == {'work','configuration','purpose','issued_at','expires_at'}
                and capture['purpose'] in ('historical-expression','current-expression','semantic-reuse'),
                'Missing capture provenance')
        # Validate persisted grant shape without reviving its historical authority.
        ReplyReadScope(subject, capture['work'], capture['configuration'], capture['purpose'],
                       (ReplyReference(value['turn'], value['message'], value['observed_version']),),
                       capture['issued_at'], capture['expires_at'])
        return value, source

    def audit_recovery_state(self):
        subject = SubjectIdentityRepository(self.connection).resolve_silas().id
        count = 0
        for row in self.connection.execute('SELECT id FROM mind_reply_bindings ORDER BY id'):
            self.read(row[0], subject)
            count += 1
        return count


class ReplySourceReader:
    """Trusted internal composition port; not constructible from API JSON.

The issuer must bind guard to current deployment + exact work/read approval.
Each call rechecks it; a stored binding itself never authorizes another read.
"""
    def __init__(self, connection, scope, *, guard, clock, enabled=False):
        require(type(scope) is ReplyReadScope and callable(guard) and callable(clock)
                and enabled is True, 'Source issuer disabled')
        self.connection, self.scope = connection, scope
        self.guard, self.clock, self.enabled = guard, clock, enabled
        self.repository = ReplySourceRepository(connection)
        self._authority(scope)

    def _authority(self, scope):
        require(type(scope) is ReplyReadScope and scope == self.scope and self.enabled is True,
                'Unissued source scope')
        # Subject and exact scope precede guard/readback, which may inspect owners.
        require(SubjectIdentityRepository(self.connection).resolve_silas().id == scope.subject, 'Foreign reply Subject')
        now = self.clock()
        require(type(now) is int and scope.issued_at <= now < scope.expires_at, 'Expired source scope/clock regression')
        require(self.guard(self.connection, scope) is True, 'Current source authority lost')

    @staticmethod
    def _lifecycle(source, purpose):
        require(source['status'] == 'sent' and source['recalled_at_ms'] is None,
                'Recalled reply is not new formation material')
        require(source['deleted_at_ms'] is None or (
            purpose == 'historical-expression' and source['delete_reason'] == 'regenerated'),
            'Deleted/replaced reply is outside this current read purpose')

    def capture(self, scope):
        self._authority(scope)
        with immediate_transaction(self.connection):
            self._authority(scope)
            prepared = []
            # Validate the whole batch before any capture; a forged later member
            # cannot cause partial binding writes or domain effects.
            for ref in scope.references:
                acceptance,source,value = self.repository.reference(scope.subject,ref,work=scope.work)
                self._lifecycle(source, scope.purpose)
                identity = binding_id(scope.subject, ref.message)
                existing = value is not None
                if not existing:
                    value = dict(contract=CONTRACT, id=identity, subject=scope.subject.to_database(), turn=ref.turn,
                        message=ref.message, accepted_version=1, observed_version=ref.version, acceptance=digest(acceptance),
                        producer=_producer(self.connection, scope.subject, acceptance),
                        capture={k: getattr(scope,k) for k in ('work','configuration','purpose','issued_at','expires_at')})
                    require(len(canonical(value).encode()) <= 16384, 'Reply provenance exceeds supported bound')
                prepared.append((value, source, not existing))
            for value, _, fresh in prepared:
                if fresh:
                    self.connection.execute('INSERT INTO mind_reply_bindings VALUES(?,?,?,?,?,?)',
                        (value['id'],value['subject'],value['message'],value['turn'],canonical(value),digest(value)))
            return tuple(v['id'] for v, _, _ in prepared)

    def read(self, scope, identity):
        self._authority(scope)
        with immediate_transaction(self.connection):
            self._authority(scope)
            require(identity in {binding_id(scope.subject,r.message) for r in scope.references}, 'Reply outside exact grant')
            ref = next(r for r in scope.references if binding_id(scope.subject,r.message)==identity)
            _,source,value = self.repository.reference(scope.subject,ref,work=scope.work)
            require(value is not None and ref.turn==value['turn'],'Changed exact source reference')
            self._lifecycle(source, scope.purpose)
            # Semantic reuse requires the additional final Dependency/Cause
            # profile. This source view alone never certifies sentence content.
            require(scope.purpose != 'semantic-reuse', 'Semantic reuse requires composed final gate')
            return dict(message_value(source), accepted_version=1, source_binding=identity,
                        use='expression-occurrence-only', producer_status=value['producer']['status'])

    def permits_pin(self, connection, pin):
        """Final transaction port; this is a read grant, not an allowed snapshot."""
        from .dependency import ReplyExpressionPin
        require(connection is self.connection and connection.in_transaction, 'Final source transaction required')
        self._authority(self.scope)
        require(type(pin) is ReplyExpressionPin and pin.subject == self.scope.subject
                and str(pin.identity) in {binding_id(self.scope.subject,r.message) for r in self.scope.references},
                'Unissued expression pin')
        require((pin.use == 'semantic-reuse') == (self.scope.purpose == 'semantic-reuse'), 'Changed expression use')
        return True
