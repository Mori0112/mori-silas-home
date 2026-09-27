-- Scene owner history and checked projections. Home delegation is Home-owned.
ALTER TABLE turns ADD COLUMN execution_protocol TEXT NOT NULL DEFAULT 'home-v1'
    CHECK(execution_protocol IN ('home-v1','scene-v1'));
CREATE INDEX turns_scene_recovery ON turns(execution_protocol,id);
CREATE TRIGGER turns_scene_protocol_immutable BEFORE UPDATE ON turns
WHEN NEW.execution_protocol != OLD.execution_protocol
 OR (OLD.execution_protocol='scene-v1' AND (NEW.id!=OLD.id OR NEW.rowid!=OLD.rowid
     OR NEW.session_id!=OLD.session_id OR NEW.client_turn_id!=OLD.client_turn_id
     OR NEW.request_hash!=OLD.request_hash OR NEW.kind!=OLD.kind))
BEGIN SELECT RAISE(ABORT, 'Home Scene delegation is immutable'); END;
CREATE TRIGGER turns_scene_no_replace BEFORE INSERT ON turns
WHEN EXISTS(SELECT 1 FROM turns WHERE execution_protocol='scene-v1'
    AND (id=NEW.id OR rowid=NEW.rowid OR (session_id=NEW.session_id AND client_turn_id=NEW.client_turn_id)))
BEGIN SELECT RAISE(ABORT, 'Home Scene delegation cannot be replaced'); END;
CREATE TRIGGER turns_scene_no_delete BEFORE DELETE ON turns WHEN OLD.execution_protocol='scene-v1'
BEGIN SELECT RAISE(ABORT, 'Home Scene delegation cannot be removed'); END;

CREATE TABLE mind_scene_events (
    seq INTEGER PRIMARY KEY CHECK(typeof(seq)='integer' AND seq>0),
    scene_id TEXT NOT NULL,
    subject_id TEXT NOT NULL REFERENCES mind_subjects(id),
    command_json TEXT NOT NULL CHECK(json_valid(command_json) AND length(CAST(command_json AS BLOB))<=2228224),
    state_json TEXT NOT NULL CHECK(json_valid(state_json) AND length(CAST(state_json AS BLOB))<=65536),
    digest TEXT NOT NULL CHECK(length(digest)=64)
) WITHOUT ROWID;
CREATE INDEX mind_scene_history ON mind_scene_events(scene_id,seq);
CREATE INDEX mind_scene_admission_lookup ON mind_evidence_admission_obligations(settled_home_turn_id)
    WHERE state='settled';
CREATE TABLE mind_scenes (
    id TEXT PRIMARY KEY,
    subject_id TEXT NOT NULL REFERENCES mind_subjects(id),
    data_json TEXT NOT NULL CHECK(json_valid(data_json)),
    event_seq INTEGER NOT NULL REFERENCES mind_scene_events(seq)
) WITHOUT ROWID;
CREATE UNIQUE INDEX mind_scene_active_subject ON mind_scenes(subject_id)
    WHERE json_extract(data_json,'$.status') IN ('preparing','running');
CREATE UNIQUE INDEX mind_scene_home_turn ON mind_scenes(json_extract(data_json,'$.home_turn'))
    WHERE json_extract(data_json,'$.home_turn') IS NOT NULL;
CREATE TABLE mind_scene_inputs (
    scene_id TEXT PRIMARY KEY REFERENCES mind_scenes(id),
    data_json TEXT NOT NULL CHECK(json_valid(data_json) AND length(CAST(data_json AS BLOB))<=2228224),
    event_seq INTEGER NOT NULL REFERENCES mind_scene_events(seq)
) WITHOUT ROWID;
CREATE TRIGGER mind_scene_events_insert BEFORE INSERT ON mind_scene_events
WHEN EXISTS(SELECT 1 FROM mind_scene_events WHERE seq=NEW.seq)
 OR NEW.seq!=COALESCE((SELECT MAX(seq) FROM mind_scene_events),0)+1
 OR json_extract(NEW.command_json,'$.scene')!=NEW.scene_id
 OR json_extract(NEW.state_json,'$.id')!=NEW.scene_id
 OR json_extract(NEW.state_json,'$.subject')!=NEW.subject_id
 OR json_extract(NEW.state_json,'$.version')!=COALESCE(
    (SELECT json_extract(data_json,'$.version') FROM mind_scenes WHERE id=NEW.scene_id),0)+1
BEGIN SELECT RAISE(ABORT, 'Invalid Scene event append'); END;
CREATE TRIGGER mind_scene_events_no_update BEFORE UPDATE ON mind_scene_events
BEGIN SELECT RAISE(ABORT, 'Scene history is immutable'); END;
CREATE TRIGGER mind_scene_events_no_delete BEFORE DELETE ON mind_scene_events
BEGIN SELECT RAISE(ABORT, 'Scene history is immutable'); END;
-- An outer event OR REPLACE can override the projection insert conflict policy.
-- Abort before SQLite can implicitly delete another Scene's unique-key owner.
CREATE TRIGGER mind_scenes_insert BEFORE INSERT ON mind_scenes
WHEN NEW.event_seq!=(SELECT MAX(seq) FROM mind_scene_events)
 OR NOT EXISTS(SELECT 1 FROM mind_scene_events WHERE seq=NEW.event_seq
    AND scene_id=NEW.id AND subject_id=NEW.subject_id AND state_json=NEW.data_json)
 OR json_extract(NEW.data_json,'$.version')!=COALESCE(
    (SELECT json_extract(data_json,'$.version') FROM mind_scenes WHERE id=NEW.id),0)+1
 OR (json_extract(NEW.data_json,'$.status') IN ('preparing','running')
    AND EXISTS(SELECT 1 FROM mind_scenes WHERE subject_id=NEW.subject_id AND id!=NEW.id
        AND json_extract(data_json,'$.status') IN ('preparing','running')))
 OR EXISTS(SELECT 1 FROM mind_scenes WHERE id!=NEW.id
    AND json_extract(data_json,'$.home_turn') IS NOT NULL
    AND json_extract(data_json,'$.home_turn')=json_extract(NEW.data_json,'$.home_turn'))
BEGIN SELECT RAISE(ABORT, 'Scene projection requires next event'); END;
CREATE TRIGGER mind_scenes_update BEFORE UPDATE ON mind_scenes
WHEN NEW.id!=OLD.id OR NEW.subject_id!=OLD.subject_id OR NEW.event_seq<=OLD.event_seq
 OR json_extract(NEW.data_json,'$.version')!=json_extract(OLD.data_json,'$.version')+1
 OR NOT EXISTS(SELECT 1 FROM mind_scene_events WHERE seq=NEW.event_seq
    AND scene_id=NEW.id AND subject_id=NEW.subject_id AND state_json=NEW.data_json)
BEGIN SELECT RAISE(ABORT, 'Invalid Scene projection advance'); END;
CREATE TRIGGER mind_scenes_no_delete BEFORE DELETE ON mind_scenes
BEGIN SELECT RAISE(ABORT, 'Scene projection cannot be removed'); END;
CREATE TRIGGER mind_scene_inputs_insert BEFORE INSERT ON mind_scene_inputs
WHEN EXISTS(SELECT 1 FROM mind_scene_inputs WHERE scene_id=NEW.scene_id)
 OR NOT EXISTS(SELECT 1 FROM mind_scene_events WHERE seq=NEW.event_seq AND scene_id=NEW.scene_id
    AND json_extract(command_json,'$.action')='seal' AND json_extract(command_json,'$.args')=NEW.data_json)
BEGIN SELECT RAISE(ABORT, 'Scene input requires sealed event'); END;
CREATE TRIGGER mind_scene_inputs_no_update BEFORE UPDATE ON mind_scene_inputs
BEGIN SELECT RAISE(ABORT, 'Scene input is immutable'); END;
CREATE TRIGGER mind_scene_inputs_no_delete BEFORE DELETE ON mind_scene_inputs
BEGIN SELECT RAISE(ABORT, 'Scene input is immutable'); END;
CREATE TRIGGER mind_scene_events_project AFTER INSERT ON mind_scene_events
BEGIN
    INSERT INTO mind_scenes VALUES(NEW.scene_id,NEW.subject_id,NEW.state_json,NEW.seq)
        ON CONFLICT(id) DO UPDATE SET data_json=excluded.data_json,event_seq=excluded.event_seq;
    INSERT INTO mind_scene_inputs SELECT NEW.scene_id,json_extract(NEW.command_json,'$.args'),NEW.seq
        WHERE json_extract(NEW.command_json,'$.action')='seal';
END;
