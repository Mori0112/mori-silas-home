-- F2-4: versioned Recall acceptance and Scene-owned call references, not bodies.
-- 0001-0018 are unchanged. Rebuild the FK pair within the migrator transaction.
CREATE TABLE mind_recall_requests_v19 (
 id TEXT PRIMARY KEY,
 scene_id TEXT NOT NULL UNIQUE REFERENCES mind_scenes(id),
 subject_id TEXT NOT NULL REFERENCES mind_subjects(id),
 data_json TEXT NOT NULL CHECK(json_valid(data_json) AND length(CAST(data_json AS BLOB))<=16384),
 digest TEXT NOT NULL CHECK(length(digest)=64),
 CHECK(COALESCE(json_extract(data_json,'$.contract') IN ('recall-acceptance-v1','context-recall-acceptance-v1')
  AND json_extract(data_json,'$.id')=id AND json_extract(data_json,'$.scene')=scene_id
  AND json_extract(data_json,'$.subject')=subject_id,0))
) WITHOUT ROWID;
CREATE TABLE mind_recall_events_v19 (
 request_id TEXT NOT NULL REFERENCES mind_recall_requests_v19(id),
 sequence INTEGER NOT NULL CHECK(typeof(sequence)='integer' AND sequence BETWEEN 1 AND 96),
 id TEXT NOT NULL UNIQUE,
 attempt TEXT NOT NULL,
 stage TEXT NOT NULL CHECK(stage IN ('started','supplied','failed')),
 data_json TEXT NOT NULL CHECK(json_valid(data_json) AND length(CAST(data_json AS BLOB))<=131072),
 digest TEXT NOT NULL CHECK(length(digest)=64),
 PRIMARY KEY(request_id,sequence), UNIQUE(request_id,attempt,stage),
 CHECK(COALESCE(json_extract(data_json,'$.contract')='recall-page-event-v1'
   AND json_extract(data_json,'$.request')=request_id AND json_extract(data_json,'$.sequence')=sequence
   AND json_extract(data_json,'$.id')=id AND json_extract(data_json,'$.attempt')=attempt
   AND json_extract(data_json,'$.stage')=stage,0))
) WITHOUT ROWID;
INSERT INTO mind_recall_requests_v19 SELECT * FROM mind_recall_requests;
INSERT INTO mind_recall_events_v19 SELECT * FROM mind_recall_events;
DROP TABLE mind_recall_events;
DROP TABLE mind_recall_requests;
ALTER TABLE mind_recall_requests_v19 RENAME TO mind_recall_requests;
ALTER TABLE mind_recall_events_v19 RENAME TO mind_recall_events;
CREATE TRIGGER mind_recall_requests_no_replace BEFORE INSERT ON mind_recall_requests
WHEN EXISTS(SELECT 1 FROM mind_recall_requests WHERE id=NEW.id OR scene_id=NEW.scene_id)
BEGIN SELECT RAISE(ABORT,'Immutable Recall acceptance'); END;
CREATE TRIGGER mind_recall_requests_no_update BEFORE UPDATE ON mind_recall_requests
BEGIN SELECT RAISE(ABORT,'Immutable Recall acceptance'); END;
CREATE TRIGGER mind_recall_requests_no_delete BEFORE DELETE ON mind_recall_requests
BEGIN SELECT RAISE(ABORT,'Immutable Recall acceptance'); END;
CREATE TRIGGER mind_recall_events_no_replace BEFORE INSERT ON mind_recall_events
WHEN EXISTS(SELECT 1 FROM mind_recall_events WHERE id=NEW.id
 OR (request_id=NEW.request_id AND sequence=NEW.sequence)
 OR (request_id=NEW.request_id AND attempt=NEW.attempt AND stage=NEW.stage))
BEGIN SELECT RAISE(ABORT,'Immutable Recall event'); END;
CREATE TRIGGER mind_recall_events_sequence BEFORE INSERT ON mind_recall_events
WHEN NEW.sequence<>COALESCE((SELECT MAX(sequence)+1 FROM mind_recall_events WHERE request_id=NEW.request_id),1)
BEGIN SELECT RAISE(ABORT,'Non-contiguous Recall event'); END;
CREATE TRIGGER mind_recall_events_no_update BEFORE UPDATE ON mind_recall_events
BEGIN SELECT RAISE(ABORT,'Immutable Recall event'); END;
CREATE TRIGGER mind_recall_events_no_delete BEFORE DELETE ON mind_recall_events
BEGIN SELECT RAISE(ABORT,'Immutable Recall event'); END;

CREATE TABLE mind_context_calls (
 scene_id TEXT NOT NULL REFERENCES mind_scenes(id),
 phase TEXT NOT NULL CHECK(phase IN ('g0','g1')),
 attempt INTEGER NOT NULL CHECK(typeof(attempt)='integer' AND attempt BETWEEN 1 AND 129),
 subject_id TEXT NOT NULL REFERENCES mind_subjects(id),
 data_json TEXT NOT NULL CHECK(json_valid(data_json) AND length(CAST(data_json AS BLOB))<=65536),
 digest TEXT NOT NULL CHECK(length(digest)=64),
 PRIMARY KEY(scene_id,phase,attempt),
 CHECK(COALESCE(json_extract(data_json,'$.contract')='context-call-v1'
  AND json_extract(data_json,'$.scene')=scene_id AND json_extract(data_json,'$.phase')=phase
  AND json_extract(data_json,'$.home_attempt')=attempt
  AND json_extract(data_json,'$.subject')=subject_id,0))
) WITHOUT ROWID;
CREATE TRIGGER mind_context_calls_no_replace BEFORE INSERT ON mind_context_calls
WHEN EXISTS(SELECT 1 FROM mind_context_calls WHERE scene_id=NEW.scene_id AND phase=NEW.phase AND attempt=NEW.attempt)
BEGIN SELECT RAISE(ABORT,'Immutable Context call'); END;
CREATE TRIGGER mind_context_calls_no_update BEFORE UPDATE ON mind_context_calls
BEGIN SELECT RAISE(ABORT,'Immutable Context call'); END;
CREATE TRIGGER mind_context_calls_no_delete BEFORE DELETE ON mind_context_calls
BEGIN SELECT RAISE(ABORT,'Immutable Context call'); END;
CREATE TABLE mind_context_uses (
 scene_id TEXT PRIMARY KEY REFERENCES mind_scenes(id),
 subject_id TEXT NOT NULL REFERENCES mind_subjects(id),
 data_json TEXT NOT NULL CHECK(json_valid(data_json) AND length(CAST(data_json AS BLOB))<=4096),
 digest TEXT NOT NULL CHECK(length(digest)=64),
 CHECK(COALESCE(json_extract(data_json,'$.contract')='context-use-v1'
  AND json_extract(data_json,'$.scene')=scene_id AND json_extract(data_json,'$.subject')=subject_id,0))
) WITHOUT ROWID;
CREATE TRIGGER mind_context_uses_no_replace BEFORE INSERT ON mind_context_uses
WHEN EXISTS(SELECT 1 FROM mind_context_uses WHERE scene_id=NEW.scene_id)
BEGIN SELECT RAISE(ABORT,'Immutable Context use'); END;
CREATE TRIGGER mind_context_uses_no_update BEFORE UPDATE ON mind_context_uses
BEGIN SELECT RAISE(ABORT,'Immutable Context use'); END;
CREATE TRIGGER mind_context_uses_no_delete BEFORE DELETE ON mind_context_uses
BEGIN SELECT RAISE(ABORT,'Immutable Context use'); END;
