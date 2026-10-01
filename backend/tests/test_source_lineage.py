from __future__ import annotations

import asyncio
import hashlib
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import threading
import unittest
import uuid
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

from app.db.connection import connect_database, connect_existing_database, immediate_transaction, backup_database
from app.db.migrator import MIGRATIONS_DIR, upgrade_database
from app.db.repositories import DEFAULT_SESSION_ID, MessageRepository
from app.api.database import validate_datastore
from app.whole_mind.identity import SubjectId
from app.whole_mind.raw_evidence import (
    CurrentUseEligibility, RawEvidenceError, RawEvidenceHeadInvariantError,
    RawEvidenceId, RawEvidenceNotCurrentError, RawEvidenceStaleHeadError,
    HomeTurnSubmitMoriMessageSourceRef,
)
from app.whole_mind.raw_evidence_repository import RawEvidenceRepository
from app.whole_mind.source_lineage import (
    SourceChangeKind, SourceChangeScope, EvidenceUse, EvidenceUsePurpose,
    EvidenceVersionPin, SourceChangeRejected, SourceChangeConflict,
)
from app.whole_mind.source_lineage_storage import encode_request
from source_lineage_test_support import (
    ControlledSourceChangeAuthority, approval, change_for, create_pair,
)


class SourceLineageTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / "home.sqlite3"
        self.old, self.new = create_pair(self.path)
        self.connection = connect_database(self.path)
        self.addCleanup(self.connection.close)
        self.repo = RawEvidenceRepository(self.connection)
        self.change = change_for(self.old, self.new)

    def writer(self, change=None, connection=None):
        return RawEvidenceRepository(connection or self.connection,
            source_change_authority=ControlledSourceChangeAuthority(approval(change or self.change)))

    def count(self):
        return self.connection.execute("SELECT COUNT(*) FROM mind_evidence_source_lineage").fetchone()[0]

    def test_new_occurrence_does_not_supersede_old_or_grant_authority(self):
        self.assertEqual(self.repo.require_current_use(self.old.id), self.old)
        self.assertEqual(self.repo.require_current_use(self.new.id), self.new)
        with self.assertRaises(SourceChangeRejected):
            self.repo.record_source_change(self.change)
        self.assertEqual(self.count(), 0)

    def test_all_four_changes_are_distinct_and_history_preserves_identity(self):
        for kind in SourceChangeKind:
            original = self.repo.get_by_id(self.old.id)
            change = change_for(original, self.new if kind in (
                SourceChangeKind.REVISION, SourceChangeKind.TEMPORAL_SUPERSESSION) else None, kind=kind)
            result = self.writer(change).record_source_change(change)
            self.assertEqual(result.authorization.request.kind, kind)
        history = self.repo.get_by_id(self.old.id)
        self.assertEqual(history.id, self.old.id)
        self.assertEqual(history.source_fingerprint, self.old.source_fingerprint)
        self.assertEqual(history.historical_existence, "occurred")
        self.assertEqual(history.current_head_version, 1)
        self.assertEqual(history.source_lineage_version, 4)
        self.assertEqual(len(history.lineage_restrictions), 4)
        self.assertEqual(self.repo.get_by_source(self.old.subject_id, self.old.source_ref), history)
        with self.assertRaises(RawEvidenceNotCurrentError):
            self.repo.require_current_use(self.old.id)
        self.assertEqual(self.repo.require_current_use(self.new.id), self.new)

    def test_scope_is_enforced_half_open_purpose_and_legacy_is_conservative(self):
        scope = SourceChangeScope(EvidenceUsePurpose.EVIDENTIAL_SUPPORT, 100, 200)
        change = replace(self.change, scope=scope)
        self.writer(change).record_source_change(change)
        for purpose, time, allowed in (
            (EvidenceUsePurpose.EVIDENTIAL_SUPPORT, 99, True),
            (EvidenceUsePurpose.EVIDENTIAL_SUPPORT, 100, False),
            (EvidenceUsePurpose.EVIDENTIAL_SUPPORT, 199, False),
            (EvidenceUsePurpose.EVIDENTIAL_SUPPORT, 200, True),
            (EvidenceUsePurpose.CAUSAL_HISTORY, 150, True),
        ):
            decision = self.repo.check_current_use(self.old.id, EvidenceUse(purpose, time))
            self.assertEqual(decision.allowed, allowed)
            self.assertEqual(bool(decision.restrictions), not allowed)
        self.assertEqual(len(self.repo.get_by_id(self.old.id).lineage_restrictions), 1)
        with self.assertRaises(RawEvidenceNotCurrentError):
            self.repo.require_current_use(self.old.id)

    def test_replay_exact_and_changed_payload_conflicts(self):
        writer = self.writer()
        result = writer.record_source_change(self.change)
        self.assertEqual(writer.record_source_change(self.change), result)
        changed = replace(self.change, scope=SourceChangeScope(None, 100))
        with self.assertRaises(SourceChangeConflict):
            self.writer(changed).record_source_change(changed)
        self.assertEqual(self.count(), 1)

    def test_new_operation_cannot_evade_version_or_source_event(self):
        result = self.writer().record_source_change(self.change)
        changed = replace(self.change, operation_id=uuid.uuid4())
        with self.assertRaises(RawEvidenceStaleHeadError):
            self.writer(changed).record_source_change(changed)
        new_pin = EvidenceVersionPin.of(self.repo.get_by_id(self.old.id))
        changed = replace(changed, original=new_pin)
        authorization = replace(result.authorization, request=changed)
        writer = RawEvidenceRepository(self.connection,
            source_change_authority=ControlledSourceChangeAuthority(authorization))
        with self.assertRaises(SourceChangeConflict):
            writer.record_source_change(changed)
        self.assertEqual(self.count(), 1)

    def test_no_caller_role_or_unapproved_operation_grants_authority(self):
        with self.assertRaises(TypeError):
            self.writer().record_source_change({"owner": "home_message_authority", "trusted": True})
        other = replace(self.change, operation_id=uuid.uuid4())
        with self.assertRaises(SourceChangeRejected):
            self.writer().record_source_change(other)
        for mode in ("off", "shadow", "blocked"):
            writer = RawEvidenceRepository(self.connection,
                source_change_authority=ControlledSourceChangeAuthority(approval(self.change), mode=mode))
            with self.assertRaises(SourceChangeRejected):
                writer.record_source_change(self.change)
        self.assertEqual(self.count(), 0)

    def test_real_off_shadow_and_config_active_do_not_access_or_activate_lineage(self):
        from app.main import create_app
        from app.whole_mind.runtime_gate import build_runtime_gate_snapshot, CHAT_INGRESS_MODE_ENV
        from tests.asgi import request

        existing = self.writer().record_source_change(self.change)
        attempts = []
        def authorized_connection(*args, **kwargs):
            connection = connect_existing_database(*args, **kwargs)
            def authorize(action, table, column, database, trigger):
                if table == "mind_evidence_source_lineage" or (
                    table == "mind_raw_evidence" and column == "source_lineage_version"
                ):
                    attempts.append((action, table, column))
                    return sqlite3.SQLITE_DENY
                return sqlite3.SQLITE_OK
            connection.set_authorizer(authorize)
            return connection
        for mode in ("off", "shadow", "active"):
            app = create_app(self.path, whole_mind_runtime_gate=build_runtime_gate_snapshot(
                {CHAT_INGRESS_MODE_ENV: mode}))  # no synthetic durable READY
            body = dict(client_turn_id=str(uuid.uuid4()), kind="submit", mori_messages=[
                dict(client_id=f"plain-{mode}", type="text", content="ordinary controlled chat",
                     reply_to_id=None, group_id=None, metadata={})])
            async def exercise():
                async with app.router.lifespan_context(app):
                    return await request(app, "POST", f"/api/sessions/{DEFAULT_SESSION_ID}/turns", body)
            with patch("app.main.connect_existing_database", side_effect=authorized_connection), patch(
                "app.api.database.connect_existing_database", side_effect=authorized_connection
            ):
                status, _ = asyncio.run(exercise())
            self.assertEqual(status, 503 if mode == "active" else 201)
        self.assertEqual(attempts, [])
        self.assertEqual(self.repo.source_lineage_history(self.old.id), (existing,))
        self.assertEqual(self.connection.execute("SELECT COUNT(*) FROM mind_raw_evidence").fetchone()[0], 2)

    def test_unknown_alias_versions_and_unsupported_owner_are_rejected(self):
        for kwargs in (
            dict(source_owner="foreign_owner"), dict(source_kind="unsupported"),
            dict(fingerprint_version="future-v2"), dict(validity_version=True),
            dict(evidence_id=self.old.source_ref), dict(fingerprint="bad"),
        ):
            with self.subTest(kwargs=kwargs), self.assertRaises((TypeError, ValueError)):
                replace(self.change.original, **kwargs)
        for kwargs in (dict(kind="revision"), dict(contract_version="future"),
                       dict(subject_id=self.old.source_ref), dict(replacement=self.change.original)):
            with self.subTest(kwargs=kwargs), self.assertRaises((TypeError, ValueError)):
                replace(self.change, **kwargs)
        for scope in ((None, True, None), (None, 20, 20), ("unknown", 0, None)):
            with self.assertRaises((TypeError, ValueError)):
                SourceChangeScope(*scope)

    def test_wrong_subject_source_unknown_version_and_missing_replacement_no_backfill(self):
        bad_requests = [
            replace(self.change, subject_id=SubjectId(uuid.uuid4())),
            replace(self.change, original=replace(self.change.original,
                source_ref=HomeTurnSubmitMoriMessageSourceRef(uuid.uuid4()))),
            replace(self.change, original=replace(self.change.original, validity_version=99)),
            replace(self.change, replacement=replace(self.change.replacement, evidence_id=RawEvidenceId.new())),
        ]
        for change in bad_requests:
            with self.subTest(change=change), self.assertRaises((RawEvidenceError, RuntimeError)):
                self.writer(change).record_source_change(change)
        self.assertEqual(self.count(), 0)
        self.assertEqual(self.connection.execute("SELECT COUNT(*) FROM mind_raw_evidence").fetchone()[0], 2)

    def test_existing_other_subject_replacement_is_rejected(self):
        other = SubjectId(uuid.uuid4())
        self.connection.execute("INSERT INTO mind_subjects (id, subject_key, created_at_ms) VALUES (?, 'fixture-other', 1)",
                                (other.to_database(),))
        # Direct A1 setup only for a foreign-Subject adversary; not a production
        # admission claim. Main fixtures traverse real /turns and A2 settlement.
        foreign = self.repo.admit_home_turn_message(subject_id=other, source_ref=self.new.source_ref)
        change = replace(self.change, replacement=EvidenceVersionPin.of(foreign))
        with self.assertRaises(SourceChangeRejected):
            self.writer(change).record_source_change(change)
        self.assertEqual(self.count(), 0)

    def test_restricted_replacement_is_not_a_silent_repoint_or_scope_escape(self):
        restricted = change_for(self.new, kind=SourceChangeKind.WITHDRAWAL,
                                scope=SourceChangeScope(EvidenceUsePurpose.DECISION_REASON, 500))
        self.writer(restricted).record_source_change(restricted)
        change = replace(self.change, replacement=EvidenceVersionPin.of(self.repo.get_by_id(self.new.id)))
        with self.assertRaises(SourceChangeRejected):
            self.writer(change).record_source_change(change)
        self.assertEqual(self.count(), 1)

    def test_favorite_message_version_is_not_content_version(self):
        before = self.connection.execute("SELECT version FROM messages WHERE id=?", (self.old.source_ref.to_database(),)).fetchone()[0]
        MessageRepository(self.connection).set_favorite_for_session(
            DEFAULT_SESSION_ID, self.old.source_ref.to_database(), is_favorite=True, expected_version=before)
        self.writer().record_source_change(self.change)
        self.assertEqual(self.repo.get_by_id(self.old.id).source_fingerprint, self.old.source_fingerprint)

    def test_direct_content_mutation_cannot_be_legitimized_and_quarantine_survives_rejection(self):
        self.connection.execute("UPDATE messages SET content='unauthorized' WHERE id=?", (self.old.source_ref.to_database(),))
        with self.assertRaises(SourceChangeRejected):
            self.writer().record_source_change(self.change)
        self.assertEqual(self.count(), 0)
        independent = connect_database(self.path)
        try:
            actual = RawEvidenceRepository(independent).get_by_id(self.old.id)
            self.assertEqual(actual.current_use_eligibility, CurrentUseEligibility.QUARANTINED)
            self.assertEqual(actual.current_head_version, 2)
            self.assertEqual(actual.source_fingerprint, self.old.source_fingerprint)
        finally:
            independent.close()

    def test_replacement_corruption_rejects_and_keeps_its_quarantine(self):
        self.connection.execute("UPDATE messages SET content='unauthorized' WHERE id=?", (self.new.source_ref.to_database(),))
        with self.assertRaises(SourceChangeRejected):
            self.writer().record_source_change(self.change)
        self.assertEqual(self.repo.get_by_id(self.new.id).current_use_eligibility, CurrentUseEligibility.QUARANTINED)
        self.assertEqual(self.count(), 0)

    def test_history_replay_is_not_current_permission_and_rejection_keeps_both_histories(self):
        record = self.writer().record_source_change(self.change)
        self.connection.execute("UPDATE messages SET content='unauthorized' WHERE id=?", (self.old.source_ref.to_database(),))
        with immediate_transaction(self.connection):
            decision = self.repo.check_current_use(self.old.id)
            self.assertFalse(decision.allowed)
            self.assertEqual(decision.restrictions, (record,))
        self.assertEqual(self.repo.get_by_id(self.old.id).current_head_version, 2)
        self.assertEqual(self.repo.source_lineage_history(self.old.id), (record,))
        self.assertEqual(self.writer().record_source_change(self.change), record)
        historical_replay = self.repo.admit_home_turn_message(
            subject_id=self.old.subject_id, source_ref=self.old.source_ref)
        self.assertEqual(historical_replay.lineage_restrictions, (record,))
        with self.assertRaises(RawEvidenceNotCurrentError):
            self.repo.require_current_use(self.old.id)

    def test_existing_home_recall_remains_real_withdrawal_history(self):
        MessageRepository(self.connection).recall_for_session(DEFAULT_SESSION_ID,
            self.old.source_ref.to_database(), expected_version=1)
        with self.assertRaises(RawEvidenceNotCurrentError):
            self.repo.require_current_use(self.old.id)
        self.assertEqual(self.repo.validity_events(self.old.id)[-1].transition_kind.value, "source_recall_withdrawal")
        self.assertEqual(self.count(), 0)

    def test_nested_throwing_api_rejected_and_explicit_result_commits_denial(self):
        self.connection.execute("UPDATE messages SET content='unauthorized' WHERE id=?", (self.old.source_ref.to_database(),))
        with immediate_transaction(self.connection):
            with self.assertRaises(SourceChangeRejected):
                self.repo.require_current_use(self.old.id)
            with self.assertRaises(SourceChangeRejected):
                self.writer().record_source_change(self.change)
            decision = self.repo.check_current_use(self.old.id)
            if decision.allowed:
                self.fail("Target write must not be reached")
        self.assertEqual(self.repo.get_by_id(self.old.id).current_head_version, 2)

    def test_cached_allowed_result_is_not_final_acceptance_permission(self):
        cached = self.repo.check_current_use(self.old.id)
        self.writer().record_source_change(self.change)
        self.assertTrue(cached.allowed)
        with immediate_transaction(self.connection):
            final = self.repo.check_current_use(self.old.id)
            self.assertFalse(final.allowed)
        self.assertEqual(self.count(), 1)

    def test_concurrent_gate_waits_for_lineage_commit_not_cached_eligibility(self):
        self.assertTrue(self.repo.check_current_use(self.old.id).allowed)
        inserted = threading.Event()
        gate_started = threading.Event()
        def write():
            connection = connect_database(self.path)
            try:
                writer = self.writer(connection=connection)
                append = writer._append_source_lineage
                def intercept(*args):
                    result = append(*args)
                    inserted.set()
                    if not gate_started.wait(10):
                        raise AssertionError("gate did not start")
                    return result
                with patch.object(writer, "_append_source_lineage", side_effect=intercept):
                    return writer.record_source_change(self.change)
            finally:
                connection.close()
        def use():
            if not inserted.wait(10):
                raise AssertionError("writer did not reach transaction")
            connection = connect_database(self.path)
            try:
                gate_started.set()
                with immediate_transaction(connection):
                    decision = RawEvidenceRepository(connection).check_current_use(self.old.id)
                    return decision.allowed
            finally:
                connection.close()
        with ThreadPoolExecutor(2) as pool:
            writing, checking = pool.submit(write), pool.submit(use)
            self.assertIsNotNone(writing.result())
            self.assertFalse(checking.result())

    def test_concurrent_home_recall_before_lineage_acceptance_persists_denial(self):
        recalled = threading.Event()
        accepting = threading.Event()
        def recall():
            connection = connect_database(self.path)
            try:
                with immediate_transaction(connection):
                    MessageRepository(connection).recall_for_session(DEFAULT_SESSION_ID,
                        self.old.source_ref.to_database(), expected_version=1)
                    recalled.set()
                    if not accepting.wait(10):
                        raise AssertionError("acceptance did not start")
            finally:
                connection.close()
        def accept():
            if not recalled.wait(10):
                raise AssertionError("recall did not start")
            connection = connect_database(self.path)
            try:
                accepting.set()
                with self.assertRaises(SourceChangeRejected):
                    self.writer(connection=connection).record_source_change(self.change)
            finally:
                connection.close()
        with ThreadPoolExecutor(2) as pool:
            first, second = pool.submit(recall), pool.submit(accept)
            first.result()
            second.result()
        self.assertEqual(self.count(), 0)
        self.assertEqual(self.repo.get_by_id(self.old.id).current_head_version, 2)

    def test_concurrent_same_operation_converges_and_competing_versions_do_not(self):
        def run(change, barrier):
            connection = connect_database(self.path)
            try:
                barrier.wait(timeout=10)
                return self.writer(change, connection).record_source_change(change)
            finally:
                connection.close()
        barrier = threading.Barrier(2)
        with ThreadPoolExecutor(2) as pool:
            futures = [pool.submit(run, self.change, barrier) for _ in range(2)]
            self.assertEqual(futures[0].result(), futures[1].result())
        pinned = self.repo.get_by_id(self.old.id)
        requests = [change_for(pinned, self.new) for _ in range(2)]
        barrier = threading.Barrier(2)
        with ThreadPoolExecutor(2) as pool:
            futures = [pool.submit(run, item, barrier) for item in requests]
            results = []
            for future in futures:
                try:
                    results.append(future.result())
                except RawEvidenceStaleHeadError:
                    results.append(None)
        self.assertEqual(sum(item is not None for item in results), 1)
        self.assertEqual(self.count(), 2)

    def test_history_queries_share_one_snapshot_during_concurrent_lineage_commit(self):
        for entry in ("get_by_id", "get_by_source", "source_lineage_history",
                      "audit_source_lineage", "audit_recovery_state"):
            with self.subTest(entry=entry):
                original = self.repo.get_by_id(self.old.id)
                change = change_for(original, self.new)
                base_read, committed = threading.Event(), threading.Event()
                def read():
                    connection = connect_database(self.path)
                    try:
                        repo = RawEvidenceRepository(connection)
                        hook = "_source_row" if entry == "get_by_source" else "_lineage_base_record"
                        original_read = getattr(repo, hook)
                        blocked = False
                        def intercept(*args):
                            nonlocal blocked
                            result = original_read(*args)
                            if not blocked:
                                blocked = True
                                base_read.set()
                                if not committed.wait(10):
                                    raise AssertionError("writer did not commit")
                            return result
                        with patch.object(repo, hook, side_effect=intercept):
                            if entry == "get_by_source":
                                result = repo.get_by_source(self.old.subject_id, self.old.source_ref)
                            elif entry.startswith("audit_"):
                                result = getattr(repo, entry)()
                            else:
                                result = getattr(repo, entry)(self.old.id)
                        self.assertFalse(connection.in_transaction)
                        return result
                    finally:
                        connection.close()
                with ThreadPoolExecutor(1) as pool:
                    reading = pool.submit(read)
                    self.assertTrue(base_read.wait(10))
                    try:
                        self.writer(change).record_source_change(change)
                    finally:
                        committed.set()
                    result = reading.result(timeout=10)
                if entry == "audit_recovery_state":
                    result = next(item for item in result[0] if item.id == self.old.id)
                if entry in ("source_lineage_history", "audit_source_lineage"):
                    self.assertEqual(len(result), original.source_lineage_version)
                else:
                    self.assertEqual(result.source_lineage_version, original.source_lineage_version)
                    self.assertEqual(len(result.lineage_restrictions), result.source_lineage_version)
                self.assertEqual(self.repo.get_by_id(self.old.id).source_lineage_version,
                                 original.source_lineage_version + 1)

    def test_insert_then_failure_rolls_back_record_and_head_together(self):
        writer = self.writer()
        real = writer._append_source_lineage
        def fail(*args):
            real(*args)
            raise RuntimeError("controlled post-write failure")
        with patch.object(writer, "_append_source_lineage", side_effect=fail):
            with self.assertRaises(RuntimeError):
                writer.record_source_change(self.change)
        self.assertEqual(self.count(), 0)
        self.assertEqual(self.repo.get_by_id(self.old.id).source_lineage_version, 0)
        writer.record_source_change(self.change)
        self.assertEqual(self.count(), 1)

    def test_history_snapshot_reuses_caller_transaction_and_closes_own_on_error(self):
        with self.assertRaisesRegex(RuntimeError, "controlled outer rollback"):
            with immediate_transaction(self.connection):
                self.connection.execute("UPDATE messages SET is_favorite=1 WHERE id=?",
                                        (self.old.source_ref.to_database(),))
                self.repo.get_by_id(self.old.id)
                self.repo.get_by_source(self.old.subject_id, self.old.source_ref)
                self.repo.source_lineage_history(self.old.id)
                self.repo.audit_source_lineage()
                self.repo.audit_recovery_state()
                self.assertTrue(self.connection.in_transaction)
                raise RuntimeError("controlled outer rollback")
        self.assertEqual(self.connection.execute("SELECT is_favorite FROM messages WHERE id=?",
                                                (self.old.source_ref.to_database(),)).fetchone()[0], 0)
        self.connection.execute("UPDATE mind_raw_evidence SET source_lineage_version=1 WHERE id=?", (self.old.id.to_database(),))
        with self.assertRaises(RawEvidenceHeadInvariantError):
            self.repo.get_by_id(self.old.id)
        self.assertFalse(self.connection.in_transaction)

    def test_immutable_sql_and_independent_owner_backup_readback(self):
        result = self.writer().record_source_change(self.change)
        for sql in ("DELETE FROM mind_evidence_source_lineage", "UPDATE mind_evidence_source_lineage SET origin='x'"):
            with self.assertRaises(sqlite3.IntegrityError):
                self.connection.execute(sql)
        target = Path(self.temp.name) / "restored.sqlite3"
        backup_database(self.path, target)
        connection = connect_database(target)
        try:
            repo = RawEvidenceRepository(connection)
            self.assertEqual(repo.audit_source_lineage(), (result,))
            self.assertFalse(repo.check_current_use(self.old.id).allowed)
        finally:
            connection.close()

    def test_replace_cannot_overwrite_any_unique_lineage_identity(self):
        change = replace(self.change, scope=SourceChangeScope(
            EvidenceUsePurpose.EVIDENTIAL_SUPPORT, 100, 200))
        record = self.writer(change).record_source_change(change)
        before = self.repo.get_by_id(self.old.id)
        stored = dict(self.connection.execute(
            "SELECT * FROM mind_evidence_source_lineage").fetchone())
        schema = self.connection.execute(
            "SELECT type, name, sql FROM sqlite_schema ORDER BY type, name").fetchall()
        self.assertEqual(self.connection.execute("PRAGMA recursive_triggers").fetchone()[0], 0)
        self.assertEqual(self.connection.execute("PRAGMA foreign_keys").fetchone()[0], 1)
        self.assertEqual(self.connection.execute("PRAGMA ignore_check_constraints").fetchone()[0], 0)
        columns = ','.join(f'"{column}"' for column in stored)
        sql = (f'INSERT OR REPLACE INTO mind_evidence_source_lineage ({columns}) '
               f'VALUES ({",".join("?" for _ in stored)})')
        for conflict in ("all", "operation", "sequence", "event"):
            with self.subTest(conflict=conflict):
                candidate = dict(stored)
                # Each single-key case leaves the other unique keys fresh.
                if conflict not in ("all", "operation"):
                    candidate["operation_id"] = str(uuid.uuid4())
                if conflict not in ("all", "sequence"):
                    candidate["lineage_version"] = 2
                if conflict not in ("all", "event"):
                    candidate["source_event_id"] = str(uuid.uuid4())
                changed = replace(change,
                    operation_id=uuid.UUID(candidate["operation_id"]),
                    original=replace(change.original, lineage_version=candidate["lineage_version"] - 1),
                    scope=SourceChangeScope(EvidenceUsePurpose.EVIDENTIAL_SUPPORT, 200, 300))
                raw = encode_request(changed)
                candidate.update(request_json=raw, request_sha256=hashlib.sha256(raw.encode()).hexdigest())
                # Roll back even on the pre-fix red run, isolating all four probes.
                self.connection.execute("SAVEPOINT replace_probe")
                try:
                    with self.assertRaisesRegex(sqlite3.IntegrityError, "Source lineage is immutable"):
                        self.connection.execute(sql, tuple(candidate.values()))
                    self.assertEqual(dict(self.connection.execute(
                        "SELECT * FROM mind_evidence_source_lineage").fetchone()), stored)
                    self.assertEqual(self.count(), 1)
                    self.assertEqual(self.repo.get_by_id(self.old.id), before)
                    self.assertEqual(self.repo.audit_source_lineage(), (record,))
                    for purpose, at_ms, allowed in (
                        (EvidenceUsePurpose.EVIDENTIAL_SUPPORT, 150, False),
                        (EvidenceUsePurpose.EVIDENTIAL_SUPPORT, 250, True),
                        (EvidenceUsePurpose.CAUSAL_HISTORY, 150, True),
                    ):
                        self.assertEqual(self.repo.check_current_use(
                            self.old.id, EvidenceUse(purpose, at_ms)).allowed, allowed)
                finally:
                    self.connection.execute("ROLLBACK TO replace_probe")
                    self.connection.execute("RELEASE replace_probe")
        self.assertEqual(self.connection.execute(
            "SELECT type, name, sql FROM sqlite_schema ORDER BY type, name").fetchall(), schema)
        self.assertEqual(self.connection.execute("PRAGMA foreign_key_check").fetchall(), [])
        self.assertEqual(self.connection.execute("PRAGMA integrity_check").fetchone()[0], "ok")
        self.assertEqual(self.writer(change).record_source_change(change), record)
        with self.assertRaises(SourceChangeConflict):
            changed = replace(change, scope=SourceChangeScope(None))
            self.writer(changed).record_source_change(changed)
        appended_change = change_for(before, self.new)
        appended = self.writer(appended_change).record_source_change(appended_change)
        self.assertEqual(appended.lineage_version, 2)
        self.assertEqual(self.repo.source_lineage_history(self.old.id), (record, appended))

    def test_owner_readback_rejects_tampered_head_and_missing_history(self):
        self.writer().record_source_change(self.change)
        self.connection.execute("UPDATE mind_raw_evidence SET source_lineage_version=2 WHERE id=?", (self.old.id.to_database(),))
        with self.assertRaises(RawEvidenceHeadInvariantError):
            self.repo.get_by_id(self.old.id)

    def test_replace_cannot_address_a_hidden_rowid(self):
        record = self.writer().record_source_change(self.change)
        before = self.repo.get_by_id(self.old.id)
        stored = dict(self.connection.execute(
            "SELECT * FROM mind_evidence_source_lineage").fetchone())
        # All three business unique keys are fresh, isolating the hidden key.
        change = change_for(before, self.new, scope=SourceChangeScope(None, 200))
        raw = encode_request(change)
        candidate = dict(stored, operation_id=str(change.operation_id),
                         source_event_id=str(approval(change).source_event_id),
                         lineage_version=2, request_json=raw,
                         request_sha256=hashlib.sha256(raw.encode()).hexdigest())
        columns = ','.join(f'"{column}"' for column in candidate)
        for alias in ("rowid", "_rowid_", "oid"):
            with self.subTest(alias=alias):
                self.connection.execute("SAVEPOINT hidden_key_probe")
                try:
                    # The first row of a disposable pre-fix table has rowid 1.
                    with self.assertRaisesRegex(sqlite3.OperationalError, "has no column named " + alias):
                        self.connection.execute(
                            f'INSERT OR REPLACE INTO mind_evidence_source_lineage ("{alias}",{columns}) '
                            f'VALUES (1,{",".join("?" for _ in candidate)})', tuple(candidate.values()))
                    self.assertEqual(dict(self.connection.execute(
                        "SELECT * FROM mind_evidence_source_lineage").fetchone()), stored)
                    self.assertEqual(self.count(), 1)
                    self.assertEqual(self.repo.get_by_id(self.old.id), before)
                    self.assertEqual(self.repo.audit_source_lineage(), (record,))
                    self.assertFalse(self.repo.check_current_use(self.old.id,
                        EvidenceUse(EvidenceUsePurpose.EVIDENTIAL_SUPPORT, 150)).allowed)
                finally:
                    self.connection.execute("ROLLBACK TO hidden_key_probe")
                    self.connection.execute("RELEASE hidden_key_probe")

    def test_upgrade_from_frozen_0008_preserves_actual_evidence_and_ids(self):
        migrations = Path(self.temp.name) / "old-migrations"
        migrations.mkdir()
        for path in sorted(MIGRATIONS_DIR.glob("*.sql"))[:8]:
            shutil.copyfile(path, migrations / path.name)
        old_path = Path(self.temp.name) / "schema8.sqlite3"
        upgrade_database(old_path, migrations_dir=migrations)
        old_connection = connect_database(old_path)
        try:
            # Copy controlled authoritative records into the actual frozen v8
            # schema, not a mock schema or a downgrade of v9.
            tables = [row[0] for row in old_connection.execute(
                "SELECT name FROM sqlite_schema WHERE type='table' AND name NOT LIKE 'sqlite_%' AND name != 'schema_migrations'")]
            old_connection.execute("PRAGMA foreign_keys=OFF")
            with immediate_transaction(old_connection):
                for table in tables:
                    old_connection.execute(f'DELETE FROM "{table}"')
                    columns = [row[1] for row in old_connection.execute(f'PRAGMA table_info("{table}")')]
                    names = ','.join(f'"{column}"' for column in columns)
                    rows = self.connection.execute(f'SELECT {names} FROM "{table}"').fetchall()
                    old_connection.executemany(f'INSERT INTO "{table}" ({names}) VALUES ({",".join("?" for _ in columns)})',
                                              [tuple(row) for row in rows])
            old_connection.execute("PRAGMA foreign_keys=ON")
            self.assertEqual(old_connection.execute("PRAGMA foreign_key_check").fetchall(), [])
            with self.assertRaises(RuntimeError):
                validate_datastore(old_path)
            self.assertEqual(old_connection.execute("SELECT MAX(version) FROM schema_migrations").fetchone()[0], 8)
            self.assertEqual(upgrade_database(old_path).applied_versions, (9, 10, 11, 12, 13, 14, 15, 16, 17, 18))
            validate_datastore(old_path)
            repo = RawEvidenceRepository(old_connection)
            self.assertEqual(repo.get_by_id(self.old.id), self.old)
            self.assertEqual(repo.get_by_id(self.new.id), self.new)
            self.assertEqual(repo.audit_source_lineage(), ())
            self.writer(connection=old_connection).record_source_change(self.change)
            self.assertFalse(repo.check_current_use(self.old.id).allowed)
        finally:
            old_connection.close()

    def test_process_death_before_and_after_commit(self):
        script = '''
import os, sys, uuid
from app.db.connection import connect_database
from app.whole_mind.raw_evidence import RawEvidenceId
from app.whole_mind.raw_evidence_repository import RawEvidenceRepository
from source_lineage_test_support import change_for, approval, ControlledSourceChangeAuthority
c = connect_database(sys.argv[1])
r = RawEvidenceRepository(c)
a,b = [r.get_by_id(RawEvidenceId.from_database(v)) for v in sys.argv[2:4]]
change = change_for(a,b,operation_id=uuid.UUID(sys.argv[4]))
r = RawEvidenceRepository(c, source_change_authority=ControlledSourceChangeAuthority(approval(change)))
if sys.argv[5] == "before":
    real = r._append_source_lineage
    def crash(*args):
        real(*args)
        os._exit(23)
    r._append_source_lineage = crash
r.record_source_change(change)
os._exit(23)
'''
        for point in ("before", "after"):
            child = subprocess.run([sys.executable, "-B", "-c", script, str(self.path),
                self.old.id.to_database(), self.new.id.to_database(), str(self.change.operation_id), point],
                capture_output=True, text=True, timeout=60)
            self.assertEqual(child.returncode, 23, child.stderr)
            self.assertEqual(self.count(), 0 if point == "before" else 1)
            self.assertEqual(self.repo.get_by_id(self.old.id).source_lineage_version, self.count())
        result = self.writer().record_source_change(self.change)
        self.assertEqual(result.lineage_version, 1)
        self.assertEqual(self.count(), 1)


if __name__ == "__main__":
    unittest.main()
