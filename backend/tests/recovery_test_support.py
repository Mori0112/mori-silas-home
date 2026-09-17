from __future__ import annotations

import hashlib
import json
import os
import subprocess
import time
import uuid
from dataclasses import dataclass
from pathlib import Path

from app.api.models import TurnCreateRequest
from app.db.connection import connect_database, immediate_transaction
from app.db.message_authority import MoriMessageInput, TurnRepository
from app.db.migrator import initialize_database
from app.db.repositories import DEFAULT_SESSION_ID
from app.whole_mind.evidence_admission import (
    AdmissionEpochAuthorization,
    AdmissionSettlementAuthority,
    AdmissionSourceScope,
    CANONICAL_DEFAULT_HOME_SESSION_ID,
    RuntimeConfigurationGenerationRef,
)
from app.whole_mind.evidence_admission_repository import EvidenceAdmissionRepository
from app.whole_mind.identity import SubjectIdentityRepository
from app.whole_mind.raw_evidence import HomeTurnSubmitMoriMessageSourceRef
from app.whole_mind.raw_evidence_repository import RawEvidenceRepository
from app.recovery.age_tool import VerifiedAgeTool, verify_age_tool_installation
from app.recovery.revision import (
    VerifiedRepositoryRevision,
    verify_runtime_repository_checkout,
)


RUNTIME_REPOSITORY_ROOT = Path(__file__).resolve().parents[2]
REPOSITORY_REVISION = subprocess.run(
    ("git", "-C", str(RUNTIME_REPOSITORY_ROOT), "rev-parse", "HEAD"),
    check=True,
    capture_output=True,
    text=True,
    timeout=30,
).stdout.strip()


def create_clean_test_checkout(root: Path) -> tuple[Path, VerifiedRepositoryRevision]:
    del root
    return RUNTIME_REPOSITORY_ROOT, verify_runtime_repository_checkout(
        requested_revision=REPOSITORY_REVISION,
    )


def request_hash(payload: TurnCreateRequest) -> str:
    return hashlib.sha256(
        json.dumps(
            payload.model_dump(mode="json"),
            ensure_ascii=False,
            allow_nan=False,
            separators=(",", ":"),
            sort_keys=True,
        ).encode("utf-8")
    ).hexdigest()


def payload(client_turn_id: uuid.UUID, content: str) -> TurnCreateRequest:
    return TurnCreateRequest.model_validate(
        {
            "client_turn_id": str(client_turn_id),
            "kind": "submit",
            "mori_messages": [
                {
                    "client_id": f"client-{client_turn_id}",
                    "type": "text",
                    "content": content,
                    "reply_to_id": None,
                    "group_id": None,
                    "metadata": {"recovery": True},
                }
            ],
        }
    )


def create_authoritative_recovery_database(path: Path) -> dict[str, str]:
    initialize_database(path)
    connection = connect_database(path)
    try:
        base_time = int(time.time() * 1_000) + 10
        subject = SubjectIdentityRepository(connection).resolve_silas()
        admissions = EvidenceAdmissionRepository(connection)
        epoch = admissions.create_or_replay_epoch(
            authorization=AdmissionEpochAuthorization(
                subject.id,
                AdmissionSourceScope.HOME_TURN_SUBMIT_ACCEPTED_MORI_MESSAGE_V1,
                CANONICAL_DEFAULT_HOME_SESSION_ID,
                RuntimeConfigurationGenerationRef("recovery-test-generation"),
            ),
            admission_epoch_key="recovery-test-epoch",
            created_at_ms=base_time,
        )
        accepted_payload = payload(
            uuid.UUID("11111111-1111-4111-8111-111111111111"),
            "controlled recovery evidence",
        )
        accepted_hash = request_hash(accepted_payload)
        settled_obligation = admissions.create_or_replay_obligation(
            epoch_fence=epoch.fence(),
            client_turn_id=accepted_payload.client_turn_id,
            request_hash=accepted_hash,
            expected_mori_message_count=1,
            created_at_ms=base_time + 10,
        ).record
        turn = TurnRepository(connection).begin(
            session_id=DEFAULT_SESSION_ID,
            client_turn_id=str(accepted_payload.client_turn_id),
            kind="submit",
            request_hash=accepted_hash,
            mori_messages=(
                MoriMessageInput(
                    client_id=accepted_payload.mori_messages[0].client_id,
                    type="text",
                    content=accepted_payload.mori_messages[0].content,
                    reply_to_id=None,
                    group_id=None,
                    metadata={"recovery": True},
                ),
            ),
            regenerate_from_message_id=None,
            expected_message_version=None,
            now_ms=base_time + 20,
        )
        with immediate_transaction(connection):
            prepared = admissions.require_current_prepared_continuation(
                settled_obligation.id,
                AdmissionSettlementAuthority(epoch.fence()),
            )
            message = turn.snapshot.mori_messages[0]
            evidence = RawEvidenceRepository(connection).admit_home_turn_message(
                subject_id=subject.id,
                source_ref=HomeTurnSubmitMoriMessageSourceRef.from_database(message.id),
                ingested_at_ms=base_time + 30,
            )
            admissions.settle_prepared(
                prepared,
                authority=AdmissionSettlementAuthority(epoch.fence()),
                evidence_records=(evidence,),
                settled_at_ms=base_time + 40,
            )
        prepared_client_turn_id = uuid.UUID("22222222-2222-4222-8222-222222222222")
        prepared_obligation = admissions.create_or_replay_obligation(
            epoch_fence=epoch.fence(),
            client_turn_id=prepared_client_turn_id,
            request_hash="a" * 64,
            expected_mori_message_count=1,
            created_at_ms=base_time + 50,
        ).record
        return {
            "subject_id": subject.id.to_database(),
            "message_id": turn.snapshot.mori_messages[0].id,
            "evidence_id": evidence.id.to_database(),
            "epoch_id": epoch.id.to_database(),
            "settled_obligation_id": settled_obligation.id.to_database(),
            "prepared_obligation_id": prepared_obligation.id.to_database(),
            "prepared_client_turn_id": str(prepared_client_turn_id),
        }
    finally:
        connection.close()


@dataclass(frozen=True, slots=True)
class ConfiguredAgeTools:
    verified: VerifiedAgeTool
    keygen: Path
    lock: Path
    platform: str
    archive: Path
    proof: Path


def configured_age_tools() -> ConfiguredAgeTools | None:
    directory = os.getenv("HOME_RECOVERY_AGE_DIR")
    if not directory:
        return None
    root = Path(directory)
    age = root / ("age.exe" if os.name == "nt" else "age")
    keygen = root / ("age-keygen.exe" if os.name == "nt" else "age-keygen")
    platform = "windows-amd64" if os.name == "nt" else "linux-amd64"
    suffix = "zip" if os.name == "nt" else "tar.gz"
    archive = root.parent.parent / f"age-v1.3.2-{platform}.{suffix}"
    proof = Path(f"{archive}.proof")
    lock = Path(__file__).resolve().parents[1] / "recovery-tools.lock.json"
    if not all(path.is_file() for path in (age, keygen, archive, proof, lock)):
        return None
    verified = verify_age_tool_installation(
        lock_path=lock,
        platform=platform,
        artifact_path=archive,
        proof_path=proof,
        age_binary=age,
    )
    return ConfiguredAgeTools(verified, keygen, lock, platform, archive, proof)


def generate_pq_identity(keygen: Path, destination: Path) -> str:
    subprocess.run(
        (str(keygen), "-pq", "-o", str(destination)),
        check=True,
        capture_output=True,
        text=True,
        timeout=30,
    )
    result = subprocess.run(
        (str(keygen), "-y", str(destination)),
        check=True,
        capture_output=True,
        text=True,
        timeout=30,
    )
    return result.stdout.strip()
