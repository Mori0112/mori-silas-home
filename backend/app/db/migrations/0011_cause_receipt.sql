-- Cause Admission owns immutable scoped receipts and restriction events only.
-- Inheritance uses the existing exact dependency manifest and direct edges.
CREATE TABLE mind_cause_receipts (
    id TEXT PRIMARY KEY NOT NULL,
    operation_id TEXT NOT NULL UNIQUE,
    authorization_event TEXT NOT NULL UNIQUE,
    subject_id TEXT NOT NULL REFERENCES mind_subjects(id),
    scope_key TEXT NOT NULL CHECK (length(scope_key) <= 1024),
    sequence INTEGER NOT NULL CHECK (typeof(sequence) = 'integer' AND sequence > 0),
    previous_id TEXT REFERENCES mind_cause_receipts(id),
    manifest_id TEXT NOT NULL REFERENCES mind_dependency_manifests(operation_id),
    request_json TEXT NOT NULL CHECK (length(CAST(request_json AS BLOB)) <= 65536),
    roots_json TEXT NOT NULL CHECK (length(CAST(roots_json AS BLOB)) <= 65536),
    payload_sha256 TEXT NOT NULL CHECK (length(payload_sha256) = 64),
    issued_at_ms INTEGER NOT NULL CHECK (typeof(issued_at_ms) = 'integer' AND issued_at_ms >= 0),
    UNIQUE (scope_key, sequence)
) WITHOUT ROWID;
CREATE TABLE mind_cause_revocations (
    operation_id TEXT PRIMARY KEY NOT NULL,
    authorization_event TEXT NOT NULL UNIQUE,
    subject_id TEXT NOT NULL REFERENCES mind_subjects(id),
    target_key TEXT NOT NULL CHECK (length(target_key) <= 2048),
    revision INTEGER NOT NULL CHECK (typeof(revision) = 'integer' AND revision > 0),
    request_json TEXT NOT NULL CHECK (length(CAST(request_json AS BLOB)) <= 65536),
    payload_sha256 TEXT NOT NULL CHECK (length(payload_sha256) = 64),
    recorded_at_ms INTEGER NOT NULL CHECK (typeof(recorded_at_ms) = 'integer' AND recorded_at_ms >= 0),
    UNIQUE (subject_id, target_key, revision)
) WITHOUT ROWID;
CREATE TRIGGER mind_cause_receipts_no_replace BEFORE INSERT ON mind_cause_receipts
WHEN EXISTS (SELECT 1 FROM mind_cause_receipts WHERE id = NEW.id
    OR operation_id = NEW.operation_id OR authorization_event = NEW.authorization_event
    OR (scope_key = NEW.scope_key AND sequence = NEW.sequence))
BEGIN SELECT RAISE(ABORT, 'Cause receipt history is immutable'); END;
CREATE TRIGGER mind_cause_receipts_no_update BEFORE UPDATE ON mind_cause_receipts
BEGIN SELECT RAISE(ABORT, 'Cause receipt history is immutable'); END;
CREATE TRIGGER mind_cause_receipts_no_delete BEFORE DELETE ON mind_cause_receipts
BEGIN SELECT RAISE(ABORT, 'Cause receipt history is immutable'); END;
CREATE TRIGGER mind_cause_revocations_no_replace BEFORE INSERT ON mind_cause_revocations
WHEN EXISTS (SELECT 1 FROM mind_cause_revocations WHERE operation_id = NEW.operation_id
    OR authorization_event = NEW.authorization_event
    OR (subject_id = NEW.subject_id AND target_key = NEW.target_key AND revision = NEW.revision))
BEGIN SELECT RAISE(ABORT, 'Cause revocation history is immutable'); END;
CREATE TRIGGER mind_cause_revocations_no_update BEFORE UPDATE ON mind_cause_revocations
BEGIN SELECT RAISE(ABORT, 'Cause revocation history is immutable'); END;
CREATE TRIGGER mind_cause_revocations_no_delete BEFORE DELETE ON mind_cause_revocations
BEGIN SELECT RAISE(ABORT, 'Cause revocation history is immutable'); END;
