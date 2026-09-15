from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
import tempfile
import threading
import textwrap
import unittest
import uuid
from concurrent.futures import ThreadPoolExecutor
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
    EvidenceAdmissionConflictError,
    EvidenceAdmissionStaleFenceError,
    HomeReconciliationClassification,
    RuntimeConfigurationGenerationRef,
)
from app.whole_mind.evidence_admission_repository import (
    EvidenceAdmissionRepository,
)
from app.whole_mind.identity import SubjectIdentityRepository
from app.whole_mind.raw_evidence import (
    HomeTurnSubmitMoriMessageSourceRef,
    RawEvidenceId,
)
from app.whole_mind.raw_evidence_repository import RawEvidenceRepository


def hash_payload(payload: TurnCreateRequest) -> str:
    return hashlib.sha256(
        json.dumps(
            payload.model_dump(mode="json"),
            ensure_ascii=False,
            allow_nan=False,
            separators=(",", ":"),
            sort_keys=True,
        ).encode("utf-8")
    ).hexdigest()


class EvidenceAdmissionCrashRecoveryTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary_directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary_directory.cleanup)
        self.database_path = Path(self.temporary_directory.name) / "home.sqlite3"
        initialize_database(self.database_path)
        self.connection = connect_database(self.database_path)
        self.addCleanup(self.connection.close)
        self.subject = SubjectIdentityRepository(self.connection).resolve_silas()
        self.repository = EvidenceAdmissionRepository(self.connection)

    def authorization(self, generation: str):
        return AdmissionEpochAuthorization(
            self.subject.id,
            AdmissionSourceScope.HOME_TURN_SUBMIT_ACCEPTED_MORI_MESSAGE_V1,
            CANONICAL_DEFAULT_HOME_SESSION_ID,
            RuntimeConfigurationGenerationRef(generation),
        )

    def run_crashing_child(self, body: str, *arguments: str) -> None:
        script = textwrap.dedent(
            """
            import os
            import sys
            import uuid
            from app.db.connection import connect_existing_database, immediate_transaction
            from app.db.message_authority import MoriMessageInput, TurnRepository
            from app.db.repositories import DEFAULT_SESSION_ID
            from app.whole_mind.evidence_admission import (
                AdmissionEpochAuthorization, AdmissionEpochId,
                AdmissionObligationId, AdmissionSettlementAuthority,
                AdmissionSourceScope, CANONICAL_DEFAULT_HOME_SESSION_ID,
                RuntimeConfigurationGenerationRef,
            )
            from app.whole_mind.evidence_admission_repository import EvidenceAdmissionRepository
            from app.whole_mind.identity import CANONICAL_SILAS_SUBJECT_ID
            from app.whole_mind.raw_evidence import HomeTurnSubmitMoriMessageSourceRef
            from app.whole_mind.raw_evidence_repository import RawEvidenceRepository

            connection = connect_existing_database(sys.argv[1])
            """
        ) + textwrap.dedent(body)
        environment = dict(os.environ)
        environment["PYTHONDONTWRITEBYTECODE"] = "1"
        completed = subprocess.run(
            [sys.executable, "-c", script, str(self.database_path), *arguments],
            cwd=Path(__file__).resolve().parents[1],
            env=environment,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(
            completed.returncode,
            23,
            msg=f"child stdout={completed.stdout!r} stderr={completed.stderr!r}",
        )

    @staticmethod
    def payload(client_turn_id: uuid.UUID, count: int = 1) -> TurnCreateRequest:
        return TurnCreateRequest.model_validate(
            {
                "client_turn_id": str(client_turn_id),
                "kind": "submit",
                "mori_messages": [
                    {
                        "client_id": f"mori-client-{index}",
                        "type": "text" if index == 0 else "link",
                        "content": (
                            "accepted during Home operation"
                            if index == 0
                            else "https://example.test/recovery"
                        ),
                        "reply_to_id": None,
                        "group_id": "recovery" if count > 1 else None,
                        "metadata": {"index": index},
                    }
                    for index in range(count)
                ],
            }
        )

    @staticmethod
    def begin(connection, payload: TurnCreateRequest) -> None:
        TurnRepository(connection).begin(
            session_id=DEFAULT_SESSION_ID,
            client_turn_id=str(payload.client_turn_id),
            kind="submit",
            request_hash=hash_payload(payload),
            mori_messages=tuple(
                MoriMessageInput(
                    client_id=message.client_id,
                    type=message.type,
                    content=message.content,
                    reply_to_id=(
                        None
                        if message.reply_to_id is None
                        else str(message.reply_to_id)
                    ),
                    group_id=message.group_id,
                    metadata=message.metadata,
                )
                for message in payload.mori_messages
            ),
            regenerate_from_message_id=None,
            expected_message_version=None,
            now_ms=10,
        )

    def test_epoch_and_obligation_creation_rollback_leave_no_partial_rows(self) -> None:
        with self.assertRaisesRegex(RuntimeError, "crash"):
            with immediate_transaction(self.connection):
                self.repository.create_or_replay_epoch(
                    authorization=self.authorization("generation-a"),
                    admission_epoch_key="rollback-epoch",
                )
                raise RuntimeError("crash")
        self.assertEqual(
            self.connection.execute(
                "SELECT COUNT(*) FROM mind_evidence_admission_epochs"
            ).fetchone()[0],
            0,
        )

        epoch = self.repository.create_or_replay_epoch(
            authorization=self.authorization("generation-a"),
            admission_epoch_key="committed-epoch",
        )
        with self.assertRaisesRegex(RuntimeError, "crash"):
            with immediate_transaction(self.connection):
                self.repository.create_or_replay_obligation(
                    epoch_fence=epoch.fence(),
                    client_turn_id=uuid.uuid4(),
                    request_hash="a" * 64,
                    expected_mori_message_count=1,
                )
                raise RuntimeError("crash")
        self.assertEqual(
            self.connection.execute(
                "SELECT COUNT(*) FROM mind_evidence_admission_obligations"
            ).fetchone()[0],
            0,
        )

    def test_process_exit_with_uncommitted_epoch_and_obligation_leaves_no_rows(self) -> None:
        self.connection.close()
        self.run_crashing_child(
            """
            repository = EvidenceAdmissionRepository(connection)
            with immediate_transaction(connection):
                epoch = repository.create_or_replay_epoch(
                    authorization=AdmissionEpochAuthorization(
                        CANONICAL_SILAS_SUBJECT_ID,
                        AdmissionSourceScope.HOME_TURN_SUBMIT_ACCEPTED_MORI_MESSAGE_V1,
                        CANONICAL_DEFAULT_HOME_SESSION_ID,
                        RuntimeConfigurationGenerationRef("crash-generation"),
                    ),
                    admission_epoch_key="crash-uncommitted",
                    created_at_ms=1,
                )
                repository.create_or_replay_obligation(
                    epoch_fence=epoch.fence(),
                    client_turn_id=uuid.UUID("11111111-1111-4111-8111-111111111111"),
                    request_hash="a" * 64,
                    expected_mori_message_count=1,
                    created_at_ms=2,
                )
                os._exit(23)
            """
        )
        self.connection = connect_database(self.database_path)
        self.addCleanup(self.connection.close)
        self.repository = EvidenceAdmissionRepository(self.connection)
        self.assertEqual(
            self.connection.execute(
                "SELECT COUNT(*) FROM mind_evidence_admission_epochs"
            ).fetchone()[0],
            0,
        )
        self.assertEqual(
            self.connection.execute(
                "SELECT COUNT(*) FROM mind_evidence_admission_obligations"
            ).fetchone()[0],
            0,
        )

    def test_process_exit_after_home_begin_recovers_without_new_home_occurrence(self) -> None:
        epoch = self.repository.create_or_replay_epoch(
            authorization=self.authorization("process-home-begin"),
            admission_epoch_key="process-home-begin",
            created_at_ms=1,
        )
        payload = self.payload(uuid.uuid4())
        obligation = self.repository.create_or_replay_obligation(
            epoch_fence=epoch.fence(),
            client_turn_id=payload.client_turn_id,
            request_hash=hash_payload(payload),
            expected_mori_message_count=1,
            created_at_ms=2,
        ).record
        self.connection.close()
        self.run_crashing_child(
            """
            client_turn_id, request_hash = sys.argv[2:4]
            TurnRepository(connection).begin(
                session_id=DEFAULT_SESSION_ID,
                client_turn_id=client_turn_id,
                kind="submit",
                request_hash=request_hash,
                mori_messages=(MoriMessageInput(
                    client_id="mori-client-0", type="text",
                    content="accepted during Home operation",
                    reply_to_id=None, group_id=None, metadata={"index": 0},
                ),),
                regenerate_from_message_id=None,
                expected_message_version=None,
                now_ms=10,
            )
            os._exit(23)
            """,
            str(payload.client_turn_id),
            hash_payload(payload),
        )
        self.connection = connect_database(self.database_path)
        self.addCleanup(self.connection.close)
        self.repository = EvidenceAdmissionRepository(self.connection)
        self.assertEqual(
            self.repository.reconcile(obligation.id).classification,
            HomeReconciliationClassification.MATCHING_ACCEPTED_BATCH,
        )
        replay = TurnRepository(self.connection).begin(
            session_id=DEFAULT_SESSION_ID,
            client_turn_id=str(payload.client_turn_id),
            kind="submit",
            request_hash=hash_payload(payload),
            mori_messages=(
                MoriMessageInput(
                    client_id="mori-client-0",
                    type="text",
                    content="accepted during Home operation",
                    reply_to_id=None,
                    group_id=None,
                    metadata={"index": 0},
                ),
            ),
            regenerate_from_message_id=None,
            expected_message_version=None,
            now_ms=20,
        )
        self.assertFalse(replay.started)
        self.assertEqual(
            self.connection.execute("SELECT COUNT(*) FROM turns").fetchone()[0], 1
        )
        self.assertEqual(
            self.connection.execute("SELECT COUNT(*) FROM messages").fetchone()[0], 1
        )
        self.assertEqual(
            self.connection.execute("SELECT COUNT(*) FROM mind_raw_evidence").fetchone()[0], 0
        )

    def test_process_exit_before_outer_settlement_commit_rolls_back_both_owners(self) -> None:
        epoch = self.repository.create_or_replay_epoch(
            authorization=self.authorization("process-uncommitted-settlement"),
            admission_epoch_key="process-uncommitted-settlement",
            created_at_ms=1,
        )
        payload = self.payload(uuid.uuid4())
        obligation = self.repository.create_or_replay_obligation(
            epoch_fence=epoch.fence(), client_turn_id=payload.client_turn_id,
            request_hash=hash_payload(payload), expected_mori_message_count=1,
            created_at_ms=2,
        ).record
        self.begin(self.connection, payload)
        self.connection.close()
        self.run_crashing_child(
            """
            obligation_id = AdmissionObligationId.from_database(sys.argv[2])
            epoch = EvidenceAdmissionRepository(connection).get_epoch(
                AdmissionEpochId.from_database(sys.argv[3])
            )
            repository = EvidenceAdmissionRepository(connection)
            with immediate_transaction(connection):
                current = repository.require_current_prepared_continuation(
                    obligation_id, AdmissionSettlementAuthority(epoch.fence())
                )
                message = TurnRepository(connection).snapshot(
                    DEFAULT_SESSION_ID, sys.argv[4]
                ).mori_messages[0]
                evidence = RawEvidenceRepository(connection).admit_home_turn_message(
                    subject_id=CANONICAL_SILAS_SUBJECT_ID,
                    source_ref=HomeTurnSubmitMoriMessageSourceRef.from_database(message.id),
                    ingested_at_ms=20,
                )
                repository.settle_prepared(
                    current, authority=AdmissionSettlementAuthority(epoch.fence()),
                    evidence_records=(evidence,), settled_at_ms=21,
                )
                os._exit(23)
            """,
            obligation.id.to_database(),
            epoch.id.to_database(),
            str(payload.client_turn_id),
        )
        self.connection = connect_database(self.database_path)
        self.addCleanup(self.connection.close)
        self.repository = EvidenceAdmissionRepository(self.connection)
        self.assertEqual(
            self.repository.get_obligation(obligation.id).state,
            AdmissionObligationState.PREPARED,
        )
        self.assertEqual(
            self.connection.execute("SELECT COUNT(*) FROM mind_raw_evidence").fetchone()[0], 0
        )

    def test_process_exit_after_committed_settlement_replays_without_duplication(self) -> None:
        epoch = self.repository.create_or_replay_epoch(
            authorization=self.authorization("process-committed-settlement"),
            admission_epoch_key="process-committed-settlement",
            created_at_ms=1,
        )
        payload = self.payload(uuid.uuid4())
        obligation = self.repository.create_or_replay_obligation(
            epoch_fence=epoch.fence(), client_turn_id=payload.client_turn_id,
            request_hash=hash_payload(payload), expected_mori_message_count=1,
            created_at_ms=2,
        ).record
        self.begin(self.connection, payload)
        self.connection.close()
        self.run_crashing_child(
            """
            obligation_id = AdmissionObligationId.from_database(sys.argv[2])
            repository = EvidenceAdmissionRepository(connection)
            epoch = repository.get_epoch(AdmissionEpochId.from_database(sys.argv[3]))
            with immediate_transaction(connection):
                current = repository.require_current_prepared_continuation(
                    obligation_id, AdmissionSettlementAuthority(epoch.fence())
                )
                message = TurnRepository(connection).snapshot(
                    DEFAULT_SESSION_ID, sys.argv[4]
                ).mori_messages[0]
                evidence = RawEvidenceRepository(connection).admit_home_turn_message(
                    subject_id=CANONICAL_SILAS_SUBJECT_ID,
                    source_ref=HomeTurnSubmitMoriMessageSourceRef.from_database(message.id),
                    ingested_at_ms=20,
                )
                repository.settle_prepared(
                    current, authority=AdmissionSettlementAuthority(epoch.fence()),
                    evidence_records=(evidence,), settled_at_ms=21,
                )
            os._exit(23)
            """,
            obligation.id.to_database(),
            epoch.id.to_database(),
            str(payload.client_turn_id),
        )
        self.connection = connect_database(self.database_path)
        self.addCleanup(self.connection.close)
        self.repository = EvidenceAdmissionRepository(self.connection)
        row = self.connection.execute("SELECT id FROM mind_raw_evidence").fetchone()
        self.assertIsNotNone(row)
        evidence = RawEvidenceRepository(self.connection).get_by_id(
            RawEvidenceId.from_database(row["id"])
        )
        message = TurnRepository(self.connection).snapshot(
            DEFAULT_SESSION_ID, str(payload.client_turn_id)
        ).mori_messages[0]
        replayed_evidence = RawEvidenceRepository(
            self.connection
        ).admit_home_turn_message(
            subject_id=self.subject.id,
            source_ref=HomeTurnSubmitMoriMessageSourceRef.from_database(message.id),
            ingested_at_ms=30,
        )
        self.assertEqual(replayed_evidence.id, evidence.id)
        settled = self.repository.replay_settlement(
            obligation.id, evidence_records=(replayed_evidence,)
        )
        self.assertEqual(settled.state, AdmissionObligationState.SETTLED)
        self.assertEqual(
            self.connection.execute("SELECT COUNT(*) FROM mind_raw_evidence").fetchone()[0], 1
        )
        self.assertEqual(
            self.connection.execute(
                "SELECT COUNT(*) FROM mind_evidence_admission_obligations"
            ).fetchone()[0],
            1,
        )

    def test_exact_stale_epoch_off_interval_accident_is_fail_closed(self) -> None:
        epoch_one = self.repository.create_or_replay_epoch(
            authorization=self.authorization("generation-active-one"),
            admission_epoch_key="active-episode-one",
            created_at_ms=1,
        )
        payload = self.payload(uuid.uuid4())
        obligation = self.repository.create_or_replay_obligation(
            epoch_fence=epoch_one.fence(),
            client_turn_id=payload.client_turn_id,
            request_hash=hash_payload(payload),
            expected_mori_message_count=1,
            created_at_ms=2,
        ).record

        # Crash before begin; ordinary Home later accepts the request while Mind is Off.
        self.begin(self.connection, payload)

        epoch_two = self.repository.create_or_replay_epoch(
            authorization=self.authorization("generation-active-two"),
            admission_epoch_key="active-episode-two",
            expected_current_fence=epoch_one.fence(),
            created_at_ms=20,
        )

        result = self.repository.reconcile(obligation.id)
        self.assertEqual(
            result.classification,
            HomeReconciliationClassification.STALE_EPOCH_UNRESOLVED_HISTORY,
        )
        with self.assertRaises(EvidenceAdmissionStaleFenceError):
            self.repository.require_current_prepared_continuation(
                obligation.id,
                AdmissionSettlementAuthority(epoch_one.fence()),
            )
        with self.assertRaises(EvidenceAdmissionStaleFenceError):
            self.repository.require_current_prepared_continuation(
                obligation.id,
                AdmissionSettlementAuthority(epoch_two.fence()),
            )
        self.assertEqual(
            self.repository.get_obligation(obligation.id).state,
            AdmissionObligationState.PREPARED,
        )
        self.assertEqual(
            self.connection.execute("SELECT COUNT(*) FROM mind_raw_evidence").fetchone()[0],
            0,
        )

    def test_supersession_rollback_restores_old_current_epoch(self) -> None:
        epoch = self.repository.create_or_replay_epoch(
            authorization=self.authorization("generation-a"),
            admission_epoch_key="before-rollback",
        )

        with self.assertRaisesRegex(RuntimeError, "crash"):
            with immediate_transaction(self.connection):
                self.repository.create_or_replay_epoch(
                    authorization=self.authorization("generation-b"),
                    admission_epoch_key="rolled-back-successor",
                    expected_current_fence=epoch.fence(),
                )
                raise RuntimeError("crash")

        restored = self.repository.get_epoch(epoch.id)
        self.assertEqual(restored.owner_version, 1)
        self.assertEqual(
            self.connection.execute(
                "SELECT COUNT(*) FROM mind_evidence_admission_epochs"
            ).fetchone()[0],
            1,
        )

    def test_concurrent_duplicate_obligation_converges(self) -> None:
        epoch = self.repository.create_or_replay_epoch(
            authorization=self.authorization("generation-a"),
            admission_epoch_key="obligation-concurrency",
        )
        client_turn_id = uuid.uuid4()
        barrier = threading.Barrier(2)

        def create(_: int) -> str:
            connection = connect_database(self.database_path)
            try:
                barrier.wait()
                result = EvidenceAdmissionRepository(
                    connection
                ).create_or_replay_obligation(
                    epoch_fence=epoch.fence(),
                    client_turn_id=client_turn_id,
                    request_hash="b" * 64,
                    expected_mori_message_count=1,
                )
                return result.record.id.to_database()
            finally:
                connection.close()

        with ThreadPoolExecutor(max_workers=2) as executor:
            identifiers = list(executor.map(create, range(2)))

        self.assertEqual(len(set(identifiers)), 1)

    def test_concurrent_identical_settlement_converges_once(self) -> None:
        epoch = self.repository.create_or_replay_epoch(
            authorization=self.authorization("generation-settle"),
            admission_epoch_key="settlement-concurrency",
        )
        payload = self.payload(uuid.uuid4())
        obligation = self.repository.create_or_replay_obligation(
            epoch_fence=epoch.fence(),
            client_turn_id=payload.client_turn_id,
            request_hash=hash_payload(payload),
            expected_mori_message_count=1,
            created_at_ms=2,
        ).record
        self.begin(self.connection, payload)
        barrier = threading.Barrier(2)

        def settle(_: int) -> str:
            connection = connect_database(self.database_path)
            try:
                repository = EvidenceAdmissionRepository(connection)
                prepared = repository.require_current_prepared_continuation(
                    obligation.id,
                    AdmissionSettlementAuthority(epoch.fence()),
                )
                barrier.wait()
                with immediate_transaction(connection):
                    message = TurnRepository(connection).snapshot(
                        DEFAULT_SESSION_ID,
                        str(payload.client_turn_id),
                    ).mori_messages[0]
                    evidence = RawEvidenceRepository(
                        connection
                    ).admit_home_turn_message(
                        subject_id=self.subject.id,
                        source_ref=HomeTurnSubmitMoriMessageSourceRef(
                            uuid.UUID(message.id)
                        ),
                        ingested_at_ms=20,
                    )
                    result = repository.settle_prepared(
                        prepared,
                        authority=AdmissionSettlementAuthority(epoch.fence()),
                        evidence_records=(evidence,),
                        settled_at_ms=21,
                    )
                return result.settlement_manifest_digest
            finally:
                connection.close()

        with ThreadPoolExecutor(max_workers=2) as executor:
            digests = list(executor.map(settle, range(2)))

        self.assertEqual(len(set(digests)), 1)
        self.assertEqual(
            self.connection.execute("SELECT COUNT(*) FROM mind_raw_evidence").fetchone()[0],
            1,
        )
        self.assertEqual(
            self.repository.get_obligation(obligation.id).state,
            AdmissionObligationState.SETTLED,
        )

    def test_concurrent_conflicting_settlement_material_fails_closed(self) -> None:
        epoch = self.repository.create_or_replay_epoch(
            authorization=self.authorization("generation-conflict"),
            admission_epoch_key="settlement-conflict",
        )
        payload = self.payload(uuid.uuid4(), count=2)
        obligation = self.repository.create_or_replay_obligation(
            epoch_fence=epoch.fence(),
            client_turn_id=payload.client_turn_id,
            request_hash=hash_payload(payload),
            expected_mori_message_count=2,
            created_at_ms=2,
        ).record
        self.begin(self.connection, payload)
        barrier = threading.Barrier(2)

        def settle(reverse: bool) -> str:
            connection = connect_database(self.database_path)
            try:
                repository = EvidenceAdmissionRepository(connection)
                prepared = repository.require_current_prepared_continuation(
                    obligation.id,
                    AdmissionSettlementAuthority(epoch.fence()),
                )
                barrier.wait()
                try:
                    with immediate_transaction(connection):
                        messages = TurnRepository(connection).snapshot(
                            DEFAULT_SESSION_ID,
                            str(payload.client_turn_id),
                        ).mori_messages
                        evidence = tuple(
                            RawEvidenceRepository(
                                connection
                            ).admit_home_turn_message(
                                subject_id=self.subject.id,
                                source_ref=HomeTurnSubmitMoriMessageSourceRef(
                                    uuid.UUID(message.id)
                                ),
                                ingested_at_ms=20 + index,
                            )
                            for index, message in enumerate(messages)
                        )
                        repository.settle_prepared(
                            prepared,
                            authority=AdmissionSettlementAuthority(epoch.fence()),
                            evidence_records=(
                                tuple(reversed(evidence)) if reverse else evidence
                            ),
                            settled_at_ms=30,
                        )
                except EvidenceAdmissionConflictError:
                    return "conflict"
                return "settled"
            finally:
                connection.close()

        with ThreadPoolExecutor(max_workers=2) as executor:
            results = list(executor.map(settle, (False, True)))

        self.assertEqual(sorted(results), ["conflict", "settled"])
        self.assertEqual(
            self.connection.execute("SELECT COUNT(*) FROM mind_raw_evidence").fetchone()[0],
            2,
        )
        self.assertEqual(
            self.repository.get_obligation(obligation.id).state,
            AdmissionObligationState.SETTLED,
        )


if __name__ == "__main__":
    unittest.main()
