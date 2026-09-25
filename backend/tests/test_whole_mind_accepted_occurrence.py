from __future__ import annotations

import tempfile
import copy
import sqlite3
import threading
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
import unittest
import uuid
from pathlib import Path
from unittest import mock

from app.db.connection import connect_database
from app.db.migrator import initialize_database
from app.db.repositories import DEFAULT_SESSION_ID
from app.main import create_app
from app.turn_service import FixedTurnProvider
from app.whole_mind.accepted_occurrence_admission import (
    AcceptedOccurrenceAdmissionCoordinator,
    PreparedAcceptedOccurrence,
)
from app.whole_mind.evidence_admission_repository import EvidenceAdmissionRepository
from app.whole_mind.durable_activation import (
    DURABLE_ACTIVE_GATE_ENV,
    DURABLE_ACTIVATION_SCHEMA_VERSION,
    DurableActivationSnapshot,
    DurableActivationState,
    DurableActivationValidity,
    _generation_for,
    build_durable_activation_snapshot,
)
from app.whole_mind.evidence_admission import (
    AdmissionEpochAuthorization,
    EvidenceAdmissionConflictError,
)
from app.whole_mind.runtime_gate import (
    CHAT_INGRESS_MODE_ENV,
    WholeMindMode,
    build_runtime_gate_snapshot,
)
from tests.asgi import request


class RecordingProvider:
    def __init__(self, *, fail: bool = False) -> None:
        self.fail = fail
        self.calls = 0

    def generate(self, context, *, kind):
        del context, kind
        self.calls += 1
        if self.fail:
            raise RuntimeError("private provider failure")
        return (
            {
                "role": "silas",
                "type": "text",
                "content": "回复",
                "metadata": {},
            },
        )


class AcceptedOccurrenceProductionTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.database_path = Path(self.temporary.name) / "home.sqlite3"
        initialize_database(self.database_path)
        self.session_id = DEFAULT_SESSION_ID

    def body(self, *, client_turn_id: str | None = None, count: int = 1) -> dict:
        messages = []
        for index in range(count):
            messages.append(
                {
                    "client_id": f"m-{index}-{uuid.uuid4()}",
                    "type": "text" if index == 0 else "link",
                    "content": "第一条" if index == 0 else "https://example.test",
                    "reply_to_id": None,
                    "group_id": "batch" if count > 1 else None,
                    "metadata": {"index": index},
                }
            )
        return {
            "client_turn_id": client_turn_id or str(uuid.uuid4()),
            "kind": "submit",
            "mori_messages": messages,
            "regenerate_from_message_id": None,
            "expected_message_version": None,
        }

    def app(self, provider=None, *, durable_ready: bool = True):
        runtime = build_runtime_gate_snapshot(
            {CHAT_INGRESS_MODE_ENV: WholeMindMode.ACTIVE.value}
        )
        durable = build_durable_activation_snapshot({})
        if durable_ready:
            # Synthetic authority in a disposable test database, never a
            # production configuration switch or evidence that Stage 2D passed.
            durable = DurableActivationSnapshot(
                schema_version=DURABLE_ACTIVATION_SCHEMA_VERSION,
                state=DurableActivationState.READY,
                validity=DurableActivationValidity.VALID,
                generation=_generation_for(
                    schema_version=DURABLE_ACTIVATION_SCHEMA_VERSION,
                    state=DurableActivationState.READY,
                    validity=DurableActivationValidity.VALID,
                ),
            )
        return create_app(
            self.database_path,
            turn_provider=provider or RecordingProvider(),
            whole_mind_runtime_gate=runtime,
            whole_mind_durable_activation=durable,
        )

    async def post(self, app, body):
        return await request(
            app,
            "POST",
            f"/api/sessions/{self.session_id}/turns",
            body,
        )

    def counts(self) -> tuple[int, int, int]:
        connection = connect_database(self.database_path)
        try:
            return (
                connection.execute(
                    "SELECT COUNT(*) FROM mind_raw_evidence"
                ).fetchone()[0],
                connection.execute(
                    "SELECT COUNT(*) FROM mind_evidence_admission_obligations"
                ).fetchone()[0],
                connection.execute(
                    """
                    SELECT COUNT(*)
                    FROM mind_evidence_admission_obligations
                    WHERE state = 'settled'
                    """
                ).fetchone()[0],
            )
        finally:
            connection.close()

    async def test_move_in_gate_blocks_active_before_home_persistence(self) -> None:
        provider = RecordingProvider()
        app = self.app(provider, durable_ready=False)

        status, response = await self.post(app, self.body())

        self.assertEqual(status, 503)
        self.assertEqual(
            response["error"]["code"],
            "WHOLE_MIND_CAPABILITY_NOT_READY",
        )
        self.assertEqual(provider.calls, 0)
        connection = connect_database(self.database_path)
        try:
            self.assertEqual(
                connection.execute("SELECT COUNT(*) FROM turns").fetchone()[0],
                0,
            )
            self.assertEqual(
                connection.execute("SELECT COUNT(*) FROM messages").fetchone()[0],
                0,
            )
        finally:
            connection.close()

    async def test_configuration_ready_cannot_bypass_pending_acceptance(self) -> None:
        provider = RecordingProvider()
        app = create_app(
            self.database_path,
            turn_provider=provider,
            whole_mind_runtime_gate=build_runtime_gate_snapshot(
                {CHAT_INGRESS_MODE_ENV: "active"}
            ),
            whole_mind_durable_activation=build_durable_activation_snapshot(
                {DURABLE_ACTIVE_GATE_ENV: "ready"}
            ),
        )
        status, response = await self.post(app, self.body())
        self.assertEqual(status, 503)
        self.assertEqual(response["error"]["code"], "WHOLE_MIND_CAPABILITY_NOT_READY")
        self.assertEqual(provider.calls, 0)
        self.assertEqual(self.counts(), (0, 0, 0))
        connection = connect_database(self.database_path)
        try:
            for table in ("turns", "messages", "mind_evidence_admission_epochs"):
                self.assertEqual(
                    connection.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0],
                    0,
                )
        finally:
            connection.close()

    async def test_active_submit_admits_each_accepted_message_once(self) -> None:
        provider = RecordingProvider()
        app = self.app(provider)
        body = self.body(count=2)

        status, response = await self.post(app, body)
        replay_status, replay = await self.post(app, body)

        self.assertEqual(status, 201)
        self.assertEqual(response["data"]["turn"]["status"], "completed")
        self.assertEqual(replay_status, 200)
        self.assertTrue(replay["data"]["replayed"])
        self.assertEqual(provider.calls, 1)
        self.assertEqual(self.counts(), (2, 1, 1))

    async def test_provider_failure_does_not_erase_accepted_evidence(self) -> None:
        provider = RecordingProvider(fail=True)
        app = self.app(provider)
        body = self.body()

        status, response = await self.post(app, body)

        self.assertEqual(status, 201)
        self.assertEqual(response["data"]["turn"]["status"], "failed")
        self.assertEqual(self.counts(), (1, 1, 1))

        app.state.turn_provider = FixedTurnProvider()
        retry_status, retried = await request(
            app,
            "POST",
            (
                f"/api/sessions/{self.session_id}/turns/"
                f"{body['client_turn_id']}/retry"
            ),
            {"expected_attempt_no": 1},
        )
        self.assertEqual(retry_status, 200)
        self.assertEqual(retried["data"]["turn"]["status"], "completed")
        self.assertEqual(self.counts(), (1, 1, 1))

    async def test_existing_off_history_is_not_backfilled(self) -> None:
        body = self.body()
        off_app = create_app(
            self.database_path,
            turn_provider=RecordingProvider(),
            whole_mind_runtime_gate=build_runtime_gate_snapshot({}),
        )
        first_status, _ = await self.post(off_app, body)
        self.assertEqual(first_status, 201)
        self.assertEqual(self.counts(), (0, 0, 0))

        active_app = self.app(RecordingProvider())
        replay_status, replay = await self.post(active_app, body)

        self.assertEqual(replay_status, 200)
        self.assertTrue(replay["data"]["replayed"])
        self.assertEqual(self.counts(), (0, 0, 0))

    async def test_startup_recovers_prepared_matching_occurrence(self) -> None:
        app = self.app(RecordingProvider())
        body = self.body()

        with mock.patch(
            "app.whole_mind.accepted_occurrence_admission."
            "AcceptedOccurrenceAdmissionCoordinator.settle",
            side_effect=EvidenceAdmissionConflictError(
                "synthetic settlement stop"
            ),
        ):
            status, response = await self.post(app, body)

        self.assertEqual(status, 201)
        self.assertEqual(response["data"]["turn"]["status"], "failed")
        self.assertEqual(self.counts(), (0, 1, 0))

        restarted = self.app(RecordingProvider())
        async with restarted.router.lifespan_context(restarted):
            pass

        self.assertEqual(self.counts(), (1, 1, 1))

    async def test_off_interval_does_not_promote_interrupted_preparation(self) -> None:
        body = self.body()
        active = self.app()
        with mock.patch(
            "app.db.message_authority.TurnRepository.begin",
            side_effect=sqlite3.OperationalError("synthetic stop before begin"),
        ):
            status, _ = await self.post(active, body)
        self.assertEqual(status, 503)
        self.assertEqual(self.counts(), (0, 1, 0))
        off = create_app(
            self.database_path,
            whole_mind_runtime_gate=build_runtime_gate_snapshot({}),
        )
        async with off.router.lifespan_context(off):
            status, _ = await self.post(off, body)
        self.assertEqual(status, 201)
        restarted = self.app()
        async with restarted.router.lifespan_context(restarted):
            pass
        self.assertEqual(self.counts(), (0, 1, 0))

    async def test_submit_replay_settles_without_second_provider_or_messages(self) -> None:
        provider = RecordingProvider()
        app = self.app(provider)
        body = self.body(count=2)
        with mock.patch.object(AcceptedOccurrenceAdmissionCoordinator, "settle"):
            status, first = await self.post(app, body)
        self.assertEqual(status, 201)
        self.assertEqual(self.counts(), (0, 1, 0))
        status, replay = await self.post(app, body)
        self.assertEqual(status, 200)
        self.assertEqual(first["data"]["turn"], replay["data"]["turn"])
        self.assertEqual(provider.calls, 1)
        self.assertEqual(self.counts(), (2, 1, 1))
        connection = connect_database(self.database_path)
        try:
            self.assertEqual(connection.execute("SELECT COUNT(*) FROM messages").fetchone()[0], 3)
        finally:
            connection.close()

    async def test_retry_replay_settles_without_second_provider(self) -> None:
        provider = RecordingProvider(fail=True)
        app = self.app(provider)
        body = self.body()
        with mock.patch.object(AcceptedOccurrenceAdmissionCoordinator, "settle"):
            await self.post(app, body)
            provider.fail = False
            status, _ = await request(
                app, "POST",
                f"/api/sessions/{self.session_id}/turns/{body['client_turn_id']}/retry",
                {"expected_attempt_no": 1},
            )
            self.assertEqual(status, 200)
        status, response = await request(
            app, "POST",
            f"/api/sessions/{self.session_id}/turns/{body['client_turn_id']}/retry",
            {"expected_attempt_no": 1},
        )
        self.assertEqual(status, 200)
        self.assertTrue(response["data"]["replayed"])
        self.assertEqual(provider.calls, 2)
        self.assertEqual(self.counts(), (1, 1, 1))

    async def test_request_payload_conflict_is_409(self) -> None:
        provider = RecordingProvider()
        app = self.app(provider)
        body = self.body()
        await self.post(app, body)
        changed = copy.deepcopy(body)
        changed["mori_messages"][0]["content"] = "different"
        status, response = await self.post(app, changed)
        self.assertEqual(status, 409)
        self.assertEqual(response["error"]["code"], "TURN_IDEMPOTENCY_CONFLICT")
        self.assertEqual(provider.calls, 1)
        self.assertEqual(self.counts(), (1, 1, 1))

    async def test_supersession_between_prepare_and_begin_rejects_home_write(self) -> None:
        original = AcceptedOccurrenceAdmissionCoordinator.prepare_submit

        def supersede(coordinator, **kwargs):
            prepared = original(coordinator, **kwargs)
            fence = prepared.epoch_fence
            EvidenceAdmissionRepository(coordinator.connection).create_or_replay_epoch(
                authorization=AdmissionEpochAuthorization(
                    subject_id=fence.subject_id,
                    source_scope=fence.source_scope,
                    covered_session_id=fence.covered_session_id,
                    runtime_configuration_generation=fence.runtime_configuration_generation,
                ),
                admission_epoch_key="synthetic-successor",
                expected_current_fence=fence,
            )
            return prepared

        provider = RecordingProvider()
        with mock.patch.object(AcceptedOccurrenceAdmissionCoordinator, "prepare_submit", supersede):
            status, response = await self.post(self.app(provider), self.body())
        self.assertEqual(status, 503)
        self.assertEqual(response["error"]["code"], "WHOLE_MIND_ADMISSION_UNAVAILABLE")
        self.assertEqual(provider.calls, 0)
        connection = connect_database(self.database_path)
        try:
            for table in ("turns", "messages", "mind_raw_evidence"):
                self.assertEqual(connection.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0], 0)
        finally:
            connection.close()

    def coordinator(self, connection, app):
        return AcceptedOccurrenceAdmissionCoordinator(
            connection,
            runtime_gate_generation=app.state.whole_mind_runtime_gate.generation,
            durable_activation_generation=app.state.whole_mind_durable_activation.generation,
        )

    async def test_recovery_page_advances_past_unresolved_prefix(self) -> None:
        app = self.app()
        connection = connect_database(self.database_path)
        try:
            coordinator = self.coordinator(connection, app)
            for _ in range(101):
                coordinator.prepare_submit(
                    session_id=uuid.UUID(self.session_id),
                    client_turn_id=uuid.uuid4(), request_hash="a" * 64,
                    expected_mori_message_count=1,
                )
            connection.execute(
                "UPDATE mind_evidence_admission_obligations SET created_at_ms = 0, head_updated_at_ms = 0"
            )
            with mock.patch.object(AcceptedOccurrenceAdmissionCoordinator, "settle"):
                await self.post(app, self.body())
            first = coordinator.recover_matching_prepared(limit=100)
            self.assertEqual(self.counts(), (0, 102, 0))
            self.assertIsNotNone(first.next_cursor)
            second = coordinator.recover_matching_prepared(limit=100, after=first.next_cursor)
            self.assertEqual(len(second.settled), 1)
            self.assertIsNone(second.next_cursor)
            self.assertEqual(self.counts(), (1, 102, 1))
        finally:
            connection.close()

    async def test_recovery_isolates_one_settlement_failure(self) -> None:
        app = self.app()
        with mock.patch.object(AcceptedOccurrenceAdmissionCoordinator, "settle"):
            await self.post(app, self.body())
            await self.post(app, self.body())
        connection = connect_database(self.database_path)
        try:
            first = EvidenceAdmissionRepository(connection).list_prepared()[0].id
            original = AcceptedOccurrenceAdmissionCoordinator.settle

            def fail_one(coordinator, prepared):
                if prepared.obligation_id == first:
                    raise EvidenceAdmissionConflictError("synthetic item failure")
                return original(coordinator, prepared)

            with mock.patch.object(AcceptedOccurrenceAdmissionCoordinator, "settle", fail_one):
                result = self.coordinator(connection, app).recover_matching_prepared()
            self.assertEqual(result.failed, (first,))
            self.assertEqual(len(result.settled), 1)
            self.assertEqual(self.counts(), (1, 2, 1))
        finally:
            connection.close()

    async def test_replay_settlement_failure_keeps_completed_home_result(self) -> None:
        provider = RecordingProvider()
        app = self.app(provider)
        body = self.body()
        with mock.patch.object(AcceptedOccurrenceAdmissionCoordinator, "settle"):
            _, first = await self.post(app, body)
        with mock.patch.object(
            AcceptedOccurrenceAdmissionCoordinator, "settle",
            side_effect=EvidenceAdmissionConflictError("synthetic settlement failure"),
        ):
            status, replay = await self.post(app, body)
        self.assertEqual(status, 503)
        self.assertEqual(replay["error"]["code"], "WHOLE_MIND_ADMISSION_UNAVAILABLE")
        lookup_status, replay = await request(
            app, "GET", f"/api/sessions/{self.session_id}/turns/{body['client_turn_id']}"
        )
        self.assertEqual(lookup_status, 200)
        self.assertFalse(replay["data"]["recovery_required"])
        self.assertEqual(replay["data"]["turn"], first["data"]["turn"])
        self.assertEqual(provider.calls, 1)
        self.assertEqual(self.counts(), (0, 1, 0))

    async def test_shadow_and_blocked_startup_fence_old_episode(self) -> None:
        for mode, ready in (("shadow", True), ("active", False)):
            with self.subTest(mode=mode):
                active = self.app()
                body = self.body()
                with mock.patch("app.db.message_authority.TurnRepository.begin", side_effect=sqlite3.OperationalError("stop")):
                    self.assertEqual((await self.post(active, body))[0], 503)
                old_fence = active.state.whole_mind_epoch_fence
                disabled = self.app(durable_ready=ready) if mode == "active" else create_app(
                    self.database_path,
                    whole_mind_runtime_gate=build_runtime_gate_snapshot({CHAT_INGRESS_MODE_ENV: mode}),
                )
                async with disabled.router.lifespan_context(disabled):
                    if mode == "shadow":
                        self.assertEqual((await self.post(disabled, body))[0], 201)
                # Revocation survives a second disabled startup and does not read
                # source content or resolve Subject authority.
                with mock.patch("app.whole_mind.identity.SubjectIdentityRepository.resolve_silas", side_effect=AssertionError("disabled Subject read")):
                    async with disabled.router.lifespan_context(disabled):
                        pass
                self.assertEqual((await self.post(active, self.body()))[0], 503)
                restarted = self.app()
                async with restarted.router.lifespan_context(restarted):
                    self.assertNotEqual(old_fence.epoch_id, restarted.state.whole_mind_epoch_fence.epoch_id)
                    self.assertEqual(old_fence.runtime_configuration_generation, restarted.state.whole_mind_epoch_fence.runtime_configuration_generation)
                self.assertEqual(self.counts()[0], 0)

    async def test_same_episode_restart_preserves_pre_begin_obligation(self) -> None:
        active = self.app()
        body = self.body()
        with mock.patch("app.db.message_authority.TurnRepository.begin", side_effect=sqlite3.OperationalError("stop")):
            self.assertEqual((await self.post(active, body))[0], 503)
        old_fence = active.state.whole_mind_epoch_fence
        restarted = self.app()
        async with restarted.router.lifespan_context(restarted):
            self.assertEqual(old_fence, restarted.state.whole_mind_epoch_fence)
            self.assertEqual((await self.post(restarted, body))[0], 201)
        self.assertEqual(self.counts(), (1, 1, 1))

    async def test_historical_settlement_replays_after_disabled_epoch(self) -> None:
        active = self.app()
        body = self.body()
        _, original = await self.post(active, body)
        off = create_app(self.database_path, whole_mind_runtime_gate=build_runtime_gate_snapshot({}))
        async with off.router.lifespan_context(off):
            pass
        provider = RecordingProvider()
        restarted = self.app(provider)
        async with restarted.router.lifespan_context(restarted):
            status, replay = await self.post(restarted, body)
        self.assertEqual(status, 200)
        self.assertEqual(original["data"]["turn"], replay["data"]["turn"])
        self.assertEqual(provider.calls, 0)
        self.assertEqual(self.counts(), (1, 1, 1))

    async def test_disablement_between_prepare_and_begin_rejects_home_write(self) -> None:
        original = AcceptedOccurrenceAdmissionCoordinator.prepare_submit

        def disable(coordinator, **kwargs):
            prepared = original(coordinator, **kwargs)
            EvidenceAdmissionRepository(coordinator.connection).disable_current_epochs(reason="off")
            return prepared

        with mock.patch.object(AcceptedOccurrenceAdmissionCoordinator, "prepare_submit", disable):
            status, _ = await self.post(self.app(), self.body())
        self.assertEqual(status, 503)
        self.assertEqual(self.counts(), (0, 1, 0))
        connection = connect_database(self.database_path)
        try:
            self.assertEqual(connection.execute("SELECT COUNT(*) FROM turns").fetchone()[0], 0)
        finally:
            connection.close()

    async def test_failed_disablement_stops_startup_before_acceptance(self) -> None:
        await self.post(self.app(), self.body())
        off = create_app(self.database_path, whole_mind_runtime_gate=build_runtime_gate_snapshot({}))
        with mock.patch.object(EvidenceAdmissionRepository, "disable_current_epochs", side_effect=sqlite3.OperationalError("revocation unavailable")):
            with self.assertRaises(sqlite3.OperationalError):
                async with off.router.lifespan_context(off):
                    self.fail("Startup must not yield before revocation commits.")

    async def test_pending_submit_replay_settles_without_dispatch(self) -> None:
        provider = RecordingProvider()
        app = self.app(provider)
        body = self.body()
        with mock.patch("app.turn_service.TurnOrchestrator._execute", side_effect=sqlite3.OperationalError("stop after begin")):
            self.assertEqual((await self.post(app, body))[0], 503)
        status, replay = await self.post(app, body)
        self.assertEqual(status, 202)
        self.assertEqual(replay["data"]["turn"]["status"], "pending")
        self.assertTrue(replay["data"]["recovery_required"])
        self.assertEqual(provider.calls, 0)
        self.assertEqual(self.counts(), (1, 1, 1))

    async def test_regenerate_and_its_retry_are_outside_blocked_admission(self) -> None:
        off = create_app(self.database_path, whole_mind_runtime_gate=build_runtime_gate_snapshot({}))
        _, submitted = await self.post(off, self.body())
        target = submitted["data"]["silas_messages"][-1]
        body = {
            "client_turn_id": str(uuid.uuid4()), "kind": "regenerate",
            "mori_messages": [], "regenerate_from_message_id": target["id"],
            "expected_message_version": target["version"],
        }
        provider = RecordingProvider(fail=True)
        app = self.app(provider, durable_ready=False)
        status, failed = await self.post(app, body)
        self.assertEqual(status, 201)
        self.assertEqual(failed["data"]["turn"]["error_code"], "PROVIDER_UNAVAILABLE")
        provider.fail = False
        status, retried = await request(
            app, "POST", f"/api/sessions/{self.session_id}/turns/{body['client_turn_id']}/retry",
            {"expected_attempt_no": 1},
        )
        self.assertEqual(status, 200)
        self.assertEqual(retried["data"]["turn"]["status"], "completed")
        self.assertEqual(self.counts(), (0, 0, 0))

    async def test_concurrent_settlement_converges_on_same_evidence(self) -> None:
        app = self.app()
        with mock.patch.object(AcceptedOccurrenceAdmissionCoordinator, "settle"):
            await self.post(app, self.body(count=2))
        connection = connect_database(self.database_path)
        try:
            obligation = EvidenceAdmissionRepository(connection).list_prepared()[0]
            epoch = EvidenceAdmissionRepository(connection).get_epoch(obligation.epoch_id)
            prepared = PreparedAcceptedOccurrence(obligation.id, epoch.fence(), obligation.subject_id)
        finally:
            connection.close()
        barrier = threading.Barrier(2)

        def settle(_):
            connection = connect_database(self.database_path)
            try:
                barrier.wait(timeout=10)
                return tuple(record.id for record in self.coordinator(connection, app).settle(prepared))
            finally:
                connection.close()

        with ThreadPoolExecutor(max_workers=2) as executor:
            first, second = executor.map(settle, range(2))
        self.assertEqual(first, second)
        self.assertEqual(self.counts(), (2, 1, 1))

    async def test_provider_runs_after_home_transaction_commits(self) -> None:
        provider = RecordingProvider()
        original = provider.generate

        def check(context, *, kind):
            connection = connect_database(self.database_path, timeout_seconds=0.1)
            try:
                connection.execute("BEGIN IMMEDIATE")
                self.assertEqual(connection.execute("SELECT COUNT(*) FROM messages WHERE role = 'mori'").fetchone()[0], 1)
                connection.rollback()
            finally:
                connection.close()
            return original(context, kind=kind)

        provider.generate = check
        status, response = await self.post(self.app(provider), self.body())
        self.assertEqual(status, 201)
        self.assertEqual(response["data"]["turn"]["status"], "completed")
        self.assertEqual(provider.calls, 1)

    async def test_still_running_off_app_cannot_supply_active_preparation(self) -> None:
        off = create_app(self.database_path, whole_mind_runtime_gate=build_runtime_gate_snapshot({}))
        async with off.router.lifespan_context(off):
            active = self.app()
            async with active.router.lifespan_context(active):
                body = self.body()
                with mock.patch("app.db.message_authority.TurnRepository.begin", side_effect=sqlite3.OperationalError("stop before Home")):
                    self.assertEqual((await self.post(active, body))[0], 503)
                self.assertEqual((await self.post(off, body))[0], 201)
                restarted = self.app()
                async with restarted.router.lifespan_context(restarted):
                    pass
                self.assertEqual(self.counts(), (0, 1, 0))
                status, replay = await self.post(restarted, body)
                self.assertEqual(status, 200)
                self.assertTrue(replay["data"]["replayed"])
                self.assertEqual(self.counts(), (0, 1, 0))

    async def test_acceptance_binding_failure_rolls_back_home_begin(self) -> None:
        provider = RecordingProvider()
        app = self.app(provider)
        body = self.body()
        with mock.patch.object(EvidenceAdmissionRepository, "record_home_acceptance", side_effect=sqlite3.OperationalError("binding write failed")):
            status, _ = await self.post(app, body)
        self.assertEqual(status, 503)
        connection = connect_database(self.database_path)
        try:
            for table in ("turns", "messages", "mind_evidence_admission_home_acceptances"):
                self.assertEqual(connection.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0], 0)
        finally:
            connection.close()
        self.assertEqual(provider.calls, 0)
        self.assertEqual(self.counts(), (0, 1, 0))
        self.assertEqual((await self.post(app, body))[0], 201)
        self.assertEqual(self.counts(), (1, 1, 1))

    async def test_stale_process_recovery_does_not_acquire_successor_authority(self) -> None:
        old_app = self.app()
        with mock.patch("app.db.message_authority.TurnRepository.begin", side_effect=sqlite3.OperationalError("stop")):
            await self.post(old_app, self.body())
        old_fence = old_app.state.whole_mind_epoch_fence
        off = create_app(self.database_path, whole_mind_runtime_gate=build_runtime_gate_snapshot({}))
        async with off.router.lifespan_context(off):
            pass
        new_app = self.app()
        with mock.patch.object(AcceptedOccurrenceAdmissionCoordinator, "settle"):
            await self.post(new_app, self.body())
        connection = connect_database(self.database_path)
        try:
            old = AcceptedOccurrenceAdmissionCoordinator(
                connection,
                runtime_gate_generation=old_app.state.whole_mind_runtime_gate.generation,
                durable_activation_generation=old_app.state.whole_mind_durable_activation.generation,
                epoch_fence=old_fence,
            )
            self.assertEqual(old.recover_matching_prepared().settled, ())
            self.assertEqual(self.counts(), (0, 2, 0))
            self.assertEqual(len(self.coordinator(connection, new_app).recover_matching_prepared().settled), 1)
            self.assertEqual(self.counts(), (1, 2, 1))
        finally:
            connection.close()

    async def test_process_death_after_fenced_home_begin_recovers_without_provider(self) -> None:
        script = "\n".join((
            "import asyncio, os, sys",
            "from pathlib import Path",
            "from unittest import mock",
            "from app.db.repositories import DEFAULT_SESSION_ID",
            "from app.whole_mind.accepted_occurrence_admission import AcceptedOccurrenceAdmissionCoordinator",
            "from tests.test_whole_mind_accepted_occurrence import AcceptedOccurrenceProductionTests",
            "fixture = AcceptedOccurrenceProductionTests()",
            "fixture.database_path = Path(sys.argv[1])",
            "fixture.session_id = DEFAULT_SESSION_ID",
            "with mock.patch.object(AcceptedOccurrenceAdmissionCoordinator, 'settle', side_effect=lambda *args: os._exit(73)):",
            "    asyncio.run(fixture.post(fixture.app(), fixture.body()))",
        ))
        child = subprocess.run([sys.executable, "-B", "-c", script, str(self.database_path)], capture_output=True, timeout=30)
        self.assertEqual(child.returncode, 73, child.stderr.decode(errors="replace"))
        self.assertEqual(self.counts(), (0, 1, 0))
        provider = RecordingProvider()
        restarted = self.app(provider)
        async with restarted.router.lifespan_context(restarted):
            pass
        self.assertEqual(self.counts(), (1, 1, 1))
        self.assertEqual(provider.calls, 0)

    async def test_active_ingress_retries_failed_recovery_after_sweep_end(self) -> None:
        app = self.app()
        with mock.patch.object(AcceptedOccurrenceAdmissionCoordinator, "settle"):
            await self.post(app, self.body())
        restarted = self.app()
        with mock.patch.object(AcceptedOccurrenceAdmissionCoordinator, "settle", side_effect=EvidenceAdmissionConflictError("temporary failure")):
            async with restarted.router.lifespan_context(restarted):
                pass
        self.assertEqual(self.counts(), (0, 1, 0))
        self.assertIsNone(restarted.state.whole_mind_recovery_cursor)
        self.assertEqual((await self.post(restarted, self.body()))[0], 201)
        self.assertEqual(self.counts(), (2, 2, 2))

    async def seed_poisoned_recovery_page(self, app, *, corrupt_time=False, prefix=1):
        """Full migrated disposable DB; keep CHECK/FK enforcement enabled."""
        connection = connect_database(self.database_path)
        try:
            coordinator = self.coordinator(connection, app)
            ids = []
            for _ in range(prefix):
                prepared = coordinator.prepare_submit(
                    session_id=uuid.UUID(self.session_id),
                    client_turn_id=uuid.uuid4(), request_hash="a" * 64,
                    expected_mori_message_count=1,
                )
                ids.append(prepared.obligation_id.to_database())
            connection.execute(
                "UPDATE mind_evidence_admission_obligations SET created_at_ms = 0, head_updated_at_ms = 0"
            )
            body = self.body()
            with mock.patch.object(AcceptedOccurrenceAdmissionCoordinator, "settle"):
                self.assertEqual((await self.post(app, body))[0], 201)
            # Corrupt the final prefix row, including the page boundary case.
            bad_id = ids[-1]
            if corrupt_time:
                connection.execute(
                    "UPDATE mind_evidence_admission_obligations "
                    "SET created_at_ms = 1.5, head_updated_at_ms = 2 WHERE id = ?",
                    (bad_id,),
                )
            else:
                connection.execute(
                    "UPDATE mind_evidence_admission_obligations SET id = ? WHERE id = ?",
                    ("z" * 36, bad_id),
                )
                bad_id = "z" * 36
            self.assertEqual(connection.execute("PRAGMA ignore_check_constraints").fetchone()[0], 0)
            self.assertEqual(connection.execute("PRAGMA foreign_keys").fetchone()[0], 1)
            self.assertEqual(connection.execute("PRAGMA foreign_key_check").fetchall(), [])
            bad_row = tuple(connection.execute(
                "SELECT * FROM mind_evidence_admission_obligations WHERE id = ?", (bad_id,),
            ).fetchone())
            return body, bad_id, bad_row
        finally:
            connection.close()

    def assert_poisoned_obligation_unchanged(self, bad_id, expected_row):
        connection = connect_database(self.database_path)
        try:
            row = connection.execute(
                "SELECT * FROM mind_evidence_admission_obligations WHERE id = ?", (bad_id,),
            ).fetchone()
            self.assertEqual(tuple(row), expected_row)
            self.assertEqual(row["state"], "prepared")
            self.assertEqual(connection.execute(
                "SELECT COUNT(*) FROM mind_evidence_admission_home_acceptances WHERE obligation_id = ?",
                (bad_id,),
            ).fetchone()[0], 0)
        finally:
            connection.close()

    async def test_recovery_isolates_malformed_uuid_before_valid_bound_obligation(self):
        provider = RecordingProvider()
        app = self.app(provider)
        _, bad_id, bad_row = await self.seed_poisoned_recovery_page(app)
        connection = connect_database(self.database_path)
        try:
            with self.assertLogs("app.whole_mind.accepted_occurrence_admission", level="WARNING"):
                page = self.coordinator(connection, app).recover_matching_prepared()
            self.assertEqual(len(page.decode_failed), 1)
            self.assertEqual(page.failed, ())
            self.assertEqual(len(page.settled), 1)
            self.assertEqual(self.counts(), (1, 2, 1))
            self.assertEqual(provider.calls, 1)
            self.assert_poisoned_obligation_unchanged(bad_id, bad_row)
        finally:
            connection.close()

    async def test_recovery_isolates_noninteger_stored_time_without_coercion(self):
        provider = RecordingProvider()
        app = self.app(provider)
        _, bad_id, bad_row = await self.seed_poisoned_recovery_page(app, corrupt_time=True)
        connection = connect_database(self.database_path)
        try:
            page = self.coordinator(connection, app).recover_matching_prepared()
            self.assertEqual(len(page.decode_failed), 1)
            self.assertEqual(len(page.settled), 1)
            self.assertEqual(self.counts(), (1, 2, 1))
            self.assertEqual(provider.calls, 1)
            self.assert_poisoned_obligation_unchanged(bad_id, bad_row)
        finally:
            connection.close()

    async def test_recovery_cursor_crosses_poisoned_page_boundary_with_100_item_cap(self):
        await self.assert_recovery_crosses_poisoned_boundary(corrupt_time=False)

    async def test_recovery_cursor_crosses_noninteger_time_at_page_boundary(self):
        await self.assert_recovery_crosses_poisoned_boundary(corrupt_time=True)

    async def assert_recovery_crosses_poisoned_boundary(self, *, corrupt_time):
        provider = RecordingProvider()
        app = self.app(provider)
        _, bad_id, bad_row = await self.seed_poisoned_recovery_page(
            app, prefix=100, corrupt_time=corrupt_time,
        )
        sizes = []
        original = EvidenceAdmissionRepository.prepared_recovery_candidates

        def record_page(repository, **kwargs):
            candidates = original(repository, **kwargs)
            sizes.append(len(candidates))
            return candidates

        connection = connect_database(self.database_path)
        try:
            coordinator = self.coordinator(connection, app)
            with mock.patch.object(EvidenceAdmissionRepository, "prepared_recovery_candidates", record_page):
                first = coordinator.recover_matching_prepared()
                self.assertEqual(first.settled, ())
                self.assertEqual(len(first.decode_failed), 1)
                self.assertIsNotNone(first.next_cursor)
                second = coordinator.recover_matching_prepared(after=first.next_cursor)
            self.assertEqual(sizes, [100, 1])
            self.assertEqual(len(second.settled), 1)
            self.assertIsNone(second.next_cursor)
            self.assertEqual(self.counts(), (1, 101, 1))
            self.assertEqual(provider.calls, 1)
            with self.assertRaises(ValueError):
                coordinator.recover_matching_prepared(limit=101)
            self.assert_poisoned_obligation_unchanged(bad_id, bad_row)
        finally:
            connection.close()

    async def test_active_startup_isolates_bad_uuid_and_replay_does_not_regenerate(self):
        original_provider = RecordingProvider()
        body, bad_id, bad_row = await self.seed_poisoned_recovery_page(self.app(original_provider))
        provider = RecordingProvider()
        restarted = self.app(provider)
        async with restarted.router.lifespan_context(restarted):
            self.assertEqual(self.counts(), (1, 2, 1))
            self.assertEqual(provider.calls, 0)
            status, replay = await self.post(restarted, body)
            self.assertEqual(status, 200)
            self.assertTrue(replay["data"]["replayed"])
        self.assertEqual(provider.calls, 0)
        self.assertEqual(original_provider.calls, 1)
        self.assertEqual(self.counts(), (1, 2, 1))
        self.assert_poisoned_obligation_unchanged(bad_id, bad_row)

    async def test_active_ingress_isolates_bad_time_before_accepting_its_own_message(self):
        provider = RecordingProvider()
        app = self.app(provider)
        _, bad_id, bad_row = await self.seed_poisoned_recovery_page(app, corrupt_time=True)
        status, response = await self.post(app, self.body())
        self.assertEqual(status, 201)
        self.assertEqual(response["data"]["turn"]["status"], "completed")
        self.assertEqual(self.counts(), (2, 3, 2))
        self.assertEqual(provider.calls, 2)
        self.assert_poisoned_obligation_unchanged(bad_id, bad_row)

    async def test_bad_candidate_does_not_prevent_transient_failure_retry_next_sweep(self):
        _, bad_id, bad_row = await self.seed_poisoned_recovery_page(self.app())
        provider = RecordingProvider()
        restarted = self.app(provider)
        with mock.patch.object(AcceptedOccurrenceAdmissionCoordinator, "settle", side_effect=EvidenceAdmissionConflictError("temporary failure")):
            async with restarted.router.lifespan_context(restarted):
                pass
        self.assertEqual(self.counts(), (0, 2, 0))
        self.assertIsNone(restarted.state.whole_mind_recovery_cursor)
        self.assertEqual((await self.post(restarted, self.body()))[0], 201)
        self.assertEqual(self.counts(), (2, 3, 2))
        self.assertEqual(provider.calls, 1)
        self.assert_poisoned_obligation_unchanged(bad_id, bad_row)

    async def test_recovery_page_query_failure_remains_global(self):
        connection = connect_database(self.database_path)
        try:
            coordinator = self.coordinator(connection, self.app())
            with mock.patch.object(
                EvidenceAdmissionRepository, "prepared_recovery_candidates",
                side_effect=sqlite3.DatabaseError("page query unavailable"),
            ):
                with self.assertRaises(sqlite3.DatabaseError):
                    coordinator.recover_matching_prepared()
            self.assertEqual(self.counts(), (0, 0, 0))
        finally:
            connection.close()


if __name__ == "__main__":
    unittest.main()
