-- Exact target lookup; unchanged input/role/ordinal and owner acceptance.
-- No new authority/projection, no rewritten 0001--0023 bytes.
CREATE INDEX mind_context_use_turn ON mind_context_uses(json_extract(data_json,'$.turn'));
CREATE INDEX mind_recent_walk_node ON mind_recent_walk(node,restriction_id);
CREATE INDEX mind_recent_home_changes_kind ON home_recent_changes(kind,sequence);
CREATE INDEX mind_recent_invalid_evidence ON mind_raw_evidence(subject_id,id)
 WHERE current_use_eligibility<>'eligible';

-- Independent target/pending enumeration remains unchanged, so a missing
-- message/input cannot disappear into absence or clear pending coverage.
DROP VIEW mind_recent_expected_edges;
CREATE VIEW mind_recent_expected_edges AS
SELECT u.subject_id AS subject_id, t.id AS target,
 json_extract(r.value,'$.id') AS source, json_extract(r.value,'$.version') AS source_version,
 c.scene_id AS scene_id, c.digest AS call_digest, r.key AS ordinal,
 r.value AS reference_json
FROM messages t
JOIN home_reply_acceptances a ON a.turn_id=t.turn_id
JOIN mind_context_uses u ON json_extract(u.data_json,'$.turn')=t.turn_id
JOIN mind_context_calls c ON c.scene_id=u.scene_id
 AND c.phase='g0' AND c.attempt=json_extract(u.data_json,'$.phases[0][1]')
JOIN json_each(a.data_json,'$.batch') b ON json_extract(b.value,'$.id')=t.id
JOIN json_each(c.data_json,'$.refs') r
WHERE json_array_length(json_extract(u.data_json,'$.phases'))=1
 AND json_extract(u.data_json,'$.phases[0][0]')='g0'
UNION ALL
SELECT s.subject_id,t.id,json_extract(i.value,'$.pin.source'),
 json_extract(i.value,'$.pin.version'),s.id,json_extract(s.data_json,'$.sealed'),i.key,i.value
FROM messages t
JOIN home_reply_acceptances a ON a.turn_id=t.turn_id
JOIN mind_scenes s ON json_extract(s.data_json,'$.home_turn')=t.turn_id
JOIN mind_scene_inputs sn ON sn.scene_id=s.id
JOIN json_each(a.data_json,'$.batch') b ON json_extract(b.value,'$.id')=t.id
JOIN json_each(json_extract(sn.data_json,'$.manifest'),'$.inputs') i
WHERE json_extract(s.data_json,'$.capability')='controlled-provider-v1'
 AND json_extract(s.data_json,'$.status')='completed'
 AND json_extract(i.value,'$.pin.kind')='evidence';
