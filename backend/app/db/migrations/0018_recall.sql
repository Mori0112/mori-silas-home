-- F2-3: request/page evidence only, never a second Memory/chat text owner.
-- New migration; 0001-0017 remain byte-for-byte unchanged.
CREATE TABLE mind_recall_requests (
 id TEXT PRIMARY KEY,
 scene_id TEXT NOT NULL UNIQUE REFERENCES mind_scenes(id),
 subject_id TEXT NOT NULL REFERENCES mind_subjects(id),
 data_json TEXT NOT NULL CHECK(json_valid(data_json) AND length(CAST(data_json AS BLOB))<=16384),
 digest TEXT NOT NULL CHECK(length(digest)=64),
 CHECK(COALESCE(json_extract(data_json,'$.contract')='recall-acceptance-v1'
   AND json_extract(data_json,'$.id')=id AND json_extract(data_json,'$.scene')=scene_id
   AND json_extract(data_json,'$.subject')=subject_id,0))
) WITHOUT ROWID;
CREATE TRIGGER mind_recall_requests_no_replace BEFORE INSERT ON mind_recall_requests
WHEN EXISTS(SELECT 1 FROM mind_recall_requests WHERE id=NEW.id OR scene_id=NEW.scene_id)
BEGIN SELECT RAISE(ABORT,'Immutable Recall acceptance'); END;
CREATE TRIGGER mind_recall_requests_no_update BEFORE UPDATE ON mind_recall_requests
BEGIN SELECT RAISE(ABORT,'Immutable Recall acceptance'); END;
CREATE TRIGGER mind_recall_requests_no_delete BEFORE DELETE ON mind_recall_requests
BEGIN SELECT RAISE(ABORT,'Immutable Recall acceptance'); END;

CREATE TABLE mind_recall_events (
 request_id TEXT NOT NULL REFERENCES mind_recall_requests(id),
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

-- No full-text/body mirror. These ordinary indexes only narrow owner/range.
CREATE INDEX mind_memory_recall_subject ON mind_memory_versions(subject_id,id,version);
CREATE INDEX mind_memory_recall_occurred ON mind_memory_versions(subject_id,json_extract(data_json,'$.occurred_at_ms'),id,version);
CREATE INDEX mind_memory_recall_accepted ON mind_memory_versions(subject_id,json_extract(data_json,'$.accepted_at_ms'),id,version);
