from __future__ import annotations

import unittest
import uuid

from app.whole_mind.identity import SubjectId
from app.whole_mind.ingress import IngressId
from app.whole_mind.raw_evidence import RawEvidenceId, ValidityEventId


CANONICAL_UUID = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"


class RawEvidenceIdentityTests(unittest.TestCase):
    def test_raw_evidence_id_has_a_strict_runtime_database_boundary(self) -> None:
        with self.assertRaises(TypeError):
            RawEvidenceId(CANONICAL_UUID)  # type: ignore[arg-type]
        with self.assertRaises(ValueError):
            RawEvidenceId.from_database(CANONICAL_UUID.upper())

        evidence_id = RawEvidenceId.from_database(CANONICAL_UUID)
        self.assertEqual(evidence_id.to_database(), CANONICAL_UUID)
        self.assertIs(type(evidence_id), RawEvidenceId)

    def test_validity_event_id_has_a_strict_runtime_database_boundary(self) -> None:
        with self.assertRaises(TypeError):
            ValidityEventId(CANONICAL_UUID)  # type: ignore[arg-type]

        event_id = ValidityEventId.from_database(CANONICAL_UUID)
        self.assertEqual(event_id.to_database(), CANONICAL_UUID)
        self.assertIs(type(event_id), ValidityEventId)

    def test_evidence_id_does_not_alias_other_whole_mind_ids(self) -> None:
        raw_uuid = uuid.UUID(CANONICAL_UUID)
        evidence_id = RawEvidenceId(raw_uuid)
        event_id = ValidityEventId(raw_uuid)
        subject_id = SubjectId(raw_uuid)
        ingress_id = IngressId(raw_uuid)

        self.assertNotEqual(evidence_id, event_id)
        self.assertNotEqual(evidence_id, subject_id)
        self.assertNotEqual(evidence_id, ingress_id)

    def test_owner_issued_ids_are_uuid4_and_distinct(self) -> None:
        evidence_id = RawEvidenceId.new()
        event_id = ValidityEventId.new()

        self.assertEqual(evidence_id.value.version, 4)
        self.assertEqual(event_id.value.version, 4)
        self.assertNotEqual(evidence_id.to_database(), event_id.to_database())


if __name__ == "__main__":
    unittest.main()
