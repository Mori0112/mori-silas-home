from __future__ import annotations

import unittest
import uuid

from app.whole_mind.evidence_admission import (
    AdmissionEpochId,
    AdmissionObligationId,
    HomeSessionId,
    RuntimeConfigurationGenerationRef,
    fingerprint_admission_epoch_key,
)
from app.whole_mind.identity import SubjectId
from app.whole_mind.ingress import IngressId
from app.whole_mind.raw_evidence import RawEvidenceId


class EvidenceAdmissionIdentityTests(unittest.TestCase):
    def test_epoch_and_obligation_ids_have_distinct_runtime_boundaries(self) -> None:
        value = uuid.UUID("11111111-1111-4111-8111-111111111111")

        self.assertNotEqual(AdmissionEpochId(value), AdmissionObligationId(value))
        self.assertNotEqual(AdmissionEpochId(value), RawEvidenceId(value))
        self.assertNotEqual(AdmissionEpochId(value), IngressId(value))
        self.assertNotEqual(AdmissionEpochId(value), SubjectId(value))
        with self.assertRaises(TypeError):
            AdmissionEpochId(str(value))  # type: ignore[arg-type]
        with self.assertRaises(TypeError):
            AdmissionObligationId(str(value))  # type: ignore[arg-type]

    def test_database_identity_decoding_requires_canonical_uuid_text(self) -> None:
        canonical = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"

        self.assertEqual(
            AdmissionEpochId.from_database(canonical).to_database(), canonical
        )
        self.assertEqual(
            AdmissionObligationId.from_database(canonical).to_database(), canonical
        )
        with self.assertRaises(ValueError):
            AdmissionEpochId.from_database(canonical.upper())
        with self.assertRaises(TypeError):
            AdmissionObligationId.from_database(uuid.UUID(canonical))

    def test_home_session_id_is_not_subject_id(self) -> None:
        value = uuid.UUID("1ae8d3af-f948-5171-b094-e5b3aa06cede")

        self.assertNotEqual(HomeSessionId(value), SubjectId(value))

    def test_epoch_key_fingerprint_is_exact_and_versioned(self) -> None:
        first = fingerprint_admission_epoch_key("release-2026.09.14:episode-1")
        replay = fingerprint_admission_epoch_key("release-2026.09.14:episode-1")
        changed = fingerprint_admission_epoch_key("release-2026.09.14:episode-2")

        self.assertEqual(first, replay)
        self.assertNotEqual(first, changed)
        self.assertEqual(len(first.value), 64)

    def test_epoch_key_rejects_normalization_and_bounds_violations(self) -> None:
        for invalid in ("", " leading", "trailing ", "slash/key", "épisode"):
            with self.subTest(invalid=invalid):
                with self.assertRaises((UnicodeEncodeError, ValueError)):
                    fingerprint_admission_epoch_key(invalid)
        with self.assertRaises(ValueError):
            fingerprint_admission_epoch_key("a" * 129)

    def test_runtime_generation_is_an_opaque_bounded_exact_token(self) -> None:
        current_f1_2 = RuntimeConfigurationGenerationRef("wmcfg-v1:" + "a" * 64)
        unrelated_format = RuntimeConfigurationGenerationRef("future-generation/2")

        self.assertEqual(current_f1_2.to_database(), "wmcfg-v1:" + "a" * 64)
        self.assertEqual(unrelated_format.to_database(), "future-generation/2")
        self.assertNotEqual(current_f1_2, unrelated_format)
        with self.assertRaises(ValueError):
            RuntimeConfigurationGenerationRef("")
        with self.assertRaises(ValueError):
            RuntimeConfigurationGenerationRef("x" * 257)


if __name__ == "__main__":
    unittest.main()
