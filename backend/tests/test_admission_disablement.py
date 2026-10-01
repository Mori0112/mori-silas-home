from __future__ import annotations

import shutil
import sqlite3
import subprocess
import sys
import tempfile
import threading
import unittest
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from app.db.connection import connect_database, immediate_transaction
from app.db.migrator import MIGRATIONS_DIR, initialize_database, upgrade_database
from app.whole_mind.accepted_occurrence_admission import AcceptedOccurrenceAdmissionCoordinator
from app.whole_mind.evidence_admission import (
    AdmissionSettlementAuthority,
    CANONICAL_DEFAULT_HOME_SESSION_ID,
    EvidenceAdmissionStaleFenceError,
)
from app.whole_mind.evidence_admission_repository import EvidenceAdmissionRepository


class AdmissionDisablementTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.path = self.root / "disposable.sqlite3"
        initialize_database(self.path)
        self.connection = connect_database(self.path)
        self.addCleanup(self.connection.close)
        self.repository = EvidenceAdmissionRepository(self.connection)

    def coordinator(self, connection=None):
        return AcceptedOccurrenceAdmissionCoordinator(
            connection or self.connection,
            runtime_gate_generation="synthetic-runtime",
            durable_activation_generation="synthetic-test-only-ready",
        )

    def prepare(self):
        return self.coordinator().prepare_submit(
            session_id=CANONICAL_DEFAULT_HOME_SESSION_ID.value,
            client_turn_id=uuid.uuid4(), request_hash="a" * 64,
            expected_mori_message_count=1,
        )

    def crash(self, body):
        code = "\n".join((
            "import os, sys, uuid",
            "from app.db.connection import connect_database, immediate_transaction",
            "from app.whole_mind.evidence_admission_repository import EvidenceAdmissionRepository",
            "from app.whole_mind.accepted_occurrence_admission import AcceptedOccurrenceAdmissionCoordinator",
            "from app.whole_mind.evidence_admission import CANONICAL_DEFAULT_HOME_SESSION_ID",
            "connection = connect_database(sys.argv[1])",
            "repository = EvidenceAdmissionRepository(connection)",
            body,
        ))
        result = subprocess.run(
            [sys.executable, "-B", "-c", code, str(self.path)],
            capture_output=True, timeout=30,
        )
        self.assertEqual(result.returncode, 73, result.stderr.decode(errors="replace"))

    def test_upgrade_from_0006_preserves_authority_and_starts_without_markers(self):
        migrations = self.root / "old-migrations"
        migrations.mkdir()
        for source in sorted(MIGRATIONS_DIR.glob("*.sql"))[:6]:
            shutil.copy2(source, migrations / source.name)
        old_path = self.root / "old.sqlite3"
        initialize_database(old_path, migrations_dir=migrations)
        result = upgrade_database(old_path)
        self.assertEqual(result.applied_versions, (7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18))
        connection = connect_database(old_path)
        try:
            self.assertEqual(connection.execute("SELECT COUNT(*) FROM mind_evidence_admission_epoch_disablements").fetchone()[0], 0)
            self.assertEqual(connection.execute("PRAGMA foreign_key_check").fetchall(), [])
        finally:
            connection.close()
        self.assertEqual(upgrade_database(old_path).applied_versions, ())

    def test_disablement_is_idempotent_immutable_and_revokes_fence(self):
        prepared = self.prepare()
        self.repository.disable_current_epochs(reason="off")
        first = tuple(self.connection.execute("SELECT * FROM mind_evidence_admission_epoch_disablements").fetchone())
        self.repository.disable_current_epochs(reason="shadow")
        self.assertEqual(tuple(self.connection.execute("SELECT * FROM mind_evidence_admission_epoch_disablements").fetchone()), first)
        with self.assertRaises(EvidenceAdmissionStaleFenceError):
            self.repository.require_current_prepared_continuation(
                prepared.obligation_id, AdmissionSettlementAuthority(prepared.epoch_fence)
            )
        for sql in (
            "DELETE FROM mind_evidence_admission_epoch_disablements",
            "UPDATE mind_evidence_admission_epoch_disablements SET reason = 'shadow'",
        ):
            with self.assertRaises(sqlite3.IntegrityError):
                self.connection.execute(sql)
        successor = self.coordinator().activate_epoch()
        self.assertNotEqual(prepared.epoch_fence.epoch_id, successor.epoch_id)
        self.assertEqual(prepared.epoch_fence.runtime_configuration_generation, successor.runtime_configuration_generation)
        self.repository.audit_recovery_state()

    def test_disablement_reads_only_control_plane(self):
        self.prepare()
        reads = set()
        writes = set()

        def authorize(action, table, column, database, trigger):
            if action == sqlite3.SQLITE_READ:
                reads.add(table)
                if table not in {"mind_evidence_admission_epochs", "mind_evidence_admission_epoch_disablements"}:
                    return sqlite3.SQLITE_DENY
            if action in {sqlite3.SQLITE_INSERT, sqlite3.SQLITE_UPDATE, sqlite3.SQLITE_DELETE}:
                writes.add(table)
            return sqlite3.SQLITE_OK

        self.connection.set_authorizer(authorize)
        try:
            self.repository.disable_current_epochs(reason="blocked")
        finally:
            self.connection.set_authorizer(None)
        self.assertEqual(writes, {"mind_evidence_admission_epoch_disablements"})
        self.assertIn("mind_evidence_admission_epochs", reads)

    def test_crash_before_disablement_commit_does_not_claim_a_disabled_period(self):
        original = self.prepare().epoch_fence
        self.crash("with immediate_transaction(connection):\n    repository.disable_current_epochs(reason='off')\n    os._exit(73)")
        self.assertFalse(self.repository.is_epoch_disabled(original.epoch_id))
        self.assertEqual(self.coordinator().activate_epoch(), original)

    def test_crash_after_disablement_commit_preserves_revocation(self):
        original = self.prepare().epoch_fence
        self.crash("repository.disable_current_epochs(reason='off')\nos._exit(73)")
        self.assertTrue(self.repository.is_epoch_disabled(original.epoch_id))
        self.assertNotEqual(self.coordinator().activate_epoch().epoch_id, original.epoch_id)

    def test_real_process_death_after_prepare_preserves_same_episode(self):
        self.crash(
            "coordinator = AcceptedOccurrenceAdmissionCoordinator(connection, runtime_gate_generation='synthetic-runtime', durable_activation_generation='synthetic-test-only-ready')\n"
            "coordinator.prepare_submit(session_id=CANONICAL_DEFAULT_HOME_SESSION_ID.value, client_turn_id=uuid.uuid4(), request_hash='a' * 64, expected_mori_message_count=1)\n"
            "os._exit(73)"
        )
        prepared = self.repository.list_prepared()
        self.assertEqual(len(prepared), 1)
        fence = self.coordinator().activate_epoch()
        self.assertEqual(fence.epoch_id, prepared[0].epoch_id)
        self.repository.require_current_prepared_continuation(prepared[0].id, AdmissionSettlementAuthority(fence))

    def test_concurrent_activation_reuses_one_live_episode(self):
        barrier = threading.Barrier(2)

        def activate(_):
            connection = connect_database(self.path)
            try:
                barrier.wait(timeout=10)
                return self.coordinator(connection).activate_epoch()
            finally:
                connection.close()

        with ThreadPoolExecutor(max_workers=2) as executor:
            first, second = executor.map(activate, range(2))
        self.assertEqual(first, second)
        self.assertEqual(self.connection.execute("SELECT COUNT(*) FROM mind_evidence_admission_epochs").fetchone()[0], 1)
