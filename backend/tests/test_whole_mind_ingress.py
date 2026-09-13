from __future__ import annotations

import os
import tempfile
import unittest
import uuid
from dataclasses import dataclass
from pathlib import Path
from unittest import mock

from app.db.connection import connect_database
from app.db.migrator import initialize_database
from app.db.repositories import DEFAULT_SESSION_ID
from app.main import create_app
from app.whole_mind.identity import CANONICAL_SILAS_SUBJECT_ID
from app.whole_mind.ingress import (
    ChatTurnSourceRef,
    IngressAuthority,
    IngressId,
    IngressSourceReference,
    ShadowIngressObservation,
    build_chat_shadow_observation,
    deliver_shadow_observation,
)
from app.whole_mind.runtime_gate import (
    CHAT_INGRESS_MODE_ENV,
    CHAT_TYPED_INGRESS_GATE,
    ConfigurationValidity,
    WholeMindMode,
    build_runtime_gate_snapshot,
)
from tests.asgi import request


class RecordingProvider:
    def __init__(self) -> None:
        self.calls: list[tuple] = []

    def generate(self, context, *, kind):
        self.calls.append((tuple(context), kind))
        return (
            {
                "role": "silas",
                "type": "text",
                "content": "回复",
                "metadata": {},
            },
        )


class RecordingObserver:
    def __init__(self, *, fail: bool = False) -> None:
        self.observations: list[ShadowIngressObservation] = []
        self.fail = fail

    def observe(self, observation: ShadowIngressObservation) -> None:
        self.observations.append(observation)
        if self.fail:
            raise RuntimeError("private observer failure")


@dataclass(frozen=True)
class TestOnlyNonChatSource:
    event_id: uuid.UUID

    @property
    def source_kind(self) -> str:
        return "test_only_non_chat_shape"

    def correlation_material(self) -> str:
        return f"{self.source_kind}:{self.event_id}"


class IngressTypeTests(unittest.TestCase):
    def _subject_record(self):
        from app.whole_mind.identity import SubjectRecord

        return SubjectRecord(
            id=CANONICAL_SILAS_SUBJECT_ID,
            subject_key="silas",
            created_at_ms=0,
        )

    def _observation(self, request_hash: str = "a" * 64):
        decision = build_runtime_gate_snapshot(
            {CHAT_INGRESS_MODE_ENV: "shadow"}
        ).decide(CHAT_TYPED_INGRESS_GATE)
        return build_chat_shadow_observation(
            decision=decision,
            subject=self._subject_record(),
            session_id=uuid.UUID("00000000-0000-4000-8000-000000000001"),
            client_turn_id=uuid.UUID("00000000-0000-4000-8000-000000000002"),
            request_hash=request_hash,
        )

    def test_exact_replay_has_same_observation_identity(self) -> None:
        first = self._observation()
        second = self._observation()

        self.assertEqual(first.envelope.ingress_id, second.envelope.ingress_id)
        self.assertIsInstance(first.envelope.ingress_id, IngressId)
        self.assertNotEqual(
            first.envelope.ingress_id.value,
            first.envelope.source_ref.client_turn_id,
        )
        self.assertNotEqual(
            first.envelope.ingress_id.value,
            CANONICAL_SILAS_SUBJECT_ID.value,
        )

    def test_conflicting_payload_has_distinct_observation_identity(self) -> None:
        first = self._observation("a" * 64)
        conflict = self._observation("b" * 64)

        self.assertNotEqual(first.envelope.ingress_id, conflict.envelope.ingress_id)

    def test_material_is_explicitly_pre_admission_only(self) -> None:
        envelope = self._observation().envelope

        self.assertEqual(
            envelope.authority,
            IngressAuthority.PRE_ADMISSION_OBSERVATION_ONLY,
        )
        for forbidden in (
            "scene_id",
            "attempt_id",
            "cause_receipt_id",
            "budget_chain_id",
            "raw_evidence_id",
            "owner_fence",
            "authoritative_sink",
        ):
            self.assertFalse(hasattr(envelope, forbidden))

    def test_source_reference_shape_does_not_require_a_chat_session(self) -> None:
        source = TestOnlyNonChatSource(uuid.uuid4())

        self.assertIsInstance(source, IngressSourceReference)
        self.assertFalse(hasattr(source, "session_id"))

    def test_observer_failure_is_contained(self) -> None:
        observer = RecordingObserver(fail=True)

        delivered = deliver_shadow_observation(observer, self._observation())

        self.assertFalse(delivered)
        self.assertEqual(len(observer.observations), 1)

    def test_non_shadow_decision_cannot_build_shadow_material(self) -> None:
        decision = build_runtime_gate_snapshot({}).decide(
            CHAT_TYPED_INGRESS_GATE
        )

        with self.assertRaises(ValueError):
            build_chat_shadow_observation(
                decision=decision,
                subject=self._subject_record(),
                session_id=uuid.uuid4(),
                client_turn_id=uuid.uuid4(),
                request_hash="a" * 64,
            )


class WholeMindChatIngressTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        self.temporary_directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary_directory.cleanup)
        self.database_path = Path(self.temporary_directory.name) / "home.sqlite3"
        initialize_database(self.database_path)
        self.provider = RecordingProvider()
        self.session_id = DEFAULT_SESSION_ID

    def _snapshot(self, mode: WholeMindMode):
        return build_runtime_gate_snapshot(
            {CHAT_INGRESS_MODE_ENV: mode.value}
        )

    def _turn_body(
        self,
        *,
        client_turn_id: str | None = None,
        content: str = "第一条",
    ) -> dict:
        return {
            "client_turn_id": client_turn_id or str(uuid.uuid4()),
            "kind": "submit",
            "mori_messages": [
                {
                    "client_id": str(uuid.uuid4()),
                    "type": "text",
                    "content": content,
                    "reply_to_id": None,
                    "group_id": None,
                    "metadata": {},
                }
            ],
            "regenerate_from_message_id": None,
            "expected_message_version": None,
        }

    async def _post(self, app, body, *, target: str | None = None, headers=None):
        return await request(
            app,
            "POST",
            target or f"/api/sessions/{self.session_id}/turns",
            body,
            headers=headers,
        )

    def _row_counts(self) -> tuple[int, int]:
        connection = connect_database(self.database_path)
        try:
            return (
                connection.execute("SELECT COUNT(*) FROM turns").fetchone()[0],
                connection.execute("SELECT COUNT(*) FROM messages").fetchone()[0],
            )
        finally:
            connection.close()

    async def test_off_production_path_does_no_subject_or_observer_work(self) -> None:
        observer = RecordingObserver(fail=True)
        app = create_app(
            self.database_path,
            turn_provider=self.provider,
            whole_mind_runtime_gate=self._snapshot(WholeMindMode.OFF),
            whole_mind_shadow_observer=observer,
        )

        with mock.patch(
            "app.api.routes.SubjectIdentityRepository.resolve_silas",
            side_effect=AssertionError("Off must not resolve Subject"),
        ):
            status, response = await self._post(app, self._turn_body())

        self.assertEqual(status, 201)
        self.assertEqual(response["data"]["turn"]["status"], "completed")
        self.assertEqual(observer.observations, [])
        self.assertEqual(len(self.provider.calls), 1)

    async def test_shadow_resolves_explicit_subject_and_preserves_home_result(self) -> None:
        observer = RecordingObserver()
        app = create_app(
            self.database_path,
            turn_provider=self.provider,
            whole_mind_runtime_gate=self._snapshot(WholeMindMode.SHADOW),
            whole_mind_shadow_observer=observer,
        )

        status, response = await self._post(app, self._turn_body())

        self.assertEqual(status, 201)
        self.assertEqual(response["data"]["turn"]["status"], "completed")
        self.assertEqual(len(observer.observations), 1)
        envelope = observer.observations[0].envelope
        self.assertEqual(envelope.subject_id, CANONICAL_SILAS_SUBJECT_ID)
        self.assertNotEqual(
            envelope.subject_id.value,
            envelope.source_ref.session_id,
        )
        self.assertEqual(envelope.capability, CHAT_TYPED_INGRESS_GATE.capability)
        self.assertEqual(len(self.provider.calls), 1)

    async def test_shadow_subject_failure_is_isolated_without_repair(self) -> None:
        connection = connect_database(self.database_path)
        try:
            connection.execute("DELETE FROM mind_subjects")
        finally:
            connection.close()
        observer = RecordingObserver()
        app = create_app(
            self.database_path,
            turn_provider=self.provider,
            whole_mind_runtime_gate=self._snapshot(WholeMindMode.SHADOW),
            whole_mind_shadow_observer=observer,
        )

        status, response = await self._post(app, self._turn_body())

        self.assertEqual(status, 201)
        self.assertEqual(response["data"]["turn"]["status"], "completed")
        self.assertEqual(observer.observations, [])
        connection = connect_database(self.database_path)
        try:
            self.assertEqual(
                connection.execute("SELECT COUNT(*) FROM mind_subjects").fetchone()[0],
                0,
            )
        finally:
            connection.close()

    async def test_shadow_observer_failure_is_isolated_from_home(self) -> None:
        observer = RecordingObserver(fail=True)
        app = create_app(
            self.database_path,
            turn_provider=self.provider,
            whole_mind_runtime_gate=self._snapshot(WholeMindMode.SHADOW),
            whole_mind_shadow_observer=observer,
        )

        status, response = await self._post(app, self._turn_body())

        self.assertEqual(status, 201)
        self.assertEqual(response["data"]["turn"]["status"], "completed")
        self.assertEqual(len(observer.observations), 1)
        self.assertEqual(len(self.provider.calls), 1)

    async def test_shadow_adds_no_durable_schema_or_records(self) -> None:
        observer = RecordingObserver()
        app = create_app(
            self.database_path,
            turn_provider=self.provider,
            whole_mind_runtime_gate=self._snapshot(WholeMindMode.SHADOW),
            whole_mind_shadow_observer=observer,
        )
        connection = connect_database(self.database_path)
        try:
            tables_before = {
                row[0]
                for row in connection.execute(
                    "SELECT name FROM sqlite_master WHERE type = 'table'"
                )
            }
        finally:
            connection.close()

        await self._post(app, self._turn_body())

        connection = connect_database(self.database_path)
        try:
            tables_after = {
                row[0]
                for row in connection.execute(
                    "SELECT name FROM sqlite_master WHERE type = 'table'"
                )
            }
        finally:
            connection.close()
        self.assertEqual(tables_after, tables_before)
        self.assertFalse(any("shadow" in table for table in tables_after))
        self.assertFalse(any("ingress" in table for table in tables_after))

    async def test_active_fails_before_home_persistence_and_provider(self) -> None:
        observer = RecordingObserver()
        app = create_app(
            self.database_path,
            turn_provider=self.provider,
            whole_mind_runtime_gate=self._snapshot(WholeMindMode.ACTIVE),
            whole_mind_shadow_observer=observer,
        )

        with mock.patch(
            "app.api.routes.SubjectIdentityRepository.resolve_silas",
            side_effect=AssertionError("unsupported Active must not resolve Subject"),
        ):
            status, response = await self._post(app, self._turn_body())

        self.assertEqual(status, 503)
        self.assertEqual(
            response["error"]["code"],
            "WHOLE_MIND_CAPABILITY_NOT_READY",
        )
        self.assertEqual(self._row_counts(), (0, 0))
        self.assertEqual(observer.observations, [])
        self.assertEqual(self.provider.calls, [])

    async def test_caller_cannot_choose_gate_authority_inputs(self) -> None:
        observer = RecordingObserver(fail=True)
        app = create_app(
            self.database_path,
            turn_provider=self.provider,
            whole_mind_runtime_gate=self._snapshot(WholeMindMode.OFF),
            whole_mind_shadow_observer=observer,
        )
        body = self._turn_body()
        body["whole_mind_mode"] = "active"

        invalid_status, invalid_response = await self._post(app, body)
        allowed_status, allowed_response = await self._post(
            app,
            self._turn_body(),
            target=(
                f"/api/sessions/{self.session_id}/turns"
                "?whole_mind_mode=active&capability=anything"
            ),
            headers={
                "x-whole-mind-mode": "active",
                "x-whole-mind-subject": str(CANONICAL_SILAS_SUBJECT_ID.value),
            },
        )

        self.assertEqual(invalid_status, 422)
        self.assertEqual(invalid_response["error"]["code"], "VALIDATION_ERROR")
        self.assertEqual(allowed_status, 201)
        self.assertEqual(allowed_response["data"]["turn"]["status"], "completed")
        self.assertEqual(observer.observations, [])

    async def test_pre_begin_observation_is_not_home_acceptance(self) -> None:
        observer = RecordingObserver()
        app = create_app(
            self.database_path,
            turn_provider=self.provider,
            whole_mind_runtime_gate=self._snapshot(WholeMindMode.SHADOW),
            whole_mind_shadow_observer=observer,
        )
        client_turn_id = str(uuid.uuid4())
        body = self._turn_body(client_turn_id=client_turn_id, content="原内容")

        first_status, _ = await self._post(app, body)
        replay_status, replay = await self._post(app, body)
        conflict_body = {
            **body,
            "mori_messages": [
                {**body["mori_messages"][0], "content": "冲突内容"}
            ],
        }
        conflict_status, conflict = await self._post(app, conflict_body)

        self.assertEqual(first_status, 201)
        self.assertEqual(replay_status, 200)
        self.assertTrue(replay["data"]["replayed"])
        self.assertEqual(conflict_status, 409)
        self.assertEqual(conflict["error"]["code"], "TURN_IDEMPOTENCY_CONFLICT")
        self.assertEqual(len(observer.observations), 3)
        ingress_ids = [item.envelope.ingress_id for item in observer.observations]
        self.assertEqual(ingress_ids[0], ingress_ids[1])
        self.assertNotEqual(ingress_ids[0], ingress_ids[2])
        self.assertEqual(len(self.provider.calls), 1)

    async def test_shadow_regenerate_uses_real_route_without_new_authority(self) -> None:
        observer = RecordingObserver()
        app = create_app(
            self.database_path,
            turn_provider=self.provider,
            whole_mind_runtime_gate=self._snapshot(WholeMindMode.SHADOW),
            whole_mind_shadow_observer=observer,
        )
        submit_status, submit = await self._post(app, self._turn_body())
        silas = submit["data"]["silas_messages"][-1]
        regeneration = {
            "client_turn_id": str(uuid.uuid4()),
            "kind": "regenerate",
            "mori_messages": [],
            "regenerate_from_message_id": silas["id"],
            "expected_message_version": silas["version"],
        }

        regenerate_status, regenerated = await self._post(app, regeneration)

        self.assertEqual(submit_status, 201)
        self.assertEqual(regenerate_status, 201)
        self.assertEqual(regenerated["data"]["turn"]["status"], "completed")
        self.assertEqual(len(observer.observations), 2)
        self.assertEqual(len(self.provider.calls), 2)

    async def test_legacy_chat_remains_outside_whole_mind_observation(self) -> None:
        observer = RecordingObserver()
        app = create_app(
            self.database_path,
            turn_provider=self.provider,
            whole_mind_runtime_gate=self._snapshot(WholeMindMode.SHADOW),
            whole_mind_shadow_observer=observer,
        )

        status, response = await request(
            app,
            "POST",
            "/api/chat",
            {"message": "在吗？"},
        )

        self.assertEqual(status, 200)
        self.assertEqual(response["data"]["reply"], "我在。")
        self.assertEqual(observer.observations, [])

    async def test_malformed_config_is_visible_but_startup_stays_available(self) -> None:
        with mock.patch.dict(
            os.environ,
            {CHAT_INGRESS_MODE_ENV: "private-invalid-value"},
        ):
            with self.assertLogs("app.main", level="ERROR") as captured:
                app = create_app(self.database_path, turn_provider=self.provider)

        self.assertEqual(
            app.state.whole_mind_runtime_gate.validity,
            ConfigurationValidity.MALFORMED_EFFECTIVE_OFF,
        )
        diagnostic = " ".join(captured.output)
        self.assertIn("invalid_chat_ingress_mode", diagnostic)
        self.assertNotIn("private-invalid-value", diagnostic)
        async with app.router.lifespan_context(app):
            self.assertEqual(app.state.database_path, self.database_path.resolve())


if __name__ == "__main__":
    unittest.main()
