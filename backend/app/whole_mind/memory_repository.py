"""Memory-owned immutable history and independently checked projections.

Internal history readback is not a grant to use or present historical content.
Current reads are issued by the controlled Memory runtime and gated there.
"""
import uuid

from . import memory as protocol
from .scene import SceneId, canonical, decode, digest, require, attempt_id, MAX_ATTEMPTS
from .identity import SubjectId, SubjectIdentityRepository
from .dependency import OwnerPin, InputManifest
from .dependency_repository import DependencyRepository
from .cause_receipt import CauseReceiptId
from .cause_repository import CauseRepository
from .budget import issued
from .budget_repository import BudgetRepository
from .scene_repository import SceneRepository


class MemoryRepository:
    def __init__(self, connection):
        self.connection = connection

    @staticmethod
    def pin(value):
        names = {protocol.CONTRACT: 'memory', protocol.CANDIDATE: 'memory-candidate',
                 protocol.DISPOSITION: 'memory-disposition'}
        return OwnerPin(names[value['contract']], uuid.UUID(value['id']), value['version'],
                        value['contract'], SubjectId.from_database(value['subject']))

    @staticmethod
    def value(row, maximum=protocol.MAX_RECORD_BYTES):
        require(row is not None, 'Missing Memory owner record')
        value = decode(row['data_json'], maximum)
        require(digest(value) == row['digest'], 'Corrupt Memory owner digest')
        return value

    def record(self, pin):
        require(type(pin) is OwnerPin, 'Exact typed Memory owner pin required')
        tables = {'memory': ('mind_memory_versions', protocol.CONTRACT),
                  'memory-candidate': ('mind_memory_candidates', protocol.CANDIDATE),
                  'memory-disposition': ('mind_memory_candidate_events', protocol.DISPOSITION)}
        require(pin.owner in tables and pin.contract == tables[pin.owner][1], 'Unsupported Memory owner/version')
        table = tables[pin.owner][0]
        if pin.owner == 'memory':
            row = self.connection.execute(f'SELECT * FROM {table} WHERE id=? AND version=?',
                                          (str(pin.identity), pin.version)).fetchone()
        else:
            require(pin.version == 1, 'Unsupported candidate/disposition version')
            row = self.connection.execute(f'SELECT * FROM {table} WHERE id=?', (str(pin.identity),)).fetchone()
        if row is None:
            return None
        value = self.value(row)
        require(self.pin(value) == pin and value['subject'] == row['subject_id']
                and value['commit'] == row['commit_id'], 'Memory index/identity binding mismatch')
        manifest = DependencyRepository(self.connection).get(pin)
        require(value['manifest'] == manifest.digest and str(manifest.operation) == row['manifest_id'],
                'Missing Memory capture history')
        if pin.owner in ('memory', 'memory-candidate'):
            require(set(value) == {'contract','id','version','subject','commit','scene','manifest','content',
                    'occurred_at_ms','accepted_at_ms','kind','previous','origin_chain','presentation'}, 'Unknown Memory record shape')
            require(value['kind'] == 'experience-v1' and type(value['content']) is str and bool(value['content'])
                    and type(value['accepted_at_ms']) is int and value['accepted_at_ms'] >= 0
                    and (value['occurred_at_ms'] is None or type(value['occurred_at_ms']) is int)
                    and value['presentation'] == 'presentation-not-installed', 'Malformed accepted Memory content')
            require(value['previous'] == (pin.version-1 if pin.version > 1 else None), 'Memory version history broken')
        else:
            require(value['status'] == 'retired' and value['candidate'] == row['candidate_id']
                    and row['sequence'] == 2, 'Disposition is not a Memory/content endorsement')
        return value

    def head(self, identity):
        require(type(identity) is protocol.MemoryId, 'Typed MemoryId required')
        row = self.connection.execute('SELECT * FROM mind_memory_heads WHERE id=?', (identity.encode(),)).fetchone()
        if row is None:
            return None
        pin = OwnerPin('memory', identity.value, row['version'], protocol.CONTRACT, SubjectId.from_database(row['subject_id']))
        return self.record(pin)

    def recall_rows(self, subject, query, after, limit):
        """Internal owner primitive; issued enumeration is required by caller.

        This is not a public history/search endpoint or an authorization port.
        The surrounding search engine enforces cumulative VM/row/byte limits.
        Exact references use the existing primary key; time is never inferred.
        """
        from .recall import RecallQuery
        require(type(subject) is SubjectId and type(query) is RecallQuery
                and query.source == 'memory' and type(limit) is int and 1 <= limit <= 64,
                'Invalid Memory scan')
        where, params = ['m.subject_id=?'], [subject.to_database()]
        join = ''
        if query.purpose == 'current_use' and query.exact_version is None:
            join = ' JOIN mind_memory_heads h ON h.id=m.id AND h.version=m.version AND h.subject_id=m.subject_id'
        if query.exact is not None:
            where.append('m.id=?')
            params.append(query.exact)
        if query.exact_version is not None:
            where.append('m.version=?')
            params.append(query.exact_version)
        for operator, stamp in (('>=', query.start), ('<=', query.end)):
            if stamp is not None:
                # time_field is a closed RecallQuery enum, never arbitrary SQL.
                where.append(f"json_extract(m.data_json,'$.{query.time_field}'){operator}?")
                params.append(stamp)
        if after is not None:
            where.append('(m.id,m.version)>(?,?)')
            params.extend(after)
        params.append(limit)
        return self.connection.execute('SELECT m.* FROM mind_memory_versions m'+join+' WHERE '+
            ' AND '.join(where)+' ORDER BY m.id,m.version LIMIT ?', params).fetchall()

    def dependency_header(self, pin, subject, *, current_use=False, pending_pin=None, pending_commit=None):
        """Owner readback shared by write composition and a read-only consumer.

        This is structural readback, not an issued read permission. A caller must
        validate its Subject/scope before entering this owner. Only the existing
        accepting Memory writer supplies the explicit pending acceptance pair.
        """
        from .dependency import OwnerHeader
        from .cause_repository import CauseRepository
        from .cause_receipt import CauseReceiptId
        require(pin.subject == subject, 'Foreign Memory header')
        value = self.record(pin)
        if value is None:
            return None
        current = True
        if pin.owner == 'memory':
            head = self.head(protocol.MemoryId(pin.identity))
            current = head is not None and head['version'] == pin.version
        row = self.connection.execute('SELECT data_json FROM mind_subjective_commits WHERE id=?',
                                      (value['commit'],)).fetchone()
        if row is None:
            require(pending_pin == pin and pending_commit == value['commit'] and self.connection.in_transaction,
                    'Memory effect has no canonical Commit')
        elif current_use:
            accepted = decode(row[0], 131072)
            receipt = CauseRepository(self.connection).bound(CauseReceiptId.parse(accepted['cause']))
            current = current and not CauseRepository(self.connection).revoked(receipt.request, receipt.roots, receipt.id)
        return OwnerHeader(pin, value['manifest'], current)

    def candidate(self, identity, subject):
        require(type(identity) is protocol.CandidateId and type(subject) is SubjectId, 'Typed candidate/Subject required')
        row = self.connection.execute('SELECT subject_id FROM mind_memory_candidates WHERE id=?', (identity.encode(),)).fetchone()
        require(row is not None and row[0] == subject.to_database(), 'Foreign/missing candidate')
        return self.record(OwnerPin('memory-candidate', identity.value, 1, protocol.CANDIDATE, subject))

    def lifecycle(self, identity, subject):
        self.candidate(identity, subject)
        rows = self.connection.execute('SELECT * FROM mind_memory_candidate_events WHERE candidate_id=? ORDER BY sequence LIMIT 3',
                                       (identity.encode(),)).fetchall()
        require(1 <= len(rows) <= 2, 'Incomplete candidate lifecycle')
        values = []
        for n, row in enumerate(rows, 1):
            value = self.value(row, 16384)
            require(set(value)=={'contract','id','version','subject','candidate','commit','scene',
                    'status','memory','accepted_at_ms','manifest'}
                    and type(value['version']) is int and value['version']==1
                    and type(value['accepted_at_ms']) is int and 0<=value['accepted_at_ms']<=2**53-1,
                    'Unsupported candidate event shape/version')
            require(row['sequence'] == n and row['subject_id'] == subject.to_database()
                    and value['candidate'] == identity.encode() and value['subject'] == row['subject_id']
                    and value['commit'] == row['commit_id'] and value['status'] == row['status']
                    and value['id'] == row['id'], 'Candidate event index mismatch')
            require(value['status'] == 'pending' if n == 1 else value['status'] in ('adopted','retired'),
                    'Invalid candidate lifecycle')
            retired = value['status']=='retired'
            require(value['contract']==(protocol.DISPOSITION if retired else 'memory-candidate-lifecycle-v1')
                    and str(uuid.UUID(value['scene']))==value['scene']
                    and value['id']==protocol.identity(value['scene'],'pending' if n==1 else 'terminal')
                    and value['commit']==protocol.identity(value['scene'],'commit'), 'Changed candidate event identity')
            # Read only the canonical header here: calling commit_for_scene
            # would recursively ask for this same lifecycle. Full Commit audit
            # separately checks Scene/Budget/manifest/Cause acceptance history.
            header = self.connection.execute('SELECT * FROM mind_subjective_commits WHERE id=?',(value['commit'],)).fetchone()
            commit = self.value(header,131072)
            from .formation_continuation import output_protocol as resolve_protocol
            lifecycle_protocol=resolve_protocol(commit['contract'])
            require(header['decision_id'] is None
                    and commit['decision'] is None and commit['scene']==header['scene_id']==value['scene']
                    and commit['subject']==header['subject_id']==value['subject']
                    and commit['id']==value['commit'] and type(commit['accepted_at_ms']) is int
                    and commit['accepted_at_ms']==value['accepted_at_ms'], 'Candidate event/Commit binding mismatch')
            lifecycle_protocol.validate_output(commit['output'])
            require(len(commit['output']['effects'])==1, 'Candidate event has no accepted operation')
            op = commit['output']['effects'][0]
            expected_op = 'defer' if n==1 else 'retire-deferred' if retired else 'adopt'
            require(op['operation']==expected_op and (n==1 or (op['target']==identity.encode() and op['expected']==1)),
                    'Candidate event changed accepted operation')
            from .dependency import pin_value, decode_pin
            if n==1:
                expected_result = pin_value(OwnerPin('memory-candidate',identity.value,1,protocol.CANDIDATE,subject))
            elif retired:
                expected_result = pin_value(OwnerPin('memory-disposition',uuid.UUID(value['id']),1,protocol.DISPOSITION,subject))
            else:
                expected_result = pin_value(OwnerPin('memory',uuid.UUID(protocol.identity(value['scene'],'memory')),1,protocol.CONTRACT,subject))
            require(canonical(commit['result'])==canonical(expected_result)
                    and canonical(value['memory'])==canonical(expected_result if value['status']=='adopted' else None),
                    'Candidate event changed accepted result')
            if retired:
                manifest = DependencyRepository(self.connection).get(decode_pin(expected_result))
                require(value['manifest']==commit['manifest']==manifest.digest
                        and row['manifest_id']==str(manifest.operation)==value['commit'], 'Broken disposal manifest')
            else:
                require(value['manifest'] is None and row['manifest_id'] is None, 'Unexpected lifecycle manifest')
            values.append(value)
        head = self.connection.execute('SELECT * FROM mind_memory_candidate_heads WHERE id=?', (identity.encode(),)).fetchone()
        require(head is not None and (head['sequence'],head['subject_id'],head['status']) ==
                (len(rows),subject.to_database(),values[-1]['status']), 'Corrupt candidate projection')
        return values[-1]

    def commit_for_scene(self, scene):
        require(type(scene) is SceneId, 'Typed SceneId required')
        row = self.connection.execute('SELECT * FROM mind_subjective_commits WHERE scene_id=?', (scene.encode(),)).fetchone()
        if row is None:
            commit_id = protocol.identity(scene.encode(),'commit')
            for table in ('mind_memory_versions','mind_memory_candidates','mind_memory_candidate_events'):
                # Every accepted owner effect uses this deterministic Commit
                # identity. Existing UNIQUE indexes make absence bounded;
                # the independent full audit still checks all historical rows.
                require(self.connection.execute(f'SELECT 1 FROM {table} WHERE commit_id=?',
                                                (commit_id,)).fetchone() is None, 'Orphan Memory operation')
            return None
        commit = self.value(row, 131072)
        from .formation_continuation import output_protocol as resolve_protocol, interpretation
        output_protocol=resolve_protocol(commit.get('contract'))
        formation=output_protocol is not protocol
        formation_new=commit.get('contract')=='formation-memory-commit-v1'
        require(set(commit) == {'contract','id','scene','subject','attempt','fence','snapshot','chain','reservation',
                'decision','output','scope_pins','manifest','cause','cause_version','result','accepted_at_ms'}
                and commit['contract'] == output_protocol.COMMIT and row['decision_id'] is None and commit['decision'] is None
                and commit['id'] == row['id'] == protocol.identity(scene.encode(), 'commit')
                and commit['scene'] == row['scene_id'] == scene.encode() and commit['subject'] == row['subject_id'],
                'Memory Commit header mismatch')
        output_protocol.validate_output(commit['output'])
        require(len(commit['output']['effects']) == 1, 'Accepted Memory Commit has no operation')
        from .dependency import decode_pin
        pin = decode_pin(commit['result'])
        require(type(pin) is OwnerPin and pin.subject.to_database() == commit['subject'], 'Foreign Memory result')
        record = self.record(pin)
        require(record is not None and record['commit'] == commit['id'] and record['scene'] == scene.encode()
                and record['manifest'] == commit['manifest'] and record['accepted_at_ms'] == commit['accepted_at_ms'],
                'Memory Commit/effect mismatch')
        op = commit['output']['effects'][0]
        expected_owner = 'memory-candidate' if op['operation']=='defer' else (
            'memory-disposition' if op['operation']=='retire-deferred' else 'memory')
        require(pin.owner == expected_owner, 'Operation/result type mismatch')
        if pin.owner != 'memory-disposition':
            require(record['content'] == op['content'] and record['occurred_at_ms'] == op['occurred_at_ms'],
                    'Accepted content/output mismatch')
        state = SceneRepository(self.connection).read(scene)
        snapshot = SceneRepository(self.connection).snapshot(scene)
        require(state is not None and snapshot is not None and state['capability'] == output_protocol.CAPABILITY
                and state['subject'] == commit['subject'] and state['sealed'] == commit['snapshot']
                and snapshot['chain'] == commit['chain'], 'Memory Commit/Scene mismatch')
        from .dependency import DependencyInput
        from .source_lineage import EvidenceUsePurpose
        source = InputManifest.decode(snapshot['manifest'])
        manifest = DependencyRepository(self.connection).get(pin)
        require(all(p['index']<len(source.inputs) for p in op['premises']), 'Unknown accepted Memory premise')
        expected_inputs = tuple(DependencyInput(source.inputs[p['index']].pin,EvidenceUsePurpose(p['role'])) for p in op['premises'])
        if formation:
            from .formation_continuation import captured_inputs
            expected_inputs=captured_inputs(source,commit['output'])
        require(manifest.inputs==expected_inputs and str(manifest.operation)==commit['id']
                and str(manifest.capture_event)==protocol.identity(scene.encode(),'capture')
                and manifest.configuration==state['configuration'], 'Memory manifest/output mismatch')
        if formation_new:
            selected = {p['index'] for p in op['premises']}
            excluded = op['excluded']
            require(selected | set(excluded) == set(range(len(source.inputs)))
                    and not manifest.excluded
                    and manifest.profile == 'whole-mind-formation-dependency-v1'
                    and manifest.interpretation == interpretation(commit['output']),
                    'Incomplete actual formation input/disposition')
        if formation:
            require(manifest.profile=='whole-mind-formation-dependency-v1'
                    and manifest.interpretation==interpretation(commit['output']),'Changed formation use interpretation')
        if op['operation']=='revise':
            previous = OwnerPin('memory',uuid.UUID(op['target']),op['expected'],protocol.CONTRACT,pin.subject)
            old_inputs = DependencyRepository(self.connection).get(previous).inputs
            require(all(n<len(old_inputs) for n in op['excluded']) and manifest.previous==previous
                    and pin.identity==previous.identity and pin.version==previous.version+1
                    and manifest.excluded==tuple(old_inputs[n] for n in op['excluded']), 'Revision silently replaced history')
        else:
            kind = 'candidate' if op['operation']=='defer' else 'terminal' if op['operation']=='retire-deferred' else 'memory'
            require(str(pin.identity)==protocol.identity(scene.encode(),kind) and pin.version==1
                    and manifest.previous is None and (formation_new or not manifest.excluded), 'Unexpected new Memory identity/history')
        if op['operation'] in ('adopt','revise','retire-deferred'):
            review = snapshot.get('review')
            require(review is not None and review['identity']==op['target'] and review['version']==op['expected']
                    and snapshot['operation']==op['operation'], 'Effect changed admitted historical target')
        chain = BudgetRepository(self.connection).read(snapshot['chain'])
        if pin.owner!='memory-disposition':
            require(chain is not None and record['origin_chain']==chain['root'], 'Changed original Memory budget root')
        require(type(commit['fence']) is int and 1 <= commit['fence'] <= MAX_ATTEMPTS
                and commit['attempt'] == attempt_id(scene.encode(),commit['fence']).encode(), 'Invalid Memory accepting fence')
        accepted = self.connection.execute("SELECT * FROM mind_scene_events WHERE scene_id=? "
            "AND json_extract(state_json,'$.attempt')=? AND json_extract(state_json,'$.fence')=? "
            "AND json_extract(state_json,'$.status')='running' AND json_extract(state_json,'$.sealed')=? LIMIT 1",
            (scene.encode(),commit['attempt'],commit['fence'],commit['snapshot'])).fetchone()
        require(accepted is not None, 'Missing Memory accepting Scene history')
        _, accepted = SceneRepository.event(accepted)
        attempt = str(accepted['home_attempt']) if accepted['home_turn'] else accepted['attempt']
        reservation = BudgetRepository(self.connection).read(commit['reservation'])
        require(reservation is not None and reservation['state']=='settled' and reservation['subject']==commit['subject']
                and commit['reservation']==issued('reservation',[commit['chain'],attempt])
                and reservation['binding']['attempt']==attempt and reservation['binding']['epoch']==accepted['epoch']
                and reservation['binding']['configuration']==accepted['configuration'], 'Missing Memory generation consumption')
        receipt = CauseRepository(self.connection).bound(CauseReceiptId.parse(commit['cause']))
        require(receipt.request.target == pin and receipt.request.manifest_digest == commit['manifest']
                and type(commit['cause_version']) is int and commit['cause_version']==1,
                'Missing Memory Cause acceptance history')
        if formation:
            require(receipt.request.profile == 'whole-mind-formation-cause-v1'
                    and receipt.request.purpose.value == ('causal_history' if manifest.interpretation=='expression-only' else 'semantic_content'),
                    'Changed formation Cause use scope')
        if state['home_turn']:
            from .decision_scope import DecisionScopeRepository, required_scopes
            require(set(commit['scope_pins']) == set(required_scopes(state['home_turn'])), 'Missing Memory reply scope history')
            for scope, generation in commit['scope_pins'].items():
                old = self.connection.execute('SELECT * FROM mind_decision_scope_events WHERE subject_id=? AND scope=? AND generation=?',
                                             (commit['subject'],scope,generation)).fetchone()
                require(old is not None and not DecisionScopeRepository.read_row(old)['blocked'], 'Invalid Memory accepted scope')
        else:
            require(commit['scope_pins'] == {}, 'Nonchat cannot invent Home reply scopes')
        if op['operation'] in ('defer','adopt','retire-deferred'):
            candidate_id = pin.identity if op['operation']=='defer' else uuid.UUID(op['target'])
            lifecycle = self.lifecycle(protocol.CandidateId(candidate_id), pin.subject)
            sequence = 1 if op['operation']=='defer' else 2
            event = self.connection.execute('SELECT * FROM mind_memory_candidate_events WHERE candidate_id=? AND sequence=?',
                                           (str(candidate_id),sequence)).fetchone()
            require(event is not None and event['commit_id']==commit['id'], 'Missing atomic candidate lifecycle')
            if op['operation']=='adopt':
                require(self.value(event)['memory'] == commit['result'], 'Candidate adoption result mismatch')
        return commit

    def record_use(self, execution, commit, messages):
        require(self.connection.in_transaction, 'Memory use requires final accepting transaction')
        value = dict(contract='memory-operation-use-v1',scene=execution.permit.scene.encode(),commit=commit['id'],
            subject=commit['subject'],result=commit['result'],basis=commit['output']['reply_basis'],
            attempt=execution.permit.attempt.encode(),fence=execution.permit.fence,
            reply_digest=digest(commit['output']['reply']),messages=[m.id for m in messages],
            turn=execution.home.id if execution.home else None)
        self.connection.execute('INSERT INTO mind_memory_uses VALUES(?,?,?,?,?)',
            (value['scene'],value['commit'],value['turn'],canonical(value),digest(value)))

    def read_use(self, row):
        from ..turn_service import _normalize_provider_output
        value = self.value(row,16384)
        require(set(value)=={'contract','scene','commit','subject','result','basis','attempt','fence','reply_digest','messages','turn'}
                and value['contract']=='memory-operation-use-v1' and value['scene']==row['scene_id']
                and value['commit']==row['commit_id'] and value['turn']==row['turn_id'], 'Memory use binding mismatch')
        commit = self.commit_for_scene(SceneId(uuid.UUID(value['scene'])))
        require(commit is not None and value['commit']==commit['id'] and value['subject']==commit['subject']
                and canonical(value['result'])==canonical(commit['result']) and value['basis']==commit['output']['reply_basis']
                and value['basis'] in ('memory','operation') and value['reply_digest']==digest(commit['output']['reply']),
                'Memory use does not match accepted operation')
        event = self.connection.execute("SELECT * FROM mind_scene_events WHERE scene_id=? "
            "AND json_extract(state_json,'$.attempt')=? AND json_extract(state_json,'$.fence')=? "
            "AND json_extract(state_json,'$.status')='completed' LIMIT 1",
            (value['scene'],value['attempt'],value['fence'])).fetchone()
        require(event is not None, 'Missing completed Memory use Scene')
        _, state = SceneRepository.event(event)
        require(type(value['fence']) is int and state['home_turn']==value['turn'], 'Memory use/Scene mismatch')
        if value['turn']:
            home = self.connection.execute('SELECT status,attempt_no FROM turns WHERE id=?',(value['turn'],)).fetchone()
            require(home is not None and tuple(home)==('completed',state['home_attempt']), 'Missing Memory Home use')
            rows = self.connection.execute("SELECT * FROM messages WHERE turn_id=? AND role='silas' ORDER BY created_at_ms,id", (value['turn'],)).fetchall()
            expected = _normalize_provider_output(commit['output']['reply'])
            require([r['id'] for r in rows]==value['messages'] and len(rows)==len(expected), 'Missing actual Memory reply sink')
            import json
            for actual, accepted in zip(rows,expected):
                recalled = actual['recalled_at_ms'] is not None
                require((actual['status']=='recalled')==recalled, 'Corrupt recalled Memory reply')
                content = actual['original_content'] if recalled else actual['content']
                require(content==accepted.content and actual['type']==accepted.type
                        and canonical(json.loads(actual['metadata_json']))==canonical(accepted.metadata), 'Changed Memory reply history')
        else:
            require(value['messages']==[], 'Nonchat cannot fabricate Home message use')
        return value

    def audit_recovery_state(self):
        subject = SubjectIdentityRepository(self.connection).resolve_silas().id
        counts = []
        for table, owner, contract in (('mind_memory_versions','memory',protocol.CONTRACT),
                                       ('mind_memory_candidates','memory-candidate',protocol.CANDIDATE)):
            count = 0
            for row in self.connection.execute(f'SELECT * FROM {table} ORDER BY id'):
                pin = OwnerPin(owner,uuid.UUID(row['id']),row['version'] if owner=='memory' else 1,contract,subject)
                value = self.record(pin)
                commit = self.commit_for_scene(SceneId(uuid.UUID(value['scene'])))
                require(commit is not None and commit['id']==value['commit'], 'Orphan Memory effect')
                count += 1
            counts.append(count)
        heads = 0
        for row in self.connection.execute('SELECT * FROM mind_memory_heads ORDER BY id'):
            require(row['subject_id']==subject.to_database(), 'Foreign Memory head')
            value = self.head(protocol.MemoryId(uuid.UUID(row['id'])))
            shape = self.connection.execute('SELECT COUNT(*),MIN(version),MAX(version) FROM mind_memory_versions WHERE id=?', (row['id'],)).fetchone()
            require(tuple(shape)==(value['version'],1,value['version']), 'Incomplete Memory version sequence')
            heads += 1
        require(heads == self.connection.execute('SELECT COUNT(DISTINCT id) FROM mind_memory_versions').fetchone()[0], 'Missing Memory projection')
        events = 0
        for row in self.connection.execute('SELECT id FROM mind_memory_candidates ORDER BY id'):
            terminal = self.lifecycle(protocol.CandidateId(uuid.UUID(row[0])),subject)
            if terminal['status'] != 'pending':
                self.commit_for_scene(SceneId(uuid.UUID(terminal['scene'])))
            events += 1 if terminal['status']=='pending' else 2
        require(events == self.connection.execute('SELECT COUNT(*) FROM mind_memory_candidate_events').fetchone()[0], 'Orphan candidate event')
        require(counts[1] == self.connection.execute('SELECT COUNT(*) FROM mind_memory_candidate_heads').fetchone()[0], 'Orphan candidate head')
        uses = 0
        for row in self.connection.execute('SELECT * FROM mind_memory_uses ORDER BY scene_id'):
            self.read_use(row)
            uses += 1
        for row in self.connection.execute("SELECT scene_id FROM mind_subjective_commits WHERE decision_id IS NULL"):
            commit = self.commit_for_scene(SceneId(uuid.UUID(row[0])))
            state = SceneRepository(self.connection).read(SceneId(uuid.UUID(row[0])))
            if state['status']=='completed' and commit['output']['reply_basis']!='independent':
                require(self.connection.execute('SELECT 1 FROM mind_memory_uses WHERE scene_id=?',(row[0],)).fetchone() is not None,
                        'Completed dependent result lacks actual use linkage')
        return counts[0], heads, counts[1], events, counts[1], uses
