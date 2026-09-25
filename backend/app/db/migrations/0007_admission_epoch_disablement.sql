-- Control-plane revocation only; no Evidence or subjective content.
-- A current chain head may be disabled until a new episode supersedes it.
CREATE TABLE mind_evidence_admission_epoch_disablements (
    epoch_id TEXT PRIMARY KEY
        REFERENCES mind_evidence_admission_epochs(id) ON DELETE RESTRICT,
    record_contract_version TEXT NOT NULL CHECK (
        record_contract_version = 'whole-mind-admission-disablement-v1'
    ),
    disabled_at_ms INTEGER NOT NULL CHECK (disabled_at_ms >= 0),
    reason TEXT NOT NULL CHECK (reason IN ('off', 'shadow', 'blocked'))
);

CREATE TRIGGER mind_admission_disablement_no_update
BEFORE UPDATE ON mind_evidence_admission_epoch_disablements
BEGIN
    SELECT RAISE(ABORT, 'Admission disablement is immutable');
END;

CREATE TRIGGER mind_admission_disablement_no_delete
BEFORE DELETE ON mind_evidence_admission_epoch_disablements
BEGIN
    SELECT RAISE(ABORT, 'Admission disablement is immutable');
END;
