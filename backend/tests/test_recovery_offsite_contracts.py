from __future__ import annotations

import base64
import json
import unittest
from collections.abc import Callable

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from app.recovery.contracts import canonical_json_bytes
from app.recovery.offsite_contracts import (
    MAX_CANONICAL_RECORD_BYTES,
    MAX_SIGNED_COMMIT_BYTES,
    OFFSITE_PREFIX,
    OffsiteCommitRecord,
    OffsiteContractError,
    OffsiteObjectVersion,
    SignedOffsiteCommit,
)
from app.recovery.offsite_crypto import (
    OffsiteSignatureError,
    TrustedEd25519PublicKey,
    VerifiedSignedOffsiteCommit,
    _sign_for_checked_producer,
    public_key_fingerprint,
    verify_signed_commit,
)
from app.recovery import offsite_crypto


BACKUP_ID = "123e4567-e89b-42d3-a456-426614174000"
EXPECTED_RECORD_DIGEST = "8fe1b85ac53bd9f8aa90acebcfe91b4d16634cd3b4a63b117d9a63954f1ef426"
EXPECTED_SIGNATURE_B64 = (
    "rk3Vuc6+v2Vgv98WLOgxI6mJNj4XrYLsrsrRy14miQws5LlOO5ekMSjySoVjiiZv"
    "Yo4xbcYSGfjFCrs4QZFxCQ=="
)


def _private_key() -> Ed25519PrivateKey:
    return Ed25519PrivateKey.from_private_bytes(bytes(range(32)))


def _trusted_key(private_key: Ed25519PrivateKey | None = None) -> TrustedEd25519PublicKey:
    key = private_key or _private_key()
    raw = key.public_key().public_bytes(
        serialization.Encoding.Raw, serialization.PublicFormat.Raw
    )
    return TrustedEd25519PublicKey.from_raw_bytes(raw)


def _record(private_key: Ed25519PrivateKey | None = None) -> OffsiteCommitRecord:
    trusted = _trusted_key(private_key)
    root = f"{OFFSITE_PREFIX}{BACKUP_ID}/"
    return OffsiteCommitRecord(
        backup_id=BACKUP_ID,
        backup_created_at_ms=1_700_000_000_123,
        repository_revision="1" * 40,
        publisher_repository_revision="2" * 40,
        account_id="account-1",
        bucket_id="bucket-1",
        bucket_name="home-recovery",
        commit_object_name=f"{root}commit",
        artifact=OffsiteObjectVersion(
            object_name=f"{root}artifact",
            file_id="4_zartifact",
            size_bytes=123_456,
            sha256="a" * 64,
        ),
        receipt=OffsiteObjectVersion(
            object_name=f"{root}receipt",
            file_id="4_zreceipt",
            size_bytes=456,
            sha256="b" * 64,
        ),
        signer_key_fingerprint=trusted.fingerprint,
    )


def _signed() -> tuple[SignedOffsiteCommit, TrustedEd25519PublicKey]:
    private_key = _private_key()
    return (
        _sign_for_checked_producer(_record(private_key), private_key=private_key),
        _trusted_key(private_key),
    )


def _changed_envelope(
    commit: SignedOffsiteCommit, change: Callable[[dict[str, object]], None]
) -> bytes:
    value = commit.as_value()
    change(value)
    return canonical_json_bytes(value)


class OffsiteWireContractTests(unittest.TestCase):
    def test_fixed_canonical_record_and_envelope_vectors(self) -> None:
        commit, _ = _signed()
        expected_record = (
            b'{"account_id":"account-1","artifact":{"file_id":"4_zartifact",'
            b'"object_name":"home-recovery-b2-v1/123e4567-e89b-42d3-a456-426614174000/artifact",'
            b'"sha256":"' + b"a" * 64 + b'","size_bytes":123456},'
            b'"backup_created_at_ms":1700000000123,"backup_id":"123e4567-e89b-42d3-a456-426614174000",'
            b'"bucket_id":"bucket-1","bucket_name":"home-recovery",'
            b'"commit_object_name":"home-recovery-b2-v1/123e4567-e89b-42d3-a456-426614174000/commit",'
            b'"contract_version":"home-offsite-commit-record-v1","prefix":"home-recovery-b2-v1/",'
            b'"provider":"backblaze-b2-native","publisher_repository_revision":"' + b"2" * 40
            + b'","realm":"production","receipt":{"file_id":"4_zreceipt",'
            b'"object_name":"home-recovery-b2-v1/123e4567-e89b-42d3-a456-426614174000/receipt",'
            b'"sha256":"' + b"b" * 64 + b'","size_bytes":456},'
            b'"receipt_contract_version":"mori-silas-home-recovery-receipt-v1",'
            b'"repository_revision":"' + b"1" * 40 + b'",'
            b'"retention_policy":"home-b2-governance-30d-v1",'
            b'"signature_scheme":"ed25519-rfc8032-v1",'
            b'"signer_key_fingerprint":"sha256:56475aa75463474c0285df5dbf2bcab73da651358839e9b77481b2eab107708c"}'
        )
        self.assertEqual(commit.record.to_bytes(), expected_record)
        self.assertEqual(commit.record.record_digest, EXPECTED_RECORD_DIGEST)
        self.assertEqual(commit.signature_b64, EXPECTED_SIGNATURE_B64)
        expected_envelope = canonical_json_bytes(
            {
                "envelope_contract_version": "home-offsite-signed-commit-v1",
                "record": json.loads(expected_record),
                "signature_b64": EXPECTED_SIGNATURE_B64,
            }
        )
        self.assertEqual(commit.to_bytes(), expected_envelope)
        self.assertNotIn(b"\n", commit.to_bytes())

    def test_round_trip_and_generated_ed25519_verification(self) -> None:
        commit, trusted = _signed()
        self.assertEqual(SignedOffsiteCommit.parse(commit.to_bytes()), commit)
        self.assertEqual(OffsiteCommitRecord.parse(commit.record.to_bytes()), commit.record)
        verified = verify_signed_commit(commit.to_bytes(), trusted_public_key=trusted)
        self.assertEqual(verified.commit, commit)
        self.assertEqual(verified.record_digest, EXPECTED_RECORD_DIGEST)
        self.assertEqual(verified.trusted_signer_fingerprint, trusted.fingerprint)

    def test_wrong_trusted_key_and_signature_mutation_fail_closed(self) -> None:
        commit, _ = _signed()
        wrong = _trusted_key(Ed25519PrivateKey.generate())
        with self.assertRaises(OffsiteSignatureError):
            verify_signed_commit(commit.to_bytes(), trusted_public_key=wrong)
        changed_signature = bytearray(commit.signature)
        changed_signature[0] ^= 1
        changed = SignedOffsiteCommit(
            record=commit.record,
            signature_b64=base64.b64encode(changed_signature).decode("ascii"),
        )
        with self.assertRaises(OffsiteSignatureError):
            verify_signed_commit(changed.to_bytes(), trusted_public_key=_trusted_key())

    def test_trusted_key_fingerprint_cannot_be_caller_forged(self) -> None:
        trusted = _trusted_key()
        with self.assertRaises(OffsiteSignatureError):
            TrustedEd25519PublicKey(trusted.raw_public_key, "sha256:" + "f" * 64)
        with self.assertRaises(TypeError):
            VerifiedSignedOffsiteCommit()  # type: ignore[call-arg]

    def test_every_signed_security_field_is_covered(self) -> None:
        commit, trusted = _signed()
        other_backup = "223e4567-e89b-42d3-a456-426614174000"

        def change_backup(record: dict[str, object]) -> None:
            record["backup_id"] = other_backup
            root = f"{OFFSITE_PREFIX}{other_backup}/"
            record["commit_object_name"] = f"{root}commit"
            for name in ("artifact", "receipt"):
                nested = record[name]
                assert isinstance(nested, dict)
                nested["object_name"] = f"{root}{name}"

        mutations = {
            "contract_version": lambda r: r.__setitem__("contract_version", "home-offsite-commit-record-v2"),
            "backup_id": change_backup,
            "backup_created_at_ms": lambda r: r.__setitem__("backup_created_at_ms", 1_700_000_000_124),
            "repository_revision": lambda r: r.__setitem__("repository_revision", "3" * 40),
            "publisher_repository_revision": lambda r: r.__setitem__("publisher_repository_revision", "4" * 40),
            "receipt_contract_version": lambda r: r.__setitem__("receipt_contract_version", "receipt-v2"),
            "provider": lambda r: r.__setitem__("provider", "other-provider"),
            "realm": lambda r: r.__setitem__("realm", "other"),
            "account_id": lambda r: r.__setitem__("account_id", "account-2"),
            "bucket_id": lambda r: r.__setitem__("bucket_id", "bucket-2"),
            "bucket_name": lambda r: r.__setitem__("bucket_name", "other-bucket"),
            "prefix": lambda r: r.__setitem__("prefix", "other/"),
            "commit_object_name": lambda r: r.__setitem__("commit_object_name", "home-recovery-b2-v1/" + BACKUP_ID + "/artifact"),
            "artifact_object_name": lambda r: r["artifact"].__setitem__("object_name", "home-recovery-b2-v1/" + BACKUP_ID + "/receipt"),  # type: ignore[union-attr]
            "artifact_file_id": lambda r: r["artifact"].__setitem__("file_id", "4_zother"),  # type: ignore[union-attr]
            "artifact_size": lambda r: r["artifact"].__setitem__("size_bytes", 123_457),  # type: ignore[union-attr]
            "artifact_hash": lambda r: r["artifact"].__setitem__("sha256", "c" * 64),  # type: ignore[union-attr]
            "receipt_object_name": lambda r: r["receipt"].__setitem__("object_name", "home-recovery-b2-v1/" + BACKUP_ID + "/artifact"),  # type: ignore[union-attr]
            "receipt_file_id": lambda r: r["receipt"].__setitem__("file_id", "4_zother"),  # type: ignore[union-attr]
            "receipt_size": lambda r: r["receipt"].__setitem__("size_bytes", 457),  # type: ignore[union-attr]
            "receipt_hash": lambda r: r["receipt"].__setitem__("sha256", "d" * 64),  # type: ignore[union-attr]
            "retention": lambda r: r.__setitem__("retention_policy", "other-policy"),
            "scheme": lambda r: r.__setitem__("signature_scheme", "other-scheme"),
            "fingerprint": lambda r: r.__setitem__("signer_key_fingerprint", "sha256:" + "f" * 64),
        }
        for name, mutate_record in mutations.items():
            with self.subTest(field=name):
                def mutate_envelope(value: dict[str, object]) -> None:
                    record = value["record"]
                    assert isinstance(record, dict)
                    mutate_record(record)

                with self.assertRaises((OffsiteContractError, OffsiteSignatureError)):
                    verify_signed_commit(
                        _changed_envelope(commit, mutate_envelope),
                        trusted_public_key=trusted,
                    )

    def test_duplicate_unknown_missing_and_noncanonical_json_are_rejected(self) -> None:
        commit, _ = _signed()
        raw = commit.to_bytes()
        duplicate = raw.replace(
            b'{"envelope_contract_version":',
            b'{"signature_b64":"' + EXPECTED_SIGNATURE_B64.encode("ascii") + b'","envelope_contract_version":',
            1,
        )
        with self.assertRaises(OffsiteContractError):
            SignedOffsiteCommit.parse(duplicate)
        for change in (
            lambda value: value.__setitem__("unknown", 1),
            lambda value: value.pop("signature_b64"),
        ):
            value = commit.as_value()
            change(value)
            with self.assertRaises(OffsiteContractError):
                SignedOffsiteCommit.parse(canonical_json_bytes(value))
        with self.assertRaises(OffsiteContractError):
            SignedOffsiteCommit.parse(json.dumps(commit.as_value()).encode("utf-8"))
        with self.assertRaises(OffsiteContractError):
            SignedOffsiteCommit.parse(b"\xef\xbb\xbf" + raw)
        with self.assertRaises(OffsiteContractError):
            SignedOffsiteCommit.parse(raw + b"\n")

    def test_nonfinite_float_and_bool_integer_positions_are_rejected(self) -> None:
        commit, _ = _signed()
        base = commit.to_bytes()
        needle = b'"backup_created_at_ms":1700000000123'
        for replacement in (b'"backup_created_at_ms":NaN', b'"backup_created_at_ms":Infinity', b'"backup_created_at_ms":1.0', b'"backup_created_at_ms":true'):
            with self.subTest(replacement=replacement):
                with self.assertRaises(OffsiteContractError):
                    SignedOffsiteCommit.parse(base.replace(needle, replacement))
        value = commit.record.as_value()
        value["artifact"]["size_bytes"] = False  # type: ignore[index]
        with self.assertRaises(OffsiteContractError):
            OffsiteCommitRecord.parse(canonical_json_bytes(value))

    def test_bad_uuid_revisions_hashes_and_provider_identifiers_are_rejected(self) -> None:
        commit, _ = _signed()
        cases = (
            ("uuid", lambda r: r.__setitem__("backup_id", BACKUP_ID.upper())),
            ("revision-short", lambda r: r.__setitem__("repository_revision", "1" * 39)),
            ("revision-uppercase", lambda r: r.__setitem__("publisher_repository_revision", "A" * 40)),
            ("sha-uppercase", lambda r: r["artifact"].__setitem__("sha256", "A" * 64)),  # type: ignore[union-attr]
            ("control", lambda r: r.__setitem__("account_id", "bad\naccount")),
            ("unicode", lambda r: r.__setitem__("bucket_id", "桶")),
            ("oversize", lambda r: r.__setitem__("bucket_name", "x" * 257)),
            ("bad-object", lambda r: r["receipt"].__setitem__("object_name", "latest")),  # type: ignore[union-attr]
        )
        for name, mutate in cases:
            with self.subTest(case=name):
                value = commit.record.as_value()
                mutate(value)
                with self.assertRaises(OffsiteContractError):
                    OffsiteCommitRecord.parse(canonical_json_bytes(value))

    def test_signature_base64_length_scheme_and_version_downgrade_are_rejected(self) -> None:
        commit, _ = _signed()
        values = []
        unpadded = commit.as_value()
        unpadded["signature_b64"] = commit.signature_b64.rstrip("=")
        values.append(unpadded)
        short = commit.as_value()
        short["signature_b64"] = base64.b64encode(b"x" * 63).decode("ascii")
        values.append(short)
        envelope_version = commit.as_value()
        envelope_version["envelope_contract_version"] = "home-offsite-signed-commit-v0"
        values.append(envelope_version)
        scheme = commit.as_value()
        scheme["record"]["signature_scheme"] = "ed25519-v0"  # type: ignore[index]
        values.append(scheme)
        for value in values:
            with self.assertRaises(OffsiteContractError):
                SignedOffsiteCommit.parse(canonical_json_bytes(value))

    def test_record_envelope_and_depth_bounds_are_enforced_before_semantics(self) -> None:
        oversized_record = b'{"x":"' + b"a" * MAX_CANONICAL_RECORD_BYTES + b'"}'
        with self.assertRaises(OffsiteContractError):
            OffsiteCommitRecord.parse(oversized_record)
        oversized_envelope = b'{"x":"' + b"a" * MAX_SIGNED_COMMIT_BYTES + b'"}'
        with self.assertRaises(OffsiteContractError):
            SignedOffsiteCommit.parse(oversized_envelope)
        deep = canonical_json_bytes({"a": {"b": {"c": {"d": 1}}}})
        with self.assertRaisesRegex(OffsiteContractError, "deeply nested"):
            OffsiteCommitRecord.parse(deep)
        with self.assertRaises(OffsiteContractError):
            SignedOffsiteCommit.parse(b'{"x":"\\ud800"}')

    def test_internal_signer_rejects_fingerprint_substitution(self) -> None:
        self.assertNotIn("_sign_for_checked_producer", offsite_crypto.__all__)
        key = _private_key()
        value = _record(key).as_value()
        value["signer_key_fingerprint"] = "sha256:" + "f" * 64
        substituted = OffsiteCommitRecord.from_value(value)
        with self.assertRaises(OffsiteSignatureError):
            _sign_for_checked_producer(substituted, private_key=key)


if __name__ == "__main__":
    unittest.main()
