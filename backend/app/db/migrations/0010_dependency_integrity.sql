-- Structural authority only. Existing evidence/source-lineage semantics unchanged.
CREATE TABLE mind_dependency_manifests (
    operation_id TEXT PRIMARY KEY NOT NULL,
    subject_id TEXT NOT NULL REFERENCES mind_subjects(id),
    target_owner TEXT NOT NULL,
    target_id TEXT NOT NULL,
    target_version INTEGER NOT NULL CHECK (typeof(target_version) = 'integer' AND target_version > 0),
    target_contract TEXT NOT NULL,
    manifest_json TEXT NOT NULL CHECK (length(manifest_json) <= 65536),
    manifest_sha256 TEXT NOT NULL CHECK (length(manifest_sha256) = 64),
    input_count INTEGER NOT NULL CHECK (input_count BETWEEN 1 AND 32),
    recorded_at_ms INTEGER NOT NULL CHECK (recorded_at_ms >= 0),
    UNIQUE (target_owner, target_id, target_version)
) WITHOUT ROWID;
CREATE TABLE mind_dependency_edges (
    manifest_id TEXT NOT NULL REFERENCES mind_dependency_manifests(operation_id),
    ordinal INTEGER NOT NULL CHECK (ordinal BETWEEN 0 AND 31),
    source_owner TEXT NOT NULL,
    source_id TEXT NOT NULL,
    source_version INTEGER NOT NULL CHECK (source_version > 0),
    source_lineage INTEGER NOT NULL CHECK (source_lineage >= 0),
    role TEXT NOT NULL CHECK (role IN ('evidential_support','decision_reason',
        'authorization_prerequisite','causal_history','semantic_content')),
    pin_json TEXT NOT NULL CHECK (length(pin_json) <= 4096),
    PRIMARY KEY (manifest_id, ordinal)
) WITHOUT ROWID;
CREATE INDEX mind_dependency_direct_source ON mind_dependency_edges(source_owner, source_id, source_version);
CREATE TABLE mind_dependency_obligations (
    manifest_id TEXT NOT NULL,
    ordinal INTEGER NOT NULL,
    cause TEXT NOT NULL CHECK (length(cause) BETWEEN 1 AND 256),
    opened_at_ms INTEGER NOT NULL CHECK (opened_at_ms >= 0),
    PRIMARY KEY (manifest_id, ordinal, cause),
    FOREIGN KEY (manifest_id, ordinal) REFERENCES mind_dependency_edges(manifest_id, ordinal)
) WITHOUT ROWID;
CREATE TABLE mind_dependency_revalidations (
    old_manifest TEXT PRIMARY KEY NOT NULL REFERENCES mind_dependency_manifests(operation_id),
    new_manifest TEXT NOT NULL UNIQUE REFERENCES mind_dependency_manifests(operation_id),
    result TEXT NOT NULL CHECK (result = 'owner_rebuilt_new_version'),
    recorded_at_ms INTEGER NOT NULL CHECK (recorded_at_ms >= 0)
) WITHOUT ROWID;
CREATE TRIGGER mind_dependency_manifests_no_replace BEFORE INSERT ON mind_dependency_manifests
WHEN EXISTS (SELECT 1 FROM mind_dependency_manifests WHERE operation_id = NEW.operation_id OR (target_owner = NEW.target_owner AND target_id = NEW.target_id AND target_version = NEW.target_version))
BEGIN SELECT RAISE(ABORT, 'Dependency history is immutable'); END;
CREATE TRIGGER mind_dependency_manifests_no_update BEFORE UPDATE ON mind_dependency_manifests
BEGIN SELECT RAISE(ABORT, 'Dependency history is immutable'); END;
CREATE TRIGGER mind_dependency_manifests_no_delete BEFORE DELETE ON mind_dependency_manifests
BEGIN SELECT RAISE(ABORT, 'Dependency history is immutable'); END;
CREATE TRIGGER mind_dependency_edges_no_replace BEFORE INSERT ON mind_dependency_edges
WHEN EXISTS (SELECT 1 FROM mind_dependency_edges WHERE manifest_id = NEW.manifest_id AND ordinal = NEW.ordinal)
BEGIN SELECT RAISE(ABORT, 'Dependency history is immutable'); END;
CREATE TRIGGER mind_dependency_edges_no_update BEFORE UPDATE ON mind_dependency_edges
BEGIN SELECT RAISE(ABORT, 'Dependency history is immutable'); END;
CREATE TRIGGER mind_dependency_edges_no_delete BEFORE DELETE ON mind_dependency_edges
BEGIN SELECT RAISE(ABORT, 'Dependency history is immutable'); END;
CREATE TRIGGER mind_dependency_obligations_no_replace BEFORE INSERT ON mind_dependency_obligations
WHEN EXISTS (SELECT 1 FROM mind_dependency_obligations WHERE manifest_id = NEW.manifest_id AND ordinal = NEW.ordinal AND cause = NEW.cause)
BEGIN SELECT RAISE(ABORT, 'Dependency history is immutable'); END;
CREATE TRIGGER mind_dependency_obligations_no_update BEFORE UPDATE ON mind_dependency_obligations
BEGIN SELECT RAISE(ABORT, 'Dependency history is immutable'); END;
CREATE TRIGGER mind_dependency_obligations_no_delete BEFORE DELETE ON mind_dependency_obligations
BEGIN SELECT RAISE(ABORT, 'Dependency history is immutable'); END;
CREATE TRIGGER mind_dependency_revalidations_no_replace BEFORE INSERT ON mind_dependency_revalidations
WHEN EXISTS (SELECT 1 FROM mind_dependency_revalidations WHERE old_manifest = NEW.old_manifest OR new_manifest = NEW.new_manifest)
BEGIN SELECT RAISE(ABORT, 'Dependency history is immutable'); END;
CREATE TRIGGER mind_dependency_revalidations_no_update BEFORE UPDATE ON mind_dependency_revalidations
BEGIN SELECT RAISE(ABORT, 'Dependency history is immutable'); END;
CREATE TRIGGER mind_dependency_revalidations_no_delete BEFORE DELETE ON mind_dependency_revalidations
BEGIN SELECT RAISE(ABORT, 'Dependency history is immutable'); END;
-- One-hop indexed invalidation, in the accepting source transaction. No
-- transitive traversal or rewriting of a dependent owner's canonical content.
CREATE TRIGGER mind_dependency_evidence_change
AFTER UPDATE OF current_head_version, source_lineage_version ON mind_raw_evidence
WHEN OLD.current_head_version != NEW.current_head_version
  OR OLD.source_lineage_version != NEW.source_lineage_version
BEGIN
    INSERT INTO mind_dependency_obligations
    SELECT e.manifest_id, e.ordinal,
        'evidence:' || NEW.id || ':' || NEW.current_head_version || ':' || NEW.source_lineage_version,
        max(NEW.head_updated_at_ms, m.recorded_at_ms,
            coalesce((SELECT max(recorded_at_ms) FROM mind_evidence_source_lineage
                      WHERE original_evidence_id = NEW.id), 0))
    FROM mind_dependency_edges e
    JOIN mind_dependency_manifests m ON m.operation_id = e.manifest_id
    WHERE e.source_owner = 'raw_evidence' AND e.source_id = NEW.id
      AND (e.source_version != NEW.current_head_version OR e.source_lineage != NEW.source_lineage_version)
      AND NOT EXISTS (SELECT 1 FROM mind_dependency_obligations o
        WHERE o.manifest_id = e.manifest_id AND o.ordinal = e.ordinal
          AND o.cause = 'evidence:' || NEW.id || ':' || NEW.current_head_version || ':' || NEW.source_lineage_version);
END;
CREATE TRIGGER mind_dependency_owner_version_change AFTER INSERT ON mind_dependency_manifests
BEGIN
    INSERT INTO mind_dependency_obligations
    SELECT e.manifest_id, e.ordinal, 'owner:' || NEW.operation_id, NEW.recorded_at_ms
    FROM mind_dependency_edges e
    WHERE e.source_owner = NEW.target_owner AND e.source_id = NEW.target_id
      AND e.source_version != NEW.target_version
      AND NOT EXISTS (SELECT 1 FROM mind_dependency_obligations o
        WHERE o.manifest_id = e.manifest_id AND o.ordinal = e.ordinal
          AND o.cause = 'owner:' || NEW.operation_id);
END;
