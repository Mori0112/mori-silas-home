CREATE TABLE mind_evidence_admission_epochs (
    id TEXT PRIMARY KEY CHECK (length(id) = 36),
    record_contract_version TEXT NOT NULL CHECK (
        record_contract_version = 'whole-mind-evidence-admission-epoch-v1'
    ),
    subject_id TEXT NOT NULL REFERENCES mind_subjects(id) ON DELETE RESTRICT,
    source_scope TEXT NOT NULL CHECK (
        source_scope = 'home_turn_submit_accepted_mori_message_v1'
    ),
    covered_session_id TEXT NOT NULL CHECK (
        covered_session_id = '1ae8d3af-f948-5171-b094-e5b3aa06cede'
    ),
    epoch_key_fingerprint_contract_version TEXT NOT NULL CHECK (
        epoch_key_fingerprint_contract_version =
            'whole-mind-admission-epoch-key-fingerprint-v1'
    ),
    epoch_key_fingerprint TEXT NOT NULL CHECK (
        length(epoch_key_fingerprint) = 64
        AND epoch_key_fingerprint NOT GLOB '*[^0-9a-f]*'
    ),
    runtime_configuration_generation_contract_version TEXT NOT NULL CHECK (
        runtime_configuration_generation_contract_version =
            'whole-mind-runtime-configuration-generation-ref-v1'
    ),
    runtime_configuration_generation TEXT NOT NULL CHECK (
        length(runtime_configuration_generation) BETWEEN 1 AND 256
    ),
    start_watermark_created_at_ms INTEGER,
    start_watermark_message_id TEXT,
    lifecycle TEXT NOT NULL CHECK (lifecycle IN ('current', 'superseded')),
    owner_version INTEGER NOT NULL CHECK (owner_version IN (1, 2)),
    created_at_ms INTEGER NOT NULL CHECK (created_at_ms >= 0),
    superseded_at_ms INTEGER CHECK (superseded_at_ms >= 0),
    superseded_by_epoch_id TEXT,
    UNIQUE (
        epoch_key_fingerprint_contract_version,
        epoch_key_fingerprint
    ),
    UNIQUE (id, subject_id, source_scope, covered_session_id),
    FOREIGN KEY (
        superseded_by_epoch_id,
        subject_id,
        source_scope,
        covered_session_id
    ) REFERENCES mind_evidence_admission_epochs (
        id,
        subject_id,
        source_scope,
        covered_session_id
    ) ON DELETE RESTRICT DEFERRABLE INITIALLY DEFERRED,
    CHECK (
        (start_watermark_created_at_ms IS NULL
            AND start_watermark_message_id IS NULL)
        OR
        (start_watermark_created_at_ms IS NOT NULL
            AND start_watermark_message_id IS NOT NULL
            AND start_watermark_created_at_ms >= 0
            AND length(start_watermark_message_id) = 36)
    ),
    CHECK (
        (lifecycle = 'current'
            AND owner_version = 1
            AND superseded_at_ms IS NULL
            AND superseded_by_epoch_id IS NULL)
        OR
        (lifecycle = 'superseded'
            AND owner_version = 2
            AND superseded_at_ms IS NOT NULL
            AND superseded_at_ms >= created_at_ms
            AND superseded_by_epoch_id IS NOT NULL
            AND superseded_by_epoch_id <> id)
    )
);

CREATE UNIQUE INDEX mind_evidence_admission_current_scope
ON mind_evidence_admission_epochs (
    subject_id,
    source_scope,
    covered_session_id
)
WHERE lifecycle = 'current';

CREATE INDEX mind_evidence_admission_epochs_scope_history
ON mind_evidence_admission_epochs (
    subject_id,
    source_scope,
    covered_session_id,
    created_at_ms,
    id
);

CREATE TABLE mind_evidence_admission_obligations (
    id TEXT PRIMARY KEY CHECK (length(id) = 36),
    record_contract_version TEXT NOT NULL CHECK (
        record_contract_version = 'whole-mind-evidence-admission-obligation-v1'
    ),
    epoch_id TEXT NOT NULL,
    subject_id TEXT NOT NULL,
    source_scope TEXT NOT NULL CHECK (
        source_scope = 'home_turn_submit_accepted_mori_message_v1'
    ),
    covered_session_id TEXT NOT NULL CHECK (
        covered_session_id = '1ae8d3af-f948-5171-b094-e5b3aa06cede'
    ),
    client_turn_id TEXT NOT NULL CHECK (length(client_turn_id) = 36),
    request_hash_contract_version TEXT NOT NULL CHECK (
        request_hash_contract_version = 'home-turn-submit-request-hash-v1'
    ),
    request_hash TEXT NOT NULL CHECK (
        length(request_hash) = 64
        AND request_hash NOT GLOB '*[^0-9a-f]*'
    ),
    expected_mori_message_count INTEGER NOT NULL CHECK (
        expected_mori_message_count BETWEEN 1 AND 16
    ),
    state TEXT NOT NULL CHECK (state IN ('prepared', 'settled')),
    current_version INTEGER NOT NULL CHECK (current_version IN (1, 2)),
    created_at_ms INTEGER NOT NULL CHECK (created_at_ms >= 0),
    head_updated_at_ms INTEGER NOT NULL CHECK (
        head_updated_at_ms >= created_at_ms
    ),
    settled_home_turn_id TEXT,
    settled_home_turn_created_at_ms INTEGER CHECK (
        settled_home_turn_created_at_ms >= 0
    ),
    settlement_manifest_contract_version TEXT CHECK (
        settlement_manifest_contract_version IS NULL
        OR settlement_manifest_contract_version =
            'whole-mind-evidence-admission-settlement-manifest-v1'
    ),
    settlement_manifest_digest TEXT CHECK (
        settlement_manifest_digest IS NULL
        OR (
            length(settlement_manifest_digest) = 64
            AND settlement_manifest_digest NOT GLOB '*[^0-9a-f]*'
        )
    ),
    settled_message_count INTEGER CHECK (
        settled_message_count BETWEEN 1 AND 16
    ),
    settled_at_ms INTEGER CHECK (settled_at_ms >= 0),
    FOREIGN KEY (
        epoch_id,
        subject_id,
        source_scope,
        covered_session_id
    ) REFERENCES mind_evidence_admission_epochs (
        id,
        subject_id,
        source_scope,
        covered_session_id
    ) ON DELETE RESTRICT,
    UNIQUE (epoch_id, covered_session_id, client_turn_id),
    CHECK (
        (state = 'prepared'
            AND current_version = 1
            AND settled_home_turn_id IS NULL
            AND settled_home_turn_created_at_ms IS NULL
            AND settlement_manifest_contract_version IS NULL
            AND settlement_manifest_digest IS NULL
            AND settled_message_count IS NULL
            AND settled_at_ms IS NULL)
        OR
        (state = 'settled'
            AND current_version = 2
            AND settled_home_turn_id IS NOT NULL
            AND length(settled_home_turn_id) = 36
            AND settled_home_turn_created_at_ms IS NOT NULL
            AND settlement_manifest_contract_version IS NOT NULL
            AND settlement_manifest_contract_version =
                'whole-mind-evidence-admission-settlement-manifest-v1'
            AND settlement_manifest_digest IS NOT NULL
            AND settled_message_count IS NOT NULL
            AND settled_message_count = expected_mori_message_count
            AND settled_at_ms IS NOT NULL
            AND settled_at_ms >= created_at_ms
            AND head_updated_at_ms >= settled_at_ms)
    )
);

CREATE INDEX mind_evidence_admission_obligations_recovery
ON mind_evidence_admission_obligations (state, created_at_ms, id);

CREATE INDEX mind_evidence_admission_obligations_epoch
ON mind_evidence_admission_obligations (epoch_id, state, created_at_ms, id);

CREATE INDEX mind_evidence_admission_obligations_client_turn_integrity
ON mind_evidence_admission_obligations (client_turn_id, created_at_ms, id);
