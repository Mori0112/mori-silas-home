from __future__ import annotations

import sqlite3
import uuid
from dataclasses import dataclass


SUBJECT_ID_NAMESPACE_NAME = "https://mori-silas.invalid/whole-mind/subjects"
SUBJECT_ID_NAMESPACE = uuid.uuid5(uuid.NAMESPACE_URL, SUBJECT_ID_NAMESPACE_NAME)
CANONICAL_SILAS_SUBJECT_NAME = "silas"
CANONICAL_SILAS_SUBJECT_KEY = "silas"
_EXPECTED_CANONICAL_SILAS_UUID = uuid.UUID(
    "32b560e2-bc75-5a41-b3d2-0b34b7e87250"
)


@dataclass(frozen=True, slots=True)
class SubjectId:
    """Runtime-distinct Subject identity with an explicit SQLite boundary."""

    value: uuid.UUID

    def __post_init__(self) -> None:
        if type(self.value) is not uuid.UUID:
            raise TypeError("SubjectId requires a UUID value, not a raw string.")

    @classmethod
    def from_database(cls, value: object) -> SubjectId:
        if type(value) is not str:
            raise TypeError("Database SubjectId must be a string.")
        try:
            parsed = uuid.UUID(value)
        except (ValueError, AttributeError) as error:
            raise ValueError("Database SubjectId is not a UUID.") from error
        if str(parsed) != value:
            raise ValueError("Database SubjectId is not canonically encoded.")
        return cls(parsed)

    def to_database(self) -> str:
        return str(self.value)


_derived_silas_uuid = uuid.uuid5(
    SUBJECT_ID_NAMESPACE,
    CANONICAL_SILAS_SUBJECT_NAME,
)
if _derived_silas_uuid != _EXPECTED_CANONICAL_SILAS_UUID:
    raise RuntimeError("Canonical Silas SubjectId derivation drifted.")

CANONICAL_SILAS_SUBJECT_ID = SubjectId(_derived_silas_uuid)


@dataclass(frozen=True, slots=True)
class SubjectRecord:
    id: SubjectId
    subject_key: str
    created_at_ms: int


class SubjectIdentityError(RuntimeError):
    """Base error for the canonical Subject Identity authority."""


class SubjectNotFoundError(SubjectIdentityError):
    """Raised when the authoritative registry has no requested Subject."""


class SubjectIdentityInvariantError(SubjectIdentityError):
    """Raised when persisted identity data violates the canonical contract."""


def _subject_from_row(row: sqlite3.Row) -> SubjectRecord:
    try:
        subject_id = SubjectId.from_database(row["id"])
    except (TypeError, ValueError) as error:
        raise SubjectIdentityInvariantError(
            "Persisted SubjectId is invalid."
        ) from error
    subject_key = row["subject_key"]
    created_at_ms = row["created_at_ms"]
    if type(subject_key) is not str or not subject_key:
        raise SubjectIdentityInvariantError("Persisted subject key is invalid.")
    if type(created_at_ms) is not int or created_at_ms < 0:
        raise SubjectIdentityInvariantError(
            "Persisted subject creation time is invalid."
        )
    return SubjectRecord(subject_id, subject_key, created_at_ms)


class SubjectIdentityRepository:
    """Narrow read owner for the Home SQLite Subject Identity registry.

    The numbered migration is the only F1-1 bootstrap issuer. This API exposes
    no arbitrary Subject creation, deletion, rename, or repair operation.
    """

    def __init__(self, connection: sqlite3.Connection) -> None:
        self.connection = connection

    def get_by_id(self, subject_id: SubjectId) -> SubjectRecord:
        if type(subject_id) is not SubjectId:
            raise TypeError("get_by_id requires SubjectId.")
        row = self.connection.execute(
            """
            SELECT id, subject_key, created_at_ms
            FROM mind_subjects
            WHERE id = ?
            """,
            (subject_id.to_database(),),
        ).fetchone()
        if row is None:
            raise SubjectNotFoundError("Subject identity was not found.")
        return _subject_from_row(row)

    def get_by_subject_key(self, subject_key: str) -> SubjectRecord:
        if type(subject_key) is not str or not subject_key:
            raise TypeError("get_by_subject_key requires a non-empty string.")
        row = self.connection.execute(
            """
            SELECT id, subject_key, created_at_ms
            FROM mind_subjects
            WHERE subject_key = ?
            """,
            (subject_key,),
        ).fetchone()
        if row is None:
            raise SubjectNotFoundError("Subject identity was not found.")
        return _subject_from_row(row)

    def resolve_silas(self) -> SubjectRecord:
        subject = self.get_by_subject_key(CANONICAL_SILAS_SUBJECT_KEY)
        if subject.id != CANONICAL_SILAS_SUBJECT_ID:
            raise SubjectIdentityInvariantError(
                "Canonical Silas SubjectId does not match its subject key."
            )
        return subject

    def audit_recovery_state(self) -> tuple[SubjectRecord, ...]:
        """Validate the complete current Subject registry without repairing it."""
        rows = self.connection.execute(
            "SELECT id, subject_key, created_at_ms FROM mind_subjects ORDER BY id"
        ).fetchall()
        records = tuple(_subject_from_row(row) for row in rows)
        canonical = self.resolve_silas()
        if len(records) != 1 or records[0] != canonical:
            raise SubjectIdentityInvariantError(
                "The v1 recovery set requires exactly one canonical Silas Subject."
            )
        return records
