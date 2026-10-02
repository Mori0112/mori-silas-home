-- Limited G0 disclosure candidate. No edits to 0001--0020; no C1 fallback.
-- Home witnesses are Home-only, including when Mind is Off or unavailable.
CREATE TABLE home_recent_changes (
 sequence INTEGER PRIMARY KEY AUTOINCREMENT,
 message_id TEXT NOT NULL,
 old_version INTEGER NOT NULL,
 new_version INTEGER,
 kind TEXT NOT NULL CHECK(kind IN ('restriction','favorite'))
);
CREATE TRIGGER home_recent_update AFTER UPDATE ON messages
BEGIN
 INSERT INTO home_recent_changes(message_id,old_version,new_version,kind)
 VALUES(OLD.id,OLD.version,NEW.version,CASE WHEN
  NEW.id=OLD.id AND NEW.session_id=OLD.session_id AND NEW.turn_id IS OLD.turn_id
  AND NEW.client_id=OLD.client_id AND NEW.reply_to_id IS OLD.reply_to_id AND NEW.group_id IS OLD.group_id
  AND NEW.role=OLD.role AND NEW.type=OLD.type AND NEW.content=OLD.content
  AND NEW.metadata_json=OLD.metadata_json AND NEW.original_content IS OLD.original_content
  AND NEW.created_at_ms=OLD.created_at_ms AND NEW.status=OLD.status
  AND NEW.deleted_at_ms IS OLD.deleted_at_ms AND NEW.recalled_at_ms IS OLD.recalled_at_ms
  AND NEW.delete_reason IS OLD.delete_reason AND NEW.is_favorite<>OLD.is_favorite
  THEN 'favorite' ELSE 'restriction' END);
END;
CREATE TRIGGER home_recent_delete AFTER DELETE ON messages
BEGIN
 INSERT INTO home_recent_changes(message_id,old_version,new_version,kind)
 VALUES(OLD.id,OLD.version,NULL,'restriction');
END;
CREATE TRIGGER home_recent_replace BEFORE INSERT ON messages
WHEN EXISTS(SELECT 1 FROM messages WHERE id=NEW.id OR rowid=NEW.rowid
 OR (session_id=NEW.session_id AND client_id=NEW.client_id))
BEGIN
 INSERT INTO home_recent_changes(message_id,old_version,new_version,kind)
 SELECT id,version,NEW.version,'restriction' FROM messages WHERE id=NEW.id OR rowid=NEW.rowid
 OR (session_id=NEW.session_id AND client_id=NEW.client_id);
END;
CREATE TRIGGER home_recent_change_no_update BEFORE UPDATE ON home_recent_changes
BEGIN SELECT RAISE(ABORT,'Immutable Home change'); END;
CREATE TRIGGER home_recent_change_no_delete BEFORE DELETE ON home_recent_changes
BEGIN SELECT RAISE(ABORT,'Immutable Home change'); END;
CREATE TRIGGER home_recent_change_no_replace BEFORE INSERT ON home_recent_changes
WHEN EXISTS(SELECT 1 FROM home_recent_changes WHERE sequence=NEW.sequence)
BEGIN SELECT RAISE(ABORT,'Immutable Home change'); END;
CREATE TRIGGER home_recent_turn_update AFTER UPDATE ON turns
WHEN OLD.status='completed'
BEGIN
 INSERT INTO home_recent_changes(message_id,old_version,new_version,kind)
 SELECT id,version,version,'restriction' FROM messages WHERE turn_id=OLD.id;
END;
CREATE TRIGGER home_recent_turn_delete BEFORE DELETE ON turns
BEGIN
 INSERT INTO home_recent_changes(message_id,old_version,new_version,kind)
 SELECT id,version,NULL,'restriction' FROM messages WHERE turn_id=OLD.id;
END;
-- Existing lifecycle restrictions predate this journal, not the restriction.
INSERT INTO home_recent_changes(message_id,old_version,new_version,kind)
 SELECT id,version,version,'restriction' FROM messages
 WHERE deleted_at_ms IS NOT NULL OR recalled_at_ms IS NOT NULL OR status='recalled';

-- Authoritative前像 stays in Context/Home. This view includes every G0 input,
-- not a substring, selected premise, or generated reply's word overlap.
CREATE VIEW mind_recent_expected_edges AS
SELECT u.subject_id AS subject_id, json_extract(b.value,'$.id') AS target,
 json_extract(r.value,'$.id') AS source, json_extract(r.value,'$.version') AS source_version,
 c.scene_id AS scene_id, c.digest AS call_digest, r.key AS ordinal,
 r.value AS reference_json
FROM mind_context_uses u
JOIN mind_context_calls c ON c.scene_id=u.scene_id
 AND c.phase='g0' AND c.attempt=json_extract(u.data_json,'$.phases[0][1]')
JOIN home_reply_acceptances a ON a.turn_id=json_extract(u.data_json,'$.turn')
JOIN json_each(a.data_json,'$.batch') b
JOIN json_each(c.data_json,'$.refs') r
WHERE json_array_length(json_extract(u.data_json,'$.phases'))=1
 AND json_extract(u.data_json,'$.phases[0][0]')='g0'
UNION ALL
SELECT s.subject_id,json_extract(b.value,'$.id'),json_extract(i.value,'$.pin.source'),
 json_extract(i.value,'$.pin.version'),s.id,json_extract(s.data_json,'$.sealed'),i.key,i.value
FROM mind_scenes s JOIN mind_scene_inputs sn ON sn.scene_id=s.id
JOIN home_reply_acceptances a ON a.turn_id=json_extract(s.data_json,'$.home_turn')
JOIN json_each(a.data_json,'$.batch') b
JOIN json_each(json_extract(sn.data_json,'$.manifest'),'$.inputs') i
WHERE json_extract(s.data_json,'$.capability')='controlled-provider-v1'
 AND json_extract(s.data_json,'$.status')='completed'
 AND json_extract(i.value,'$.pin.kind')='evidence';

CREATE TABLE mind_recent_coverage (
 target TEXT PRIMARY KEY,
 subject_id TEXT NOT NULL REFERENCES mind_subjects(id),
 scene_id TEXT NOT NULL,
 call_digest TEXT NOT NULL,
 input_count INTEGER NOT NULL CHECK(input_count BETWEEN 1 AND 32)
) WITHOUT ROWID;
CREATE TABLE mind_recent_edges (
 target TEXT NOT NULL REFERENCES mind_recent_coverage(target),
 ordinal INTEGER NOT NULL CHECK(ordinal BETWEEN 0 AND 31),
 source TEXT NOT NULL,
 source_version INTEGER NOT NULL CHECK(source_version>=1),
 PRIMARY KEY(target,ordinal)
) WITHOUT ROWID;
CREATE INDEX mind_recent_reverse ON mind_recent_edges(source,target);
CREATE TABLE mind_recent_pending_coverage (
 target TEXT PRIMARY KEY
) WITHOUT ROWID;
INSERT INTO mind_recent_pending_coverage
 SELECT DISTINCT target FROM mind_recent_expected_edges;

CREATE TRIGGER recent_coverage_validate BEFORE INSERT ON mind_recent_coverage
WHEN EXISTS(SELECT 1 FROM mind_recent_coverage WHERE target=NEW.target)
 OR NEW.input_count<>(SELECT count(*) FROM mind_recent_expected_edges WHERE target=NEW.target)
 OR NOT EXISTS(SELECT 1 FROM mind_recent_expected_edges WHERE target=NEW.target
 AND subject_id=NEW.subject_id AND scene_id=NEW.scene_id AND call_digest=NEW.call_digest)
BEGIN SELECT RAISE(ABORT,'Unbound disclosure coverage'); END;
CREATE TRIGGER recent_edge_validate BEFORE INSERT ON mind_recent_edges
WHEN EXISTS(SELECT 1 FROM mind_recent_edges WHERE target=NEW.target AND ordinal=NEW.ordinal)
 OR NOT EXISTS(SELECT 1 FROM mind_recent_expected_edges WHERE target=NEW.target
 AND ordinal=NEW.ordinal AND source=NEW.source AND source_version=NEW.source_version)
BEGIN SELECT RAISE(ABORT,'Unbound disclosure edge'); END;
CREATE TRIGGER recent_coverage_fill AFTER INSERT ON mind_recent_coverage
BEGIN
 INSERT INTO mind_recent_edges SELECT target,ordinal,source,source_version
 FROM mind_recent_expected_edges WHERE target=NEW.target;
 DELETE FROM mind_recent_pending_coverage WHERE target=NEW.target;
END;
CREATE TRIGGER recent_pending_delete BEFORE DELETE ON mind_recent_pending_coverage
WHEN NOT EXISTS(SELECT 1 FROM mind_recent_coverage c WHERE c.target=OLD.target
 AND c.input_count=(SELECT count(*) FROM mind_recent_edges e WHERE e.target=c.target))
BEGIN SELECT RAISE(ABORT,'Missing complete coverage'); END;
CREATE TRIGGER recent_pending_update BEFORE UPDATE ON mind_recent_pending_coverage
BEGIN SELECT RAISE(ABORT,'Immutable pending identity'); END;
CREATE TRIGGER recent_pending_replace BEFORE INSERT ON mind_recent_pending_coverage
WHEN EXISTS(SELECT 1 FROM mind_recent_pending_coverage WHERE target=NEW.target)
BEGIN SELECT RAISE(ABORT,'Immutable pending identity'); END;
CREATE TRIGGER recent_use_registered AFTER INSERT ON mind_context_uses
BEGIN
 INSERT INTO mind_recent_pending_coverage
 SELECT DISTINCT target FROM mind_recent_expected_edges WHERE scene_id=NEW.scene_id;
END;
CREATE TRIGGER recent_legacy_registered AFTER UPDATE ON mind_scenes
WHEN json_extract(NEW.data_json,'$.capability')='controlled-provider-v1'
 AND json_extract(NEW.data_json,'$.status')='completed'
 AND json_extract(OLD.data_json,'$.status')<>'completed'
BEGIN
 INSERT INTO mind_recent_pending_coverage
 SELECT DISTINCT target FROM mind_recent_expected_edges WHERE scene_id=NEW.id;
END;
CREATE TRIGGER recent_coverage_no_update BEFORE UPDATE ON mind_recent_coverage
BEGIN SELECT RAISE(ABORT,'Immutable coverage'); END;
CREATE TRIGGER recent_coverage_no_delete BEFORE DELETE ON mind_recent_coverage
BEGIN SELECT RAISE(ABORT,'Immutable coverage'); END;
CREATE TRIGGER recent_edges_no_update BEFORE UPDATE ON mind_recent_edges
BEGIN SELECT RAISE(ABORT,'Immutable actual influence'); END;
CREATE TRIGGER recent_edges_no_delete BEFORE DELETE ON mind_recent_edges
BEGIN SELECT RAISE(ABORT,'Immutable actual influence'); END;

CREATE TABLE mind_recent_restrictions (
 id TEXT PRIMARY KEY,
 subject_id TEXT NOT NULL REFERENCES mind_subjects(id),
 source TEXT NOT NULL,
 origin TEXT NOT NULL CHECK(origin IN ('home','lineage','controlled')),
 origin_key TEXT NOT NULL,
 starts INTEGER NOT NULL CHECK(typeof(starts)='integer' AND starts>=0),
 ends INTEGER CHECK(ends IS NULL OR (typeof(ends)='integer' AND ends>starts)),
 home_boundary INTEGER NOT NULL CHECK(home_boundary>=0),
 UNIQUE(origin,origin_key)
) WITHOUT ROWID;
-- Existing source facts, not mere origin-key occupancy, determine the interval.
-- A projection cannot pre-empt a real event with a different source or time.
CREATE TRIGGER recent_restriction_origin BEFORE INSERT ON mind_recent_restrictions
WHEN NEW.id<>NEW.origin||':'||NEW.origin_key
 OR NEW.home_boundary<>(SELECT coalesce(max(rowid),0) FROM messages)
 OR (NEW.origin='home' AND NOT EXISTS(SELECT 1 FROM home_recent_changes h
     WHERE CAST(h.sequence AS TEXT)=NEW.origin_key AND h.kind='restriction'
     AND h.message_id=NEW.source AND NEW.starts=0 AND NEW.ends IS NULL))
 OR (NEW.origin='lineage' AND NOT EXISTS(
     SELECT 1 FROM mind_evidence_source_lineage l JOIN mind_raw_evidence e ON e.id=l.original_evidence_id
     WHERE l.operation_id=NEW.origin_key AND e.subject_id=NEW.subject_id AND e.source_message_id=NEW.source
     AND NEW.starts IS json_extract(l.request_json,'$.scope.from_ms')
     AND NEW.ends IS json_extract(l.request_json,'$.scope.until_ms')))
BEGIN SELECT RAISE(ABORT,'Restriction projection differs from source owner'); END;
-- There is intentionally no writable 'done' or 'allowed' record.
-- Each page is exactly the next <=64 indexed children. Cursor jumping is
-- rejected by SQL; advancing atomically discovers all children in that page.
CREATE TABLE mind_recent_walk (
 restriction_id TEXT NOT NULL REFERENCES mind_recent_restrictions(id),
 node TEXT NOT NULL,
 cursor TEXT NOT NULL DEFAULT '',
 PRIMARY KEY(restriction_id,node)
) WITHOUT ROWID;
CREATE VIEW mind_recent_next AS
 SELECT w.restriction_id,w.node,w.cursor,
 (SELECT max(target) FROM (SELECT DISTINCT target FROM mind_recent_edges
   WHERE source=w.node AND target>w.cursor ORDER BY target LIMIT 64)) AS next_cursor
 FROM mind_recent_walk w;
CREATE TRIGGER recent_walk_insert BEFORE INSERT ON mind_recent_walk
WHEN NEW.cursor<>'' OR EXISTS(SELECT 1 FROM mind_recent_walk
 WHERE restriction_id=NEW.restriction_id AND node=NEW.node)
 OR NOT EXISTS(SELECT 1 FROM mind_recent_restrictions r WHERE r.id=NEW.restriction_id
 AND (r.source=NEW.node OR EXISTS(SELECT 1 FROM mind_recent_walk p
 JOIN mind_recent_edges e ON e.source=p.node AND e.target=NEW.node
 WHERE p.restriction_id=r.id AND e.target<=p.cursor)))
BEGIN SELECT RAISE(ABORT,'Unbound propagation node'); END;
CREATE TRIGGER recent_walk_update BEFORE UPDATE ON mind_recent_walk
WHEN NEW.restriction_id<>OLD.restriction_id OR NEW.node<>OLD.node
 OR NEW.cursor IS NOT (SELECT next_cursor FROM mind_recent_next
 WHERE restriction_id=OLD.restriction_id AND node=OLD.node)
BEGIN SELECT RAISE(ABORT,'Propagation cannot skip a page'); END;
CREATE TRIGGER recent_walk_expand AFTER UPDATE ON mind_recent_walk
BEGIN
 INSERT INTO mind_recent_walk(restriction_id,node)
 SELECT NEW.restriction_id,target FROM mind_recent_edges e
 WHERE source=NEW.node AND target>OLD.cursor AND target<=NEW.cursor
 AND NOT EXISTS(SELECT 1 FROM mind_recent_walk w
 WHERE w.restriction_id=NEW.restriction_id AND w.node=e.target)
 GROUP BY target;
END;
CREATE TRIGGER recent_walk_no_delete BEFORE DELETE ON mind_recent_walk
BEGIN SELECT RAISE(ABORT,'Propagation history cannot disappear'); END;
CREATE TRIGGER recent_restriction_seed AFTER INSERT ON mind_recent_restrictions
BEGIN INSERT INTO mind_recent_walk(restriction_id,node) VALUES(NEW.id,NEW.source); END;
CREATE TRIGGER recent_restriction_no_replace BEFORE INSERT ON mind_recent_restrictions
WHEN EXISTS(SELECT 1 FROM mind_recent_restrictions WHERE id=NEW.id
 OR (origin=NEW.origin AND origin_key=NEW.origin_key))
BEGIN SELECT RAISE(ABORT,'Immutable restriction'); END;
CREATE TRIGGER recent_restriction_no_update BEFORE UPDATE ON mind_recent_restrictions
BEGIN SELECT RAISE(ABORT,'Immutable restriction'); END;
CREATE TRIGGER recent_restriction_no_delete BEFORE DELETE ON mind_recent_restrictions
BEGIN SELECT RAISE(ABORT,'Immutable restriction'); END;

-- A new edge behind a consumed cursor invalidates completion by seeding its
-- actual target, including when an older event had previously fully closed.
CREATE TRIGGER recent_edge_inherit AFTER INSERT ON mind_recent_edges
BEGIN
 INSERT INTO mind_recent_walk(restriction_id,node)
 SELECT p.restriction_id,NEW.target FROM mind_recent_walk p
 WHERE p.node=NEW.source AND NEW.target<=p.cursor
 AND NOT EXISTS(SELECT 1 FROM mind_recent_walk w
 WHERE w.restriction_id=p.restriction_id AND w.node=NEW.target);
END;

CREATE TABLE mind_recent_closed (
 restriction_id TEXT PRIMARY KEY REFERENCES mind_recent_restrictions(id)
) WITHOUT ROWID;
CREATE TRIGGER recent_closed_validate BEFORE INSERT ON mind_recent_closed
WHEN EXISTS(SELECT 1 FROM mind_recent_closed WHERE restriction_id=NEW.restriction_id)
 OR EXISTS(SELECT 1 FROM mind_recent_pending_coverage)
 OR NOT EXISTS(SELECT 1 FROM mind_recent_restrictions r JOIN mind_recent_walk w
 ON w.restriction_id=r.id AND w.node=r.source WHERE r.id=NEW.restriction_id)
 OR EXISTS(SELECT 1 FROM mind_recent_next WHERE restriction_id=NEW.restriction_id AND next_cursor IS NOT NULL)
BEGIN SELECT RAISE(ABORT,'Propagation is not closed'); END;
CREATE TRIGGER recent_closed_no_update BEFORE UPDATE ON mind_recent_closed
BEGIN SELECT RAISE(ABORT,'No self-issued completion'); END;
-- Deleting closure is conservative, never a grant. New actual influence
-- reopens affected closures in the same transaction that inserts the edge.
CREATE TRIGGER recent_edge_reopens AFTER INSERT ON mind_recent_edges
BEGIN DELETE FROM mind_recent_closed WHERE restriction_id IN
 (SELECT restriction_id FROM mind_recent_walk WHERE node=NEW.source); END;
