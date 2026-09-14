from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from app.db.connection import connect_database
from app.db.message_authority import MoriMessageInput, TurnRepository
from app.db.migrator import initialize_database
from app.db.repositories import DEFAULT_SESSION_ID, MessageRepository
from app.whole_mind.home_evidence_source import (
    HomeEvidenceSourceInvariantError,
    HomeMessageFingerprintMaterial,
    HomeTurnMoriMessageSourceReader,
    build_home_turn_submit_mori_message_fingerprint,
)
from app.whole_mind.raw_evidence import (
    HOME_MESSAGE_FINGERPRINT_CONTRACT_VERSION,
    HomeTurnSubmitMoriMessageSourceRef,
    SourceLifecycle,
)


class RawEvidenceFingerprintContractTests(unittest.TestCase):
    def test_exact_fingerprint_contract_is_deterministic(self) -> None:
        material = HomeMessageFingerprintMaterial(
            message_id="11111111-1111-4111-8111-111111111111",
            session_id="22222222-2222-4222-8222-222222222222",
            turn_id="33333333-3333-4333-8333-333333333333",
            turn_request_hash="a" * 64,
            client_id="mori-client-1",
            role="mori",
            message_type="text",
            accepted_content="黑巧 🍫",
            reply_to_id=None,
            group_id="group-1",
            metadata={"nested": {"b": 2, "a": True}},
            created_at_ms=1234,
        )

        self.assertEqual(
            HOME_MESSAGE_FINGERPRINT_CONTRACT_VERSION,
            "home-turn-submit-mori-message-fingerprint-v1",
        )
        self.assertEqual(
            build_home_turn_submit_mori_message_fingerprint(material),
            "0ff51365b6b6980d8026b0ba15a236db623090badfed921442b254cd1ba3613f",
        )


class HomeEvidenceSourceReaderTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary_directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary_directory.cleanup)
        self.database_path = Path(self.temporary_directory.name) / "home.sqlite3"
        initialize_database(self.database_path)
        self.connection = connect_database(self.database_path)
        self.addCleanup(self.connection.close)
        self.message = self._begin_message()
        self.reference = HomeTurnSubmitMoriMessageSourceRef.from_database(
            self.message.id
        )
        self.reader = HomeTurnMoriMessageSourceReader(self.connection)

    def _begin_message(self):
        result = TurnRepository(self.connection).begin(
            session_id=DEFAULT_SESSION_ID,
            client_turn_id="aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa",
            kind="submit",
            request_hash="b" * 64,
            mori_messages=(
                MoriMessageInput(
                    client_id="mori-client-1",
                    type="text",
                    content="Mori 喜欢黑巧。",
                    reply_to_id=None,
                    group_id="group-1",
                    metadata={"z": 1, "nested": {"answer": True}},
                ),
            ),
            regenerate_from_message_id=None,
            expected_message_version=None,
            now_ms=100,
        )
        return result.snapshot.mori_messages[0]

    def test_favorite_and_mutable_version_do_not_change_fingerprint(self) -> None:
        before = self.reader.resolve(self.reference)

        MessageRepository(self.connection).set_favorite_for_session(
            DEFAULT_SESSION_ID,
            self.message.id,
            is_favorite=True,
            expected_version=self.message.version,
            updated_at_ms=200,
        )
        after = self.reader.resolve(self.reference)

        self.assertEqual(after.fingerprint, before.fingerprint)
        self.assertEqual(after.lifecycle, SourceLifecycle.CURRENT)

    def test_recall_reconstructs_the_original_accepted_fingerprint(self) -> None:
        before = self.reader.resolve(self.reference)

        MessageRepository(self.connection).recall_for_session(
            DEFAULT_SESSION_ID,
            self.message.id,
            expected_version=self.message.version,
            recalled_at_ms=200,
        )
        after = self.reader.resolve(self.reference)

        self.assertEqual(after.fingerprint, before.fingerprint)
        self.assertEqual(after.material.accepted_content, "Mori 喜欢黑巧。")
        self.assertEqual(after.lifecycle, SourceLifecycle.RECALLED)

    def test_soft_delete_preserves_the_accepted_fingerprint(self) -> None:
        before = self.reader.resolve(self.reference)

        MessageRepository(self.connection).soft_delete_for_session(
            DEFAULT_SESSION_ID,
            self.message.id,
            reason="user",
            deleted_at_ms=200,
        )
        after = self.reader.resolve(self.reference)

        self.assertEqual(after.fingerprint, before.fingerprint)
        self.assertEqual(after.material.accepted_content, "Mori 喜欢黑巧。")
        self.assertEqual(after.lifecycle, SourceLifecycle.SOFT_DELETED)

    def test_recalled_then_deleted_uses_original_content(self) -> None:
        before = self.reader.resolve(self.reference)
        repository = MessageRepository(self.connection)
        recalled, _ = repository.recall_for_session(
            DEFAULT_SESSION_ID,
            self.message.id,
            expected_version=self.message.version,
            recalled_at_ms=200,
        )
        repository.soft_delete_for_session(
            DEFAULT_SESSION_ID,
            self.message.id,
            reason="user",
            deleted_at_ms=300,
        )

        after = self.reader.resolve(self.reference)
        self.assertEqual(after.fingerprint, before.fingerprint)
        self.assertEqual(after.lifecycle, SourceLifecycle.SOFT_DELETED)
        self.assertEqual(recalled.original_content, "Mori 喜欢黑巧。")

    def test_semantic_source_mutation_changes_fingerprint(self) -> None:
        before = self.reader.resolve(self.reference)
        self.connection.execute(
            "UPDATE messages SET content = 'silently changed' WHERE id = ?",
            (self.message.id,),
        )

        after = self.reader.resolve(self.reference)
        self.assertNotEqual(after.fingerprint, before.fingerprint)

    def test_malformed_stored_metadata_fails_closed(self) -> None:
        self.connection.execute(
            "UPDATE messages SET metadata_json = '{bad' WHERE id = ?",
            (self.message.id,),
        )

        with self.assertRaises(HomeEvidenceSourceInvariantError):
            self.reader.resolve(self.reference)

    def test_metadata_over_16_kib_fails_closed(self) -> None:
        oversized = json.dumps(
            {"payload": "x" * 16_384},
            separators=(",", ":"),
        )
        self.connection.execute(
            "UPDATE messages SET metadata_json = ? WHERE id = ?",
            (oversized, self.message.id),
        )

        with self.assertRaises(HomeEvidenceSourceInvariantError):
            self.reader.resolve(self.reference)

    def test_metadata_deeper_than_eight_containers_fails_closed(self) -> None:
        value: object = "leaf"
        for _ in range(9):
            value = {"next": value}
        self.connection.execute(
            "UPDATE messages SET metadata_json = ? WHERE id = ?",
            (json.dumps(value), self.message.id),
        )

        with self.assertRaises(HomeEvidenceSourceInvariantError):
            self.reader.resolve(self.reference)

    def test_non_finite_metadata_fails_closed(self) -> None:
        self.connection.execute(
            "UPDATE messages SET metadata_json = '{\"value\":NaN}' WHERE id = ?",
            (self.message.id,),
        )

        with self.assertRaises(HomeEvidenceSourceInvariantError):
            self.reader.resolve(self.reference)


if __name__ == "__main__":
    unittest.main()
