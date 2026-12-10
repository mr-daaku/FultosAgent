CREATE TABLE intent_cache (
    key TEXT PRIMARY KEY,
    program_json TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
