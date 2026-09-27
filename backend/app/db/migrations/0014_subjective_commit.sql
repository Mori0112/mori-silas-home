-- F1-7 immutable owner records; no caller-controlled current-state projection.
CREATE TABLE mind_subjective_commits (
 id TEXT PRIMARY KEY, scene_id TEXT NOT NULL UNIQUE REFERENCES mind_scenes(id),
 subject_id TEXT NOT NULL REFERENCES mind_subjects(id),
 decision_id TEXT NOT NULL UNIQUE REFERENCES mind_decisions(id) DEFERRABLE INITIALLY DEFERRED,
 data_json TEXT NOT NULL CHECK(json_valid(data_json) AND length(CAST(data_json AS BLOB))<=131072),
 digest TEXT NOT NULL CHECK(length(digest)=64)
) WITHOUT ROWID;
CREATE TABLE mind_decisions (
 id TEXT PRIMARY KEY, commit_id TEXT NOT NULL UNIQUE REFERENCES mind_subjective_commits(id) DEFERRABLE INITIALLY DEFERRED,
 subject_id TEXT NOT NULL REFERENCES mind_subjects(id),
 manifest_id TEXT NOT NULL UNIQUE REFERENCES mind_dependency_manifests(operation_id),
 data_json TEXT NOT NULL CHECK(json_valid(data_json) AND length(CAST(data_json AS BLOB))<=65536),
 digest TEXT NOT NULL CHECK(length(digest)=64)
) WITHOUT ROWID;
CREATE TABLE mind_decision_scope_events (
 subject_id TEXT NOT NULL REFERENCES mind_subjects(id), scope TEXT NOT NULL,
 generation INTEGER NOT NULL CHECK(typeof(generation)='integer' AND generation>0),
 event_id TEXT NOT NULL UNIQUE,
 data_json TEXT NOT NULL CHECK(json_valid(data_json) AND length(CAST(data_json AS BLOB))<=4096),
 digest TEXT NOT NULL CHECK(length(digest)=64),
 PRIMARY KEY(subject_id,scope,generation)
) WITHOUT ROWID;
CREATE TABLE mind_decision_uses (
 turn_id TEXT PRIMARY KEY REFERENCES turns(id),
 decision_id TEXT NOT NULL REFERENCES mind_decisions(id),
 data_json TEXT NOT NULL CHECK(json_valid(data_json) AND length(CAST(data_json AS BLOB))<=16384),
 digest TEXT NOT NULL CHECK(length(digest)=64)
) WITHOUT ROWID;
CREATE INDEX mind_decision_scene_lookup ON mind_decisions(json_extract(data_json,'$.scene'));
CREATE INDEX mind_scene_attempt_readback ON mind_scene_events(scene_id,
 json_extract(state_json,'$.attempt'),json_extract(state_json,'$.fence'));
CREATE TRIGGER mind_decision_scope_sequence BEFORE INSERT ON mind_decision_scope_events
WHEN NEW.generation != COALESCE((SELECT MAX(generation) FROM mind_decision_scope_events
 WHERE subject_id=NEW.subject_id AND scope=NEW.scope),0)+1
BEGIN SELECT RAISE(ABORT,'Scope requires next generation'); END;
CREATE TRIGGER mind_subjective_commits_no_replace BEFORE INSERT ON mind_subjective_commits
WHEN EXISTS(SELECT 1 FROM mind_subjective_commits WHERE id=NEW.id OR scene_id=NEW.scene_id OR decision_id=NEW.decision_id)
BEGIN SELECT RAISE(ABORT,'Immutable owner record cannot be replaced'); END;
CREATE TRIGGER mind_subjective_commits_no_update BEFORE UPDATE ON mind_subjective_commits
BEGIN SELECT RAISE(ABORT,'Immutable owner history'); END;
CREATE TRIGGER mind_subjective_commits_no_delete BEFORE DELETE ON mind_subjective_commits
BEGIN SELECT RAISE(ABORT,'Immutable owner history'); END;
CREATE TRIGGER mind_decisions_no_replace BEFORE INSERT ON mind_decisions
WHEN EXISTS(SELECT 1 FROM mind_decisions WHERE id=NEW.id OR commit_id=NEW.commit_id OR manifest_id=NEW.manifest_id)
BEGIN SELECT RAISE(ABORT,'Immutable owner record cannot be replaced'); END;
CREATE TRIGGER mind_decisions_no_update BEFORE UPDATE ON mind_decisions
BEGIN SELECT RAISE(ABORT,'Immutable owner history'); END;
CREATE TRIGGER mind_decisions_no_delete BEFORE DELETE ON mind_decisions
BEGIN SELECT RAISE(ABORT,'Immutable owner history'); END;
CREATE TRIGGER mind_decision_scope_events_no_replace BEFORE INSERT ON mind_decision_scope_events
WHEN EXISTS(SELECT 1 FROM mind_decision_scope_events WHERE event_id=NEW.event_id OR (subject_id=NEW.subject_id AND scope=NEW.scope AND generation=NEW.generation))
BEGIN SELECT RAISE(ABORT,'Immutable owner record cannot be replaced'); END;
CREATE TRIGGER mind_decision_scope_events_no_update BEFORE UPDATE ON mind_decision_scope_events
BEGIN SELECT RAISE(ABORT,'Immutable owner history'); END;
CREATE TRIGGER mind_decision_scope_events_no_delete BEFORE DELETE ON mind_decision_scope_events
BEGIN SELECT RAISE(ABORT,'Immutable owner history'); END;
CREATE TRIGGER mind_decision_uses_no_replace BEFORE INSERT ON mind_decision_uses
WHEN EXISTS(SELECT 1 FROM mind_decision_uses WHERE turn_id=NEW.turn_id)
BEGIN SELECT RAISE(ABORT,'Immutable owner record cannot be replaced'); END;
CREATE TRIGGER mind_decision_uses_no_update BEFORE UPDATE ON mind_decision_uses
BEGIN SELECT RAISE(ABORT,'Immutable owner history'); END;
CREATE TRIGGER mind_decision_uses_no_delete BEFORE DELETE ON mind_decision_uses
BEGIN SELECT RAISE(ABORT,'Immutable owner history'); END;
