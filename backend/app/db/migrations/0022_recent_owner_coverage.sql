-- Forward-only: preserve 0021 bytes and its weak coverage/history unchanged.
-- Only v2 acceptance below may establish structural coverage for a new read.
CREATE TABLE mind_recent_owner_coverage (
 target TEXT PRIMARY KEY REFERENCES mind_recent_coverage(target) DEFERRABLE INITIALLY DEFERRED,
 subject_id TEXT NOT NULL REFERENCES mind_subjects(id),
 scene_id TEXT NOT NULL,
 call_digest TEXT NOT NULL,
 input_count INTEGER NOT NULL CHECK(input_count BETWEEN 1 AND 32),
 protocol TEXT NOT NULL DEFAULT 'recent-owner-coverage-v2' CHECK(protocol='recent-owner-coverage-v2')
) WITHOUT ROWID;

-- Enumerate accepted outputs independently of the filtered input-edge view.
-- A missing/unknown input cannot remove the target from pending verification.
CREATE VIEW mind_recent_owner_targets AS
 SELECT u.subject_id,u.scene_id,json_extract(b.value,'$.id') AS target
 FROM mind_context_uses u JOIN home_reply_acceptances a ON a.turn_id=json_extract(u.data_json,'$.turn')
 JOIN json_each(a.data_json,'$.batch') b
 UNION
 SELECT s.subject_id,s.id,json_extract(b.value,'$.id')
 FROM mind_scenes s JOIN home_reply_acceptances a ON a.turn_id=json_extract(s.data_json,'$.home_turn')
 JOIN json_each(a.data_json,'$.batch') b
 WHERE json_extract(s.data_json,'$.capability')='controlled-provider-v1'
 AND json_extract(s.data_json,'$.status')='completed';
CREATE VIEW mind_recent_owner_pending AS
 SELECT target FROM mind_recent_owner_targets
 UNION SELECT target FROM mind_recent_coverage
 EXCEPT SELECT target FROM mind_recent_owner_coverage;

CREATE TRIGGER recent_owner_accept BEFORE INSERT ON mind_recent_owner_coverage
BEGIN
 SELECT CASE WHEN EXISTS(SELECT 1 FROM mind_recent_owner_coverage WHERE target=NEW.target)
   OR NEW.protocol<>'recent-owner-coverage-v2'
   OR recent_owner_verify(NEW.target,NEW.subject_id,NEW.scene_id,NEW.call_digest,NEW.input_count) IS NOT 1
   THEN RAISE(ABORT,'Independent owner verification required') END;
END;
CREATE TRIGGER recent_weak_requires_owner BEFORE INSERT ON mind_recent_coverage
WHEN NOT EXISTS(SELECT 1 FROM mind_recent_owner_coverage v WHERE v.target=NEW.target
 AND v.subject_id=NEW.subject_id AND v.scene_id=NEW.scene_id AND v.call_digest=NEW.call_digest
 AND v.input_count=NEW.input_count)
BEGIN SELECT RAISE(ABORT,'Weak coverage cannot self-authorize'); END;
CREATE TRIGGER recent_owner_fill AFTER INSERT ON mind_recent_owner_coverage
BEGIN
 INSERT INTO mind_recent_coverage(target,subject_id,scene_id,call_digest,input_count)
 SELECT NEW.target,NEW.subject_id,NEW.scene_id,NEW.call_digest,NEW.input_count
 WHERE NOT EXISTS(SELECT 1 FROM mind_recent_coverage WHERE target=NEW.target);
 DELETE FROM mind_recent_pending_coverage WHERE target=NEW.target;
END;
CREATE TRIGGER recent_owner_no_update BEFORE UPDATE ON mind_recent_owner_coverage
BEGIN SELECT RAISE(ABORT,'Immutable verified input coverage'); END;
CREATE TRIGGER recent_owner_no_delete BEFORE DELETE ON mind_recent_owner_coverage
BEGIN SELECT RAISE(ABORT,'Immutable verified input coverage'); END;
CREATE TRIGGER recent_closed_requires_owner BEFORE INSERT ON mind_recent_closed
WHEN EXISTS(SELECT 1 FROM mind_recent_owner_pending)
BEGIN SELECT RAISE(ABORT,'Owner coverage is not complete'); END;

-- This namespace is unavailable to DisclosureChange's canonical UUID operation.
-- It maps existing A1 owner facts conservatively; never an inferred release.
CREATE TRIGGER recent_a1_restriction_binding BEFORE INSERT ON mind_recent_restrictions
WHEN NEW.origin='controlled' AND NEW.origin_key GLOB 'a1-validity:*'
 AND NOT EXISTS(SELECT 1 FROM mind_raw_evidence_validity_events v
 JOIN mind_raw_evidence e ON e.id=v.evidence_id
 WHERE NEW.origin_key='a1-validity:'||v.id AND v.to_use_eligibility IN ('ineligible','quarantined')
 AND e.subject_id=NEW.subject_id AND e.source_message_id=NEW.source
 AND NEW.starts=0 AND NEW.ends IS NULL)
BEGIN SELECT RAISE(ABORT,'Invalid A1 restriction projection'); END;
