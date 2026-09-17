from __future__ import annotations

import tempfile
import unittest
import subprocess
import shutil
from pathlib import Path
from unittest.mock import patch

from app.recovery.age_tool import (
    AgeToolError,
    decrypt_with_age,
    encrypt_with_age,
    validate_public_recipients,
    verify_age_tool_installation,
)
from app.recovery.contracts import RecoveryContractError
from recovery_test_support import configured_age_tools, generate_pq_identity


class RecoveryAgeTests(unittest.TestCase):
    def test_identity_and_classic_recipient_are_rejected_from_backup_api(self) -> None:
        invalid = (
            "AGE-SECRET-KEY-PQ-1XXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXX",
            "age1ql3z7hjy54pw3hyww5ayyfg7zqgvc7w3j2elw8zmrj2kg5sfn9aqmcac8p",
            "-i identity.txt",
            "",
        )
        for value in invalid:
            with self.subTest(value=value):
                with self.assertRaises(RecoveryContractError):
                    validate_public_recipients((value,))

    def test_real_pinned_age_pq_round_trip_and_wrong_identity_failure(self) -> None:
        tools = configured_age_tools()
        if tools is None:
            self.skipTest("HOME_RECOVERY_AGE_DIR does not name the pinned age tools.")
        age_tool = tools.verified
        keygen = tools.keygen
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            identity = root / "identity.txt"
            wrong_identity = root / "wrong-identity.txt"
            recipient = generate_pq_identity(keygen, identity)
            generate_pq_identity(keygen, wrong_identity)
            self.assertEqual(validate_public_recipients((recipient,)), (recipient,))
            plaintext = root / "plain"
            ciphertext = root / "cipher.age"
            restored = root / "restored"
            plaintext.write_bytes(b"authenticated recovery material")
            encrypt_with_age(
                age_tool=age_tool,
                recipients=(recipient,),
                plaintext_path=plaintext,
                ciphertext_path=ciphertext,
            )
            decrypt_with_age(
                age_tool=age_tool,
                identity_path=identity,
                ciphertext_path=ciphertext,
                plaintext_path=restored,
                maximum_plaintext_bytes=1024,
            )
            self.assertEqual(restored.read_bytes(), plaintext.read_bytes())
            with self.assertRaises(AgeToolError):
                decrypt_with_age(
                    age_tool=age_tool,
                    identity_path=wrong_identity,
                    ciphertext_path=ciphertext,
                    plaintext_path=root / "wrong-output",
                    maximum_plaintext_bytes=1024,
                )

    def test_real_decryption_stops_and_removes_output_at_plaintext_bound(self) -> None:
        tools = configured_age_tools()
        if tools is None:
            self.skipTest("HOME_RECOVERY_AGE_DIR does not name verified age evidence.")
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            identity = root / "identity.txt"
            recipient = generate_pq_identity(tools.keygen, identity)
            plaintext = root / "plain"
            ciphertext = root / "cipher"
            restored = root / "restored"
            plaintext.write_bytes(b"0123456789")
            encrypt_with_age(
                age_tool=tools.verified,
                recipients=(recipient,),
                plaintext_path=plaintext,
                ciphertext_path=ciphertext,
            )
            with self.assertRaisesRegex(AgeToolError, "exceeds its size bound"):
                decrypt_with_age(
                    age_tool=tools.verified,
                    identity_path=identity,
                    ciphertext_path=ciphertext,
                    plaintext_path=restored,
                    maximum_plaintext_bytes=9,
                )
            self.assertFalse(restored.exists())

    def test_tool_verification_rejects_wrong_platform_proof_version_and_runtime_bytes(self) -> None:
        tools = configured_age_tools()
        if tools is None:
            self.skipTest("HOME_RECOVERY_AGE_DIR does not name verified age evidence.")
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            bad_artifact = root / tools.archive.name
            bad_artifact.write_bytes(b"wrong")
            with self.assertRaises(AgeToolError):
                verify_age_tool_installation(
                    lock_path=tools.lock,
                    platform=tools.platform,
                    artifact_path=bad_artifact,
                    proof_path=tools.proof,
                    age_binary=tools.verified.binary_path,
                )
            bad_proof = root / tools.proof.name
            bad_proof.write_bytes(b"wrong")
            with self.assertRaises(AgeToolError):
                verify_age_tool_installation(
                    lock_path=tools.lock,
                    platform=tools.platform,
                    artifact_path=tools.archive,
                    proof_path=bad_proof,
                    age_binary=tools.verified.binary_path,
                )
            with self.assertRaises(AgeToolError):
                verify_age_tool_installation(
                    lock_path=tools.lock,
                    platform="linux-arm64",
                    artifact_path=tools.archive,
                    proof_path=tools.proof,
                    age_binary=tools.verified.binary_path,
                )
            with patch(
                "app.recovery.age_tool._run",
                return_value=subprocess.CompletedProcess((), 0, "v0.0.0\n", ""),
            ):
                with self.assertRaises(AgeToolError):
                    verify_age_tool_installation(
                        lock_path=tools.lock,
                        platform=tools.platform,
                        artifact_path=tools.archive,
                        proof_path=tools.proof,
                        age_binary=tools.verified.binary_path,
                    )

            copied_binary = root / tools.verified.binary_path.name
            shutil.copy2(tools.verified.binary_path, copied_binary)
            copied = verify_age_tool_installation(
                lock_path=tools.lock,
                platform=tools.platform,
                artifact_path=tools.archive,
                proof_path=tools.proof,
                age_binary=copied_binary,
            )
            copied_binary.write_bytes(copied_binary.read_bytes() + b"tampered")
            plaintext = root / "plain"
            plaintext.write_bytes(b"data")
            with self.assertRaises(AgeToolError):
                encrypt_with_age(
                    age_tool=copied,
                    recipients=(generate_pq_identity(tools.keygen, root / "identity"),),
                    plaintext_path=plaintext,
                    ciphertext_path=root / "cipher",
                )

    def test_unverified_executable_path_is_not_accepted_as_tool_evidence(self) -> None:
        tools = configured_age_tools()
        if tools is None:
            self.skipTest("HOME_RECOVERY_AGE_DIR does not name verified age evidence.")
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            plaintext = root / "plain"
            plaintext.write_bytes(b"data")
            recipient = generate_pq_identity(tools.keygen, root / "identity")
            with self.assertRaises(TypeError):
                encrypt_with_age(
                    age_tool=tools.verified.binary_path,  # type: ignore[arg-type]
                    recipients=(recipient,),
                    plaintext_path=plaintext,
                    ciphertext_path=root / "cipher",
                )


if __name__ == "__main__":
    unittest.main()
