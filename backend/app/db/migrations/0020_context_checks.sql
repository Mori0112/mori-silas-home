-- C1 controlled candidate. Forward-only from the unchanged 0019 checkpoint.
-- Home owns its history barrier; its triggers never name any Mind table.
CREATE TABLE home_history_revision (
 singleton INTEGER PRIMARY KEY CHECK(singleton=1),
 revision INTEGER NOT NULL CHECK(typeof(revision)='integer' AND revision>=0)
) WITHOUT ROWID;
INSERT INTO home_history_revision VALUES(1,0);
CREATE TRIGGER home_history_revision_monotone BEFORE UPDATE ON home_history_revision
WHEN NEW.singleton<>OLD.singleton OR NEW.revision<>OLD.revision+1
BEGIN SELECT RAISE(ABORT,'Home revision must advance once'); END;
CREATE TRIGGER home_history_revision_no_replace BEFORE INSERT ON home_history_revision
WHEN EXISTS(SELECT 1 FROM home_history_revision)
BEGIN SELECT RAISE(ABORT,'Home revision cannot reset'); END;
CREATE TRIGGER home_history_revision_no_delete BEFORE DELETE ON home_history_revision
BEGIN SELECT RAISE(ABORT,'Home revision cannot disappear'); END;
CREATE TRIGGER home_history_message_update AFTER UPDATE ON messages
BEGIN UPDATE home_history_revision SET revision=revision+1 WHERE singleton=1; END;
CREATE TRIGGER home_history_message_delete AFTER DELETE ON messages
BEGIN UPDATE home_history_revision SET revision=revision+1 WHERE singleton=1; END;
CREATE TRIGGER home_history_message_insert BEFORE INSERT ON messages
WHEN EXISTS(SELECT 1 FROM messages WHERE id=NEW.id OR rowid=NEW.rowid
 OR (session_id=NEW.session_id AND client_id=NEW.client_id))
 OR EXISTS(SELECT 1 FROM turns WHERE id=NEW.turn_id AND status='completed')
BEGIN UPDATE home_history_revision SET revision=revision+1 WHERE singleton=1; END;
CREATE TRIGGER home_history_turn_update AFTER UPDATE ON turns
WHEN OLD.status='completed' OR NEW.id<>OLD.id OR NEW.session_id<>OLD.session_id
 OR NEW.request_hash<>OLD.request_hash OR NEW.client_turn_id<>OLD.client_turn_id
 OR NEW.kind<>OLD.kind OR NEW.created_at_ms<>OLD.created_at_ms
BEGIN UPDATE home_history_revision SET revision=revision+1 WHERE singleton=1; END;
CREATE TRIGGER home_history_turn_delete AFTER DELETE ON turns
BEGIN UPDATE home_history_revision SET revision=revision+1 WHERE singleton=1; END;
CREATE TRIGGER home_history_turn_insert BEFORE INSERT ON turns
WHEN EXISTS(SELECT 1 FROM turns WHERE id=NEW.id OR rowid=NEW.rowid
 OR (session_id=NEW.session_id AND client_turn_id=NEW.client_turn_id))
BEGIN UPDATE home_history_revision SET revision=revision+1 WHERE singleton=1; END;

CREATE TABLE mind_context_revision (
 singleton INTEGER PRIMARY KEY CHECK(singleton=1),
 revision INTEGER NOT NULL CHECK(typeof(revision)='integer' AND revision>=0),
 coverage TEXT NOT NULL CHECK(coverage='c1-g0-evidence-v1')
) WITHOUT ROWID;
INSERT INTO mind_context_revision VALUES(1,0,'c1-g0-evidence-v1');
CREATE TRIGGER mind_context_revision_monotone BEFORE UPDATE ON mind_context_revision
WHEN NEW.singleton<>OLD.singleton OR NEW.revision<>OLD.revision+1 OR NEW.coverage<>OLD.coverage
BEGIN SELECT RAISE(ABORT,'C1 revision must advance once'); END;
CREATE TRIGGER mind_context_revision_no_replace BEFORE INSERT ON mind_context_revision
WHEN EXISTS(SELECT 1 FROM mind_context_revision)
BEGIN SELECT RAISE(ABORT,'C1 revision cannot reset'); END;
CREATE TRIGGER mind_context_revision_no_delete BEFORE DELETE ON mind_context_revision
BEGIN SELECT RAISE(ABORT,'C1 revision cannot disappear'); END;
CREATE TRIGGER c1_mind_raw_evidence_update AFTER UPDATE ON mind_raw_evidence
BEGIN UPDATE mind_context_revision SET revision=revision+1 WHERE singleton=1; END;
CREATE TRIGGER c1_mind_raw_evidence_delete AFTER DELETE ON mind_raw_evidence
BEGIN UPDATE mind_context_revision SET revision=revision+1 WHERE singleton=1; END;
CREATE TRIGGER c1_mind_raw_evidence_validity_events_update AFTER UPDATE ON mind_raw_evidence_validity_events
BEGIN UPDATE mind_context_revision SET revision=revision+1 WHERE singleton=1; END;
CREATE TRIGGER c1_mind_raw_evidence_validity_events_delete AFTER DELETE ON mind_raw_evidence_validity_events
BEGIN UPDATE mind_context_revision SET revision=revision+1 WHERE singleton=1; END;
CREATE TRIGGER c1_evidence_replace BEFORE INSERT ON mind_raw_evidence
WHEN EXISTS(SELECT 1 FROM mind_raw_evidence WHERE id=NEW.id OR rowid=NEW.rowid
 OR (subject_id=NEW.subject_id AND source_owner=NEW.source_owner
 AND source_kind=NEW.source_kind AND source_message_id=NEW.source_message_id))
BEGIN UPDATE mind_context_revision SET revision=revision+1 WHERE singleton=1; END;
CREATE TRIGGER c1_validity_append BEFORE INSERT ON mind_raw_evidence_validity_events
WHEN EXISTS(SELECT 1 FROM mind_raw_evidence_validity_events WHERE evidence_id=NEW.evidence_id
 OR id=NEW.id OR logical_transition_key=NEW.logical_transition_key OR rowid=NEW.rowid)
BEGIN UPDATE mind_context_revision SET revision=revision+1 WHERE singleton=1; END;
CREATE TRIGGER c1_lineage_append AFTER INSERT ON mind_evidence_source_lineage
BEGIN UPDATE mind_context_revision SET revision=revision+1 WHERE singleton=1; END;
CREATE TRIGGER c1_obligation_append AFTER INSERT ON mind_dependency_obligations
BEGIN UPDATE mind_context_revision SET revision=revision+1 WHERE singleton=1; END;
CREATE TRIGGER c1_completed_scene_change AFTER UPDATE ON mind_scenes
WHEN json_extract(OLD.data_json,'$.status')='completed'
BEGIN UPDATE mind_context_revision SET revision=revision+1 WHERE singleton=1; END;
CREATE TRIGGER c1_settled_consumption_change AFTER UPDATE ON mind_budget_heads
WHEN json_extract(OLD.data_json,'$.state')='settled'
BEGIN UPDATE mind_context_revision SET revision=revision+1 WHERE singleton=1; END;

CREATE TABLE mind_context_checks (
 id TEXT PRIMARY KEY CHECK(length(id)=64),
 scope TEXT NOT NULL CHECK(length(scope)=64),
 node TEXT NOT NULL CHECK(length(node)=64),
 subject_id TEXT NOT NULL REFERENCES mind_subjects(id),
 data_json TEXT NOT NULL CHECK(json_valid(data_json) AND length(CAST(data_json AS BLOB))<=65536),
 digest TEXT NOT NULL CHECK(length(digest)=64),
 CHECK(COALESCE(json_extract(data_json,'$.contract')='c1-check-v1'
 AND json_extract(data_json,'$.id')=id AND json_extract(data_json,'$.scope')=scope
 AND json_extract(data_json,'$.node')=node AND json_extract(data_json,'$.subject')=subject_id,0))
) WITHOUT ROWID;
CREATE INDEX mind_context_checks_lookup ON mind_context_checks(scope,node,json_extract(data_json,'$.checked') DESC,id DESC);
CREATE INDEX mind_context_checks_producer ON mind_context_checks(json_extract(data_json,'$.producer.scene'));
CREATE TRIGGER c1_existing_dependency_edge AFTER INSERT ON mind_dependency_edges
WHEN EXISTS(SELECT 1 FROM mind_dependency_manifests m JOIN mind_context_checks p
 ON json_extract(p.data_json,'$.producer.scene')=m.target_id WHERE m.operation_id=NEW.manifest_id)
BEGIN UPDATE mind_context_revision SET revision=revision+1 WHERE singleton=1; END;
CREATE TRIGGER c1_existing_dependency_version AFTER INSERT ON mind_dependency_manifests
WHEN EXISTS(SELECT 1 FROM mind_context_checks WHERE json_extract(data_json,'$.producer.scene')=NEW.target_id)
BEGIN UPDATE mind_context_revision SET revision=revision+1 WHERE singleton=1; END;
CREATE TRIGGER c1_subject_update AFTER UPDATE ON mind_subjects
BEGIN UPDATE mind_context_revision SET revision=revision+1 WHERE singleton=1; END;
CREATE TRIGGER c1_subject_delete AFTER DELETE ON mind_subjects
BEGIN UPDATE mind_context_revision SET revision=revision+1 WHERE singleton=1; END;
CREATE TRIGGER c1_subject_replace BEFORE INSERT ON mind_subjects
WHEN EXISTS(SELECT 1 FROM mind_subjects WHERE id=NEW.id OR subject_key=NEW.subject_key OR rowid=NEW.rowid)
BEGIN UPDATE mind_context_revision SET revision=revision+1 WHERE singleton=1; END;
CREATE TABLE mind_context_check_edges (
 check_id TEXT NOT NULL REFERENCES mind_context_checks(id),
 ordinal INTEGER NOT NULL CHECK(typeof(ordinal)='integer' AND ordinal BETWEEN 0 AND 31),
 source_json TEXT NOT NULL CHECK(json_valid(source_json) AND length(CAST(source_json AS BLOB))<=8192),
 child_id TEXT REFERENCES mind_context_checks(id),
 PRIMARY KEY(check_id,ordinal)
) WITHOUT ROWID;
CREATE TRIGGER mind_context_check_edges_declared BEFORE INSERT ON mind_context_check_edges
WHEN NOT EXISTS(SELECT 1 FROM mind_context_checks p,json_each(p.data_json,'$.inputs') i
 WHERE p.id=NEW.check_id AND i.key=NEW.ordinal
 AND json_extract(i.value,'$.source')=NEW.source_json
 AND json_extract(i.value,'$.child') IS NEW.child_id)
BEGIN SELECT RAISE(ABORT,'Undeclared C1 direct edge'); END;
CREATE TABLE mind_context_rechecks (
 id TEXT NOT NULL,
 sequence INTEGER NOT NULL CHECK(typeof(sequence)='integer' AND sequence BETWEEN 1 AND 2048),
 subject_id TEXT NOT NULL REFERENCES mind_subjects(id),
 data_json TEXT NOT NULL CHECK(json_valid(data_json) AND length(CAST(data_json AS BLOB))<=131072),
 digest TEXT NOT NULL CHECK(length(digest)=64),
 PRIMARY KEY(id,sequence),
 CHECK(COALESCE(json_extract(data_json,'$.contract')='c1-recheck-v1'
 AND json_extract(data_json,'$.id')=id AND json_extract(data_json,'$.sequence')=sequence
 AND json_extract(data_json,'$.subject')=subject_id,0))
) WITHOUT ROWID;
CREATE TRIGGER mind_context_rechecks_sequence BEFORE INSERT ON mind_context_rechecks
WHEN NEW.sequence<>COALESCE((SELECT MAX(sequence)+1 FROM mind_context_rechecks WHERE id=NEW.id),1)
BEGIN SELECT RAISE(ABORT,'Noncontiguous C1 progress'); END;
CREATE TRIGGER mind_context_checks_no_replace BEFORE INSERT ON mind_context_checks
WHEN EXISTS(SELECT 1 FROM mind_context_checks WHERE id=NEW.id)
BEGIN SELECT RAISE(ABORT,'Immutable C1 history'); END;
CREATE TRIGGER mind_context_checks_no_update BEFORE UPDATE ON mind_context_checks
BEGIN SELECT RAISE(ABORT,'Immutable C1 history'); END;
CREATE TRIGGER mind_context_checks_no_delete BEFORE DELETE ON mind_context_checks
BEGIN SELECT RAISE(ABORT,'Immutable C1 history'); END;
CREATE TRIGGER mind_context_check_edges_no_replace BEFORE INSERT ON mind_context_check_edges
WHEN EXISTS(SELECT 1 FROM mind_context_check_edges WHERE check_id=NEW.check_id AND ordinal=NEW.ordinal)
BEGIN SELECT RAISE(ABORT,'Immutable C1 history'); END;
CREATE TRIGGER mind_context_check_edges_no_update BEFORE UPDATE ON mind_context_check_edges
BEGIN SELECT RAISE(ABORT,'Immutable C1 history'); END;
CREATE TRIGGER mind_context_check_edges_no_delete BEFORE DELETE ON mind_context_check_edges
BEGIN SELECT RAISE(ABORT,'Immutable C1 history'); END;
CREATE TRIGGER mind_context_rechecks_no_replace BEFORE INSERT ON mind_context_rechecks
WHEN EXISTS(SELECT 1 FROM mind_context_rechecks WHERE id=NEW.id AND sequence=NEW.sequence)
BEGIN SELECT RAISE(ABORT,'Immutable C1 history'); END;
CREATE TRIGGER mind_context_rechecks_no_update BEFORE UPDATE ON mind_context_rechecks
BEGIN SELECT RAISE(ABORT,'Immutable C1 history'); END;
CREATE TRIGGER mind_context_rechecks_no_delete BEFORE DELETE ON mind_context_rechecks
BEGIN SELECT RAISE(ABORT,'Immutable C1 history'); END;
