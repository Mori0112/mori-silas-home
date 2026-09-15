from __future__ import annotations

import hashlib
import json
import tempfile
import unittest
import uuid
from dataclasses import replace
from pathlib import Path

from app.api.models import TurnCreateRequest
from app.db.connection import connect_database, immediate_transaction
from app.db.message_authority import MoriMessageInput, TurnRepository
from app.db.migrator import initialize_database
from app.db.repositories import DEFAULT_SESSION_ID
from app.whole_mind.evidence_admission import (
    AdmissionEpochAuthorization,
    AdmissionObligationState,
    AdmissionSettlementAuthority,
    AdmissionSourceScope,
    CANONICAL_DEFAULT_HOME_SESSION_ID,
    EvidenceAdmissionError,
    EvidenceAdmissionConflictError,
    EvidenceAdmissionInvariantError,
    EvidenceAdmissionOuterTransactionRequiredError,
    EvidenceAdmissionOutOfScopeError,
    EvidenceAdmissionStaleFenceError,
    RuntimeConfigurationGenerationRef,
)
from app.whole_mind.evidence_admission_repository import (
    EvidenceAdmissionRepository,
)
from app.whole_mind.identity import SubjectIdentityRepository
from app.whole_mind.ingress import build_chat_shadow_observation
from app.whole_mind.raw_evidence import (
    HomeTurnSubmitMoriMessageSourceRef,
    RawEvidenceHeadInvariantError,
)
from app.whole_mind.raw_evidence_repository import RawEvidenceRepository
from app.whole_mind.runtime_gate import (
    CHAT_TYPED_INGRESS_GATE,
    ConfigurationErrorClass,
    ConfigurationValidity,
    GateDecision,
    WholeMindMode,
)


def request_hash(payload: TurnCreateRequest) -> str:
    encoded = json.dumps(
        payload.model_dump(mode="json"),
        ensure_ascii=False,
        allow_nan=False,
        separators=(",", ":"),
        sort_keys=True,
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


class EvidenceAdmissionObligationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary_directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary_directory.cleanup)
        self.database_path = Path(self.temporary_directory.name) / "home.sqlite3"
        initialize_database(self.database_path)
        self.connection = connect_database(self.database_path)
        self.addCleanup(self.connection.close)
        self.subject = SubjectIdentityRepository(self.connection).resolve_silas()
        self.repository = EvidenceAdmissionRepository(self.connection)
        self.epoch = self.repository.create_or_replay_epoch(
            authorization=AdmissionEpochAuthorization(
                self.subject.id,
                AdmissionSourceScope.HOME_TURN_SUBMIT_ACCEPTED_MORI_MESSAGE_V1,
                CANONICAL_DEFAULT_HOME_SESSION_ID,
                RuntimeConfigurationGenerationRef("generation-a"),
            ),
            admission_epoch_key="episode-a",
            created_at_ms=1,
        )

    @staticmethod
    def payload(client_turn_id: uuid.UUID, content: str = "hello") -> TurnCreateRequest:
        return TurnCreateRequest.model_validate(
            {
                "client_turn_id": str(client_turn_id),
                "kind": "submit",
                "mori_messages": [
                    {
                        "client_id": "mori-client-1",
                        "type": "text",
                        "content": content,
                        "reply_to_id": None,
                        "group_id": None,
                        "metadata": {"source": "test"},
                    }
                ],
            }
        )

    @staticmethod
    def multi_message_payload(client_turn_id: uuid.UUID) -> TurnCreateRequest:
        return TurnCreateRequest.model_validate(
            {
                "client_turn_id": str(client_turn_id),
                "kind": "submit",
                "mori_messages": [
                    {
                        "client_id": "mori-client-1",
                        "type": "text",
                        "content": "first",
                        "reply_to_id": None,
                        "group_id": "batch",
                        "metadata": {"order": 1},
                    },
                    {
                        "client_id": "mori-client-2",
                        "type": "link",
                        "content": "https://example.test/second",
                        "reply_to_id": None,
                        "group_id": "batch",
                        "metadata": {"order": 2},
                    },
                ],
            }
        )

    @staticmethod
    def inputs(payload: TurnCreateRequest) -> tuple[MoriMessageInput, ...]:
        return tuple(
            MoriMessageInput(
                client_id=message.client_id,
                type=message.type,
                content=message.content,
                reply_to_id=None if message.reply_to_id is None else str(message.reply_to_id),
                group_id=message.group_id,
                metadata=message.metadata,
            )
            for message in payload.mori_messages
        )

    def create_obligation(self, payload: TurnCreateRequest):
        return self.repository.create_or_replay_obligation(
            epoch_fence=self.epoch.fence(),
            client_turn_id=payload.client_turn_id,
            request_hash=request_hash(payload),
            expected_mori_message_count=len(payload.mori_messages),
            created_at_ms=2,
        )

    def begin(self, payload: TurnCreateRequest):
        return TurnRepository(self.connection).begin(
            session_id=DEFAULT_SESSION_ID,
            client_turn_id=str(payload.client_turn_id),
            kind="submit",
            request_hash=request_hash(payload),
            mori_messages=self.inputs(payload),
            regenerate_from_message_id=None,
            expected_message_version=None,
            now_ms=10,
        )

    def corrupt_obligation_binding(
        self,
        obligation_id,
        column: str,
        value: str,
    ) -> None:
        if column not in {"epoch_id", "subject_id", "source_scope", "covered_session_id"}:
            raise AssertionError("test helper received an unsafe column")
        self.connection.execute("PRAGMA foreign_keys = OFF")
        self.connection.execute("PRAGMA ignore_check_constraints = ON")
        try:
            self.connection.execute(
                f"""
                UPDATE mind_evidence_admission_obligations
                SET {column} = ?
                WHERE id = ?
                """,
                (value, obligation_id.to_database()),
            )
        finally:
            self.connection.execute("PRAGMA ignore_check_constraints = OFF")
            self.connection.execute("PRAGMA foreign_keys = ON")

    def test_exact_obligation_replay_returns_the_same_record(self) -> None:
        payload = self.payload(uuid.uuid4())

        first = self.create_obligation(payload)
        replay = self.create_obligation(payload)

        self.assertEqual(first.record, replay.record)
        self.assertEqual(
            self.connection.execute(
                "SELECT COUNT(*) FROM mind_evidence_admission_obligations"
            ).fetchone()[0],
            1,
        )

    def test_same_logical_key_with_different_hash_conflicts(self) -> None:
        client_turn_id = uuid.uuid4()
        self.create_obligation(self.payload(client_turn_id, "one"))

        with self.assertRaises(EvidenceAdmissionConflictError):
            self.create_obligation(self.payload(client_turn_id, "two"))

    def test_existing_home_turn_cannot_receive_a_retroactive_obligation(self) -> None:
        payload = self.payload(uuid.uuid4())
        self.begin(payload)

        with self.assertRaises(EvidenceAdmissionOutOfScopeError):
            self.create_obligation(payload)

    def test_new_epoch_does_not_backfill_an_existing_home_turn(self) -> None:
        payload = self.payload(uuid.uuid4())
        self.begin(payload)
        replacement = self.repository.create_or_replay_epoch(
            authorization=AdmissionEpochAuthorization(
                self.subject.id,
                AdmissionSourceScope.HOME_TURN_SUBMIT_ACCEPTED_MORI_MESSAGE_V1,
                CANONICAL_DEFAULT_HOME_SESSION_ID,
                RuntimeConfigurationGenerationRef("generation-next"),
            ),
            admission_epoch_key="episode-next",
            expected_current_fence=self.epoch.fence(),
            created_at_ms=20,
        )

        with self.assertRaises(EvidenceAdmissionOutOfScopeError):
            self.repository.create_or_replay_obligation(
                epoch_fence=replacement.fence(),
                client_turn_id=payload.client_turn_id,
                request_hash=request_hash(payload),
                expected_mori_message_count=1,
                created_at_ms=21,
            )

    def test_prepared_replay_is_not_current_continuation_authority(self) -> None:
        replay = self.create_obligation(self.payload(uuid.uuid4()))

        self.assertEqual(replay.record.state, AdmissionObligationState.PREPARED)
        with self.assertRaises(TypeError):
            self.repository.settle_prepared(  # type: ignore[arg-type]
                replay,
                authority=AdmissionSettlementAuthority(self.epoch.fence()),
                evidence_records=(),
            )

    def test_shadow_observation_cannot_be_promoted_into_an_obligation(self) -> None:
        client_turn_id = uuid.uuid4()
        observation = build_chat_shadow_observation(
            decision=GateDecision(
                key=CHAT_TYPED_INGRESS_GATE,
                mode=WholeMindMode.SHADOW,
                configuration_generation="wmcfg-v1:" + "a" * 64,
                configuration_validity=ConfigurationValidity.VALID,
                configuration_error_class=ConfigurationErrorClass.NONE,
            ),
            subject=self.subject,
            session_id=uuid.UUID(DEFAULT_SESSION_ID),
            client_turn_id=client_turn_id,
            request_hash="a" * 64,
        )

        with self.assertRaises(TypeError):
            self.repository.create_or_replay_obligation(  # type: ignore[arg-type]
                epoch_fence=observation,
                client_turn_id=client_turn_id,
                request_hash="a" * 64,
                expected_mori_message_count=1,
            )
        self.assertEqual(
            self.connection.execute(
                "SELECT COUNT(*) FROM mind_evidence_admission_obligations"
            ).fetchone()[0],
            0,
        )

    def test_old_prepared_obligation_cannot_settle_after_supersession(self) -> None:
        payload = self.payload(uuid.uuid4())
        obligation = self.create_obligation(payload).record
        current = self.repository.require_current_prepared_continuation(
            obligation.id,
            AdmissionSettlementAuthority(self.epoch.fence()),
        )
        self.begin(payload)
        self.repository.create_or_replay_epoch(
            authorization=AdmissionEpochAuthorization(
                self.subject.id,
                AdmissionSourceScope.HOME_TURN_SUBMIT_ACCEPTED_MORI_MESSAGE_V1,
                CANONICAL_DEFAULT_HOME_SESSION_ID,
                RuntimeConfigurationGenerationRef("generation-b"),
            ),
            admission_epoch_key="episode-b",
            expected_current_fence=self.epoch.fence(),
            created_at_ms=20,
        )

        with immediate_transaction(self.connection):
            with self.assertRaises(EvidenceAdmissionStaleFenceError):
                self.repository.settle_prepared(
                    current,
                    authority=AdmissionSettlementAuthority(self.epoch.fence()),
                    evidence_records=(),
                    settled_at_ms=22,
                )

    def test_new_settlement_requires_an_outer_transaction(self) -> None:
        payload = self.payload(uuid.uuid4())
        obligation = self.create_obligation(payload).record
        self.begin(payload)
        current = self.repository.require_current_prepared_continuation(
            obligation.id,
            AdmissionSettlementAuthority(self.epoch.fence()),
        )

        with self.assertRaises(EvidenceAdmissionOuterTransactionRequiredError):
            self.repository.settle_prepared(
                current,
                authority=AdmissionSettlementAuthority(self.epoch.fence()),
                evidence_records=(),
                settled_at_ms=20,
            )

        self.assertEqual(
            self.repository.get_obligation(obligation.id).state,
            AdmissionObligationState.PREPARED,
        )
        self.assertEqual(
            self.connection.execute("SELECT COUNT(*) FROM mind_raw_evidence").fetchone()[0],
            0,
        )

    def test_continuation_and_settlement_revalidate_canonical_subject(self) -> None:
        payload = self.payload(uuid.uuid4())
        obligation = self.create_obligation(payload).record
        self.begin(payload)
        current = self.repository.require_current_prepared_continuation(
            obligation.id,
            AdmissionSettlementAuthority(self.epoch.fence()),
        )
        self.connection.execute("PRAGMA foreign_keys = OFF")
        try:
            self.connection.execute("DELETE FROM mind_subjects")
        finally:
            self.connection.execute("PRAGMA foreign_keys = ON")

        with self.assertRaises(EvidenceAdmissionInvariantError):
            self.repository.require_current_prepared_continuation(
                obligation.id,
                AdmissionSettlementAuthority(self.epoch.fence()),
            )
        with immediate_transaction(self.connection):
            with self.assertRaises(EvidenceAdmissionInvariantError):
                self.repository.settle_prepared(
                    current,
                    authority=AdmissionSettlementAuthority(self.epoch.fence()),
                    evidence_records=(),
                    settled_at_ms=20,
                )
        self.assertEqual(
            self.repository.get_obligation(obligation.id).state,
            AdmissionObligationState.PREPARED,
        )

    def test_settlement_validates_a1_results_and_exact_replay_survives_supersession(self) -> None:
        payload = self.payload(uuid.uuid4())
        obligation = self.create_obligation(payload).record
        self.begin(payload)
        with immediate_transaction(self.connection):
            current = self.repository.require_current_prepared_continuation(
                obligation.id,
                AdmissionSettlementAuthority(self.epoch.fence()),
            )
            message = TurnRepository(self.connection).snapshot(
                DEFAULT_SESSION_ID, str(payload.client_turn_id)
            ).mori_messages[0]
            evidence = RawEvidenceRepository(self.connection).admit_home_turn_message(
                subject_id=self.subject.id,
                source_ref=HomeTurnSubmitMoriMessageSourceRef(uuid.UUID(message.id)),
                ingested_at_ms=20,
            )
            settled = self.repository.settle_prepared(
                current,
                authority=AdmissionSettlementAuthority(self.epoch.fence()),
                evidence_records=(evidence,),
                settled_at_ms=21,
            )
        self.assertEqual(settled.state, AdmissionObligationState.SETTLED)

        self.repository.create_or_replay_epoch(
            authorization=AdmissionEpochAuthorization(
                self.subject.id,
                AdmissionSourceScope.HOME_TURN_SUBMIT_ACCEPTED_MORI_MESSAGE_V1,
                CANONICAL_DEFAULT_HOME_SESSION_ID,
                RuntimeConfigurationGenerationRef("generation-c"),
            ),
            admission_epoch_key="episode-c",
            expected_current_fence=self.epoch.fence(),
            created_at_ms=30,
        )
        replay = self.repository.replay_settlement(
            obligation.id,
            evidence_records=(evidence,),
        )
        self.assertEqual(replay, settled)

    def test_settlement_replay_rejects_semantically_corrupt_a1_history(self) -> None:
        payload = self.payload(uuid.uuid4())
        obligation = self.create_obligation(payload).record
        self.begin(payload)
        with immediate_transaction(self.connection):
            current = self.repository.require_current_prepared_continuation(
                obligation.id,
                AdmissionSettlementAuthority(self.epoch.fence()),
            )
            message = TurnRepository(self.connection).snapshot(
                DEFAULT_SESSION_ID, str(payload.client_turn_id)
            ).mori_messages[0]
            evidence = RawEvidenceRepository(self.connection).admit_home_turn_message(
                subject_id=self.subject.id,
                source_ref=HomeTurnSubmitMoriMessageSourceRef(uuid.UUID(message.id)),
                ingested_at_ms=20,
            )
            self.repository.settle_prepared(
                current,
                authority=AdmissionSettlementAuthority(self.epoch.fence()),
                evidence_records=(evidence,),
                settled_at_ms=21,
            )
        self.connection.execute("PRAGMA ignore_check_constraints = ON")
        try:
            self.connection.execute(
                """
                UPDATE mind_raw_evidence_validity_events
                SET source_validation_result = 'missing'
                WHERE evidence_id = ?
                """,
                (evidence.id.to_database(),),
            )
        finally:
            self.connection.execute("PRAGMA ignore_check_constraints = OFF")

        with self.assertRaises(RawEvidenceHeadInvariantError):
            self.repository.replay_settlement(
                obligation.id,
                evidence_records=(evidence,),
            )

    def test_outer_transaction_rollback_keeps_obligation_prepared_and_no_evidence(self) -> None:
        payload = self.payload(uuid.uuid4())
        obligation = self.create_obligation(payload).record
        self.begin(payload)
        message = TurnRepository(self.connection).snapshot(
            DEFAULT_SESSION_ID, str(payload.client_turn_id)
        ).mori_messages[0]

        with self.assertRaisesRegex(RuntimeError, "crash"):
            with immediate_transaction(self.connection):
                current = self.repository.require_current_prepared_continuation(
                    obligation.id,
                    AdmissionSettlementAuthority(self.epoch.fence()),
                )
                evidence = RawEvidenceRepository(self.connection).admit_home_turn_message(
                    subject_id=self.subject.id,
                    source_ref=HomeTurnSubmitMoriMessageSourceRef(uuid.UUID(message.id)),
                    ingested_at_ms=20,
                )
                self.repository.settle_prepared(
                    current,
                    authority=AdmissionSettlementAuthority(self.epoch.fence()),
                    evidence_records=(evidence,),
                    settled_at_ms=21,
                )
                raise RuntimeError("crash")

        self.assertEqual(
            self.repository.get_obligation(obligation.id).state,
            AdmissionObligationState.PREPARED,
        )
        self.assertEqual(
            self.connection.execute("SELECT COUNT(*) FROM mind_raw_evidence").fetchone()[0],
            0,
        )

    def test_settlement_rejects_a_fabricated_a1_result(self) -> None:
        payload = self.payload(uuid.uuid4())
        obligation = self.create_obligation(payload).record
        self.begin(payload)
        current = self.repository.require_current_prepared_continuation(
            obligation.id,
            AdmissionSettlementAuthority(self.epoch.fence()),
        )
        message = TurnRepository(self.connection).snapshot(
            DEFAULT_SESSION_ID, str(payload.client_turn_id)
        ).mori_messages[0]
        with self.assertRaises(EvidenceAdmissionConflictError):
            with immediate_transaction(self.connection):
                evidence = RawEvidenceRepository(self.connection).admit_home_turn_message(
                    subject_id=self.subject.id,
                    source_ref=HomeTurnSubmitMoriMessageSourceRef(uuid.UUID(message.id)),
                    ingested_at_ms=20,
                )
                fabricated = replace(evidence, source_fingerprint="f" * 64)
                self.repository.settle_prepared(
                    current,
                    authority=AdmissionSettlementAuthority(self.epoch.fence()),
                    evidence_records=(fabricated,),
                    settled_at_ms=21,
                )
        self.assertEqual(
            self.repository.get_obligation(obligation.id).state,
            AdmissionObligationState.PREPARED,
        )
        self.assertEqual(
            self.connection.execute("SELECT COUNT(*) FROM mind_raw_evidence").fetchone()[0],
            0,
        )

    def test_multi_message_settlement_requires_exact_a1_order_and_count(self) -> None:
        payload = self.multi_message_payload(uuid.uuid4())
        obligation = self.create_obligation(payload).record
        self.begin(payload)
        current = self.repository.require_current_prepared_continuation(
            obligation.id,
            AdmissionSettlementAuthority(self.epoch.fence()),
        )
        messages = TurnRepository(self.connection).snapshot(
            DEFAULT_SESSION_ID, str(payload.client_turn_id)
        ).mori_messages
        with immediate_transaction(self.connection):
            evidence = tuple(
                RawEvidenceRepository(self.connection).admit_home_turn_message(
                    subject_id=self.subject.id,
                    source_ref=HomeTurnSubmitMoriMessageSourceRef(uuid.UUID(message.id)),
                    ingested_at_ms=20 + index,
                )
                for index, message in enumerate(messages)
            )

            with self.assertRaises(EvidenceAdmissionConflictError):
                self.repository.settle_prepared(
                    current,
                    authority=AdmissionSettlementAuthority(self.epoch.fence()),
                    evidence_records=tuple(reversed(evidence)),
                    settled_at_ms=30,
                )
            settled = self.repository.settle_prepared(
                current,
                authority=AdmissionSettlementAuthority(self.epoch.fence()),
                evidence_records=evidence,
                settled_at_ms=31,
            )
        self.assertEqual(settled.state, AdmissionObligationState.SETTLED)
        self.assertEqual(settled.settled_message_count, 2)

    def test_crash_after_multiple_a1_admissions_before_settlement_rolls_back_all(self) -> None:
        payload = self.multi_message_payload(uuid.uuid4())
        obligation = self.create_obligation(payload).record
        self.begin(payload)
        messages = TurnRepository(self.connection).snapshot(
            DEFAULT_SESSION_ID, str(payload.client_turn_id)
        ).mori_messages

        with self.assertRaisesRegex(RuntimeError, "crash before settlement"):
            with immediate_transaction(self.connection):
                self.repository.require_current_prepared_continuation(
                    obligation.id,
                    AdmissionSettlementAuthority(self.epoch.fence()),
                )
                for index, message in enumerate(messages):
                    RawEvidenceRepository(self.connection).admit_home_turn_message(
                        subject_id=self.subject.id,
                        source_ref=HomeTurnSubmitMoriMessageSourceRef(
                            uuid.UUID(message.id)
                        ),
                        ingested_at_ms=20 + index,
                    )
                raise RuntimeError("crash before settlement")

        self.assertEqual(
            self.connection.execute("SELECT COUNT(*) FROM mind_raw_evidence").fetchone()[0],
            0,
        )
        self.assertEqual(
            self.repository.get_obligation(obligation.id).state,
            AdmissionObligationState.PREPARED,
        )

    def test_corrupt_persisted_obligation_fails_closed(self) -> None:
        obligation = self.create_obligation(self.payload(uuid.uuid4())).record
        self.connection.execute("PRAGMA ignore_check_constraints = ON")
        try:
            self.connection.execute(
                """
                UPDATE mind_evidence_admission_obligations
                SET current_version = 2
                WHERE id = ?
                """,
                (obligation.id.to_database(),),
            )
        finally:
            self.connection.execute("PRAGMA ignore_check_constraints = OFF")

        with self.assertRaises(EvidenceAdmissionInvariantError):
            self.repository.get_obligation(obligation.id)

    def test_obligation_subject_binding_corruption_fails_closed(self) -> None:
        obligation = self.create_obligation(self.payload(uuid.uuid4())).record
        self.corrupt_obligation_binding(
            obligation.id,
            "subject_id",
            str(uuid.uuid4()),
        )

        with self.assertRaises(EvidenceAdmissionInvariantError):
            self.repository.reconcile(obligation.id)

    def test_obligation_session_binding_corruption_fails_closed(self) -> None:
        obligation = self.create_obligation(self.payload(uuid.uuid4())).record
        self.corrupt_obligation_binding(
            obligation.id,
            "covered_session_id",
            str(uuid.uuid4()),
        )

        with self.assertRaises(EvidenceAdmissionInvariantError):
            self.repository.reconcile(obligation.id)

    def test_obligation_scope_binding_corruption_fails_closed(self) -> None:
        obligation = self.create_obligation(self.payload(uuid.uuid4())).record
        self.corrupt_obligation_binding(
            obligation.id,
            "source_scope",
            "corrupt_scope",
        )

        with self.assertRaises(EvidenceAdmissionInvariantError):
            self.repository.reconcile(obligation.id)

    def test_obligation_epoch_binding_corruption_fails_closed(self) -> None:
        obligation = self.create_obligation(self.payload(uuid.uuid4())).record
        self.corrupt_obligation_binding(
            obligation.id,
            "epoch_id",
            str(uuid.uuid4()),
        )

        with self.assertRaises(EvidenceAdmissionError):
            self.repository.reconcile(obligation.id)

    def test_corrupt_session_binding_cannot_be_bypassed_by_replacement(self) -> None:
        payload = self.payload(uuid.uuid4())
        obligation = self.create_obligation(payload).record
        corrupt_session_id = str(uuid.uuid4())
        self.corrupt_obligation_binding(
            obligation.id,
            "covered_session_id",
            corrupt_session_id,
        )

        with self.assertRaises(EvidenceAdmissionError):
            self.create_obligation(payload)

        rows = self.connection.execute(
            """
            SELECT id, covered_session_id
            FROM mind_evidence_admission_obligations
            WHERE client_turn_id = ?
            """,
            (str(payload.client_turn_id),),
        ).fetchall()
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["id"], obligation.id.to_database())
        self.assertEqual(rows[0]["covered_session_id"], corrupt_session_id)

    def test_missing_epoch_binding_cannot_be_bypassed_by_replacement(self) -> None:
        payload = self.payload(uuid.uuid4())
        obligation = self.create_obligation(payload).record
        missing_epoch_id = str(uuid.uuid4())
        self.corrupt_obligation_binding(
            obligation.id,
            "epoch_id",
            missing_epoch_id,
        )

        with self.assertRaises(EvidenceAdmissionError):
            self.create_obligation(payload)

        rows = self.connection.execute(
            """
            SELECT id, epoch_id
            FROM mind_evidence_admission_obligations
            WHERE client_turn_id = ?
            """,
            (str(payload.client_turn_id),),
        ).fetchall()
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["id"], obligation.id.to_database())
        self.assertEqual(rows[0]["epoch_id"], missing_epoch_id)

    def test_noncanonical_subject_epoch_history_blocks_replacement(self) -> None:
        payload = self.payload(uuid.uuid4())
        obligation = self.create_obligation(payload).record
        other_subject_id = str(uuid.uuid4())
        other_epoch_id = str(uuid.uuid4())
        self.connection.execute(
            """
            INSERT INTO mind_subjects (id, subject_key, created_at_ms)
            VALUES (?, 'other-subject', 1)
            """,
            (other_subject_id,),
        )
        self.connection.execute(
            """
            INSERT INTO mind_evidence_admission_epochs (
                id, record_contract_version, subject_id, source_scope,
                covered_session_id,
                epoch_key_fingerprint_contract_version,
                epoch_key_fingerprint,
                runtime_configuration_generation_contract_version,
                runtime_configuration_generation,
                lifecycle, owner_version, created_at_ms
            ) VALUES (
                ?, 'whole-mind-evidence-admission-epoch-v1', ?,
                'home_turn_submit_accepted_mori_message_v1', ?,
                'whole-mind-admission-epoch-key-fingerprint-v1', ?,
                'whole-mind-runtime-configuration-generation-ref-v1',
                'other-generation', 'current', 1, 1)
            """,
            (
                other_epoch_id,
                other_subject_id,
                DEFAULT_SESSION_ID,
                "f" * 64,
            ),
        )
        self.corrupt_obligation_binding(
            obligation.id,
            "epoch_id",
            other_epoch_id,
        )
        self.corrupt_obligation_binding(
            obligation.id,
            "subject_id",
            other_subject_id,
        )

        with self.assertRaises(EvidenceAdmissionInvariantError):
            self.create_obligation(payload)

        rows = self.connection.execute(
            """
            SELECT id, epoch_id, subject_id
            FROM mind_evidence_admission_obligations
            WHERE client_turn_id = ?
            """,
            (str(payload.client_turn_id),),
        ).fetchall()
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["id"], obligation.id.to_database())
        self.assertEqual(rows[0]["epoch_id"], other_epoch_id)
        self.assertEqual(rows[0]["subject_id"], other_subject_id)

    def test_valid_old_epoch_obligation_does_not_block_new_epoch_obligation(self) -> None:
        payload = self.payload(uuid.uuid4())
        old = self.create_obligation(payload).record
        replacement = self.repository.create_or_replay_epoch(
            authorization=AdmissionEpochAuthorization(
                self.subject.id,
                AdmissionSourceScope.HOME_TURN_SUBMIT_ACCEPTED_MORI_MESSAGE_V1,
                CANONICAL_DEFAULT_HOME_SESSION_ID,
                RuntimeConfigurationGenerationRef("generation-replacement"),
            ),
            admission_epoch_key="episode-replacement",
            expected_current_fence=self.epoch.fence(),
            created_at_ms=20,
        )

        new = self.repository.create_or_replay_obligation(
            epoch_fence=replacement.fence(),
            client_turn_id=payload.client_turn_id,
            request_hash=request_hash(payload),
            expected_mori_message_count=1,
            created_at_ms=21,
        ).record

        self.assertNotEqual(new.id, old.id)
        self.assertEqual(new.epoch_id, replacement.id)
        self.assertEqual(
            self.connection.execute(
                """
                SELECT COUNT(*) FROM mind_evidence_admission_obligations
                WHERE client_turn_id = ?
                """,
                (str(payload.client_turn_id),),
            ).fetchone()[0],
            2,
        )

    def test_settled_old_epoch_blocks_new_obligation_when_home_source_is_missing(
        self,
    ) -> None:
        payload = self.payload(uuid.uuid4())
        old = self.create_obligation(payload).record
        self.begin(payload)
        with immediate_transaction(self.connection):
            current = self.repository.require_current_prepared_continuation(
                old.id,
                AdmissionSettlementAuthority(self.epoch.fence()),
            )
            message = TurnRepository(self.connection).snapshot(
                DEFAULT_SESSION_ID,
                str(payload.client_turn_id),
            ).mori_messages[0]
            evidence = RawEvidenceRepository(self.connection).admit_home_turn_message(
                subject_id=self.subject.id,
                source_ref=HomeTurnSubmitMoriMessageSourceRef(uuid.UUID(message.id)),
                ingested_at_ms=20,
            )
            settled = self.repository.settle_prepared(
                current,
                authority=AdmissionSettlementAuthority(self.epoch.fence()),
                evidence_records=(evidence,),
                settled_at_ms=21,
            )

        replacement = self.repository.create_or_replay_epoch(
            authorization=AdmissionEpochAuthorization(
                self.subject.id,
                AdmissionSourceScope.HOME_TURN_SUBMIT_ACCEPTED_MORI_MESSAGE_V1,
                CANONICAL_DEFAULT_HOME_SESSION_ID,
                RuntimeConfigurationGenerationRef("generation-after-settlement"),
            ),
            admission_epoch_key="episode-after-settlement",
            expected_current_fence=self.epoch.fence(),
            created_at_ms=22,
        )
        obligation_before = dict(
            self.connection.execute(
                "SELECT * FROM mind_evidence_admission_obligations WHERE id = ?",
                (settled.id.to_database(),),
            ).fetchone()
        )
        evidence_before = dict(
            self.connection.execute(
                "SELECT * FROM mind_raw_evidence WHERE id = ?",
                (evidence.id.to_database(),),
            ).fetchone()
        )
        validity_events_before = tuple(
            dict(row)
            for row in self.connection.execute(
                """
                SELECT * FROM mind_raw_evidence_validity_events
                WHERE evidence_id = ? ORDER BY to_head_version ASC
                """,
                (evidence.id.to_database(),),
            ).fetchall()
        )

        with immediate_transaction(self.connection):
            self.connection.execute(
                "DELETE FROM messages WHERE turn_id = ?",
                (settled.settled_home_turn_id,),
            )
            self.connection.execute(
                "DELETE FROM turns WHERE id = ?",
                (settled.settled_home_turn_id,),
            )
            self.connection.execute(
                """
                UPDATE sessions
                SET last_message_at_ms = (
                    SELECT MAX(created_at_ms) FROM messages WHERE session_id = ?
                )
                WHERE id = ?
                """,
                (DEFAULT_SESSION_ID, DEFAULT_SESSION_ID),
            )

        with self.assertRaisesRegex(
            EvidenceAdmissionConflictError,
            "settled historical admission",
        ):
            self.repository.create_or_replay_obligation(
                epoch_fence=replacement.fence(),
                client_turn_id=payload.client_turn_id,
                request_hash=request_hash(payload),
                expected_mori_message_count=1,
                created_at_ms=23,
            )

        obligations = self.connection.execute(
            """
            SELECT * FROM mind_evidence_admission_obligations
            WHERE client_turn_id = ?
            """,
            (str(payload.client_turn_id),),
        ).fetchall()
        self.assertEqual(len(obligations), 1)
        self.assertEqual(dict(obligations[0]), obligation_before)
        self.assertEqual(
            dict(
                self.connection.execute(
                    "SELECT * FROM mind_raw_evidence WHERE id = ?",
                    (evidence.id.to_database(),),
                ).fetchone()
            ),
            evidence_before,
        )
        self.assertEqual(
            tuple(
                dict(row)
                for row in self.connection.execute(
                    """
                    SELECT * FROM mind_raw_evidence_validity_events
                    WHERE evidence_id = ? ORDER BY to_head_version ASC
                    """,
                    (evidence.id.to_database(),),
                ).fetchall()
            ),
            validity_events_before,
        )

    def test_settled_timestamp_and_count_corruption_fail_closed(self) -> None:
        payload = self.payload(uuid.uuid4())
        obligation = self.create_obligation(payload).record
        self.begin(payload)
        with immediate_transaction(self.connection):
            current = self.repository.require_current_prepared_continuation(
                obligation.id,
                AdmissionSettlementAuthority(self.epoch.fence()),
            )
            message = TurnRepository(self.connection).snapshot(
                DEFAULT_SESSION_ID,
                str(payload.client_turn_id),
            ).mori_messages[0]
            evidence = RawEvidenceRepository(self.connection).admit_home_turn_message(
                subject_id=self.subject.id,
                source_ref=HomeTurnSubmitMoriMessageSourceRef(uuid.UUID(message.id)),
                ingested_at_ms=20,
            )
            settled = self.repository.settle_prepared(
                current,
                authority=AdmissionSettlementAuthority(self.epoch.fence()),
                evidence_records=(evidence,),
                settled_at_ms=21,
            )

        corruptions = (
            ("settled_home_turn_created_at_ms", -1),
            ("settled_home_turn_created_at_ms", "not-an-integer"),
            ("settled_message_count", "not-an-integer"),
        )
        originals = {
            "settled_home_turn_created_at_ms": settled.settled_home_turn_created_at_ms,
            "settled_message_count": settled.settled_message_count,
        }
        for column, value in corruptions:
            with self.subTest(column=column, value=value):
                self.connection.execute("PRAGMA ignore_check_constraints = ON")
                try:
                    self.connection.execute(
                        f"""
                        UPDATE mind_evidence_admission_obligations
                        SET {column} = ?
                        WHERE id = ?
                        """,
                        (value, obligation.id.to_database()),
                    )
                finally:
                    self.connection.execute("PRAGMA ignore_check_constraints = OFF")
                with self.assertRaises(EvidenceAdmissionInvariantError):
                    self.repository.get_obligation(obligation.id)
                self.connection.execute("PRAGMA ignore_check_constraints = ON")
                try:
                    self.connection.execute(
                        f"""
                        UPDATE mind_evidence_admission_obligations
                        SET {column} = ?
                        WHERE id = ?
                        """,
                        (originals[column], obligation.id.to_database()),
                    )
                finally:
                    self.connection.execute("PRAGMA ignore_check_constraints = OFF")


if __name__ == "__main__":
    unittest.main()
