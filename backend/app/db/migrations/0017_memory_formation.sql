-- F2-2 unpublished B1 candidate. No original migration is changed.
-- G3 compatibility probe: the original canonical header, not a parallel owner.
CREATE TEMP TABLE f2_2_commit_copy AS
 SELECT id,scene_id,subject_id,decision_id,data_json,digest FROM mind_subjective_commits;
CREATE TEMP TABLE f2_2_use_copy AS
 SELECT scene_id,commit_id,turn_id,data_json,digest FROM mind_memory_uses;
-- This immediate child must be preserved before replacing its parent.
DROP TABLE mind_memory_uses;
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
    AND json_extract(data_json,'$.output.effects[0].operation') IN ('create','defer','adopt','revise','retire-deferred'))
   OR
   (json_extract(data_json,'$.contract')='formation-memory-commit-v1' AND decision_id IS NULL
    AND json_type(data_json,'$.decision')='null'
    AND json_extract(data_json,'$.output.contract')='controlled-formation-output-v1'
    AND json_array_length(data_json,'$.output.effects')=1
    AND json_extract(data_json,'$.output.effects[0].type')='formation-memory-operation-v1'
    AND json_extract(data_json,'$.output.effects[0].operation') IN ('create','defer'))
   OR
   (json_extract(data_json,'$.contract')='formation-continuation-commit-v1' AND decision_id IS NULL
    AND json_type(data_json,'$.decision')='null'
    AND json_extract(data_json,'$.output.contract')='controlled-formation-continuation-output-v1'
    AND json_array_length(data_json,'$.output.effects')=1
    AND json_extract(data_json,'$.output.effects[0].type')='memory-operation-v1'
    AND json_extract(data_json,'$.output.effects[0].operation') IN ('adopt','revise','retire-deferred')),
   0))
) WITHOUT ROWID;
INSERT INTO mind_subjective_commits(id,scene_id,subject_id,decision_id,data_json,digest)
 SELECT id,scene_id,subject_id,decision_id,data_json,digest FROM f2_2_commit_copy;
DROP TABLE f2_2_commit_copy;
CREATE TRIGGER mind_subjective_commits_no_replace BEFORE INSERT ON mind_subjective_commits
WHEN EXISTS(SELECT 1 FROM mind_subjective_commits WHERE id=NEW.id OR scene_id=NEW.scene_id OR decision_id=NEW.decision_id)
BEGIN SELECT RAISE(ABORT,'Immutable owner record cannot be replaced'); END;
CREATE TRIGGER mind_subjective_commits_no_update BEFORE UPDATE ON mind_subjective_commits
BEGIN SELECT RAISE(ABORT,'Immutable owner history'); END;
CREATE TRIGGER mind_subjective_commits_no_delete BEFORE DELETE ON mind_subjective_commits
BEGIN SELECT RAISE(ABORT,'Immutable owner history'); END;

-- Identical 0016 child definition, including its immediate FK and nullable turn.
CREATE TABLE mind_memory_uses (
 scene_id TEXT PRIMARY KEY REFERENCES mind_scenes(id),
 commit_id TEXT NOT NULL UNIQUE REFERENCES mind_subjective_commits(id),
 turn_id TEXT UNIQUE REFERENCES turns(id),
 data_json TEXT NOT NULL CHECK(json_valid(data_json) AND length(CAST(data_json AS BLOB))<=16384),
 digest TEXT NOT NULL CHECK(length(digest)=64)
) WITHOUT ROWID;
INSERT INTO mind_memory_uses(scene_id,commit_id,turn_id,data_json,digest)
 SELECT scene_id,commit_id,turn_id,data_json,digest FROM f2_2_use_copy;
DROP TABLE f2_2_use_copy;
CREATE TRIGGER mind_memory_uses_no_replace BEFORE INSERT ON mind_memory_uses
WHEN EXISTS(SELECT 1 FROM mind_memory_uses WHERE scene_id=NEW.scene_id OR commit_id=NEW.commit_id OR turn_id=NEW.turn_id)
BEGIN SELECT RAISE(ABORT,'Immutable Memory owner history cannot be replaced'); END;
CREATE TRIGGER mind_memory_uses_no_update BEFORE UPDATE ON mind_memory_uses
BEGIN SELECT RAISE(ABORT,'Immutable Memory owner history'); END;
CREATE TRIGGER mind_memory_uses_no_delete BEFORE DELETE ON mind_memory_uses
BEGIN SELECT RAISE(ABORT,'Immutable Memory owner history'); END;

-- Home owns the acceptance witness; it contains no duplicate reply body.
CREATE TABLE home_reply_acceptances (
 turn_id TEXT PRIMARY KEY REFERENCES turns(id),
 data_json TEXT NOT NULL CHECK(json_valid(data_json) AND length(CAST(data_json AS BLOB))<=16384),
 digest TEXT NOT NULL CHECK(length(digest)=64)
) WITHOUT ROWID;
CREATE TRIGGER home_reply_acceptances_no_replace BEFORE INSERT ON home_reply_acceptances
WHEN EXISTS(SELECT 1 FROM home_reply_acceptances WHERE turn_id=NEW.turn_id)
BEGIN SELECT RAISE(ABORT,'Immutable Home acceptance'); END;
CREATE TRIGGER home_reply_acceptances_no_update BEFORE UPDATE ON home_reply_acceptances
BEGIN SELECT RAISE(ABORT,'Immutable Home acceptance'); END;
CREATE TRIGGER home_reply_acceptances_no_delete BEFORE DELETE ON home_reply_acceptances
BEGIN SELECT RAISE(ABORT,'Immutable Home acceptance'); END;

-- First authorized source capture, distinct from the earlier Home acceptance.
CREATE TABLE mind_reply_bindings (
 id TEXT PRIMARY KEY,
 subject_id TEXT NOT NULL REFERENCES mind_subjects(id),
 message_id TEXT NOT NULL REFERENCES messages(id),
 turn_id TEXT NOT NULL REFERENCES home_reply_acceptances(turn_id),
 data_json TEXT NOT NULL CHECK(json_valid(data_json) AND length(CAST(data_json AS BLOB))<=16384),
 digest TEXT NOT NULL CHECK(length(digest)=64),
 UNIQUE(subject_id,message_id)
) WITHOUT ROWID;
CREATE TRIGGER mind_reply_bindings_no_replace BEFORE INSERT ON mind_reply_bindings
WHEN EXISTS(SELECT 1 FROM mind_reply_bindings WHERE id=NEW.id OR (subject_id=NEW.subject_id AND message_id=NEW.message_id))
BEGIN SELECT RAISE(ABORT,'Immutable reply binding'); END;
CREATE TRIGGER mind_reply_bindings_no_update BEFORE UPDATE ON mind_reply_bindings
BEGIN SELECT RAISE(ABORT,'Immutable reply binding'); END;
CREATE TRIGGER mind_reply_bindings_no_delete BEFORE DELETE ON mind_reply_bindings
BEGIN SELECT RAISE(ABORT,'Immutable reply binding'); END;

-- Neutral source coverage only. Bodies remain with their canonical owners.
CREATE TABLE mind_formation_materials (
 id TEXT NOT NULL,
 version INTEGER NOT NULL CHECK(typeof(version)='integer' AND version=1),
 subject_id TEXT NOT NULL REFERENCES mind_subjects(id),
 manifest_id TEXT NOT NULL UNIQUE REFERENCES mind_dependency_manifests(operation_id),
 data_json TEXT NOT NULL CHECK(json_valid(data_json) AND length(CAST(data_json AS BLOB))<=65536),
 digest TEXT NOT NULL CHECK(length(digest)=64),
 PRIMARY KEY(id,version)
) WITHOUT ROWID;
CREATE TRIGGER mind_formation_materials_no_replace BEFORE INSERT ON mind_formation_materials
WHEN EXISTS(SELECT 1 FROM mind_formation_materials WHERE (id=NEW.id AND version=NEW.version) OR manifest_id=NEW.manifest_id)
BEGIN SELECT RAISE(ABORT,'Immutable material coverage'); END;
CREATE TRIGGER mind_formation_materials_no_update BEFORE UPDATE ON mind_formation_materials
BEGIN SELECT RAISE(ABORT,'Immutable material coverage'); END;
CREATE TRIGGER mind_formation_materials_no_delete BEFORE DELETE ON mind_formation_materials
BEGIN SELECT RAISE(ABORT,'Immutable material coverage'); END;

CREATE TABLE mind_formation_results (
 scene_id TEXT PRIMARY KEY REFERENCES mind_scenes(id),
 subject_id TEXT NOT NULL REFERENCES mind_subjects(id),
 commit_id TEXT UNIQUE REFERENCES mind_subjective_commits(id),
 data_json TEXT NOT NULL CHECK(json_valid(data_json) AND length(CAST(data_json AS BLOB))<=131072),
 digest TEXT NOT NULL CHECK(length(digest)=64)
) WITHOUT ROWID;
CREATE TRIGGER mind_formation_results_no_replace BEFORE INSERT ON mind_formation_results
WHEN EXISTS(SELECT 1 FROM mind_formation_results WHERE scene_id=NEW.scene_id OR commit_id=NEW.commit_id)
BEGIN SELECT RAISE(ABORT,'Immutable processing result'); END;
CREATE TRIGGER mind_formation_results_no_update BEFORE UPDATE ON mind_formation_results
BEGIN SELECT RAISE(ABORT,'Immutable processing result'); END;
CREATE TRIGGER mind_formation_results_no_delete BEFORE DELETE ON mind_formation_results
BEGIN SELECT RAISE(ABORT,'Immutable processing result'); END;
CREATE TABLE mind_formation_uses (
 scene_id TEXT PRIMARY KEY REFERENCES mind_formation_results(scene_id),
 turn_id TEXT UNIQUE REFERENCES turns(id),
 data_json TEXT NOT NULL CHECK(json_valid(data_json) AND length(CAST(data_json AS BLOB))<=16384),
 digest TEXT NOT NULL CHECK(length(digest)=64)
) WITHOUT ROWID;
CREATE TRIGGER mind_formation_uses_no_replace BEFORE INSERT ON mind_formation_uses
WHEN EXISTS(SELECT 1 FROM mind_formation_uses WHERE scene_id=NEW.scene_id OR turn_id=NEW.turn_id)
BEGIN SELECT RAISE(ABORT,'Immutable processing use'); END;
CREATE TRIGGER mind_formation_uses_no_update BEFORE UPDATE ON mind_formation_uses
BEGIN SELECT RAISE(ABORT,'Immutable processing use'); END;
CREATE TRIGGER mind_formation_uses_no_delete BEFORE DELETE ON mind_formation_uses
BEGIN SELECT RAISE(ABORT,'Immutable processing use'); END;

-- Finite source work and append-only progress, not a scheduler or Mind owner.
CREATE TABLE mind_formation_work (
 id TEXT PRIMARY KEY,
 subject_id TEXT NOT NULL REFERENCES mind_subjects(id),
 data_json TEXT NOT NULL CHECK(json_valid(data_json) AND length(CAST(data_json AS BLOB))<=65536),
 digest TEXT NOT NULL CHECK(length(digest)=64)
) WITHOUT ROWID;
CREATE TRIGGER mind_formation_work_no_replace BEFORE INSERT ON mind_formation_work
WHEN EXISTS(SELECT 1 FROM mind_formation_work WHERE id=NEW.id)
BEGIN SELECT RAISE(ABORT,'Immutable formation work'); END;
CREATE TRIGGER mind_formation_work_no_update BEFORE UPDATE ON mind_formation_work
BEGIN SELECT RAISE(ABORT,'Immutable formation work'); END;
CREATE TRIGGER mind_formation_work_no_delete BEFORE DELETE ON mind_formation_work
BEGIN SELECT RAISE(ABORT,'Immutable formation work'); END;
CREATE TABLE mind_formation_pages (
 work_id TEXT NOT NULL REFERENCES mind_formation_work(id),
 cursor INTEGER NOT NULL CHECK(typeof(cursor)='integer' AND cursor BETWEEN 0 AND 127),
 data_json TEXT NOT NULL CHECK(json_valid(data_json) AND length(CAST(data_json AS BLOB))<=4096),
 digest TEXT NOT NULL CHECK(length(digest)=64),
 PRIMARY KEY(work_id,cursor)
) WITHOUT ROWID;
CREATE TRIGGER mind_formation_pages_no_replace BEFORE INSERT ON mind_formation_pages
WHEN EXISTS(SELECT 1 FROM mind_formation_pages WHERE work_id=NEW.work_id AND cursor=NEW.cursor)
BEGIN SELECT RAISE(ABORT,'Immutable formation page'); END;
CREATE TRIGGER mind_formation_pages_no_update BEFORE UPDATE ON mind_formation_pages
BEGIN SELECT RAISE(ABORT,'Immutable formation page'); END;
CREATE TRIGGER mind_formation_pages_no_delete BEFORE DELETE ON mind_formation_pages
BEGIN SELECT RAISE(ABORT,'Immutable formation page'); END;
CREATE TABLE mind_formation_opportunities (
 id TEXT PRIMARY KEY,
 subject_id TEXT NOT NULL REFERENCES mind_subjects(id),
 data_json TEXT NOT NULL CHECK(json_valid(data_json) AND length(CAST(data_json AS BLOB))<=4096),
 digest TEXT NOT NULL CHECK(length(digest)=64)
) WITHOUT ROWID;
CREATE TRIGGER mind_formation_opportunities_no_replace BEFORE INSERT ON mind_formation_opportunities
WHEN EXISTS(SELECT 1 FROM mind_formation_opportunities WHERE id=NEW.id)
BEGIN SELECT RAISE(ABORT,'Immutable recognition opportunity'); END;
CREATE TRIGGER mind_formation_opportunities_no_update BEFORE UPDATE ON mind_formation_opportunities
BEGIN SELECT RAISE(ABORT,'Immutable recognition opportunity'); END;
CREATE TRIGGER mind_formation_opportunities_no_delete BEFORE DELETE ON mind_formation_opportunities
BEGIN SELECT RAISE(ABORT,'Immutable recognition opportunity'); END;

CREATE TABLE mind_formation_coverage (
 subject_id TEXT NOT NULL REFERENCES mind_subjects(id),
 source_key TEXT NOT NULL,
 material_id TEXT NOT NULL,
 material_version INTEGER NOT NULL CHECK(material_version=1),
 data_json TEXT NOT NULL CHECK(json_valid(data_json) AND length(CAST(data_json AS BLOB))<=4096),
 digest TEXT NOT NULL CHECK(length(digest)=64),
 PRIMARY KEY(subject_id,source_key),
 FOREIGN KEY(material_id,material_version) REFERENCES mind_formation_materials(id,version)
) WITHOUT ROWID;
CREATE TRIGGER mind_formation_coverage_no_replace BEFORE INSERT ON mind_formation_coverage
WHEN EXISTS(SELECT 1 FROM mind_formation_coverage WHERE subject_id=NEW.subject_id AND source_key=NEW.source_key)
BEGIN SELECT RAISE(ABORT,'Immutable first offering coverage'); END;
CREATE TRIGGER mind_formation_coverage_no_update BEFORE UPDATE ON mind_formation_coverage
BEGIN SELECT RAISE(ABORT,'Immutable first offering coverage'); END;
CREATE TRIGGER mind_formation_coverage_no_delete BEFORE DELETE ON mind_formation_coverage
BEGIN SELECT RAISE(ABORT,'Immutable first offering coverage'); END;
