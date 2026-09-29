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
