from __future__ import annotations

import base64
import hashlib
from dataclasses import dataclass

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import (
    Ed25519PrivateKey,
    Ed25519PublicKey,
)

from .offsite_contracts import (
    OffsiteCommitRecord,
    SignedOffsiteCommit,
    canonical_signing_payload,
)


__all__ = [
    "OffsiteSignatureError",
    "TrustedEd25519PublicKey",
    "VerifiedSignedOffsiteCommit",
    "public_key_fingerprint",
    "verify_signed_commit",
]


class OffsiteSignatureError(ValueError):
    """Raised when a D-1B signed commit is not trusted or does not verify."""


_VERIFIED_RESULT_TOKEN = object()


def public_key_fingerprint(raw_public_key: bytes) -> str:
    if type(raw_public_key) is not bytes or len(raw_public_key) != 32:
        raise OffsiteSignatureError("Trusted Ed25519 public key must be 32 raw bytes.")
    try:
        Ed25519PublicKey.from_public_bytes(raw_public_key)
    except ValueError as error:
        raise OffsiteSignatureError("Trusted Ed25519 public key is invalid.") from error
    return f"sha256:{hashlib.sha256(raw_public_key).hexdigest()}"


@dataclass(frozen=True, slots=True)
class TrustedEd25519PublicKey:
    """Independently configured trust material; never sourced from the commit."""

    raw_public_key: bytes
    fingerprint: str

    def __post_init__(self) -> None:
        if self.fingerprint != public_key_fingerprint(self.raw_public_key):
            raise OffsiteSignatureError("Trusted key fingerprint is not derived from its bytes.")

    @classmethod
    def from_raw_bytes(cls, raw_public_key: bytes) -> TrustedEd25519PublicKey:
        if type(raw_public_key) is not bytes:
            raise OffsiteSignatureError("Trusted Ed25519 public key must be raw bytes.")
        fingerprint = public_key_fingerprint(raw_public_key)
        return cls(bytes(raw_public_key), fingerprint)

    def verifier(self) -> Ed25519PublicKey:
        return Ed25519PublicKey.from_public_bytes(self.raw_public_key)


@dataclass(frozen=True, slots=True, init=False)
class VerifiedSignedOffsiteCommit:
    commit: SignedOffsiteCommit
    trusted_signer_fingerprint: str
    record_digest: str

    def __init__(
        self,
        *,
        _token: object,
        commit: SignedOffsiteCommit,
        trusted_signer_fingerprint: str,
    ) -> None:
        if _token is not _VERIFIED_RESULT_TOKEN:
            raise TypeError("Verified signed commits can only result from verification.")
        object.__setattr__(self, "commit", commit)
        object.__setattr__(
            self, "trusted_signer_fingerprint", trusted_signer_fingerprint
        )
        object.__setattr__(self, "record_digest", commit.record.record_digest)

    @classmethod
    def _from_verification(
        cls,
        commit: SignedOffsiteCommit,
        trusted_signer_fingerprint: str,
    ) -> VerifiedSignedOffsiteCommit:
        return cls(
            _token=_VERIFIED_RESULT_TOKEN,
            commit=commit,
            trusted_signer_fingerprint=trusted_signer_fingerprint,
        )


def verify_signed_commit(
    raw: bytes, *, trusted_public_key: TrustedEd25519PublicKey
) -> VerifiedSignedOffsiteCommit:
    if type(trusted_public_key) is not TrustedEd25519PublicKey:
        raise OffsiteSignatureError("A configured trusted public key is required.")
    commit = SignedOffsiteCommit.parse(raw)
    if commit.record.signer_key_fingerprint != trusted_public_key.fingerprint:
        raise OffsiteSignatureError("Signed commit does not name the trusted signer key.")
    try:
        trusted_public_key.verifier().verify(
            commit.signature, canonical_signing_payload(commit.record)
        )
    except InvalidSignature as error:
        raise OffsiteSignatureError("Signed offsite commit signature is invalid.") from error
    return VerifiedSignedOffsiteCommit._from_verification(
        commit,
        trusted_public_key.fingerprint,
    )


def _sign_for_checked_producer(
    record: OffsiteCommitRecord, *, private_key: Ed25519PrivateKey
) -> SignedOffsiteCommit:
    """Internal primitive for a future checked producer operation, not orchestration."""
    if type(record) is not OffsiteCommitRecord or not isinstance(
        private_key, Ed25519PrivateKey
    ):
        raise OffsiteSignatureError("Checked producer signing material is invalid.")
    raw_public_key = private_key.public_key().public_bytes(
        encoding=serialization.Encoding.Raw,
        format=serialization.PublicFormat.Raw,
    )
    if record.signer_key_fingerprint != public_key_fingerprint(raw_public_key):
        raise OffsiteSignatureError("Record signer fingerprint does not match the key.")
    signature = private_key.sign(canonical_signing_payload(record))
    return SignedOffsiteCommit(
        record=record,
        signature_b64=base64.b64encode(signature).decode("ascii"),
    )
