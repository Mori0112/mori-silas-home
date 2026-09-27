-- Budget Runtime is the sole owner. Events are facts; heads are checked projections.
CREATE TABLE mind_budget_events (
    seq INTEGER PRIMARY KEY CHECK (typeof(seq) = 'integer' AND seq > 0),
    operation_id TEXT NOT NULL UNIQUE,
    subject_id TEXT NOT NULL REFERENCES mind_subjects(id),
    command_json TEXT NOT NULL CHECK (json_valid(command_json) AND length(CAST(command_json AS BLOB)) <= 65536),
    changes_json TEXT NOT NULL CHECK (json_valid(changes_json) AND json_type(changes_json) = 'object' AND length(CAST(changes_json AS BLOB)) <= 131072),
    result_json TEXT NOT NULL CHECK (json_valid(result_json) AND length(CAST(result_json AS BLOB)) <= 65536),
    digest TEXT NOT NULL CHECK (length(digest) = 64)
) WITHOUT ROWID;
CREATE TABLE mind_budget_heads (
    id TEXT PRIMARY KEY,
    data_json TEXT NOT NULL CHECK (json_valid(data_json) AND length(CAST(data_json AS BLOB)) <= 16384),
    event_seq INTEGER NOT NULL REFERENCES mind_budget_events(seq)
) WITHOUT ROWID;
CREATE TRIGGER mind_budget_events_insert BEFORE INSERT ON mind_budget_events
WHEN EXISTS (SELECT 1 FROM mind_budget_events WHERE seq=NEW.seq OR operation_id=NEW.operation_id)
 OR NEW.seq != COALESCE((SELECT MAX(seq) FROM mind_budget_events), 0) + 1
 OR (SELECT COUNT(*) FROM json_each(NEW.changes_json)) > 20
BEGIN SELECT RAISE(ABORT, 'Invalid budget event append'); END;
CREATE TRIGGER mind_budget_events_no_update BEFORE UPDATE ON mind_budget_events
BEGIN SELECT RAISE(ABORT, 'Budget history is immutable'); END;
CREATE TRIGGER mind_budget_events_no_delete BEFORE DELETE ON mind_budget_events
BEGIN SELECT RAISE(ABORT, 'Budget history is immutable'); END;
CREATE TRIGGER mind_budget_heads_insert BEFORE INSERT ON mind_budget_heads
WHEN NEW.event_seq != (SELECT MAX(seq) FROM mind_budget_events)
 OR NOT EXISTS (SELECT 1 FROM mind_budget_events e, json_each(e.changes_json) j
     WHERE e.seq=NEW.event_seq AND j.key=NEW.id AND j.value=NEW.data_json)
 OR json_extract(NEW.data_json, '$.version') != COALESCE(
     (SELECT json_extract(data_json, '$.version') FROM mind_budget_heads WHERE id=NEW.id), 0) + 1
BEGIN SELECT RAISE(ABORT, 'Budget projection requires its next event'); END;
CREATE TRIGGER mind_budget_heads_update BEFORE UPDATE ON mind_budget_heads
WHEN NEW.id != OLD.id OR NEW.event_seq <= OLD.event_seq
 OR json_extract(OLD.data_json, '$.kind') = 'chain'
 OR json_extract(NEW.data_json, '$.version') != json_extract(OLD.data_json, '$.version') + 1
 OR NOT EXISTS (SELECT 1 FROM mind_budget_events e, json_each(e.changes_json) j
     WHERE e.seq=NEW.event_seq AND j.key=NEW.id AND j.value=NEW.data_json)
BEGIN SELECT RAISE(ABORT, 'Invalid budget projection advance'); END;
CREATE TRIGGER mind_budget_heads_no_delete BEFORE DELETE ON mind_budget_heads
BEGIN SELECT RAISE(ABORT, 'Budget projection cannot be removed'); END;
CREATE TRIGGER mind_budget_events_project AFTER INSERT ON mind_budget_events
BEGIN
    INSERT INTO mind_budget_heads(id, data_json, event_seq)
        SELECT key, value, NEW.seq FROM json_each(NEW.changes_json) WHERE true
        ON CONFLICT(id) DO UPDATE SET data_json=excluded.data_json, event_seq=excluded.event_seq;
END;
