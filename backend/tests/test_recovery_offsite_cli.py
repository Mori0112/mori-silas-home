from __future__ import annotations

import io
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from dataclasses import asdict, replace
from unittest.mock import patch

from cryptography.hazmat.primitives import serialization

from app.recovery.cli import EXIT_BY_STATUS, _credentials, _emit, build_parser, main
from app.recovery.offsite_transport import Role
from recovery_test_support import REPOSITORY_REVISION
from app.recovery.contracts import canonical_json_bytes
from app.recovery.offsite_transport import RetentionObservation
from app.recovery.offsite_readback import DAY_MS
from offsite_verifier_test_support import fixture, populated, write_remote_fixture


class OffsiteCliTests(unittest.TestCase):
    def test_cli_keeps_operator_steps_and_roles_separate(self):
        parser = build_parser()
        choices = next(action.choices for action in parser._actions if action.dest == 'command')
        required = {
            'offsite-init', 'offsite-create', 'offsite-status', 'offsite-publish',
            'offsite-export-scope', 'offsite-import-evidence', 'offsite-replay-commit',
            'offsite-reconcile', 'offsite-discover', 'offsite-download',
        }
        self.assertTrue(required.issubset(choices))
        producer = choices['offsite-publish'].format_help()
        verifier = choices['offsite-reconcile'].format_help()
        self.assertIn('--signing-private-key', producer)
        self.assertNotIn('--signing-private-key', verifier)
        self.assertNotIn('application-key', producer + verifier)
        self.assertNotIn('age-identity', producer + verifier)

    def test_credentials_are_role_specific_and_never_printed(self):
        environment = {
            'HOME_RECOVERY_B2_UPLOADER_KEY_ID': 'uploader-id-secret',
            'HOME_RECOVERY_B2_UPLOADER_APPLICATION_KEY': 'uploader-key-secret',
            'HOME_RECOVERY_B2_RESTORE_KEY_ID': 'restore-id-secret',
            'HOME_RECOVERY_B2_RESTORE_APPLICATION_KEY': 'restore-key-secret',
        }
        with patch.dict(os.environ, {k: v for k, v in environment.items() if 'UPLOADER' in k}, clear=True):
            uploader = _credentials(Role.UPLOADER)
        with patch.dict(os.environ, {k: v for k, v in environment.items() if 'RESTORE' in k}, clear=True):
            restore = _credentials(Role.RESTORE)
        self.assertEqual(uploader.application_key_id, environment['HOME_RECOVERY_B2_UPLOADER_KEY_ID'])
        self.assertEqual(restore.application_key_id, environment['HOME_RECOVERY_B2_RESTORE_KEY_ID'])
        self.assertNotIn(environment['HOME_RECOVERY_B2_UPLOADER_APPLICATION_KEY'], repr(uploader))
        self.assertNotIn(environment['HOME_RECOVERY_B2_RESTORE_APPLICATION_KEY'], repr(restore))

    def test_structured_status_exit_codes(self):
        for status, code in EXIT_BY_STATUS.items():
            output = io.StringIO()
            with redirect_stdout(output):
                self.assertEqual(_emit(status, operation='controlled'), code)
            self.assertEqual(json.loads(output.getvalue()),
                             {'operation': 'controlled', 'status': status})
        output = io.StringIO()
        with redirect_stdout(output):
            self.assertEqual(_emit('verified'), 0)
        self.assertEqual(json.loads(output.getvalue()), {'status': 'verified'})

    def test_errors_are_nonzero_structured_and_do_not_echo_secret_inputs(self):
        secret = 'DO-NOT-ECHO-PRIVATE-MATERIAL'
        with tempfile.TemporaryDirectory() as temporary:
            bad = Path(temporary) / 'deployment.json'
            bad.write_text(secret, encoding='utf-8')
            public = Path(temporary) / 'public.pem'
            public.write_text(secret, encoding='utf-8')
            stderr = io.StringIO()
            with redirect_stderr(stderr):
                code = main(['offsite-status', '--operational-root', temporary,
                    '--backup-id', '00000000-0000-4000-8000-000000000000',
                    '--deployment', str(bad), '--trusted-public-key', str(public),
                    '--repository-revision', REPOSITORY_REVISION])
        self.assertNotEqual(code, 0)
        self.assertNotIn(secret, stderr.getvalue())
        self.assertEqual(json.loads(stderr.getvalue())['status'], 'ERROR')


class OffsiteCliProcessTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        key, trusted, config, self.record, artifact, receipt, signed = fixture()
        self.client = populated(config, self.record, artifact, receipt, signed)
        self.now = time.time_ns() // 1_000_000
        for file_id, (version, raw) in self.client.objects.items():
            self.client.objects[file_id] = (replace(version, upload_timestamp_ms=self.now,
                retention=RetentionObservation('governance', self.now + 30 * DAY_MS)), raw)
        write_remote_fixture(self.root / 'remote.json', self.client, trusted)
        (self.root / 'deployment.json').write_bytes(canonical_json_bytes(asdict(config)))
        (self.root / 'public.pem').write_bytes(key.public_key().public_bytes(
            serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo))
        (self.root / 'private.pem').write_bytes(key.private_bytes(serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
        (self.root / 'source.age').write_bytes(artifact)
        (self.root / 'source.receipt').write_bytes(receipt)
        self.common = ['--deployment', str(self.root / 'deployment.json'),
            '--trusted-public-key', str(self.root / 'public.pem'),
            '--repository-revision', REPOSITORY_REVISION]
        self.producer = self.common + ['--operational-root', str(self.root / 'operations'),
            '--backup-id', self.record.backup_id]
        self.upload_env = {'HOME_RECOVERY_B2_UPLOADER_KEY_ID': 'CONTROLLED-uploader-id-secret',
            'HOME_RECOVERY_B2_UPLOADER_APPLICATION_KEY': 'CONTROLLED-uploader-key-secret'}
        self.restore_env = {'HOME_RECOVERY_B2_RESTORE_KEY_ID': 'CONTROLLED-restore-id-secret',
            'HOME_RECOVERY_B2_RESTORE_APPLICATION_KEY': 'CONTROLLED-restore-key-secret'}

    def run_cli(self, arguments, secrets=None, *, production=False):
        env = {k: v for k, v in os.environ.items() if not k.upper().startswith((
            'HOME_RECOVERY_B2_', 'HOME_RECOVERY_SIGNING_', 'HOME_RECOVERY_SIGNER_'))}
        env.update(secrets or {})
        command = [sys.executable, '-m', 'app.recovery.cli'] if production else [
            sys.executable, '-m', 'offsite_cli_test_support', str(self.root)]
        command += arguments
        result = subprocess.run(command, env=env, capture_output=True, text=True, timeout=90)
        for secret in (secrets or {}).values():
            if secret:
                self.assertNotIn(secret, result.stdout + result.stderr)
                self.assertNotIn(secret, ' '.join(command))
        self.assertNotIn('PRIVATE KEY', result.stdout + result.stderr)
        return result

    def create_operation(self):
        result = self.run_cli(['offsite-init', '--operational-root', str(self.root / 'operations'),
            '--repository-revision', REPOSITORY_REVISION], production=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        result = self.run_cli(['offsite-create', *self.common,
            '--operational-root', str(self.root / 'operations'),
            '--artifact', str(self.root / 'source.age'),
            '--receipt', str(self.root / 'source.receipt')], production=True)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_verifier_restore_only_and_producer_uploader_only_succeed(self):
        result = self.run_cli(['offsite-discover', *self.common], self.restore_env)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(len(json.loads(result.stdout)['candidates']), 1)
        self.assertEqual(json.loads((self.root / 'trace.json').read_text())['uploader'], 0)
        self.create_operation()
        result = self.run_cli(['offsite-publish', *self.producer,
            '--signing-private-key', str(self.root / 'private.pem')], self.upload_env)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads((self.root / 'trace.json').read_text())['restore'], 0)

    def test_mixed_role_environments_fail_before_any_operation(self):
        for command in ('offsite-discover', 'offsite-publish', 'offsite-status'):
            args = [command, *(self.common if command == 'offsite-discover' else self.producer)]
            if command == 'offsite-publish':
                args += ['--signing-private-key', str(self.root / 'private.pem')]
            for extra in (self.restore_env | self.upload_env,
                          self.restore_env | {'HOME_RECOVERY_B2_UPLOADER_APPLICATION_KEY': ''}):
                with self.subTest(command=command, names=sorted(extra)):
                    result = self.run_cli(args, extra, production=True)
                    self.assertEqual(result.returncode, 2)
                    self.assertEqual(json.loads(result.stderr)['error_type'], 'RoleEnvironmentError')
                    self.assertEqual(result.stdout, '')
        self.assertFalse((self.root / 'operations').exists())

    def test_verifier_rejects_signer_secret_or_passphrase_environment(self):
        for name in ('HOME_RECOVERY_SIGNING_KEY_PASSPHRASE', 'HOME_RECOVERY_SIGNING_PRIVATE_KEY',
                     'HOME_RECOVERY_SIGNER_SECRET'):
            for value in ('CONTROLLED-signer-secret', ''):
                with self.subTest(name=name, empty=not value):
                    result = self.run_cli(['offsite-discover', *self.common],
                        self.restore_env | {name: value}, production=True)
                    self.assertEqual(result.returncode, 2)
                    self.assertEqual(json.loads(result.stderr)['error_type'], 'RoleEnvironmentError')
                    self.assertEqual(result.stdout, '')

    def test_local_status_and_scope_export_need_no_credentials(self):
        self.create_operation()
        for arguments in (['offsite-status', *self.producer],
                          ['offsite-export-scope', *self.producer, '--output', str(self.root / 'scope.json')]):
            result = self.run_cli(arguments, production=True)
            self.assertEqual(result.returncode, 0, result.stderr)
        result = self.run_cli(['offsite-publish', *self.producer,
            '--signing-private-key', str(self.root / 'private.pem')], self.restore_env, production=True)
        self.assertEqual(json.loads(result.stderr)['error_type'], 'RoleEnvironmentError')
        self.assertEqual(result.returncode, 2)

    def download_arguments(self):
        return ['offsite-download', *self.common, '--backup-id', self.record.backup_id,
            '--record-digest', self.record.record_digest,
            '--artifact-output', str(self.root / 'download.age'),
            '--receipt-output', str(self.root / 'download.receipt')]

    def test_download_outputs_all_retention_states_and_exact_version_details(self):
        original = json.loads((self.root / 'remote.json').read_text())
        for mode, until, expected in (
            ('governance', self.now + 30 * DAY_MS, 'POLICY_MET'),
            ('governance', self.now + 2 * DAY_MS, 'POLICY_NOT_MET'),
            ('governance', self.now - 1, 'EXPIRED'),
            ('unknown', None, 'UNAVAILABLE'),
        ):
            with self.subTest(status=expected):
                for item in original['versions']:
                    if item['version']['file_id'] == self.record.receipt.file_id:
                        item['version']['retention'] = {
                            'mode': mode, 'retain_until_timestamp': until}
                (self.root / 'remote.json').write_text(json.dumps(original))
                args = self.download_arguments()
                args[args.index('--artifact-output') + 1] += expected
                args[args.index('--receipt-output') + 1] += expected
                before = time.time_ns() // 1_000_000
                result = self.run_cli(args, self.restore_env)
                after = time.time_ns() // 1_000_000
                self.assertEqual(result.returncode, 0, result.stderr)
                value = json.loads(result.stdout)
                self.assertEqual(value['content_status'], 'OFFSITE_COMMITTED_VERIFIED')
                protection = value['protection']
                self.assertEqual(protection['status'], expected)
                self.assertLessEqual(before, protection['observed_at_ms'])
                self.assertLessEqual(protection['observed_at_ms'], after)
                self.assertEqual(protection['protected_until_ms'],
                                 until if mode == 'governance' else None)
                for name, file_id in (('artifact', self.record.artifact.file_id),
                                      ('receipt', self.record.receipt.file_id), ('commit', 'commit-z')):
                    check = protection['versions'][name]
                    self.assertEqual(check['file_id'], file_id)
                    self.assertEqual(check['observed_at_ms'], protection['observed_at_ms'])
                    self.assertEqual(check['upload_timestamp_ms'], self.now)
                    self.assertEqual(check['mode'], mode if name == 'receipt' else 'governance')
                    self.assertEqual(check['retain_until_ms'], until if name == 'receipt' else self.now + 30 * DAY_MS)
                    self.assertEqual(check['status'], expected if name == 'receipt' else 'POLICY_MET')

    def test_production_cli_rejects_caller_observation_time_without_echo(self):
        result = self.run_cli(self.download_arguments() + ['--observed-at-ms', '1700000000000'],
                              self.restore_env, production=True)
        self.assertEqual(result.returncode, 2)
        self.assertEqual(json.loads(result.stderr)['error_type'], 'ArgumentError')
        self.assertEqual(result.stdout, '')
        self.assertFalse((self.root / 'download.age').exists())


if __name__ == '__main__':
    unittest.main()
