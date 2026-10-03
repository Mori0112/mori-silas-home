from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from pathlib import Path

from ..api.database import validate_datastore
from ..db.connection import connect_existing_database
from ..db.message_authority import TurnRepository
from ..db.migrator import load_migrations, validate_database
from ..db.repositories import MessageRepository, SessionRepository, SettingRepository
from ..whole_mind.evidence_admission_repository import EvidenceAdmissionRepository
from ..whole_mind.identity import SubjectIdentityRepository
from ..whole_mind.raw_evidence_repository import RawEvidenceRepository
from ..whole_mind.dependency_repository import DependencyRepository
from ..whole_mind.cause_repository import CauseRepository
from ..whole_mind.budget_repository import BudgetRepository
from ..whole_mind.scene_repository import SceneRepository
from ..whole_mind.subjective_commit import DecisionRepository
from ..whole_mind.decision_scope import DecisionScopeRepository
from .contracts import MigrationManifestEntry, RECOVERY_CLASS_NAMES
from .revision import VerifiedRepositoryRevision, require_verified_revision
from .schema import RecoverySchemaError, attest_canonical_schema


class RecoveryAuditError(RuntimeError):
    """Raised when an authoritative recovery set cannot be trusted."""


@dataclass(frozen=True, slots=True)
class RecoveryAuditSummary:
    migrations: tuple[MigrationManifestEntry, ...]
    recovery_counts: tuple[tuple[str, int], ...]

    @property
    def counts(self) -> dict[str, int]:
        return dict(self.recovery_counts)


def audit_database(
    database_path: str | Path,
    *,
    repository_revision: VerifiedRepositoryRevision,
) -> RecoveryAuditSummary:
    path = Path(database_path)
    try:
        revision = require_verified_revision(repository_revision)
        validate_database(path)
        connection = connect_existing_database(path, read_only=True)
        try:
            integrity_rows = tuple(row[0] for row in connection.execute("PRAGMA integrity_check"))
            if integrity_rows != ("ok",):
                raise RecoveryAuditError("SQLite integrity_check did not pass.")
            foreign_key_rows = connection.execute("PRAGMA foreign_key_check").fetchall()
            if foreign_key_rows:
                raise RecoveryAuditError("SQLite foreign_key_check did not pass.")

            attest_canonical_schema(connection, revision)

            sessions = SessionRepository(connection).audit_recovery_state()
            messages = MessageRepository(connection).audit_recovery_state()
            settings = SettingRepository(connection).audit_recovery_state()
            turns = TurnRepository(connection).audit_recovery_state()
            subjects = SubjectIdentityRepository(connection).audit_recovery_state()
            evidence, validity_events = RawEvidenceRepository(
                connection
            ).audit_recovery_state()
            source_lineage = RawEvidenceRepository(connection).audit_source_lineage()
            dependencies = DependencyRepository(connection).audit_recovery_state()
            causes = CauseRepository(connection).audit_recovery_state()
            budgets = BudgetRepository(connection).audit_recovery_state()
            scenes = SceneRepository(connection).audit_recovery_state()
            decisions = DecisionRepository(connection).audit_recovery_state()
            scopes = DecisionScopeRepository(connection).audit_recovery_state()
            from ..whole_mind.action_recovery import audit as audit_actions
            actions = audit_actions(connection)
            from ..whole_mind.memory_repository import MemoryRepository
            memories = MemoryRepository(connection).audit_recovery_state()
            from ..db.reply_acceptance import audit_recovery_state as audit_replies
            from ..whole_mind.reply_source import ReplySourceRepository
            from ..whole_mind.formation_material import FormationMaterialRepository
            from ..whole_mind.formation_work import FormationWorkRepository, FormationCoverage
            from ..whole_mind.formation_repository import FormationRepository
            replies=audit_replies(connection)
            reply_bindings=ReplySourceRepository(connection).audit_recovery_state()
            materials=FormationMaterialRepository(connection).audit_recovery_state()
            formation_work=FormationWorkRepository(connection).audit_recovery_state()
            formation_coverage=FormationCoverage(connection).audit_recovery_state()
            formation_results=FormationRepository(connection).audit_recovery_state()
            from ..whole_mind.recall_repository import RecallRepository
            recall_results=RecallRepository(connection).audit_recovery_state()
            from ..whole_mind.context_check_audit import ContextCheckAudit
            context_results=ContextCheckAudit(connection).audit_recovery_state()
            from ..whole_mind.recent_audit import RecentAudit
            recent_results=RecentAudit(connection).audit_recovery_state()
            epochs, obligations = EvidenceAdmissionRepository(
                connection
            ).audit_recovery_state()
        finally:
            connection.close()
        validate_datastore(path)
    except RecoveryAuditError:
        raise
    except (
        FileNotFoundError,
        ValueError,
        RuntimeError,
        RecoverySchemaError,
        sqlite3.DatabaseError,
    ) as error:
        raise RecoveryAuditError("Authoritative recovery-set validation failed.") from error

    counts = {
        "home_sessions": len(sessions),
        "home_messages": len(messages),
        "home_session_settings": len(settings),
        "home_turns": len(turns),
        "whole_mind_subjects": len(subjects),
        "whole_mind_raw_evidence": len(evidence),
        "whole_mind_validity_events": len(validity_events),
        "whole_mind_admission_epochs": len(epochs),
        "whole_mind_admission_obligations": len(obligations),
        "whole_mind_source_lineage": len(source_lineage),
        "whole_mind_dependency_manifests": dependencies[0],
        "whole_mind_dependency_edges": dependencies[1],
        "whole_mind_dependency_obligations": dependencies[2],
        "whole_mind_dependency_revalidations": dependencies[3],
        "whole_mind_cause_receipts": causes[0],
        "whole_mind_cause_revocations": causes[1],
        "whole_mind_budget_events": budgets[0],
        "whole_mind_budget_projections": budgets[1],
        "whole_mind_scene_events": scenes[0],
        "whole_mind_scenes": scenes[1],
        "whole_mind_scene_attempts": scenes[2],
        "whole_mind_scene_inputs": scenes[3],
        "whole_mind_subjective_commits": decisions[0],
        "whole_mind_decisions": decisions[1],
        "whole_mind_decision_uses": decisions[2],
        "whole_mind_decision_scope_events": scopes,
        **actions,
        "whole_mind_memory_versions": memories[0],
        "whole_mind_memory_heads": memories[1],
        "whole_mind_memory_candidates": memories[2],
        "whole_mind_memory_candidate_events": memories[3],
        "whole_mind_memory_candidate_heads": memories[4],
        "whole_mind_memory_uses": memories[5],
        "home_reply_acceptances": replies,
        "whole_mind_reply_bindings": reply_bindings,
        "whole_mind_formation_materials": materials,
        "whole_mind_formation_work": formation_work[0],
        "whole_mind_formation_pages": formation_work[1],
        "whole_mind_formation_opportunities": formation_work[2],
        "whole_mind_formation_coverage": formation_coverage,
        "whole_mind_formation_results": formation_results[0],
        "whole_mind_formation_uses": formation_results[1],
        "whole_mind_recall_requests": recall_results[0],
        "whole_mind_recall_events": recall_results[1],
        "home_history_revision": 1,
        "whole_mind_context_revision": 1,
        "whole_mind_context_calls": context_results[0],
        "whole_mind_context_uses": context_results[1],
        "whole_mind_context_checks": context_results[2],
        "whole_mind_context_check_edges": context_results[3],
        "whole_mind_context_rechecks": context_results[4],
        **recent_results,
    }
    if tuple(counts) != RECOVERY_CLASS_NAMES:
        raise AssertionError("Recovery-set count order drifted from its contract.")
    migrations = tuple(
        MigrationManifestEntry(item.version, item.name, item.checksum)
        for item in load_migrations()
    )
    return RecoveryAuditSummary(migrations, tuple(counts.items()))
