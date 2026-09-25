-- A2 operational proof that Home begin committed under the admission fence.
-- Off/Shadow never create these records; they are not Evidence or Scene reads.
CREATE TABLE mind_evidence_admission_home_acceptances (
    obligation_id TEXT PRIMARY KEY
        REFERENCES mind_evidence_admission_obligations(id) ON DELETE RESTRICT,
    record_contract_version TEXT NOT NULL CHECK (
        record_contract_version = 'whole-mind-home-admission-acceptance-v1'
    ),
    home_turn_id TEXT NOT NULL CHECK (length(home_turn_id) = 36),
    home_turn_created_at_ms INTEGER NOT NULL CHECK (home_turn_created_at_ms >= 0)
);

CREATE TRIGGER mind_admission_acceptance_no_update
BEFORE UPDATE ON mind_evidence_admission_home_acceptances
BEGIN
    SELECT RAISE(ABORT, 'Home admission acceptance is immutable');
END;

CREATE TRIGGER mind_admission_acceptance_no_delete
BEFORE DELETE ON mind_evidence_admission_home_acceptances
BEGIN
    SELECT RAISE(ABORT, 'Home admission acceptance is immutable');
END;
