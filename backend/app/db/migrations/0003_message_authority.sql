CREATE TABLE turns (
    id TEXT PRIMARY KEY,
    session_id TEXT NOT NULL REFERENCES sessions(id) ON DELETE RESTRICT,
    client_turn_id TEXT NOT NULL,
    kind TEXT NOT NULL CHECK (kind IN ('submit', 'regenerate')),
    request_hash TEXT NOT NULL CHECK (length(request_hash) = 64),
    status TEXT NOT NULL CHECK (
        status IN ('pending', 'completed', 'failed', 'canceled')
    ),
    regenerate_from_message_id TEXT REFERENCES messages(id) ON DELETE RESTRICT,
    expected_message_version INTEGER,
    replaces_turn_id TEXT REFERENCES turns(id) ON DELETE RESTRICT,
    error_code TEXT,
    attempt_no INTEGER NOT NULL DEFAULT 0 CHECK (attempt_no >= 0),
    attempt_started_at_ms INTEGER,
    attempt_expires_at_ms INTEGER,
    created_at_ms INTEGER NOT NULL,
    updated_at_ms INTEGER NOT NULL,
    completed_at_ms INTEGER,
    failed_at_ms INTEGER,
    canceled_at_ms INTEGER,
    UNIQUE (session_id, client_turn_id),
    CHECK (
        (kind = 'submit'
            AND regenerate_from_message_id IS NULL
            AND expected_message_version IS NULL
            AND replaces_turn_id IS NULL)
        OR
        (kind = 'regenerate'
            AND regenerate_from_message_id IS NOT NULL
            AND expected_message_version >= 1
            AND replaces_turn_id IS NOT NULL)
    ),
    CHECK (
        (status = 'pending'
            AND error_code IS NULL
            AND attempt_started_at_ms IS NOT NULL
            AND attempt_expires_at_ms IS NOT NULL
            AND completed_at_ms IS NULL
            AND failed_at_ms IS NULL
            AND canceled_at_ms IS NULL)
        OR
        (status = 'completed'
            AND error_code IS NULL
            AND completed_at_ms IS NOT NULL
            AND failed_at_ms IS NULL
            AND canceled_at_ms IS NULL)
        OR
        (status = 'failed'
            AND error_code IS NOT NULL
            AND completed_at_ms IS NULL
            AND failed_at_ms IS NOT NULL
            AND canceled_at_ms IS NULL)
        OR
        (status = 'canceled'
            AND error_code IS NULL
            AND completed_at_ms IS NULL
            AND failed_at_ms IS NULL
            AND canceled_at_ms IS NOT NULL)
    )
);

ALTER TABLE messages
ADD COLUMN turn_id TEXT REFERENCES turns(id) ON DELETE RESTRICT;

ALTER TABLE messages
ADD COLUMN version INTEGER NOT NULL DEFAULT 1 CHECK (version >= 1);

CREATE INDEX turns_session_status
ON turns(session_id, status, updated_at_ms, id);

CREATE INDEX turns_pending_expiry
ON turns(status, attempt_expires_at_ms, id)
WHERE status = 'pending';

CREATE INDEX messages_turn_order
ON messages(turn_id, created_at_ms, id);

CREATE INDEX messages_session_search
ON messages(session_id, type, recalled_at_ms, deleted_at_ms, created_at_ms, id);
