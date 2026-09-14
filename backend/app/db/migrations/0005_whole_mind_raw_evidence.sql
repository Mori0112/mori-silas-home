CREATE TABLE mind_raw_evidence (
    id TEXT PRIMARY KEY CHECK (length(id) = 36),
    record_contract_version TEXT NOT NULL CHECK (
        record_contract_version = 'whole-mind-raw-evidence-record-v1'
    ),
    subject_id TEXT NOT NULL
        REFERENCES mind_subjects(id) ON DELETE RESTRICT,
    source_owner TEXT NOT NULL CHECK (
        source_owner = 'home_message_authority'
    ),
    source_kind TEXT NOT NULL CHECK (
        source_kind = 'home_turn_submit_mori_text_link_v1'
    ),
    source_message_id TEXT NOT NULL CHECK (length(source_message_id) = 36),
    source_session_id TEXT NOT NULL CHECK (length(source_session_id) = 36),
    source_turn_id TEXT NOT NULL CHECK (length(source_turn_id) = 36),
    source_client_id TEXT NOT NULL CHECK (
        length(source_client_id) BETWEEN 1 AND 128
    ),
    source_turn_request_hash TEXT NOT NULL CHECK (
        length(source_turn_request_hash) = 64
        AND source_turn_request_hash NOT GLOB '*[^0-9a-f]*'
    ),
    source_message_type TEXT NOT NULL CHECK (
        source_message_type IN ('text', 'link')
    ),
    observed_actor TEXT NOT NULL CHECK (
        observed_actor = 'home_asserted_mori_role'
    ),
    provenance_kind TEXT NOT NULL CHECK (
        provenance_kind = 'home_server_accepted_message'
    ),
    source_time_ms INTEGER NOT NULL CHECK (source_time_ms >= 0),
    ingested_at_ms INTEGER NOT NULL CHECK (ingested_at_ms >= 0),
    fingerprint_contract_version TEXT NOT NULL CHECK (
        fingerprint_contract_version =
            'home-turn-submit-mori-message-fingerprint-v1'
    ),
    source_fingerprint TEXT NOT NULL CHECK (
        length(source_fingerprint) = 64
        AND source_fingerprint NOT GLOB '*[^0-9a-f]*'
    ),
    historical_existence TEXT NOT NULL CHECK (
        historical_existence = 'occurred'
    ),
    current_source_lifecycle TEXT NOT NULL CHECK (
        current_source_lifecycle IN (
            'current',
            'recalled',
            'soft_deleted',
            'missing',
            'fingerprint_mismatch'
        )
    ),
    current_use_eligibility TEXT NOT NULL CHECK (
        current_use_eligibility IN ('eligible', 'ineligible', 'quarantined')
    ),
    revalidation_state TEXT NOT NULL CHECK (
        revalidation_state IN ('not_required', 'pending')
    ),
    effect_force TEXT NOT NULL CHECK (effect_force = 'not_applicable'),
    current_head_version INTEGER NOT NULL CHECK (current_head_version >= 1),
    head_updated_at_ms INTEGER NOT NULL CHECK (
        head_updated_at_ms >= ingested_at_ms
    ),
    UNIQUE (subject_id, source_owner, source_kind, source_message_id),
    CHECK (
        (current_source_lifecycle = 'current'
            AND current_use_eligibility = 'eligible'
            AND revalidation_state = 'not_required')
        OR
        (current_source_lifecycle IN ('recalled', 'soft_deleted')
            AND current_use_eligibility = 'ineligible'
            AND revalidation_state = 'not_required')
        OR
        (current_source_lifecycle IN ('missing', 'fingerprint_mismatch')
            AND current_use_eligibility = 'quarantined'
            AND revalidation_state = 'pending')
    )
);

CREATE TABLE mind_raw_evidence_validity_events (
    id TEXT PRIMARY KEY CHECK (length(id) = 36),
    event_contract_version TEXT NOT NULL CHECK (
        event_contract_version = 'whole-mind-evidence-validity-event-v1'
    ),
    evidence_id TEXT NOT NULL
        REFERENCES mind_raw_evidence(id) ON DELETE RESTRICT,
    logical_transition_key TEXT NOT NULL UNIQUE CHECK (
        length(logical_transition_key) = 88
        AND substr(logical_transition_key, 1, 24) =
            'wm-evidence-validity-v1:'
        AND substr(logical_transition_key, 25)
            NOT GLOB '*[^0-9a-f]*'
    ),
    transition_kind TEXT NOT NULL CHECK (
        transition_kind IN (
            'admission_current',
            'source_recall_withdrawal',
            'source_delete_current_use_blocked',
            'source_missing_quarantined',
            'source_fingerprint_mismatch_quarantined'
        )
    ),
    source_validation_result TEXT NOT NULL CHECK (
        source_validation_result IN (
            'verified',
            'missing',
            'fingerprint_mismatch',
            'structure_corrupt'
        )
    ),
    source_event_at_ms INTEGER CHECK (
        source_event_at_ms IS NULL OR source_event_at_ms >= 0
    ),
    source_delete_reason TEXT CHECK (
        source_delete_reason IS NULL OR length(source_delete_reason) > 0
    ),
    observed_source_fingerprint TEXT CHECK (
        observed_source_fingerprint IS NULL
        OR (
            length(observed_source_fingerprint) = 64
            AND observed_source_fingerprint NOT GLOB '*[^0-9a-f]*'
        )
    ),
    from_head_version INTEGER NOT NULL CHECK (from_head_version >= 0),
    to_head_version INTEGER NOT NULL CHECK (
        to_head_version = from_head_version + 1
    ),
    from_source_lifecycle TEXT CHECK (
        from_source_lifecycle IS NULL
        OR from_source_lifecycle IN (
            'current',
            'recalled',
            'soft_deleted',
            'missing',
            'fingerprint_mismatch'
        )
    ),
    to_source_lifecycle TEXT NOT NULL CHECK (
        to_source_lifecycle IN (
            'current',
            'recalled',
            'soft_deleted',
            'missing',
            'fingerprint_mismatch'
        )
    ),
    from_use_eligibility TEXT CHECK (
        from_use_eligibility IS NULL
        OR from_use_eligibility IN ('eligible', 'ineligible', 'quarantined')
    ),
    to_use_eligibility TEXT NOT NULL CHECK (
        to_use_eligibility IN ('eligible', 'ineligible', 'quarantined')
    ),
    from_revalidation_state TEXT CHECK (
        from_revalidation_state IS NULL
        OR from_revalidation_state IN ('not_required', 'pending')
    ),
    to_revalidation_state TEXT NOT NULL CHECK (
        to_revalidation_state IN ('not_required', 'pending')
    ),
    effect_force TEXT NOT NULL CHECK (effect_force = 'not_applicable'),
    recorded_at_ms INTEGER NOT NULL CHECK (recorded_at_ms >= 0),
    UNIQUE (evidence_id, to_head_version),
    CHECK (
        (from_head_version = 0
            AND from_source_lifecycle IS NULL
            AND from_use_eligibility IS NULL
            AND from_revalidation_state IS NULL)
        OR
        (from_head_version > 0
            AND from_source_lifecycle IS NOT NULL
            AND from_use_eligibility IS NOT NULL
            AND from_revalidation_state IS NOT NULL)
    ),
    CHECK (
        (transition_kind = 'admission_current'
            AND source_validation_result = 'verified'
            AND from_head_version = 0
            AND to_source_lifecycle = 'current'
            AND to_use_eligibility = 'eligible'
            AND to_revalidation_state = 'not_required'
            AND source_event_at_ms IS NOT NULL
            AND source_delete_reason IS NULL
            AND observed_source_fingerprint IS NOT NULL)
        OR
        (transition_kind = 'source_recall_withdrawal'
            AND source_validation_result = 'verified'
            AND from_head_version > 0
            AND to_source_lifecycle = 'recalled'
            AND to_use_eligibility = 'ineligible'
            AND to_revalidation_state = 'not_required'
            AND source_event_at_ms IS NOT NULL
            AND source_delete_reason IS NULL
            AND observed_source_fingerprint IS NOT NULL)
        OR
        (transition_kind = 'source_delete_current_use_blocked'
            AND source_validation_result = 'verified'
            AND from_head_version > 0
            AND to_source_lifecycle = 'soft_deleted'
            AND to_use_eligibility = 'ineligible'
            AND to_revalidation_state = 'not_required'
            AND source_event_at_ms IS NOT NULL
            AND source_delete_reason IS NOT NULL
            AND observed_source_fingerprint IS NOT NULL)
        OR
        (transition_kind = 'source_missing_quarantined'
            AND source_validation_result = 'missing'
            AND from_head_version > 0
            AND to_source_lifecycle = 'missing'
            AND to_use_eligibility = 'quarantined'
            AND to_revalidation_state = 'pending'
            AND source_event_at_ms IS NULL
            AND source_delete_reason IS NULL
            AND observed_source_fingerprint IS NULL)
        OR
        (transition_kind = 'source_fingerprint_mismatch_quarantined'
            AND source_validation_result IN (
                'fingerprint_mismatch', 'structure_corrupt'
            )
            AND from_head_version > 0
            AND to_source_lifecycle = 'fingerprint_mismatch'
            AND to_use_eligibility = 'quarantined'
            AND to_revalidation_state = 'pending'
            AND source_event_at_ms IS NULL
            AND source_delete_reason IS NULL
            AND (
                (source_validation_result = 'fingerprint_mismatch'
                    AND observed_source_fingerprint IS NOT NULL)
                OR
                (source_validation_result = 'structure_corrupt'
                    AND observed_source_fingerprint IS NULL)
            ))
    )
);

CREATE INDEX mind_raw_evidence_subject_current_use
ON mind_raw_evidence (
    subject_id,
    current_use_eligibility,
    source_time_ms,
    id
);

CREATE INDEX mind_raw_evidence_validity_history
ON mind_raw_evidence_validity_events (evidence_id, to_head_version);
