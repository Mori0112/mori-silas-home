"""Accepted processing receipts, including zero-effect choices, not inner facts."""
from . import formation as protocol
from .scene import SceneId, canonical, decode, digest, require, attempt_id
from .scene_repository import SceneRepository
from .memory_repository import MemoryRepository
from .budget_repository import BudgetRepository
from .budget import issued
from .source_lineage_storage import evidence_read_snapshot


class FormationRepository:
    def __init__(self, connection):
        self.connection = connection

    @evidence_read_snapshot
    def result(self, scene):
        require(type(scene) is SceneId,'Typed formation Scene required')
        row = self.connection.execute('SELECT * FROM mind_formation_results WHERE scene_id=?',(scene.encode(),)).fetchone()
        if row is None: return None
        value = decode(row['data_json'],131072)
        require(set(value) == {'contract','scene','subject','attempt','fence','snapshot','chain','reservation','commit',
                'output','accepted_at_ms','scope_pins','operation_status'} and value['contract'] == protocol.RESULT
                and value['scene'] == row['scene_id'] == scene.encode() and value['subject'] == row['subject_id']
                and value['commit'] == row['commit_id'] and digest(value) == row['digest'],'Corrupt formation result')
        protocol.validate_output(value['output'])
        state = SceneRepository(self.connection).read(scene)
        snapshot = SceneRepository(self.connection).snapshot(scene)
        require(state is not None and snapshot is not None and state['capability'] == protocol.CAPABILITY
                and value['subject'] == state['subject'] and value['snapshot'] == state['sealed']
                and value['chain'] == snapshot['chain'],'Result/input binding mismatch')
        require(type(value['fence']) is int and value['attempt'] == attempt_id(scene.encode(),value['fence']).encode()
                and type(value['accepted_at_ms']) is int and value['accepted_at_ms'] >= 0,'Bad accepting attempt/time')
        event = self.connection.execute("SELECT * FROM mind_scene_events WHERE scene_id=? "
            "AND json_extract(state_json,'$.attempt')=? AND json_extract(state_json,'$.fence')=? "
            "AND json_extract(state_json,'$.sealed')=? AND json_extract(state_json,'$.status')='running' LIMIT 1",
            (scene.encode(),value['attempt'],value['fence'],value['snapshot'])).fetchone()
        require(event is not None,'Missing processing acceptance history')
        _, accepted = SceneRepository.event(event)
        attempt = str(accepted['home_attempt']) if accepted['home_turn'] else accepted['attempt']
        reservation = BudgetRepository(self.connection).read(value['reservation'])
        require(reservation is not None and reservation['state'] == 'settled'
                and value['reservation'] == issued('reservation',[value['chain'],attempt])
                and reservation['subject'] == value['subject'] and reservation['binding']['epoch'] == accepted['epoch']
                and reservation['binding']['configuration'] == accepted['configuration'],'Missing processing consumption')
        commit = MemoryRepository(self.connection).commit_for_scene(scene)
        if value['operation_status'] == 'accepted':
            require(bool(value['output']['effects']),'Accepted result has no proposal')
            require(commit is not None and commit['id'] == value['commit']
                    and canonical(commit['output']) == canonical(value['output'])
                    and commit['scope_pins'] == value['scope_pins'],'Missing atomic formation effect')
        else:
            require(commit is None and value['commit'] is None,'Zero-effect result fabricated a Commit')
            require(value['operation_status'] == ('rejected' if value['output']['effects'] else 'not_proposed')
                    and value['output']['reply_basis']=='independent','Unaccepted operation cannot confirm success')
        if state['home_turn']:
            from .formation_work import FormationCoverage
            from .formation_material import FormationMaterialRepository
            from .dependency import decode_pin
            material=FormationMaterialRepository(self.connection).read(decode_pin(snapshot['packet']['material']))
            require(not FormationCoverage(self.connection).new_sources(material),'Missing Home offering coverage')
            from .decision_scope import DecisionScopeRepository, required_scopes
            require(set(value['scope_pins']) == set(required_scopes(state['home_turn'])),'Missing accepted reply scope')
            for scope,generation in value['scope_pins'].items():
                event = self.connection.execute('SELECT * FROM mind_decision_scope_events WHERE subject_id=? AND scope=? AND generation=?',
                                               (value['subject'],scope,generation)).fetchone()
                require(event is not None and not DecisionScopeRepository.read_row(event)['blocked'],'Bad historical scope')
        else:
            require(value['scope_pins'] == {} and not value['output']['reply'],'Silent review invented a Home reply')
        return value

    def append(self, execution, output, commit):
        e = execution
        require(self.connection.in_transaction and e.accepting('recognition_accept'),'Processing authority lost')
        old = self.result(e.permit.scene)
        if old is not None:
            require(canonical(old['output']) == canonical(output),'Recognition replay changed output')
            return old
        snapshot = e.repo.snapshot(e.permit.scene)
        attempt = str(e.home.attempt_no) if e.home else e.permit.attempt.encode()
        value = dict(contract=protocol.RESULT,scene=e.permit.scene.encode(),subject=e.access.subject.to_database(),
            attempt=e.permit.attempt.encode(),fence=e.permit.fence,snapshot=e.repo.read(e.permit.scene)['sealed'],
            chain=snapshot['chain'],reservation=issued('reservation',[snapshot['chain'],attempt]),
            commit=commit['id'] if commit else None,output=output,accepted_at_ms=e.composition.clock(),
            scope_pins=e.subjective_pins if e.home else {},
            operation_status='accepted' if commit else 'rejected' if output['effects'] else 'not_proposed')
        self.connection.execute('INSERT INTO mind_formation_results VALUES(?,?,?,?,?)',
            (value['scene'],value['subject'],value['commit'],canonical(value),digest(value)))
        if e.home:
            from .formation_work import FormationCoverage
            from .formation_material import FormationMaterialRepository
            from .dependency import decode_pin
            material=FormationMaterialRepository(self.connection).read(decode_pin(snapshot['packet']['material']))
            FormationCoverage(self.connection).record(material,'home-result',value['scene'])
        return self.result(e.permit.scene)

    def record_use(self, execution, result, messages):
        e = execution
        require(self.connection.in_transaction and self.result(e.permit.scene) == result,'Unverified processing use')
        value = dict(contract='formation-result-use-v1',scene=e.permit.scene.encode(),result=digest(result),
            attempt=e.permit.attempt.encode(),fence=e.permit.fence,turn=e.home.id if e.home else None,
            messages=[m.id for m in messages])
        self.connection.execute('INSERT INTO mind_formation_uses VALUES(?,?,?,?)',
                               (value['scene'],value['turn'],canonical(value),digest(value)))

    def read_use(self, row):
        import uuid
        require(row is not None,'Missing formation use sink')
        value = decode(row['data_json'],16384)
        require(set(value) == {'contract','scene','result','attempt','fence','turn','messages'}
                and value['contract']=='formation-result-use-v1' and value['scene']==row['scene_id']
                and value['turn']==row['turn_id'] and digest(value)==row['digest'],'Bad processing use record')
        result = self.result(SceneId(uuid.UUID(value['scene'])))
        require(result is not None and digest(result)==value['result'],'Missing accepted processing result')
        event = self.connection.execute("SELECT * FROM mind_scene_events WHERE scene_id=? AND json_extract(state_json,'$.attempt')=? "
            "AND json_extract(state_json,'$.fence')=? AND json_extract(state_json,'$.status')='completed' LIMIT 1",
            (value['scene'],value['attempt'],value['fence'])).fetchone()
        require(event is not None,'Missing completed processing use')
        _,state = SceneRepository.event(event)
        require(state['home_turn']==value['turn'],'Foreign use sink')
        if value['turn']:
            from ..db.reply_acceptance import read_completion, message_value
            from ..turn_service import _normalize_provider_output
            _,rows = read_completion(self.connection,value['turn'])
            actual = [dict(role=r['role'],type=r['type'],content=message_value(r)['content'],metadata=message_value(r)['metadata']) for r in rows]
            # Preserve the accepted raw output/digest. Home's existing optional
            # field normalization defines the delivered message representation.
            expected=[dict(role='silas',type=m.type,content=m.content,metadata=m.metadata)
                      for m in _normalize_provider_output(result['output']['reply'])]
            require([r['id'] for r in rows]==value['messages'] and canonical(actual)==canonical(expected),
                    'Processing result was not the actual Home reply')
        else:
            require(value['messages']==[] and not result['output']['reply'],'Silent review fabricated message delivery')
        return value

    def audit_recovery_state(self):
        import uuid
        results = uses = 0
        for row in self.connection.execute('SELECT scene_id FROM mind_formation_results ORDER BY scene_id'):
            scene=SceneId(uuid.UUID(row[0]))
            self.result(scene)
            if SceneRepository(self.connection).read(scene)['status']=='completed':
                self.read_use(self.connection.execute('SELECT * FROM mind_formation_uses WHERE scene_id=?',(row[0],)).fetchone())
            results += 1
        for row in self.connection.execute('SELECT * FROM mind_formation_uses ORDER BY scene_id'):
            self.read_use(row)
            uses += 1
        return results,uses
