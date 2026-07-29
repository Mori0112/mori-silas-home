CREATE TABLE IF NOT EXISTS schema_migrations (
    version INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    checksum TEXT NOT NULL,
    applied_at_ms INTEGER NOT NULL
);

CREATE TABLE sessions (
    id TEXT PRIMARY KEY,
    kind TEXT NOT NULL,
    title TEXT NOT NULL DEFAULT '',
    created_at_ms INTEGER NOT NULL,
    updated_at_ms INTEGER NOT NULL,
    last_message_at_ms INTEGER,
    archived_at_ms INTEGER
);

CREATE TABLE messages (
    id TEXT PRIMARY KEY,
    session_id TEXT NOT NULL REFERENCES sessions(id) ON DELETE RESTRICT,
    client_id TEXT,
    role TEXT NOT NULL CHECK (role IN ('mori', 'silas', 'system')),
    type TEXT NOT NULL CHECK (
        type IN ('text', 'image', 'video', 'file', 'link', 'nudge', 'recall')
    ),
    content TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL CHECK (
        status IN ('sending', 'sent', 'failed', 'recalled')
    ),
    reply_to_id TEXT REFERENCES messages(id) ON DELETE RESTRICT,
    group_id TEXT,
    is_favorite INTEGER NOT NULL DEFAULT 0 CHECK (is_favorite IN (0, 1)),
    original_content TEXT,
    metadata_json TEXT NOT NULL DEFAULT '{}',
    created_at_ms INTEGER NOT NULL,
    updated_at_ms INTEGER NOT NULL,
    recalled_at_ms INTEGER,
    deleted_at_ms INTEGER,
    delete_reason TEXT
);

CREATE UNIQUE INDEX messages_session_client_id_unique
ON messages(session_id, client_id)
WHERE client_id IS NOT NULL;

CREATE INDEX messages_session_page
ON messages(session_id, created_at_ms, id);

CREATE INDEX messages_session_deleted_page
ON messages(session_id, deleted_at_ms, created_at_ms, id);

CREATE INDEX messages_reply_to
ON messages(reply_to_id);

CREATE INDEX messages_favorites
ON messages(session_id, created_at_ms, id)
WHERE is_favorite = 1 AND deleted_at_ms IS NULL;
