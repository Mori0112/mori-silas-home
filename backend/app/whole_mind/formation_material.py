"""Neutral bounded source coverage owner. Never a psychological/Memory owner."""
import json
import uuid

from .dependency import (OwnerPin, OwnerHeader, InputManifest, FORMATION_DEPENDENCY,
                         canonical, input_value)
from .dependency_repository import DependencyRepository
from .dependency_gate import DependencyGate
from .identity import SubjectIdentityRepository
from .scene import require
from .budget import digest

CONTRACT = 'formation-material-v1'
NAMESPACE = uuid.UUID('bcd2d429-9925-5627-a2d8-beb56f5d016b')


class FormationMaterialRepository:
    def __init__(self, connection):
        self.connection = connection

    def read(self, pin):
        require(type(pin) is OwnerPin and pin.owner == 'formation-material' and pin.contract == CONTRACT
                and pin.version == 1 and SubjectIdentityRepository(self.connection).resolve_silas().id == pin.subject,
                'Foreign material identity')
        row = self.connection.execute('SELECT * FROM mind_formation_materials WHERE id=? AND version=?',
                                       (str(pin.identity),pin.version)).fetchone()
        if row is None: return None
        require(len(row['data_json'].encode()) <= 65536,'Unbounded material')
        value = json.loads(row['data_json'])
        manifest = DependencyRepository(self.connection).get(pin)
        require(type(value) is dict and set(value) == {'contract','id','version','subject','work','manifest','sources',
                    'interpretation','grouping','captured_at_ms'} and value['contract'] == CONTRACT
                and value['id'] == row['id'] == str(pin.identity) and value['version'] == row['version'] == 1
                and value['subject'] == row['subject_id'] == pin.subject.to_database()
                and manifest.profile == FORMATION_DEPENDENCY and manifest.digest == value['manifest']
                and str(manifest.operation) == row['manifest_id']
                and canonical(value['sources']) == canonical([input_value(i) for i in manifest.inputs])
                and value['interpretation'] == manifest.interpretation
                and value['grouping'] == 'authorized-bounded-source-order-not-experience-boundary'
                and type(value['captured_at_ms']) is int and value['captured_at_ms'] >= 0
                and canonical(value) == row['data_json'] and digest(value) == row['digest'], 'Corrupt material coverage')
        expected = uuid.uuid5(NAMESPACE,canonical([value['subject'],value['work'],value['sources'],value['interpretation']]))
        require(pin.identity == expected,'Material identity/coverage mismatch')
        return value

    def audit_recovery_state(self):
        subject = SubjectIdentityRepository(self.connection).resolve_silas().id
        count = 0
        for row in self.connection.execute('SELECT id,version FROM mind_formation_materials ORDER BY id'):
            self.read(OwnerPin('formation-material',uuid.UUID(row[0]),row[1],CONTRACT,subject))
            count += 1
        return count


class FormationMaterialOwner:
    contract = CONTRACT

    def __init__(self, connection, *, subject, work, configuration, inputs, interpretation,
                 authorize, clock, enabled=False, reply_authority=None, owners=None):
        # App-issued input scope, never a request's independent/authorized flag.
        require(enabled is True and callable(authorize) and callable(clock), 'Material owner disabled')
        require(SubjectIdentityRepository(connection).resolve_silas().id == subject,'Foreign material Subject')
        self.connection,self.enabled,self.authorize,self.clock = connection,enabled,authorize,clock
        self.work = work
        from .dependency import token
        token(work)
        identity = uuid.uuid5(NAMESPACE,canonical([subject.to_database(),work,[input_value(i) for i in inputs],interpretation]))
        self.pin = OwnerPin('formation-material',identity,1,CONTRACT,subject)
        self.operation = uuid.uuid5(identity,'capture')
        self.manifest = InputManifest(self.operation,self.pin,inputs,uuid.uuid5(identity,'audit'),configuration,
                                      profile=FORMATION_DEPENDENCY,interpretation=interpretation)
        self.repository = FormationMaterialRepository(connection)
        self.gate = DependencyGate(connection,owners=dict(owners or {}, **{'formation-material':self}),
                                   formation=True,reply_authority=reply_authority)

    def permitted(self):
        return self.enabled is True and self.authorize(self.connection,self.manifest,self.work) is True

    def capture(self, connection, operation):
        require(connection is self.connection and operation == self.operation and self.permitted(),'Material capture denied')
        from .dependency import ReplyExpressionPin
        from .source_lineage import EvidenceVersionPin
        from .raw_evidence_repository import RawEvidenceRepository
        # Complete identity validation before any first edge may synchronize A1.
        for item in self.manifest.inputs:
            if type(item.pin) is EvidenceVersionPin:
                record = RawEvidenceRepository(connection).get_by_id(item.pin.evidence_id)
                require(record.subject_id == self.pin.subject, 'Foreign material Evidence')
                actual = EvidenceVersionPin.of(record)
                from dataclasses import replace
                require(replace(item.pin,validity_version=actual.validity_version,lineage_version=actual.lineage_version)==actual
                        and item.pin.validity_version <= actual.validity_version
                        and item.pin.lineage_version <= actual.lineage_version,'Forged material Evidence binding')
            else:
                require(item.pin.subject == self.pin.subject,'Foreign material source')
                if type(item.pin) is ReplyExpressionPin:
                    require(callable(self.gate.reply_authority) and self.gate.reply_authority(connection,item.pin) is True,
                            'Unissued material expression read')
        return self.manifest

    def read(self, connection, pin):
        require(connection is self.connection,'Foreign material connection')
        value = self.repository.read(pin)
        return OwnerHeader(pin,value['manifest'],True) if value else None

    def commit(self, connection, manifest):
        require(connection is self.connection and connection.in_transaction and manifest == self.manifest
                and self.permitted(),'Lost material accepting scope')
        value = dict(contract=CONTRACT,id=str(self.pin.identity),version=1,subject=self.pin.subject.to_database(),
            work=self.work,manifest=manifest.digest,sources=[input_value(i) for i in manifest.inputs],
            interpretation=manifest.interpretation,grouping='authorized-bounded-source-order-not-experience-boundary',
            captured_at_ms=self.clock())
        require(type(value['captured_at_ms']) is int and value['captured_at_ms'] >= 0
                and len(canonical(value).encode()) <= 65536,'Unbounded material acceptance')
        connection.execute('INSERT INTO mind_formation_materials VALUES(?,?,?,?,?,?)',
                           (value['id'],1,value['subject'],str(manifest.operation),canonical(value),digest(value)))

    def permits_use(self, operation, pin):
        return operation == self.operation and pin == self.pin and self.permitted()

    def use(self, connection, operation, pin):
        raise ValueError('Material read does not own a downstream effect')
