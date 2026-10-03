-- Reuse the existing pending table, not a new permission/verification class.
-- First repair it from the independent pre-migration target enumeration.
INSERT INTO mind_recent_pending_coverage
 SELECT target FROM mind_recent_owner_pending p
 WHERE NOT EXISTS(SELECT 1 FROM mind_recent_pending_coverage q WHERE q.target=p.target);

-- All future accepted target batches are registered independently of filtered
-- input edges. Weak historical coverage is never sufficient to clear pending.
DROP TRIGGER recent_use_registered;
CREATE TRIGGER recent_use_registered AFTER INSERT ON mind_context_uses
BEGIN
 INSERT INTO mind_recent_pending_coverage
 SELECT json_extract(b.value,'$.id') FROM home_reply_acceptances a
 JOIN json_each(a.data_json,'$.batch') b
 WHERE a.turn_id=json_extract(NEW.data_json,'$.turn');
END;
DROP TRIGGER recent_legacy_registered;
CREATE TRIGGER recent_legacy_registered AFTER UPDATE ON mind_scenes
WHEN json_extract(NEW.data_json,'$.capability')='controlled-provider-v1'
 AND json_extract(NEW.data_json,'$.status')='completed'
 AND json_extract(OLD.data_json,'$.status')<>'completed'
BEGIN
 INSERT INTO mind_recent_pending_coverage
 SELECT json_extract(b.value,'$.id') FROM home_reply_acceptances a
 JOIN json_each(a.data_json,'$.batch') b
 WHERE a.turn_id=json_extract(NEW.data_json,'$.home_turn');
END;
DROP TRIGGER recent_pending_delete;
CREATE TRIGGER recent_pending_delete BEFORE DELETE ON mind_recent_pending_coverage
WHEN NOT EXISTS(SELECT 1 FROM mind_recent_owner_coverage c
 JOIN mind_recent_coverage w ON w.target=c.target AND w.subject_id=c.subject_id
 AND w.scene_id=c.scene_id AND w.call_digest=c.call_digest AND w.input_count=c.input_count
 WHERE c.target=OLD.target AND c.protocol='recent-owner-coverage-v2'
 AND c.input_count=(SELECT count(*) FROM mind_recent_edges e WHERE e.target=c.target))
BEGIN SELECT RAISE(ABORT,'Strict owner coverage required to clear pending'); END;

-- Strict coverage is immutable and its SQL callback still verifies full real
-- owner preimages in the accepting transaction. No new writer or bypass.
DROP VIEW mind_recent_owner_pending;
CREATE VIEW mind_recent_owner_pending AS
 SELECT target FROM mind_recent_pending_coverage;
