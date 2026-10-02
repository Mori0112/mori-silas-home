-- Forward-only explicit source semantics. No reinterpretation of old lineage.
CREATE TABLE mind_recent_basis_changes (
 operation_id TEXT PRIMARY KEY REFERENCES mind_evidence_source_lineage(operation_id),
 subject_id TEXT NOT NULL REFERENCES mind_subjects(id),
 request_sha256 TEXT NOT NULL CHECK(length(request_sha256)=64),
 source_event_id TEXT NOT NULL,
 configuration_generation TEXT NOT NULL,
 protocol TEXT NOT NULL CHECK(protocol='basis-correction-disclosure-v1')
) WITHOUT ROWID;
CREATE TRIGGER recent_basis_accept BEFORE INSERT ON mind_recent_basis_changes
BEGIN
 SELECT CASE WHEN EXISTS(SELECT 1 FROM mind_recent_basis_changes WHERE operation_id=NEW.operation_id)
  OR NOT EXISTS(SELECT 1 FROM mind_evidence_source_lineage l WHERE l.operation_id=NEW.operation_id
   AND l.subject_id=NEW.subject_id AND l.request_sha256=NEW.request_sha256
   AND l.source_event_id=NEW.source_event_id AND l.configuration_generation=NEW.configuration_generation
   AND json_extract(l.request_json,'$.kind')='revision' AND l.replacement_evidence_id IS NOT NULL)
  OR EXISTS(SELECT 1 FROM mind_recent_restrictions WHERE origin='lineage' AND origin_key=NEW.operation_id)
  OR recent_basis_verify(NEW.operation_id,NEW.subject_id,NEW.request_sha256,NEW.source_event_id,NEW.configuration_generation) IS NOT 1
  THEN RAISE(ABORT,'Exact source-owner basis acceptance required') END;
END;
CREATE TRIGGER recent_basis_no_update BEFORE UPDATE ON mind_recent_basis_changes
BEGIN SELECT RAISE(ABORT,'Immutable source classification'); END;
CREATE TRIGGER recent_basis_no_delete BEFORE DELETE ON mind_recent_basis_changes
BEGIN SELECT RAISE(ABORT,'Immutable source classification'); END;
