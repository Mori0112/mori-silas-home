-- Same Evidence/Validity owner; never changes an admitted occurrence/fingerprint.
ALTER TABLE mind_raw_evidence ADD COLUMN source_lineage_version INTEGER NOT NULL
    DEFAULT 0 CHECK (typeof(source_lineage_version) = 'integer' AND source_lineage_version >= 0);

-- No hidden rowid: the three declared unique identities are the only possible
-- REPLACE conflict targets, all guarded below.
CREATE TABLE mind_evidence_source_lineage (
    operation_id TEXT PRIMARY KEY NOT NULL,
    subject_id TEXT NOT NULL REFERENCES mind_subjects(id) ON DELETE RESTRICT,
    original_evidence_id TEXT NOT NULL REFERENCES mind_raw_evidence(id) ON DELETE RESTRICT,
    replacement_evidence_id TEXT REFERENCES mind_raw_evidence(id) ON DELETE RESTRICT,
    origin TEXT NOT NULL CHECK (origin = 'controlled_source_change_test_v1'),
    source_event_id TEXT NOT NULL,
    configuration_generation TEXT NOT NULL,
    request_json TEXT NOT NULL CHECK (length(request_json) <= 8192),
    request_sha256 TEXT NOT NULL CHECK (length(request_sha256) = 64),
    lineage_version INTEGER NOT NULL CHECK (typeof(lineage_version) = 'integer' AND lineage_version > 0),
    recorded_at_ms INTEGER NOT NULL CHECK (typeof(recorded_at_ms) = 'integer' AND recorded_at_ms >= 0),
    UNIQUE (original_evidence_id, lineage_version),
    UNIQUE (origin, source_event_id),
    CHECK (replacement_evidence_id IS NULL OR original_evidence_id != replacement_evidence_id)
) WITHOUT ROWID;
CREATE INDEX mind_source_lineage_replacement ON mind_evidence_source_lineage(replacement_evidence_id);
-- REPLACE's implicit delete need not fire DELETE triggers. Reject every unique
-- identity collision before insertion, independently of recursive_triggers.
CREATE TRIGGER mind_source_lineage_no_replace BEFORE INSERT ON mind_evidence_source_lineage
WHEN EXISTS (
    SELECT 1 FROM mind_evidence_source_lineage
    WHERE operation_id = NEW.operation_id
       OR (original_evidence_id = NEW.original_evidence_id AND lineage_version = NEW.lineage_version)
       OR (origin = NEW.origin AND source_event_id = NEW.source_event_id)
)
BEGIN
    SELECT RAISE(ABORT, 'Source lineage is immutable');
END;
CREATE TRIGGER mind_source_lineage_no_update BEFORE UPDATE ON mind_evidence_source_lineage
BEGIN
    SELECT RAISE(ABORT, 'Source lineage is immutable');
END;
CREATE TRIGGER mind_source_lineage_no_delete BEFORE DELETE ON mind_evidence_source_lineage
BEGIN
    SELECT RAISE(ABORT, 'Source lineage is immutable');
END;
