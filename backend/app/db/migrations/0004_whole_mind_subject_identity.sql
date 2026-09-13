CREATE TABLE mind_subjects (
    id TEXT PRIMARY KEY CHECK (length(id) = 36),
    subject_key TEXT NOT NULL UNIQUE CHECK (length(subject_key) > 0),
    created_at_ms INTEGER NOT NULL CHECK (created_at_ms >= 0)
);

INSERT INTO mind_subjects (id, subject_key, created_at_ms)
VALUES (
    '32b560e2-bc75-5a41-b3d2-0b34b7e87250',
    'silas',
    1789056000000
);
