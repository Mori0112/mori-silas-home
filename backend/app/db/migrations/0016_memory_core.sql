-- F2-1 B1 compatibility gate: extend the one canonical Commit header.
-- All statements run in the existing migrator's single short transaction.
-- Keep foreign keys enabled and the original Decision/Action records intact.
CREATE TEMP TABLE f2_1_commit_copy AS SELECT * FROM mind_subjective_commits;
DROP TABLE mind_subjective_commits;
CREATE TABLE mind_subjective_commits (
 id TEXT PRIMARY KEY, scene_id TEXT NOT NULL UNIQUE REFERENCES mind_scenes(id),
 subject_id TEXT NOT NULL REFERENCES mind_subjects(id),
 decision_id TEXT UNIQUE REFERENCES mind_decisions(id) DEFERRABLE INITIALLY DEFERRED,
 data_json TEXT NOT NULL CHECK(json_valid(data_json) AND length(CAST(data_json AS BLOB))<=131072),
 digest TEXT NOT NULL CHECK(length(digest)=64),
 CHECK(COALESCE(
   (json_extract(data_json,'$.contract') IN ('subjective-commit-v1','controlled-action-commit-v1')
    AND decision_id IS NOT NULL AND json_extract(data_json,'$.decision')=decision_id)
   OR
   (json_extract(data_json,'$.contract')='memory-commit-v1' AND decision_id IS NULL
    AND json_type(data_json,'$.decision')='null'
    AND json_extract(data_json,'$.output.contract')='controlled-memory-output-v1'
    AND json_array_length(data_json,'$.output.effects')=1
    AND json_extract(data_json,'$.output.effects[0].type')='memory-operation-v1'
    AND json_extract(data_json,'$.output.effects[0].operation') IN ('create','defer','adopt','revise','retire-deferred')),
   0))
) WITHOUT ROWID;
INSERT INTO mind_subjective_commits SELECT * FROM f2_1_commit_copy;
DROP TABLE f2_1_commit_copy;
CREATE TRIGGER mind_subjective_commits_no_replace BEFORE INSERT ON mind_subjective_commits
WHEN EXISTS(SELECT 1 FROM mind_subjective_commits WHERE id=NEW.id OR scene_id=NEW.scene_id OR decision_id=NEW.decision_id)
BEGIN SELECT RAISE(ABORT,'Immutable owner record cannot be replaced'); END;
CREATE TRIGGER mind_subjective_commits_no_update BEFORE UPDATE ON mind_subjective_commits
BEGIN SELECT RAISE(ABORT,'Immutable owner history'); END;
CREATE TRIGGER mind_subjective_commits_no_delete BEFORE DELETE ON mind_subjective_commits
BEGIN SELECT RAISE(ABORT,'Immutable owner history'); END;

-- Memory owner history and exact lifecycle projection. No automatic retention policy.
CREATE TABLE mind_memory_versions (
 id TEXT NOT NULL, version INTEGER NOT NULL CHECK(typeof(version)='integer' AND version>0),
 subject_id TEXT NOT NULL REFERENCES mind_subjects(id),
 commit_id TEXT NOT NULL UNIQUE REFERENCES mind_subjective_commits(id) DEFERRABLE INITIALLY DEFERRED,
 manifest_id TEXT NOT NULL UNIQUE REFERENCES mind_dependency_manifests(operation_id),
 data_json TEXT NOT NULL CHECK(json_valid(data_json) AND length(CAST(data_json AS BLOB))<=65536),
 digest TEXT NOT NULL CHECK(length(digest)=64), PRIMARY KEY(id,version)
) WITHOUT ROWID;
CREATE TABLE mind_memory_heads (
 id TEXT PRIMARY KEY, version INTEGER NOT NULL,
 subject_id TEXT NOT NULL REFERENCES mind_subjects(id),
 FOREIGN KEY(id,version) REFERENCES mind_memory_versions(id,version)
) WITHOUT ROWID;
CREATE TABLE mind_memory_candidates (
 id TEXT PRIMARY KEY, subject_id TEXT NOT NULL REFERENCES mind_subjects(id),
 commit_id TEXT NOT NULL UNIQUE REFERENCES mind_subjective_commits(id) DEFERRABLE INITIALLY DEFERRED,
 manifest_id TEXT NOT NULL UNIQUE REFERENCES mind_dependency_manifests(operation_id),
 data_json TEXT NOT NULL CHECK(json_valid(data_json) AND length(CAST(data_json AS BLOB))<=65536),
 digest TEXT NOT NULL CHECK(length(digest)=64)
) WITHOUT ROWID;
CREATE TABLE mind_memory_candidate_events (
 id TEXT NOT NULL UNIQUE, candidate_id TEXT NOT NULL REFERENCES mind_memory_candidates(id),
 sequence INTEGER NOT NULL CHECK(typeof(sequence)='integer' AND sequence IN (1,2)),
 subject_id TEXT NOT NULL REFERENCES mind_subjects(id),
 status TEXT NOT NULL CHECK(status IN ('pending','adopted','retired')),
 commit_id TEXT NOT NULL UNIQUE REFERENCES mind_subjective_commits(id) DEFERRABLE INITIALLY DEFERRED,
 manifest_id TEXT UNIQUE REFERENCES mind_dependency_manifests(operation_id),
 data_json TEXT NOT NULL CHECK(json_valid(data_json) AND length(CAST(data_json AS BLOB))<=16384),
 digest TEXT NOT NULL CHECK(length(digest)=64), PRIMARY KEY(candidate_id,sequence)
) WITHOUT ROWID;
CREATE TABLE mind_memory_candidate_heads (
 id TEXT PRIMARY KEY REFERENCES mind_memory_candidates(id), sequence INTEGER NOT NULL,
 subject_id TEXT NOT NULL REFERENCES mind_subjects(id), status TEXT NOT NULL,
 FOREIGN KEY(id,sequence) REFERENCES mind_memory_candidate_events(candidate_id,sequence)
) WITHOUT ROWID;
CREATE TABLE mind_memory_uses (
 scene_id TEXT PRIMARY KEY REFERENCES mind_scenes(id),
 commit_id TEXT NOT NULL UNIQUE REFERENCES mind_subjective_commits(id),
 turn_id TEXT UNIQUE REFERENCES turns(id),
 data_json TEXT NOT NULL CHECK(json_valid(data_json) AND length(CAST(data_json AS BLOB))<=16384),
 digest TEXT NOT NULL CHECK(length(digest)=64)
) WITHOUT ROWID;
CREATE INDEX mind_memory_candidate_pending ON mind_memory_candidate_heads(subject_id,status,id);
CREATE TRIGGER mind_memory_version_sequence BEFORE INSERT ON mind_memory_versions
WHEN NEW.version != COALESCE((SELECT version FROM mind_memory_heads WHERE id=NEW.id),0)+1
 OR EXISTS(SELECT 1 FROM mind_memory_heads WHERE id=NEW.id AND subject_id!=NEW.subject_id)
BEGIN SELECT RAISE(ABORT,'Memory requires exact next owner version'); END;
CREATE TRIGGER mind_memory_head_insert BEFORE INSERT ON mind_memory_heads
WHEN EXISTS(SELECT 1 FROM mind_memory_heads WHERE id=NEW.id)
 OR NEW.version!=1 OR NOT EXISTS(SELECT 1 FROM mind_memory_versions WHERE id=NEW.id AND version=1 AND subject_id=NEW.subject_id)
BEGIN SELECT RAISE(ABORT,'Invalid initial Memory projection'); END;
CREATE TRIGGER mind_memory_head_update BEFORE UPDATE ON mind_memory_heads
WHEN NEW.id!=OLD.id OR NEW.subject_id!=OLD.subject_id OR NEW.version!=OLD.version+1
 OR NOT EXISTS(SELECT 1 FROM mind_memory_versions WHERE id=NEW.id AND version=NEW.version AND subject_id=NEW.subject_id)
BEGIN SELECT RAISE(ABORT,'Invalid Memory projection advance'); END;
CREATE TRIGGER mind_memory_project AFTER INSERT ON mind_memory_versions
BEGIN
 INSERT INTO mind_memory_heads SELECT NEW.id,NEW.version,NEW.subject_id WHERE NEW.version=1;
 UPDATE mind_memory_heads SET version=NEW.version WHERE id=NEW.id AND NEW.version>1;
END;
CREATE TRIGGER mind_memory_candidate_sequence BEFORE INSERT ON mind_memory_candidate_events
WHEN NEW.sequence != COALESCE((SELECT sequence FROM mind_memory_candidate_heads WHERE id=NEW.candidate_id),0)+1
 OR NOT EXISTS(SELECT 1 FROM mind_memory_candidates WHERE id=NEW.candidate_id AND subject_id=NEW.subject_id)
 OR (NEW.sequence=1 AND (NEW.status!='pending' OR NEW.manifest_id IS NOT NULL
   OR NEW.commit_id!=(SELECT commit_id FROM mind_memory_candidates WHERE id=NEW.candidate_id)))
 OR (NEW.sequence=2 AND (NEW.status NOT IN ('adopted','retired')
   OR ((NEW.status='retired')!=(NEW.manifest_id IS NOT NULL))))
BEGIN SELECT RAISE(ABORT,'Invalid candidate lifecycle sequence'); END;
CREATE TRIGGER mind_memory_candidate_head_insert BEFORE INSERT ON mind_memory_candidate_heads
WHEN EXISTS(SELECT 1 FROM mind_memory_candidate_heads WHERE id=NEW.id)
 OR NEW.sequence!=1 OR NEW.status!='pending'
 OR NOT EXISTS(SELECT 1 FROM mind_memory_candidate_events WHERE candidate_id=NEW.id AND sequence=1
   AND subject_id=NEW.subject_id AND status=NEW.status)
BEGIN SELECT RAISE(ABORT,'Invalid initial candidate projection'); END;
CREATE TRIGGER mind_memory_candidate_head_update BEFORE UPDATE ON mind_memory_candidate_heads
WHEN NEW.id!=OLD.id OR NEW.subject_id!=OLD.subject_id OR NEW.sequence!=OLD.sequence+1
 OR NOT EXISTS(SELECT 1 FROM mind_memory_candidate_events WHERE candidate_id=NEW.id AND sequence=NEW.sequence
   AND subject_id=NEW.subject_id AND status=NEW.status)
BEGIN SELECT RAISE(ABORT,'Invalid candidate projection advance'); END;
CREATE TRIGGER mind_memory_candidate_project AFTER INSERT ON mind_memory_candidate_events
BEGIN
 INSERT INTO mind_memory_candidate_heads SELECT NEW.candidate_id,NEW.sequence,NEW.subject_id,NEW.status WHERE NEW.sequence=1;
 UPDATE mind_memory_candidate_heads SET sequence=NEW.sequence,status=NEW.status WHERE id=NEW.candidate_id AND NEW.sequence=2;
END;
CREATE TRIGGER mind_memory_versions_no_replace BEFORE INSERT ON mind_memory_versions
WHEN EXISTS(SELECT 1 FROM mind_memory_versions WHERE (id=NEW.id AND version=NEW.version) OR commit_id=NEW.commit_id OR manifest_id=NEW.manifest_id)
BEGIN SELECT RAISE(ABORT,'Immutable Memory owner history cannot be replaced'); END;
CREATE TRIGGER mind_memory_versions_no_update BEFORE UPDATE ON mind_memory_versions
BEGIN SELECT RAISE(ABORT,'Immutable Memory owner history'); END;
CREATE TRIGGER mind_memory_versions_no_delete BEFORE DELETE ON mind_memory_versions
BEGIN SELECT RAISE(ABORT,'Immutable Memory owner history'); END;
CREATE TRIGGER mind_memory_candidates_no_replace BEFORE INSERT ON mind_memory_candidates
WHEN EXISTS(SELECT 1 FROM mind_memory_candidates WHERE id=NEW.id OR commit_id=NEW.commit_id OR manifest_id=NEW.manifest_id)
BEGIN SELECT RAISE(ABORT,'Immutable Memory owner history cannot be replaced'); END;
CREATE TRIGGER mind_memory_candidates_no_update BEFORE UPDATE ON mind_memory_candidates
BEGIN SELECT RAISE(ABORT,'Immutable Memory owner history'); END;
CREATE TRIGGER mind_memory_candidates_no_delete BEFORE DELETE ON mind_memory_candidates
BEGIN SELECT RAISE(ABORT,'Immutable Memory owner history'); END;
CREATE TRIGGER mind_memory_candidate_events_no_replace BEFORE INSERT ON mind_memory_candidate_events
WHEN EXISTS(SELECT 1 FROM mind_memory_candidate_events WHERE id=NEW.id OR (candidate_id=NEW.candidate_id AND sequence=NEW.sequence) OR commit_id=NEW.commit_id OR manifest_id=NEW.manifest_id)
BEGIN SELECT RAISE(ABORT,'Immutable Memory owner history cannot be replaced'); END;
CREATE TRIGGER mind_memory_candidate_events_no_update BEFORE UPDATE ON mind_memory_candidate_events
BEGIN SELECT RAISE(ABORT,'Immutable Memory owner history'); END;
CREATE TRIGGER mind_memory_candidate_events_no_delete BEFORE DELETE ON mind_memory_candidate_events
BEGIN SELECT RAISE(ABORT,'Immutable Memory owner history'); END;
CREATE TRIGGER mind_memory_uses_no_replace BEFORE INSERT ON mind_memory_uses
WHEN EXISTS(SELECT 1 FROM mind_memory_uses WHERE scene_id=NEW.scene_id OR commit_id=NEW.commit_id OR turn_id=NEW.turn_id)
BEGIN SELECT RAISE(ABORT,'Immutable Memory owner history cannot be replaced'); END;
CREATE TRIGGER mind_memory_uses_no_update BEFORE UPDATE ON mind_memory_uses
BEGIN SELECT RAISE(ABORT,'Immutable Memory owner history'); END;
CREATE TRIGGER mind_memory_uses_no_delete BEFORE DELETE ON mind_memory_uses
BEGIN SELECT RAISE(ABORT,'Immutable Memory owner history'); END;
CREATE TRIGGER mind_memory_heads_no_delete BEFORE DELETE ON mind_memory_heads
BEGIN SELECT RAISE(ABORT,'Memory projection cannot be deleted'); END;
CREATE TRIGGER mind_memory_candidate_heads_no_delete BEFORE DELETE ON mind_memory_candidate_heads
BEGIN SELECT RAISE(ABORT,'Memory projection cannot be deleted'); END;
