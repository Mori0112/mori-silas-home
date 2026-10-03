-- Named search-answer composition. Old G0 digests/coverage keep their meaning.
-- G1 preserves ALL G0 inputs plus exact Recall influence references. The owner
-- callback derives them again from canonical typed Recall/Memory manifests;
-- this index neither replaces those manifests nor creates independent roots.
DROP VIEW mind_recent_expected_edges;
CREATE VIEW mind_recent_expected_edges AS
SELECT u.subject_id,t.id AS target,json_extract(r.value,'$.id') AS source,
 json_extract(r.value,'$.version') AS source_version,c.scene_id,
 CASE WHEN g.scene_id IS NULL THEN c.digest ELSE c.digest||':'||g.digest END AS call_digest,
 r.key AS ordinal,r.value AS reference_json
FROM messages t
CROSS JOIN home_reply_acceptances a ON a.turn_id=t.turn_id
CROSS JOIN mind_context_uses u INDEXED BY mind_context_use_turn
 ON json_extract(u.data_json,'$.turn')=+t.turn_id
CROSS JOIN mind_context_calls c ON c.scene_id=u.scene_id
 AND c.phase='g0' AND c.attempt=json_extract(u.data_json,'$.phases[0][1]')
LEFT JOIN mind_context_calls g ON g.scene_id=u.scene_id AND g.phase='g1'
 AND g.attempt=json_extract(u.data_json,'$.phases[1][1]')
CROSS JOIN json_each(a.data_json,'$.batch') b ON json_extract(b.value,'$.id')=t.id
CROSS JOIN json_each(c.data_json,'$.refs') r
WHERE json_extract(u.data_json,'$.phases[0][0]')='g0'
 AND (json_array_length(json_extract(u.data_json,'$.phases'))=1 OR
 (json_array_length(json_extract(u.data_json,'$.phases'))=2
  AND json_extract(u.data_json,'$.phases[1][0]')='g1' AND g.scene_id IS NOT NULL))
UNION ALL
SELECT u.subject_id,t.id,json_extract(r.value,'$.id'),json_extract(r.value,'$.version'),
 c.scene_id,c.digest||':'||g.digest,json_array_length(c.data_json,'$.refs')+r.key,r.value
FROM messages t
CROSS JOIN home_reply_acceptances a ON a.turn_id=t.turn_id
CROSS JOIN mind_context_uses u INDEXED BY mind_context_use_turn
 ON json_extract(u.data_json,'$.turn')=+t.turn_id
CROSS JOIN mind_context_calls c ON c.scene_id=u.scene_id
 AND c.phase='g0' AND c.attempt=json_extract(u.data_json,'$.phases[0][1]')
CROSS JOIN mind_context_calls g ON g.scene_id=u.scene_id
 AND g.phase='g1' AND g.attempt=json_extract(u.data_json,'$.phases[1][1]')
CROSS JOIN json_each(a.data_json,'$.batch') b ON json_extract(b.value,'$.id')=t.id
CROSS JOIN json_each(g.data_json,'$.recall.home_refs') r
WHERE json_array_length(json_extract(u.data_json,'$.phases'))=2
 AND json_extract(u.data_json,'$.phases[0][0]')='g0'
 AND json_extract(u.data_json,'$.phases[1][0]')='g1'
UNION ALL
SELECT s.subject_id,t.id,json_extract(i.value,'$.pin.source'),
 json_extract(i.value,'$.pin.version'),s.id,json_extract(s.data_json,'$.sealed'),i.key,i.value
FROM messages t
CROSS JOIN home_reply_acceptances a ON a.turn_id=t.turn_id
CROSS JOIN mind_scenes s INDEXED BY mind_scene_home_turn
 ON json_extract(s.data_json,'$.home_turn')=+t.turn_id
CROSS JOIN mind_scene_inputs sn ON sn.scene_id=s.id
CROSS JOIN json_each(a.data_json,'$.batch') b ON json_extract(b.value,'$.id')=t.id
CROSS JOIN json_each(json_extract(sn.data_json,'$.manifest'),'$.inputs') i
WHERE json_extract(s.data_json,'$.home_turn') IS NOT NULL
 AND json_extract(s.data_json,'$.capability')='controlled-provider-v1'
 AND json_extract(s.data_json,'$.status')='completed'
 AND json_extract(i.value,'$.pin.kind')='evidence';
