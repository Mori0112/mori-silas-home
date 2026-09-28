-- F1-8: immutable named owner records and append-only histories. No hidden rowid.
CREATE TABLE mind_intents (
 id TEXT PRIMARY KEY, subject_id TEXT NOT NULL REFERENCES mind_subjects(id),
 decision_id TEXT NOT NULL UNIQUE REFERENCES mind_decisions(id) DEFERRABLE INITIALLY DEFERRED,
 data_json TEXT NOT NULL CHECK(json_valid(data_json) AND length(CAST(data_json AS BLOB))<=131072),
 digest TEXT NOT NULL CHECK(length(digest)=64)
) WITHOUT ROWID;
CREATE TRIGGER mind_intents_no_replace BEFORE INSERT ON mind_intents
WHEN EXISTS(SELECT 1 FROM mind_intents WHERE id=NEW.id OR decision_id=NEW.decision_id)
BEGIN SELECT RAISE(ABORT,'Immutable F1-8 binding'); END;
CREATE TABLE mind_actions (
 id TEXT PRIMARY KEY, subject_id TEXT NOT NULL REFERENCES mind_subjects(id),
 intent_id TEXT NOT NULL UNIQUE REFERENCES mind_intents(id) DEFERRABLE INITIALLY DEFERRED,
 data_json TEXT NOT NULL CHECK(json_valid(data_json) AND length(CAST(data_json AS BLOB))<=131072),
 digest TEXT NOT NULL CHECK(length(digest)=64)
) WITHOUT ROWID;
CREATE TRIGGER mind_actions_no_replace BEFORE INSERT ON mind_actions
WHEN EXISTS(SELECT 1 FROM mind_actions WHERE id=NEW.id OR intent_id=NEW.intent_id)
BEGIN SELECT RAISE(ABORT,'Immutable F1-8 binding'); END;
CREATE TABLE mind_pending_scope_effects (
 id TEXT PRIMARY KEY, subject_id TEXT NOT NULL REFERENCES mind_subjects(id),
 action_id TEXT NOT NULL UNIQUE REFERENCES mind_actions(id) DEFERRABLE INITIALLY DEFERRED,
 data_json TEXT NOT NULL CHECK(json_valid(data_json) AND length(CAST(data_json AS BLOB))<=131072),
 digest TEXT NOT NULL CHECK(length(digest)=64)
) WITHOUT ROWID;
CREATE TRIGGER mind_pending_scope_effects_no_replace BEFORE INSERT ON mind_pending_scope_effects
WHEN EXISTS(SELECT 1 FROM mind_pending_scope_effects WHERE id=NEW.id OR action_id=NEW.action_id)
BEGIN SELECT RAISE(ABORT,'Immutable F1-8 binding'); END;
CREATE TABLE mind_provisional_constraints (
 id TEXT PRIMARY KEY, subject_id TEXT NOT NULL REFERENCES mind_subjects(id),
 effect_id TEXT NOT NULL UNIQUE REFERENCES mind_pending_scope_effects(id) DEFERRABLE INITIALLY DEFERRED,
 data_json TEXT NOT NULL CHECK(json_valid(data_json) AND length(CAST(data_json AS BLOB))<=131072),
 digest TEXT NOT NULL CHECK(length(digest)=64)
) WITHOUT ROWID;
CREATE TRIGGER mind_provisional_constraints_no_replace BEFORE INSERT ON mind_provisional_constraints
WHEN EXISTS(SELECT 1 FROM mind_provisional_constraints WHERE id=NEW.id OR effect_id=NEW.effect_id)
BEGIN SELECT RAISE(ABORT,'Immutable F1-8 binding'); END;
CREATE TABLE mind_constraint_resolutions (
 id TEXT PRIMARY KEY, subject_id TEXT NOT NULL REFERENCES mind_subjects(id),
 constraint_id TEXT NOT NULL UNIQUE REFERENCES mind_provisional_constraints(id) DEFERRABLE INITIALLY DEFERRED,
 data_json TEXT NOT NULL CHECK(json_valid(data_json) AND length(CAST(data_json AS BLOB))<=131072),
 digest TEXT NOT NULL CHECK(length(digest)=64)
) WITHOUT ROWID;
CREATE TRIGGER mind_constraint_resolutions_no_replace BEFORE INSERT ON mind_constraint_resolutions
WHEN EXISTS(SELECT 1 FROM mind_constraint_resolutions WHERE id=NEW.id OR constraint_id=NEW.constraint_id)
BEGIN SELECT RAISE(ABORT,'Immutable F1-8 binding'); END;
CREATE TABLE mind_outbox_events (
 action_id TEXT NOT NULL REFERENCES mind_actions(id), version INTEGER NOT NULL CHECK(typeof(version)='integer' AND version>0),
 event_id TEXT NOT NULL UNIQUE, command_json TEXT NOT NULL CHECK(json_valid(command_json) AND length(CAST(command_json AS BLOB))<=131072),
 state_json TEXT NOT NULL CHECK(json_valid(state_json) AND length(CAST(state_json AS BLOB))<=131072),
 digest TEXT NOT NULL CHECK(length(digest)=64), PRIMARY KEY(action_id,version)
) WITHOUT ROWID;
CREATE TRIGGER mind_outbox_events_sequence BEFORE INSERT ON mind_outbox_events
WHEN NEW.version != COALESCE((SELECT MAX(version) FROM mind_outbox_events WHERE action_id=NEW.action_id),0)+1
BEGIN SELECT RAISE(ABORT,'Outbox requires next version'); END;
CREATE TRIGGER mind_outbox_events_no_replace BEFORE INSERT ON mind_outbox_events
WHEN EXISTS(SELECT 1 FROM mind_outbox_events WHERE event_id=NEW.event_id OR (action_id=NEW.action_id AND version=NEW.version))
BEGIN SELECT RAISE(ABORT,'Immutable Outbox history'); END;
CREATE UNIQUE INDEX mind_outbox_one_handoff ON mind_outbox_events(action_id,json_extract(command_json,'$.args.reservation'))
WHERE json_extract(command_json,'$.kind')='handoff';
CREATE TRIGGER mind_outbox_handoff_no_replace BEFORE INSERT ON mind_outbox_events
WHEN json_extract(NEW.command_json,'$.kind')='handoff' AND EXISTS(
 SELECT 1 FROM mind_outbox_events WHERE action_id=NEW.action_id AND json_extract(command_json,'$.kind')='handoff'
 AND json_extract(command_json,'$.args.reservation')=json_extract(NEW.command_json,'$.args.reservation'))
BEGIN SELECT RAISE(ABORT,'Immutable handoff cannot be replaced'); END;
CREATE INDEX mind_outbox_reservation ON mind_outbox_events(action_id,json_extract(command_json,'$.args.reservation'));
CREATE INDEX mind_outbox_kind ON mind_outbox_events(action_id,json_extract(command_json,'$.kind'),version);
CREATE TABLE mind_action_outcomes (
 id TEXT PRIMARY KEY, action_id TEXT NOT NULL REFERENCES mind_actions(id),
 reservation_id TEXT NOT NULL UNIQUE REFERENCES mind_budget_heads(id),
 data_json TEXT NOT NULL CHECK(json_valid(data_json) AND length(CAST(data_json AS BLOB))<=16384),
 digest TEXT NOT NULL CHECK(length(digest)=64)
) WITHOUT ROWID;
CREATE TRIGGER mind_action_outcomes_no_replace BEFORE INSERT ON mind_action_outcomes
WHEN EXISTS(SELECT 1 FROM mind_action_outcomes WHERE id=NEW.id OR reservation_id=NEW.reservation_id)
BEGIN SELECT RAISE(ABORT,'Immutable Outcome evidence'); END;
CREATE INDEX mind_action_outcome_lookup ON mind_action_outcomes(action_id,id);
CREATE TABLE mind_capability_scope_events (
 subject_id TEXT NOT NULL REFERENCES mind_subjects(id), target TEXT NOT NULL,
 generation INTEGER NOT NULL CHECK(typeof(generation)='integer' AND generation>0), event_id TEXT NOT NULL UNIQUE,
 data_json TEXT NOT NULL CHECK(json_valid(data_json) AND length(CAST(data_json AS BLOB))<=16384),
 digest TEXT NOT NULL CHECK(length(digest)=64), PRIMARY KEY(subject_id,target,generation)
) WITHOUT ROWID;
CREATE TRIGGER mind_capability_scope_events_sequence BEFORE INSERT ON mind_capability_scope_events
WHEN NEW.generation != COALESCE((SELECT MAX(generation) FROM mind_capability_scope_events WHERE subject_id=NEW.subject_id AND target=NEW.target),0)+1
BEGIN SELECT RAISE(ABORT,'Scope requires next version'); END;
CREATE TRIGGER mind_capability_scope_events_no_replace BEFORE INSERT ON mind_capability_scope_events
WHEN EXISTS(SELECT 1 FROM mind_capability_scope_events WHERE event_id=NEW.event_id OR (subject_id=NEW.subject_id AND target=NEW.target AND generation=NEW.generation))
BEGIN SELECT RAISE(ABORT,'Immutable scope history'); END;
CREATE INDEX mind_constraint_target ON mind_provisional_constraints(subject_id,json_extract(data_json,'$.target'),id);
CREATE INDEX mind_scope_effect_reason ON mind_capability_scope_events(subject_id,target,json_extract(data_json,'$.effect'),json_extract(data_json,'$.reason'));
CREATE INDEX mind_outbox_fact ON mind_outbox_events(action_id,json_extract(command_json,'$.kind'),json_extract(command_json,'$.args.delivery'),version);
CREATE INDEX mind_outbox_mode ON mind_outbox_events(action_id,json_extract(command_json,'$.kind'),json_extract(state_json,'$.request.mode'),version);
CREATE UNIQUE INDEX mind_actions_outbox_identity ON mind_actions(json_extract(data_json,'$.outbox'));
CREATE TRIGGER mind_actions_outbox_no_replace BEFORE INSERT ON mind_actions
WHEN EXISTS(SELECT 1 FROM mind_actions WHERE json_extract(data_json,'$.outbox')=json_extract(NEW.data_json,'$.outbox'))
BEGIN SELECT RAISE(ABORT,'Immutable Outbox identity'); END;
CREATE TRIGGER mind_intents_no_update BEFORE UPDATE ON mind_intents
BEGIN SELECT RAISE(ABORT,'Immutable F1-8 history'); END;
CREATE TRIGGER mind_intents_no_delete BEFORE DELETE ON mind_intents
BEGIN SELECT RAISE(ABORT,'Immutable F1-8 history'); END;
CREATE TRIGGER mind_actions_no_update BEFORE UPDATE ON mind_actions
BEGIN SELECT RAISE(ABORT,'Immutable F1-8 history'); END;
CREATE TRIGGER mind_actions_no_delete BEFORE DELETE ON mind_actions
BEGIN SELECT RAISE(ABORT,'Immutable F1-8 history'); END;
CREATE TRIGGER mind_pending_scope_effects_no_update BEFORE UPDATE ON mind_pending_scope_effects
BEGIN SELECT RAISE(ABORT,'Immutable F1-8 history'); END;
CREATE TRIGGER mind_pending_scope_effects_no_delete BEFORE DELETE ON mind_pending_scope_effects
BEGIN SELECT RAISE(ABORT,'Immutable F1-8 history'); END;
CREATE TRIGGER mind_provisional_constraints_no_update BEFORE UPDATE ON mind_provisional_constraints
BEGIN SELECT RAISE(ABORT,'Immutable F1-8 history'); END;
CREATE TRIGGER mind_provisional_constraints_no_delete BEFORE DELETE ON mind_provisional_constraints
BEGIN SELECT RAISE(ABORT,'Immutable F1-8 history'); END;
CREATE TRIGGER mind_constraint_resolutions_no_update BEFORE UPDATE ON mind_constraint_resolutions
BEGIN SELECT RAISE(ABORT,'Immutable F1-8 history'); END;
CREATE TRIGGER mind_constraint_resolutions_no_delete BEFORE DELETE ON mind_constraint_resolutions
BEGIN SELECT RAISE(ABORT,'Immutable F1-8 history'); END;
CREATE TRIGGER mind_outbox_events_no_update BEFORE UPDATE ON mind_outbox_events
BEGIN SELECT RAISE(ABORT,'Immutable F1-8 history'); END;
CREATE TRIGGER mind_outbox_events_no_delete BEFORE DELETE ON mind_outbox_events
BEGIN SELECT RAISE(ABORT,'Immutable F1-8 history'); END;
CREATE TRIGGER mind_action_outcomes_no_update BEFORE UPDATE ON mind_action_outcomes
BEGIN SELECT RAISE(ABORT,'Immutable F1-8 history'); END;
CREATE TRIGGER mind_action_outcomes_no_delete BEFORE DELETE ON mind_action_outcomes
BEGIN SELECT RAISE(ABORT,'Immutable F1-8 history'); END;
CREATE TRIGGER mind_capability_scope_events_no_update BEFORE UPDATE ON mind_capability_scope_events
BEGIN SELECT RAISE(ABORT,'Immutable F1-8 history'); END;
CREATE TRIGGER mind_capability_scope_events_no_delete BEFORE DELETE ON mind_capability_scope_events
BEGIN SELECT RAISE(ABORT,'Immutable F1-8 history'); END;
