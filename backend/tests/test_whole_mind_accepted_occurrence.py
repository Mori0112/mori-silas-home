from __future__ import annotations

import tempfile
import unittest
import uuid
from pathlib import Path
from unittest import mock

from app.db.connection import connect_database
from app.db.migrator import initialize_database
from app.db.repositories import DEFAULT_SESSION_ID
from app.main import create_app
from app.turn_service import FixedTurnProvider
from app.whole_mind.durable_activation import (
    DURABLE_ACTIVE_GATE_ENV,
    DURABLE_ACTIVATION_SCHEMA_VERSION,
    DurableActivationSnapshot,
    DurableActivationState,
    DurableActivationValidity,
    _generation_for,
    build_durable_activation_snapshot,
)
from app.whole_mind.evidence_admission import EvidenceAdmissionConflictError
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


if __name__ == "__main__":
    unittest.main()
