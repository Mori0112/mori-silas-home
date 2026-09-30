"""Controlled Memory acceptance: one canonical Commit, actual owner effects.

Composition is installed locally, never through a request's self-reported role.
This module does not implement Recall, Wake, presentation or automatic curation.
"""
import uuid

from ..db.connection import immediate_transaction
from . import memory as protocol
from .memory_repository import MemoryRepository
from .scene import SceneError, canonical, digest, require
from .dependency import DependencyError, DependencyInput, InputManifest, OwnerHeader, OwnerPin, pin_value
from .dependency_repository import DependencyRepository
from .dependency_gate import DependencyGate
from .cause_admission import CauseAdmission, CauseReceiptGate
from .cause_receipt import CauseRequest, CauseReceiptId, CauseUseRequirement, REQUEST_AUTHORITY_CONTRACT
from .cause_repository import CauseRepository
from .source_lineage import EvidenceUsePurpose
from .budget import issued
from .budget_repository import BudgetRepository
from .budget_dispatch import ControlledFixedAdapter
from .decision_scope import DecisionScopeRepository


class ControlledMemoryAdapter(ControlledFixedAdapter):
    capability = protocol.CAPABILITY

    def __init__(self, output):
        super().__init__(protocol.validate_output(output))

    def prepare(self, context, kind, policy):
        from .memory_input import MemoryMaterial
        if type(context) is not MemoryMaterial:
            return super().prepare(context,kind,policy)
        from .budget_dispatch import FrozenRequest
        from .budget import UNIT, decode, canonical as wire_canonical
        from .scene import decode as decode_material
        require(len(self.output)<=policy.output_limit, 'Controlled Memory output cannot fit before dispatch')
        return FrozenRequest(wire_canonical(dict(memory_input=decode_material(context.value,1048576),kind=kind,
            tools=decode(self.tools),output_limit=policy.output_limit,configuration=policy.configuration,
            capability=self.capability,unit=UNIT)).encode())


class MemoryComposition:
    def __init__(self, authorize, *, enabled=False, continuation_authority=None):
        require(callable(authorize), 'Memory composition needs its current scope authority')
        self.authorize, self.enabled = authorize, enabled
        self.continuation_authority = continuation_authority

    def permits(self, execution, operation, target):
        return (self.enabled is True and execution.access.capability == protocol.CAPABILITY
                and execution.authority() and self.authorize(execution.connection,
                    execution.access.subject, operation, target) is True)


class MemoryDependencyOwner:
    def __init__(self, coordinator, name, contract):
        self.c, self.name, self.contract = coordinator, name, contract

    @property
    def enabled(self):
        return self.c.execution.composition.enabled is True and self.c.composition.enabled is True

    def read(self, connection, pin):
        if (connection is not self.c.connection or pin.owner != self.name or pin.contract != self.contract
                or pin.subject != self.c.execution.access.subject):
            return None
        value = self.c.repository.record(pin)
        if value is None:
            return None
        current = True
        if pin.owner == 'memory':
            head = self.c.repository.head(protocol.MemoryId(pin.identity))
            current = head is not None and head['version'] == pin.version
        commit_row = connection.execute('SELECT id FROM mind_subjective_commits WHERE id=?', (value['commit'],)).fetchone()
        if commit_row is None:
            require(self.c.pin==pin and value['commit']==str(self.c.operation) and connection.in_transaction,
                    'Memory effect has no canonical Commit')
        elif self.c.read_pin is not None:
            # During current consumption, every visited Memory ancestor's
            # receipt must still qualify. This flag is deliberately absent in
            # the previous-version header check of a legitimate revision.
            from .scene import decode
            accepted = decode(connection.execute('SELECT data_json FROM mind_subjective_commits WHERE id=?',
                                                 (value['commit'],)).fetchone()[0],131072)
            receipt = CauseRepository(connection).bound(CauseReceiptId.parse(accepted['cause']))
            current = current and not CauseRepository(connection).revoked(receipt.request,receipt.roots,receipt.id)
        return OwnerHeader(pin,value['manifest'],current)

    def capture(self, connection, operation):
        require(connection is self.c.connection and operation == self.c.operation
                and self.c.valid() and self.c.pin.owner == self.name, 'Memory capture not authorized')
        return self.c.manifest

    def commit(self, connection, manifest):
        try:
            self.c.write(manifest)
        except SceneError as error:
            raise DependencyError(str(error)) from error

    def permits_use(self, operation, pin):
        return operation == self.c.operation and pin == self.c.pin and self.c.valid()

    def cause_requirement(self, operation, pin):
        if self.c.saved is None:
            return None
        purpose = EvidenceUsePurpose.SEMANTIC_CONTENT
        if self.c.saved['contract'] in ('formation-memory-commit-v1','formation-continuation-commit-v1'):
            from .formation_continuation import interpretation
            if interpretation(self.c.saved['output']) == 'expression-only':
                purpose = EvidenceUsePurpose.CAUSAL_HISTORY
        return CauseUseRequirement(CauseReceiptId.parse(self.c.saved['cause']), self.c.saved['cause_version'],purpose)

    def use(self, connection, operation, pin):
        raise SceneError('Memory use belongs to its final accepting sink')


class MemoryCoordinator:
    def __init__(self, execution):
        self.execution, self.connection = execution, execution.connection
        self.composition = execution.composition.memory
        require(self.composition is not None, 'Memory owner is not installed')
        self.scene = execution.permit.scene.encode()
        self.operation = uuid.UUID(protocol.identity(self.scene,'commit'))
        self.repository = MemoryRepository(self.connection)
        self.owners = {name: MemoryDependencyOwner(self,name,contract) for name,contract in (
            ('memory',protocol.CONTRACT),('memory-candidate',protocol.CANDIDATE),
            ('memory-disposition',protocol.DISPOSITION))}
        self.gate = DependencyGate(self.connection,owners=self.owners,cause_gate=CauseReceiptGate())
        self.saved = self.pin = self.manifest = self.output = None
        self.read_pin = None
        self.output_protocol = protocol
        if execution.access.capability == 'controlled-formation-v1':
            from . import formation
            if getattr(execution,'target_continuation',False):
                from . import formation_continuation
                self.output_protocol=formation_continuation
            else:
                self.output_protocol = formation
            self.gate = DependencyGate(self.connection,owners=self.owners,cause_gate=CauseReceiptGate(),
                                       formation=True,reply_authority=execution.reply_authority)

    def valid(self):
        e = self.execution
        if self.read_pin is not None:
            return self.composition.permits(e,'read-current',str(self.read_pin.identity))
        if self.output is None or not self.output['effects']:
            return False
        effect = self.output['effects'][0]
        if not self.composition.permits(e,effect['operation'],effect['target']):
            return False
        e.repo.check(e.access,e.permit,sealed=True)
        if e.home is not None:
            pins = self.saved['scope_pins'] if self.saved is not None else e.subjective_pins
            return DecisionScopeRepository(self.connection).current(e.access.subject,e.home.id,pins)
        return True

    def _proposal(self):
        if self.output_protocol.COMMIT == 'formation-memory-commit-v1':
            from .formation_runtime import configure_memory_proposal
            return configure_memory_proposal(self)
        e = self.execution
        effect = self.output['effects'][0]
        op = effect['operation']
        snapshot = e.repo.snapshot(e.permit.scene)
        source = InputManifest.decode(snapshot['manifest'])
        require(all(i['index'] < len(source.inputs) for i in effect['premises']), 'Unadmitted Memory premise')
        inputs = tuple(DependencyInput(source.inputs[i['index']].pin,EvidenceUsePurpose(i['role'])) for i in effect['premises'])
        if self.output_protocol.COMMIT=='formation-continuation-commit-v1':
            from .formation_continuation import captured_inputs
            inputs=captured_inputs(source,self.output)
        previous, excluded = None, ()
        self.candidate = None
        if op in ('adopt','retire-deferred','revise'):
            review = snapshot.get('review')
            require(type(review) is dict and review['identity']==effect['target']
                    and review['version']==effect['expected'], 'Target is outside accepted review scope')
            if op == 'revise':
                require(review['owner']=='memory', 'Wrong historical review target')
                previous = OwnerPin('memory',uuid.UUID(effect['target']),effect['expected'],protocol.CONTRACT,e.access.subject)
                old = self.repository.record(previous)
                require(old is not None, 'Missing historical Memory version')
                old_inputs = DependencyRepository(self.connection).get(previous).inputs
                require(all(n < len(old_inputs) for n in effect['excluded']), 'Unknown excluded old premise')
                excluded = tuple(old_inputs[n] for n in effect['excluded'])
            else:
                require(review['owner']=='memory-candidate' and effect['expected']==1, 'Wrong candidate review target')
                self.candidate = self.repository.candidate(protocol.CandidateId(uuid.UUID(effect['target'])),e.access.subject)
                lifecycle = self.repository.lifecycle(protocol.CandidateId(uuid.UUID(effect['target'])),e.access.subject)
                require(lifecycle['status']=='pending', 'Candidate already disposed')
                if op=='adopt':
                    require(any(i.pin==self.repository.pin(self.candidate) for i in inputs), 'Adoption must retain actual candidate premise')
                else:
                    require(all(i.pin!=self.repository.pin(self.candidate) for i in inputs),
                            'Retirement cannot adopt the historical candidate as a current premise')
        if op=='defer':
            count = self.connection.execute("SELECT COUNT(*) FROM mind_memory_candidate_heads WHERE subject_id=? AND status='pending'",
                                             (e.access.subject.to_database(),)).fetchone()[0]
            require(count < protocol.MAX_PENDING, 'Deferred candidate capacity reached')
            self.pin = OwnerPin('memory-candidate',uuid.UUID(protocol.identity(self.scene,'candidate')),1,protocol.CANDIDATE,e.access.subject)
        elif op=='retire-deferred':
            # This is the already-approved candidate lifecycle event, not a new
            # content owner or endorsement. Its accepted inputs are current B;
            # the precise old candidate is an immutable historical target.
            self.pin = OwnerPin('memory-disposition',uuid.UUID(protocol.identity(self.scene,'terminal')),1,protocol.DISPOSITION,e.access.subject)
        else:
            self.pin = OwnerPin('memory',previous.identity if previous else uuid.UUID(protocol.identity(self.scene,'memory')),
                                previous.version+1 if previous else 1,protocol.CONTRACT,e.access.subject)
        self.manifest = InputManifest(self.operation,self.pin,inputs,uuid.UUID(protocol.identity(self.scene,'capture')),
                                      e.access.configuration,previous,excluded)
        if self.output_protocol.COMMIT=='formation-continuation-commit-v1':
            from dataclasses import replace
            self.manifest=replace(self.manifest,profile='whole-mind-formation-dependency-v1',interpretation=self.output['interpretation'])

    def accept(self, output):
        self.output = self.output_protocol.validate_output(output)
        if not output['effects']:
            return None
        with immediate_transaction(self.connection):
            if not self.valid() or not self.execution.accepting('memory_accept'):
                return None
            old = self.repository.commit_for_scene(self.execution.permit.scene)
            if old is not None:
                require(canonical(old['output'])==canonical(output), 'Memory logical replay changed payload')
                return old
            self._proposal()
            result = self.gate._capture_in_transaction(self.pin.owner,self.operation)
            require(self.connection.in_transaction, 'SQLite aborted Memory accepting transaction')
            return self.repository.commit_for_scene(self.execution.permit.scene) if result.allowed else None

    def _event(self, status, manifest=None, memory=None):
        e = self.execution
        candidate = str(self.pin.identity) if status=='pending' else self.candidate['id']
        value = dict(contract=protocol.DISPOSITION if status=='retired' else 'memory-candidate-lifecycle-v1',
            id=protocol.identity(self.scene,'terminal' if status!='pending' else 'pending'),version=1,
            subject=e.access.subject.to_database(),candidate=candidate,commit=str(self.operation),scene=self.scene,
            status=status,memory=memory,accepted_at_ms=self.accepted_at,manifest=manifest.digest if manifest else None)
        self.connection.execute('INSERT INTO mind_memory_candidate_events VALUES(?,?,?,?,?,?,?,?,?)',
            (value['id'],candidate,1 if status=='pending' else 2,value['subject'],status,str(self.operation),
             str(manifest.operation) if manifest else None,canonical(value),digest(value)))
        return value

    def write(self, manifest):
        e = self.execution
        require(self.connection.in_transaction and self.valid() and manifest==self.manifest,
                'Lost Memory accepting authority')
        snapshot = e.repo.snapshot(e.permit.scene)
        attempt = str(e.home.attempt_no) if e.home else e.permit.attempt.encode()
        reservation_id = issued('reservation',[snapshot['chain'],attempt])
        reservation = BudgetRepository(self.connection).read(reservation_id)
        require(reservation is not None and reservation['state']=='settled'
                and reservation['subject']==e.access.subject.to_database(), 'Unverified Memory consumption')
        self.accepted_at = e.composition.clock()
        effect = self.output['effects'][0]
        op = effect['operation']
        if op=='retire-deferred':
            record = self._event('retired',manifest)
        else:
            record = dict(contract=self.pin.contract,id=str(self.pin.identity),version=self.pin.version,
                subject=e.access.subject.to_database(),commit=str(self.operation),scene=self.scene,manifest=manifest.digest,
                content=effect['content'],occurred_at_ms=effect['occurred_at_ms'],accepted_at_ms=self.accepted_at,
                kind='experience-v1',previous=manifest.previous.version if manifest.previous else None,
                origin_chain=BudgetRepository(self.connection).read(snapshot['chain'])['root'],
                presentation='presentation-not-installed')
            require(len(canonical(record).encode())<=protocol.MAX_RECORD_BYTES, 'Memory record exceeds bound')
            common = (record['subject'],record['commit'],str(manifest.operation),canonical(record),digest(record))
            if op=='defer':
                self.connection.execute('INSERT INTO mind_memory_candidates VALUES(?,?,?,?,?,?)',(record['id'],*common))
                self._event('pending')
            else:
                self.connection.execute('INSERT INTO mind_memory_versions VALUES(?,?,?,?,?,?,?)',(record['id'],record['version'],*common))
                if op=='adopt':
                    self._event('adopted',memory=pin_value(self.pin))
        e.composition.phase_hook('memory_owner_group')
        coordinator = self
        formation = self.output_protocol is not protocol
        purpose = EvidenceUsePurpose.CAUSAL_HISTORY if formation and manifest.interpretation=='expression-only' else EvidenceUsePurpose.SEMANTIC_CONTENT
        request = CauseRequest(uuid.UUID(protocol.identity(self.scene,'cause')),self.pin,manifest.digest,
            purpose,uuid.UUID(protocol.identity(self.scene,'cause-authorization')),e.access.configuration,
            profile='whole-mind-formation-cause-v1' if formation else 'whole-mind-cause-receipt-v1')
        # Cause scope is stable across owner versions. Rebuilding M/v2 with B
        # must preserve the earlier receipt lineage, not pretend to be a new
        # independent scope. The old root is not adopted into the new manifest.
        latest = CauseRepository(self.connection).latest(request.scope)
        if latest is not None:
            from dataclasses import replace
            request = replace(request,previous=CauseReceiptId.parse(latest[0]))
        class Authority:
            enabled = True
            contract = REQUEST_AUTHORITY_CONTRACT
            def admission(self, operation):
                return request if operation==request.operation and coordinator.valid() else None
        result = CauseAdmission(self.connection,owners=self.owners,authority=Authority(),formation=formation,
            reply_authority=e.reply_authority if formation else None)._admit_in_transaction(request.operation)
        require(result.admitted, 'Memory Cause acceptance refused')
        value = dict(contract=self.output_protocol.COMMIT,id=str(self.operation),scene=self.scene,subject=record['subject'],
            attempt=e.permit.attempt.encode(),fence=e.permit.fence,snapshot=e.repo.read(e.permit.scene)['sealed'],
            chain=snapshot['chain'],reservation=reservation_id,decision=None,output=self.output,
            scope_pins=e.subjective_pins if e.home else {},manifest=manifest.digest,cause=str(result.receipt.id),
            cause_version=CauseRepository(self.connection).receipt_version(result.receipt),result=pin_value(self.pin),
            accepted_at_ms=self.accepted_at)
        require(len(canonical(value).encode())<=131072, 'Memory Commit exceeds bound')
        self.connection.execute('INSERT INTO mind_subjective_commits VALUES(?,?,?,NULL,?,?)',
                                (value['id'],self.scene,value['subject'],canonical(value),digest(value)))

    def may_use(self, commit):
        require(self.connection.in_transaction, 'Memory use needs final accepting transaction')
        self.saved = self.repository.commit_for_scene(self.execution.permit.scene)
        require(self.saved is not None and canonical(self.saved)==canonical(commit), 'Unknown Memory operation use')
        self.output = commit['output']
        from .dependency import decode_pin
        self.pin = decode_pin(commit['result'])
        if not self.valid():
            return False
        return self.gate._use_in_transaction(self.operation,self.pin,preflight=True).allowed

    def current_input(self, pin):
        require(self.connection.in_transaction and pin.subject==self.execution.access.subject,
                'Current Memory input requires final same-Subject transaction')
        value = self.repository.record(pin)
        require(value is not None, 'Missing current Memory input')
        from .scene import SceneId
        self.saved = self.repository.commit_for_scene(SceneId(uuid.UUID(value['scene'])))
        self.read_pin = self.pin = pin
        return self.gate._use_in_transaction(self.operation,pin,preflight=True).allowed


def accept_output(execution, output):
    coordinator=MemoryCoordinator(execution)
    output = coordinator.output_protocol.validate_output(output)
    try:
        commit = coordinator.accept(output)
    except (SceneError, DependencyError):
        if output['reply_basis'] != 'independent':
            raise
        commit = None
    require(output['reply_basis']=='independent' or commit is not None,
            'Dependent Memory/operation confirmation cannot drop a rejected effect')
    return output, commit


def complete(execution, home, output, commit, messages):
    coordinator = MemoryCoordinator(execution)
    with immediate_transaction(execution.connection):
        def guard(connection, row, operation):
            return execution.accepting('reply') and (output['reply_basis']=='independent'
                or (commit is not None and coordinator.may_use(commit)))
        result = home.complete(execution.home.id,execution.home.attempt_no,messages,_scene_guard=guard)
        if result.applied:
            if output['reply_basis'] != 'independent':
                coordinator.repository.record_use(execution,commit,result.snapshot.silas_messages)
            execution.repo.advance(execution.access,execution.permit,'finish',dict(reason='home_reply_accepted'))
    return result
