"""I4 scoped observations only; checked producer handoff belongs to I5.

The exported descriptor limits what is being checked. It never creates an
operation, opens a journal, grants signing authority, or changes frozen IDs.
"""
from __future__ import annotations

import asyncio
import base64
import hashlib
from dataclasses import dataclass

from .contracts import MAX_ENCRYPTED_ARTIFACT_BYTES, MAX_RECOVERY_RECEIPT_BYTES, canonical_json_bytes, read_bounded_file
from .offsite_contracts import (
    OFFSITE_COMMIT_RECORD_CONTRACT_VERSION, OFFSITE_PROVIDER, OFFSITE_REALM, OFFSITE_PREFIX, MAX_SIGNED_COMMIT_BYTES,
    OffsiteCommitRecord, OffsiteObjectVersion, OffsiteContractError,
    _parse_canonical_json, _require_backup_id, _require_exact_keys, _require_mapping,
    _require_printable_ascii, _require_sha256, _require_exact_text,
)
from .offsite_crypto import OffsiteSignatureError, verify_signed_commit
from .offsite_http import TransportBoundaryError
from .offsite_journal import plain_path
from .offsite_readback import (
    ReadbackError, ScanIncomplete, ScanLimits, ScanBudget, checked_transport, restore_operation,
    check_deployment, versions, download, download_bytes, validate_receipt, publish_evidence,
)


EVIDENCE_VERSION = 'home-offsite-reconciliation-evidence-v1'
SCOPE_VERSION = 'home-offsite-reconciliation-scope-v1'
OPERATION_VERSION = 'home-offsite-local-operation-v1'
MAX_EVIDENCE_BYTES = 16_384
MAX_SCOPE_BYTES = 32_768
_DEPLOYMENT_FIELDS = ('provider', 'realm', 'account_id', 'bucket_id', 'bucket_name', 'prefix')


@dataclass(frozen=True, slots=True)
class ReconciliationScope:
    local_operation_id: str
    local_operation_digest: str
    record: OffsiteCommitRecord
    frozen_artifact_id: str | None = None
    frozen_receipt_id: str | None = None
    frozen_signed_bytes: bytes | None = None
    descriptor_raw: bytes = b''

    def __post_init__(self):
        _require_backup_id(self.local_operation_id)
        _require_sha256(self.local_operation_digest, 'operation digest')
        if type(self.record) is not OffsiteCommitRecord:
            raise ReadbackError('A validated expected record is required.')
        for value in (self.frozen_artifact_id, self.frozen_receipt_id):
            if value is not None:
                _require_printable_ascii(value, 'frozen file ID', maximum_bytes=256)
        if type(self.descriptor_raw) is not bytes or not self.descriptor_raw:
            raise ReadbackError('The original canonical operation descriptor is required.')

    @classmethod
    def from_descriptor(cls, raw: bytes, *, local_operation_id: str, local_operation_digest: str,
                        deployment, trusted_public_key, frozen_artifact_id=None,
                        frozen_receipt_id=None, frozen_signed_bytes=None):
        value = _require_mapping(_parse_canonical_json(raw, maximum_bytes=MAX_EVIDENCE_BYTES,
                                 maximum_depth=4, name='exported operation descriptor'), 'descriptor')
        _require_exact_keys(value, set(OffsiteCommitRecord.__dataclass_fields__) |
                            {'offsite_contract_version', 'local_operation_id', 'envelope_contract_version'}, 'descriptor')
        _require_backup_id(local_operation_id)
        _require_sha256(local_operation_digest, 'operation digest')
        if value.get('local_operation_id') != local_operation_id or value.get('contract_version') != OPERATION_VERSION:
            raise ReadbackError('Exported operation identity mismatch.')
        digest = hashlib.sha256((OPERATION_VERSION + '\n').encode('ascii') + raw).hexdigest()
        if digest != local_operation_digest:
            raise ReadbackError('Exported operation digest mismatch.')
        record_value = dict(value)
        record_value['contract_version'] = record_value.pop('offsite_contract_version')
        del record_value['local_operation_id']
        _require_exact_text(record_value.pop('envelope_contract_version'), deployment.envelope_contract_version, 'envelope version')
        for phase in ('artifact', 'receipt'):
            member = _require_mapping(record_value[phase], phase)
            _require_exact_keys(member, {'object_name', 'size_bytes', 'sha256'}, phase)
            record_value[phase] = {**member, 'file_id': 'unselected'}
        record = OffsiteCommitRecord.from_value(record_value)
        check_deployment(record, deployment)
        if deployment.signer_key_fingerprint != trusted_public_key.fingerprint:
            raise ReadbackError('Scope trust anchor mismatch.')
        for value in (frozen_artifact_id, frozen_receipt_id):
            if value is not None:
                _require_printable_ascii(value, 'frozen file ID', maximum_bytes=256)
        if frozen_signed_bytes is not None:
            signed = verify_signed_commit(frozen_signed_bytes, trusted_public_key=trusted_public_key).commit.record
            expected = record.as_value()
            expected['artifact']['file_id'] = signed.artifact.file_id
            expected['receipt']['file_id'] = signed.receipt.file_id
            if (signed.as_value() != expected or
                    frozen_artifact_id not in (None, signed.artifact.file_id) or
                    frozen_receipt_id not in (None, signed.receipt.file_id)):
                raise ReadbackError('Frozen record or IDs differ from operation scope.')
            frozen_artifact_id, frozen_receipt_id = signed.artifact.file_id, signed.receipt.file_id
        return cls(local_operation_id, local_operation_digest, record,
                   frozen_artifact_id, frozen_receipt_id, frozen_signed_bytes, raw)

    def to_bytes(self):
        encoded = None if self.frozen_signed_bytes is None else base64.b64encode(
            self.frozen_signed_bytes).decode('ascii')
        return canonical_json_bytes({
            'contract_version': SCOPE_VERSION,
            'descriptor': _parse_canonical_json(
                self.descriptor_raw, maximum_bytes=MAX_EVIDENCE_BYTES,
                maximum_depth=4, name='exported operation descriptor'),
            'local_operation_digest': self.local_operation_digest,
            'frozen_artifact_id': self.frozen_artifact_id,
            'frozen_receipt_id': self.frozen_receipt_id,
            'frozen_signed_b64': encoded,
        })

    def write_file(self, path, *, _stage_observer=None):
        raw = self.to_bytes()
        if len(raw) > MAX_SCOPE_BYTES:
            raise ReadbackError('Exported operation scope exceeds its bound.')
        publish_evidence(path, raw, observer=_stage_observer)

    @classmethod
    def read_file(cls, path, *, deployment, trusted_public_key):
        raw = read_bounded_file(plain_path(path), maximum_bytes=MAX_SCOPE_BYTES,
                                name='reconciliation scope')
        value = _require_mapping(_parse_canonical_json(
            raw, maximum_bytes=MAX_SCOPE_BYTES, maximum_depth=5,
            name='reconciliation scope'), 'reconciliation scope')
        _require_exact_keys(value, {'contract_version', 'descriptor',
            'local_operation_digest', 'frozen_artifact_id', 'frozen_receipt_id',
            'frozen_signed_b64'}, 'reconciliation scope')
        _require_exact_text(value['contract_version'], SCOPE_VERSION,
                            'scope contract version')
        descriptor_raw = canonical_json_bytes(value['descriptor'])
        operation_id = _require_mapping(value['descriptor'], 'descriptor').get(
            'local_operation_id')
        signed = None
        encoded = value['frozen_signed_b64']
        if encoded is not None:
            if type(encoded) is not str or len(encoded) > 4 * ((MAX_EVIDENCE_BYTES + 2) // 3):
                raise ReadbackError('Frozen signed bytes exceed their scope bound.')
            try:
                signed = base64.b64decode(encoded, validate=True)
            except ValueError:
                raise ReadbackError('Malformed frozen signed bytes.') from None
            if base64.b64encode(signed).decode('ascii') != encoded:
                raise ReadbackError('Noncanonical frozen signed bytes.')
        return cls.from_descriptor(
            descriptor_raw, local_operation_id=operation_id,
            local_operation_digest=value['local_operation_digest'],
            deployment=deployment, trusted_public_key=trusted_public_key,
            frozen_artifact_id=value['frozen_artifact_id'],
            frozen_receipt_id=value['frozen_receipt_id'],
            frozen_signed_bytes=signed)


@dataclass(frozen=True, slots=True)
class ReconciliationEvidence:
    """Canonical typed evidence, explicitly NOT proof of its author's authority."""
    raw: bytes

    def __post_init__(self):
        value = _require_mapping(_parse_canonical_json(self.raw, maximum_bytes=MAX_EVIDENCE_BYTES,
                                  maximum_depth=4, name='reconciliation evidence'), 'evidence')
        _require_exact_keys(value, {'contract_version', 'offsite_contract_version', 'backup_id',
            'local_operation_id', 'local_operation_digest', *_DEPLOYMENT_FIELDS,
            'artifact', 'receipt', 'completion_status', 'result'}, 'evidence')
        for name, expected in (('contract_version', EVIDENCE_VERSION),
            ('offsite_contract_version', OFFSITE_COMMIT_RECORD_CONTRACT_VERSION),
            ('provider', OFFSITE_PROVIDER), ('realm', OFFSITE_REALM), ('prefix', OFFSITE_PREFIX)):
            _require_exact_text(value[name], expected, name)
        backup = _require_backup_id(value['backup_id'])
        _require_backup_id(value['local_operation_id'])
        _require_sha256(value['local_operation_digest'], 'local operation digest')
        for name in ('account_id', 'bucket_id', 'bucket_name'):
            _require_printable_ascii(value[name], name, maximum_bytes=256)
        for phase, maximum in (('artifact', MAX_ENCRYPTED_ARTIFACT_BYTES), ('receipt', MAX_RECOVERY_RECEIPT_BYTES)):
            member = _require_mapping(value[phase], phase)
            _require_exact_keys(member, {'expected_object_name', 'expected_size_bytes', 'expected_sha256', 'selected_version'}, phase)
            expected = OffsiteObjectVersion.parse({'object_name': member['expected_object_name'],
                'size_bytes': member['expected_size_bytes'], 'sha256': member['expected_sha256'],
                'file_id': 'unselected'}, name=phase, maximum_size=maximum)
            if expected.object_name != f'{OFFSITE_PREFIX}{backup}/{phase}':
                raise ReadbackError('Evidence name/backup mismatch.')
            selected = member['selected_version']
            if selected is not None:
                selected = _require_mapping(selected, 'selected version')
                _require_exact_keys(selected, {'file_id', 'bucket_id', 'object_name', 'action',
                                               'actual_size_bytes', 'actual_sha256'}, 'selected version')
                observed = OffsiteObjectVersion.parse({'object_name': selected['object_name'],
                    'file_id': selected['file_id'], 'size_bytes': selected['actual_size_bytes'],
                    'sha256': selected['actual_sha256']}, name='selected version', maximum_size=maximum)
                if (selected['bucket_id'] != value['bucket_id'] or selected['action'] != 'upload' or
                        (observed.object_name, observed.size_bytes, observed.sha256) !=
                        (expected.object_name, expected.size_bytes, expected.sha256)):
                    raise ReadbackError('Expected/observed evidence binding mismatch.')
        status, result = value['completion_status'], value['result']
        if type(status) is not str or type(result) is not str or (status, result) not in {
                ('complete', 'verified_selected_pair'), ('complete', 'no_match'),
                ('complete', 'conflict'), ('incomplete', 'incomplete')}:
            raise ReadbackError('Invalid evidence completion/result combination.')
        if result == 'verified_selected_pair' and any(value[p]['selected_version'] is None for p in ('artifact', 'receipt')):
            raise ReadbackError('Verified evidence requires both downloaded members.')

    @classmethod
    def parse(cls, raw: bytes):
        return cls(raw)

    def as_value(self):
        return _parse_canonical_json(self.raw, maximum_bytes=MAX_EVIDENCE_BYTES,
                                     maximum_depth=4, name='reconciliation evidence')

    def to_bytes(self):
        return self.raw

    def validate_scope(self, scope: ReconciliationScope):
        value = self.as_value()
        if (value['backup_id'] != scope.record.backup_id or
                value['local_operation_id'] != scope.local_operation_id or
                value['local_operation_digest'] != scope.local_operation_digest):
            raise ReadbackError('Evidence belongs to a different operation.')
        for name in _DEPLOYMENT_FIELDS:
            if value[name] != getattr(scope.record, name):
                raise ReadbackError('Evidence deployment mismatch.')
        for phase in ('artifact', 'receipt'):
            expected, member = getattr(scope.record, phase), value[phase]
            if (member['expected_object_name'], member['expected_size_bytes'], member['expected_sha256']) != (
                    expected.object_name, expected.size_bytes, expected.sha256):
                raise ReadbackError('Evidence expected pair mismatch.')
            frozen = getattr(scope, 'frozen_' + phase + '_id')
            if frozen is not None and member['selected_version'] is not None and member['selected_version']['file_id'] != frozen:
                raise ReadbackError('Evidence changed a frozen provider ID.')
        return self

    def write_file(self, path, *, _stage_observer=None):
        publish_evidence(path, self.raw, observer=_stage_observer)

    @classmethod
    def read_file(cls, path):
        return cls.parse(read_bounded_file(plain_path(path), maximum_bytes=MAX_EVIDENCE_BYTES, name='reconciliation evidence'))


def _evidence(scope, selected, completion_status, result):
    value = {name: getattr(scope.record, name) for name in _DEPLOYMENT_FIELDS}
    value.update(contract_version=EVIDENCE_VERSION, offsite_contract_version=OFFSITE_COMMIT_RECORD_CONTRACT_VERSION,
        backup_id=scope.record.backup_id, local_operation_id=scope.local_operation_id,
        local_operation_digest=scope.local_operation_digest, completion_status=completion_status, result=result)
    for phase in ('artifact', 'receipt'):
        expected = getattr(scope.record, phase)
        observation = selected.get(phase)
        value[phase] = {'expected_object_name': expected.object_name, 'expected_size_bytes': expected.size_bytes,
            'expected_sha256': expected.sha256, 'selected_version': None if observation is None else {
                'file_id': observation.version.file_id, 'bucket_id': scope.record.bucket_id,
                'object_name': observation.version.object_name, 'action': observation.version.action,
                'actual_size_bytes': observation.actual_size_bytes, 'actual_sha256': observation.actual_sha256}}
    return ReconciliationEvidence(canonical_json_bytes(value)).validate_scope(scope)


@dataclass(frozen=True, slots=True)
class ReconciliationResult:
    evidence: ReconciliationEvidence
    rejected_candidates: int
    versions_scanned: int
    stop_reason: str | None
    # This is deliberately outside frozen evidence v1: commit reconciliation
    # observes an already signed publication, never licenses signing/replay.
    frozen_commit_status: str
    frozen_commit_file_id: str | None


def reconcile(*, scope: ReconciliationScope, transport, deployment, trusted_public_key,
              requested_revision, limits: ScanLimits = ScanLimits(), cancel_event=None) -> ReconciliationResult:
    checked_transport(transport, deployment, trusted_public_key, requested_revision)
    if type(scope) is not ReconciliationScope:
        raise ReadbackError('Explicit exported operation scope required.')
    check_deployment(scope.record, deployment)
    budget, selected, receipt_raw, rejected = ScanBudget(limits), {}, None, 0
    status, result, reason = 'complete', 'no_match', None
    commit_id = None
    signed_conflict = False
    # Validate frozen signature again at execution; direct dataclass construction
    # must never let contradictory IDs replace the already signed record.
    if scope.frozen_signed_bytes is not None:
        frozen_verified = verify_signed_commit(scope.frozen_signed_bytes, trusted_public_key=trusted_public_key)
        frozen = frozen_verified.commit.record
        expected = scope.record.as_value()
        expected['artifact']['file_id'], expected['receipt']['file_id'] = scope.frozen_artifact_id, scope.frozen_receipt_id
        if frozen.as_value() != expected:
            raise ReadbackError('Frozen signature/operation scope mismatch.')
    budget.cancel_event = cancel_event
    try:
        with restore_operation(transport, budget, requested_revision) as reader:
            for version in versions(reader, budget):
                if version.action != 'upload':
                    continue
                if scope.frozen_signed_bytes is not None and version.object_name == scope.record.commit_object_name:
                    if type(version.size_bytes) is not int or not 0 < version.size_bytes <= MAX_SIGNED_COMMIT_BYTES:
                        rejected += 1
                        continue
                    try:
                        raw, _ = download_bytes(reader, file_id=version.file_id, object_name=version.object_name,
                                                size=version.size_bytes, budget=budget)
                        verified = verify_signed_commit(raw, trusted_public_key=trusted_public_key)
                        check_deployment(verified.commit.record, deployment)
                        if verified.commit.record.commit_object_name != version.object_name:
                            raise ReadbackError('Listed commit name differs from signed name.')
                    except (ReadbackError, OffsiteContractError, OffsiteSignatureError, RecursionError):
                        rejected += 1
                        continue
                    # A trusted different record is a conflict even if its bytes
                    # have another length or the original commit is not visible.
                    if verified.record_digest != frozen_verified.record_digest:
                        signed_conflict = True
                    elif raw == scope.frozen_signed_bytes:
                        commit_id = min(commit_id, version.file_id) if commit_id is not None else version.file_id
                    else:
                        rejected += 1
                    continue
                phase = next((p for p in ('artifact', 'receipt') if version.object_name == getattr(scope.record, p).object_name), None)
                if phase is None:
                    continue
                expected = getattr(scope.record, phase)
                frozen_id = getattr(scope, 'frozen_' + phase + '_id')
                if frozen_id is not None and version.file_id != frozen_id:
                    continue
                if type(version.size_bytes) is not int or version.size_bytes != expected.size_bytes:
                    rejected += 1
                    continue
                try:
                    if phase == 'receipt':
                        raw, observation = download_bytes(reader, file_id=version.file_id, object_name=expected.object_name,
                            size=expected.size_bytes, sha256=expected.sha256, budget=budget)
                        validate_receipt(raw, scope.record)
                    else:
                        observation = download(reader, file_id=version.file_id, object_name=expected.object_name,
                            size=expected.size_bytes, sha256=expected.sha256, budget=budget)
                    if phase not in selected or observation.version.file_id < selected[phase].version.file_id:
                        selected[phase] = observation
                        if phase == 'receipt':
                            receipt_raw = raw
                except (ReadbackError, OffsiteContractError, ValueError, RecursionError):
                    rejected += 1
            if signed_conflict:
                result = 'conflict'
            elif len(selected) == 2:
                validate_receipt(receipt_raw, scope.record)
                result = 'verified_selected_pair'
            elif any(getattr(scope, 'frozen_' + p + '_id') is not None and p not in selected for p in ('artifact', 'receipt')):
                result = 'conflict'
    except ScanIncomplete as error:
        status, result, reason = 'incomplete', 'incomplete', str(error)
    except (TransportBoundaryError, OSError, KeyboardInterrupt, asyncio.CancelledError):
        status, result, reason = 'incomplete', 'incomplete', 'provider_or_interruption'
    # Preserve exact-download observations when the other member is absent.
    # Interrupted scans cannot determine the lexical winner; conflicts cannot
    # authorize recovery. Only complete no_match may carry a transport member.
    if status != 'complete' or result == 'conflict':
        selected = {}
    commit_status = ('not_requested' if scope.frozen_signed_bytes is None else
                     'conflict' if signed_conflict else
                     'incomplete' if status == 'incomplete' else
                     'frozen_bytes_found' if commit_id is not None else 'not_observed')
    return ReconciliationResult(_evidence(scope, selected, status, result), rejected, budget.versions,
                                reason, commit_status, commit_id)
