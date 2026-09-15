from __future__ import annotations

import hashlib
import json
import tempfile
import unittest
import uuid
from pathlib import Path

from app.api.models import TurnCreateRequest
from app.db.connection import connect_database
from app.db.message_authority import MoriMessageInput, ProviderMessage, TurnRepository
from app.db.migrator import initialize_database
from app.db.repositories import DEFAULT_SESSION_ID, MessageRepository
from app.whole_mind.evidence_admission import (
    AdmissionEpochAuthorization,
    AdmissionSourceScope,
    CANONICAL_DEFAULT_HOME_SESSION_ID,
    HomeReconciliationClassification,
    RuntimeConfigurationGenerationRef,
)
from app.whole_mind.evidence_admission_repository import (
    EvidenceAdmissionRepository,
)
from app.whole_mind.home_admission_source import (
    HomeAcceptedTurnSourceReader,
    build_home_turn_submit_request_hash,
)
from app.whole_mind.home_evidence_source import HomeTurnMoriMessageSourceReader
from app.whole_mind.identity import SubjectIdentityRepository
from app.whole_mind.raw_evidence import HomeTurnSubmitMoriMessageSourceRef


def production_hash(payload: TurnCreateRequest) -> str:
    return hashlib.sha256(
        json.dumps(
            payload.model_dump(mode="json"),
            ensure_ascii=False,
            allow_nan=False,
            separators=(",", ":"),
            sort_keys=True,
        ).encode("utf-8")
    ).hexdigest()


class EvidenceAdmissionReconciliationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary_directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary_directory.cleanup)
        self.database_path = Path(self.temporary_directory.name) / "home.sqlite3"
        initialize_database(self.database_path)
        self.connection = connect_database(self.database_path)
        self.addCleanup(self.connection.close)
        subject = SubjectIdentityRepository(self.connection).resolve_silas()
        self.repository = EvidenceAdmissionRepository(self.connection)
        self.epoch = self.repository.create_or_replay_epoch(
            authorization=AdmissionEpochAuthorization(
                subject.id,
                AdmissionSourceScope.HOME_TURN_SUBMIT_ACCEPTED_MORI_MESSAGE_V1,
                CANONICAL_DEFAULT_HOME_SESSION_ID,
                RuntimeConfigurationGenerationRef("generation"),
            ),
            admission_epoch_key="reconciliation",
            created_at_ms=1,
        )

    @staticmethod
    def payload(
        client_turn_id: uuid.UUID,
        *,
        count: int = 1,
    ) -> TurnCreateRequest:
        return TurnCreateRequest.model_validate(
            {
                "client_turn_id": str(client_turn_id),
                "kind": "submit",
                "mori_messages": [
                    {
                        "client_id": f"client-{index}",
                        "type": "text" if index == 0 else "link",
                        "content": "你好" if index == 0 else "https://example.test",
                        "reply_to_id": None,
                        "group_id": "group" if index else None,
                        "metadata": {"index": index, "nested": {"ok": True}},
                    }
                    for index in range(count)
                ],
            }
        )

    @staticmethod
    def inputs(payload: TurnCreateRequest) -> tuple[MoriMessageInput, ...]:
        return tuple(
            MoriMessageInput(
                client_id=item.client_id,
                type=item.type,
                content=item.content,
                reply_to_id=None if item.reply_to_id is None else str(item.reply_to_id),
                group_id=item.group_id,
                metadata=item.metadata,
            )
            for item in payload.mori_messages
        )

    def prepare_and_begin(self, payload: TurnCreateRequest):
        digest = production_hash(payload)
        obligation = self.repository.create_or_replay_obligation(
            epoch_fence=self.epoch.fence(),
            client_turn_id=payload.client_turn_id,
            request_hash=digest,
            expected_mori_message_count=len(payload.mori_messages),
            created_at_ms=2,
        ).record
        result = TurnRepository(self.connection).begin(
            session_id=DEFAULT_SESSION_ID,
            client_turn_id=str(payload.client_turn_id),
            kind="submit",
            request_hash=digest,
            mori_messages=self.inputs(payload),
            regenerate_from_message_id=None,
            expected_message_version=None,
            now_ms=10,
        )
        return obligation, result

    def test_fixed_vector_and_production_hash_parity(self) -> None:
        payload = self.payload(
            uuid.UUID("11111111-1111-4111-8111-111111111111"), count=2
        )
        obligation, result = self.prepare_and_begin(payload)
        reader = HomeTurnMoriMessageSourceReader(self.connection)
        sources = tuple(
            reader.resolve(
                HomeTurnSubmitMoriMessageSourceRef(uuid.UUID(message.id))
            )
            for message in result.snapshot.mori_messages
        )
        reconstructed = build_home_turn_submit_request_hash(
            client_turn_id=str(payload.client_turn_id),
            sources=sources,
        )

        self.assertEqual(reconstructed, production_hash(payload))
        self.assertEqual(reconstructed, obligation.request_hash)
        self.assertEqual(
            reconstructed,
            "ca45430ac164133f02bd7077274607ff78c0f6916b7935ef8e5bf42f09ee4591",
        )

    def test_no_home_turn_remains_unresolved(self) -> None:
        payload = self.payload(uuid.uuid4())
        obligation = self.repository.create_or_replay_obligation(
            epoch_fence=self.epoch.fence(),
            client_turn_id=payload.client_turn_id,
            request_hash=production_hash(payload),
            expected_mori_message_count=1,
        ).record

        result = self.repository.reconcile(obligation.id)

        self.assertEqual(
            result.classification,
            HomeReconciliationClassification.UNRESOLVED_NO_HOME_TURN,
        )

    def test_matching_multi_message_batch_is_accepted_in_canonical_order(self) -> None:
        obligation, result = self.prepare_and_begin(
            self.payload(uuid.uuid4(), count=2)
        )
        completed = TurnRepository(self.connection).complete(
            result.snapshot.turn.id,
            1,
            (
                ProviderMessage(
                    type="text",
                    content="Silas output is not Mori Evidence",
                    metadata={},
                ),
            ),
            now_ms=20,
        )

        reconciliation = self.repository.reconcile(obligation.id)

        self.assertEqual(
            reconciliation.classification,
            HomeReconciliationClassification.MATCHING_ACCEPTED_BATCH,
        )
        self.assertEqual(
            [source.reference.to_database() for source in reconciliation.batch.sources],
            [message.id for message in result.snapshot.mori_messages],
        )
        self.assertEqual(len(completed.snapshot.silas_messages), 1)
        self.assertNotIn(
            completed.snapshot.silas_messages[0].id,
            [source.reference.to_database() for source in reconciliation.batch.sources],
        )

    def test_semantic_batch_substitutions_fail_closed(self) -> None:
        mutations = (
            ("content = 'substituted'", ()),
            ("metadata_json = '{\"changed\":true}'", ()),
            ("client_id = 'substituted-client'", ()),
            ("group_id = 'substituted-group'", ()),
        )
        for index, (assignment, parameters) in enumerate(mutations):
            with self.subTest(assignment=assignment):
                path = Path(self.temporary_directory.name) / f"mutation-{index}.sqlite3"
                initialize_database(path)
                connection = connect_database(path)
                try:
                    subject = SubjectIdentityRepository(connection).resolve_silas()
                    repository = EvidenceAdmissionRepository(connection)
                    epoch = repository.create_or_replay_epoch(
                        authorization=AdmissionEpochAuthorization(
                            subject.id,
                            AdmissionSourceScope.HOME_TURN_SUBMIT_ACCEPTED_MORI_MESSAGE_V1,
                            CANONICAL_DEFAULT_HOME_SESSION_ID,
                            RuntimeConfigurationGenerationRef("generation"),
                        ),
                        admission_epoch_key=f"mutation-{index}",
                    )
                    payload = self.payload(uuid.uuid4())
                    obligation = repository.create_or_replay_obligation(
                        epoch_fence=epoch.fence(),
                        client_turn_id=payload.client_turn_id,
                        request_hash=production_hash(payload),
                        expected_mori_message_count=1,
                    ).record
                    turn = TurnRepository(connection).begin(
                        session_id=DEFAULT_SESSION_ID,
                        client_turn_id=str(payload.client_turn_id),
                        kind="submit",
                        request_hash=production_hash(payload),
                        mori_messages=self.inputs(payload),
                        regenerate_from_message_id=None,
                        expected_message_version=None,
                        now_ms=10,
                    )
                    connection.execute(
                        f"UPDATE messages SET {assignment} WHERE id = ?",
                        (*parameters, turn.snapshot.mori_messages[0].id),
                    )
                    self.assertEqual(
                        repository.reconcile(obligation.id).classification,
                        HomeReconciliationClassification.SOURCE_BATCH_CORRUPT,
                    )
                finally:
                    connection.close()

    def test_reply_substitution_fails_closed(self) -> None:
        payload = self.payload(uuid.uuid4())
        obligation, result = self.prepare_and_begin(payload)
        target = MessageRepository(self.connection).create(
            session_id=DEFAULT_SESSION_ID,
            role="mori",
            message_type="text",
            content="target",
            client_id="reply-target",
            created_at_ms=20,
        )
        self.connection.execute(
            "UPDATE messages SET reply_to_id = ? WHERE id = ?",
            (target.id, result.snapshot.mori_messages[0].id),
        )

        self.assertEqual(
            self.repository.reconcile(obligation.id).classification,
            HomeReconciliationClassification.SOURCE_BATCH_CORRUPT,
        )

    def test_message_reordering_and_count_preserving_substitution_fail_closed(self) -> None:
        obligation, result = self.prepare_and_begin(
            self.payload(uuid.uuid4(), count=2)
        )
        first, second = result.snapshot.mori_messages
        self.connection.execute(
            "UPDATE messages SET created_at_ms = ? WHERE id = ?",
            (second.created_at_ms + 1, first.id),
        )
        self.connection.execute(
            "UPDATE sessions SET last_message_at_ms = ? WHERE id = ?",
            (second.created_at_ms + 1, DEFAULT_SESSION_ID),
        )

        self.assertEqual(
            self.repository.reconcile(obligation.id).classification,
            HomeReconciliationClassification.SOURCE_BATCH_CORRUPT,
        )

    def test_missing_batch_and_provider_failure_have_distinct_meaning(self) -> None:
        payload = self.payload(uuid.uuid4())
        obligation, result = self.prepare_and_begin(payload)
        turn_id = result.snapshot.turn.id
        message_id = result.snapshot.mori_messages[0].id
        self.connection.execute(
            """
            UPDATE turns
            SET status = 'failed', error_code = 'PROVIDER_FAILED',
                failed_at_ms = 20, updated_at_ms = 20
            WHERE id = ?
            """,
            (turn_id,),
        )
        self.assertEqual(
            self.repository.reconcile(obligation.id).classification,
            HomeReconciliationClassification.MATCHING_ACCEPTED_BATCH,
        )

        self.connection.execute("DELETE FROM messages WHERE id = ?", (message_id,))
        self.assertEqual(
            self.repository.reconcile(obligation.id).classification,
            HomeReconciliationClassification.SOURCE_BATCH_MISSING,
        )

    def test_recalled_and_deleted_messages_reconstruct_original_request(self) -> None:
        for lifecycle in ("recalled", "deleted", "recalled_deleted"):
            with self.subTest(lifecycle=lifecycle):
                path = Path(self.temporary_directory.name) / f"lifecycle-{lifecycle}.sqlite3"
                initialize_database(path)
                connection = connect_database(path)
                try:
                    subject = SubjectIdentityRepository(connection).resolve_silas()
                    repository = EvidenceAdmissionRepository(connection)
                    epoch = repository.create_or_replay_epoch(
                        authorization=AdmissionEpochAuthorization(
                            subject.id,
                            AdmissionSourceScope.HOME_TURN_SUBMIT_ACCEPTED_MORI_MESSAGE_V1,
                            CANONICAL_DEFAULT_HOME_SESSION_ID,
                            RuntimeConfigurationGenerationRef("generation"),
                        ),
                        admission_epoch_key=f"lifecycle-{lifecycle}",
                    )
                    payload = self.payload(uuid.uuid4())
                    digest = production_hash(payload)
                    obligation = repository.create_or_replay_obligation(
                        epoch_fence=epoch.fence(),
                        client_turn_id=payload.client_turn_id,
                        request_hash=digest,
                        expected_mori_message_count=1,
                    ).record
                    turn = TurnRepository(connection).begin(
                        session_id=DEFAULT_SESSION_ID,
                        client_turn_id=str(payload.client_turn_id),
                        kind="submit",
                        request_hash=digest,
                        mori_messages=self.inputs(payload),
                        regenerate_from_message_id=None,
                        expected_message_version=None,
                        now_ms=10,
                    )
                    message = turn.snapshot.mori_messages[0]
                    if lifecycle == "deleted":
                        connection.execute(
                            """
                            UPDATE messages
                            SET deleted_at_ms = 12, delete_reason = 'cleanup'
                            WHERE id = ?
                            """,
                            (message.id,),
                        )
                    else:
                        connection.execute(
                            """
                            UPDATE messages
                            SET status = 'recalled', content = '消息已撤回',
                                original_content = ?, recalled_at_ms = 11,
                                deleted_at_ms = ?, delete_reason = ?
                            WHERE id = ?
                            """,
                            (
                                payload.mori_messages[0].content,
                                12 if lifecycle == "recalled_deleted" else None,
                                "cleanup" if lifecycle == "recalled_deleted" else None,
                                message.id,
                            ),
                        )
                    self.assertEqual(
                        repository.reconcile(obligation.id).classification,
                        HomeReconciliationClassification.MATCHING_ACCEPTED_BATCH,
                    )
                finally:
                    connection.close()

    def test_regenerate_turn_is_explicitly_excluded(self) -> None:
        source_payload = self.payload(uuid.uuid4())
        source_turn = TurnRepository(self.connection).begin(
            session_id=DEFAULT_SESSION_ID,
            client_turn_id=str(source_payload.client_turn_id),
            kind="submit",
            request_hash=production_hash(source_payload),
            mori_messages=self.inputs(source_payload),
            regenerate_from_message_id=None,
            expected_message_version=None,
            now_ms=10,
        )
        completed = TurnRepository(self.connection).complete(
            source_turn.snapshot.turn.id,
            1,
            (
                ProviderMessage(
                    type="text",
                    content="Silas reply",
                    metadata={},
                ),
            ),
            now_ms=20,
        )
        silas = completed.snapshot.silas_messages[0]
        client_turn_id = uuid.uuid4()
        digest = "a" * 64
        obligation = self.repository.create_or_replay_obligation(
            epoch_fence=self.epoch.fence(),
            client_turn_id=client_turn_id,
            request_hash=digest,
            expected_mori_message_count=1,
        ).record
        TurnRepository(self.connection).begin(
            session_id=DEFAULT_SESSION_ID,
            client_turn_id=str(client_turn_id),
            kind="regenerate",
            request_hash=digest,
            mori_messages=(),
            regenerate_from_message_id=silas.id,
            expected_message_version=silas.version,
            now_ms=30,
        )

        self.assertEqual(
            self.repository.reconcile(obligation.id).classification,
            HomeReconciliationClassification.WRONG_TURN_KIND,
        )

    def test_standalone_nudge_and_silas_messages_are_not_scanned_or_promoted(self) -> None:
        payload = self.payload(uuid.uuid4())
        obligation = self.repository.create_or_replay_obligation(
            epoch_fence=self.epoch.fence(),
            client_turn_id=payload.client_turn_id,
            request_hash=production_hash(payload),
            expected_mori_message_count=1,
        ).record
        for role, message_type, content in (
            ("mori", "nudge", "碰了碰"),
            ("mori", "text", "standalone message"),
            ("silas", "text", "standalone output"),
        ):
            MessageRepository(self.connection).create(
                session_id=DEFAULT_SESSION_ID,
                role=role,
                message_type=message_type,
                content=content,
                created_at_ms=None,
            )

        self.assertEqual(
            self.repository.reconcile(obligation.id).classification,
            HomeReconciliationClassification.UNRESOLVED_NO_HOME_TURN,
        )
        self.assertEqual(
            self.connection.execute("SELECT COUNT(*) FROM mind_raw_evidence").fetchone()[0],
            0,
        )


if __name__ == "__main__":
    unittest.main()
