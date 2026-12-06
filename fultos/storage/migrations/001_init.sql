-- 001_init.sql — full schema from docs/04_DATABASE.md §1
CREATE TABLE schema_version (version INTEGER PRIMARY KEY, applied_at TEXT NOT NULL);

CREATE TABLE tasks (
  id            TEXT PRIMARY KEY,              -- uuid4
  channel       TEXT NOT NULL,                 -- telegram | voice | api | scheduler
  user_ref      TEXT,                          -- telegram chat id etc.
  input_text    TEXT NOT NULL,
  status        TEXT NOT NULL,                 -- queued|running|waiting_confirm|paused|done|failed|cancelled
  summary       TEXT,
  error         TEXT,
  model_used    TEXT,
  steps_count   INTEGER DEFAULT 0,
  tokens_in     INTEGER DEFAULT 0,
  tokens_out    INTEGER DEFAULT 0,
  created_at    TEXT NOT NULL,
  started_at    TEXT,
  finished_at   TEXT
);
CREATE INDEX idx_tasks_status ON tasks(status, created_at);

CREATE TABLE task_steps (
  id          INTEGER PRIMARY KEY AUTOINCREMENT,
  task_id     TEXT NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
  idx         INTEGER NOT NULL,
  role        TEXT NOT NULL,                   -- assistant|tool|system
  tool_name   TEXT,
  args_json   TEXT,
  result_json TEXT,
  ok          INTEGER,
  duration_ms INTEGER,
  screenshot_path TEXT,
  created_at  TEXT NOT NULL
);
CREATE INDEX idx_steps_task ON task_steps(task_id, idx);

CREATE TABLE messages (                        -- chat history for context window
  id         INTEGER PRIMARY KEY AUTOINCREMENT,
  channel    TEXT NOT NULL,
  role       TEXT NOT NULL,                    -- user|assistant
  content    TEXT NOT NULL,
  task_id    TEXT REFERENCES tasks(id) ON DELETE SET NULL,
  created_at TEXT NOT NULL
);

CREATE TABLE memories (                        -- long-term facts/preferences
  id          INTEGER PRIMARY KEY AUTOINCREMENT,
  kind        TEXT NOT NULL,                   -- fact|preference|procedure|person
  key         TEXT,
  content     TEXT NOT NULL,
  embedding   BLOB,                            -- optional float32 vector
  importance  INTEGER DEFAULT 3,               -- 1..5
  created_at  TEXT NOT NULL,
  last_used_at TEXT,
  use_count   INTEGER DEFAULT 0
);
CREATE VIRTUAL TABLE memories_fts USING fts5(content, key, content='memories', content_rowid='id');

CREATE TABLE confirmations (
  id          TEXT PRIMARY KEY,
  task_id     TEXT NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
  tool_name   TEXT NOT NULL,
  args_json   TEXT NOT NULL,
  risk        INTEGER NOT NULL,
  status      TEXT NOT NULL,                   -- pending|allowed_once|allowed_task|denied|expired
  created_at  TEXT NOT NULL,
  resolved_at TEXT
);

CREATE TABLE audit_log (                       -- append-only, never updated/deleted by app
  id         INTEGER PRIMARY KEY AUTOINCREMENT,
  ts         TEXT NOT NULL,
  actor      TEXT NOT NULL,                    -- owner|agent|system|scheduler
  action     TEXT NOT NULL,                    -- tool.run|auth.denied|config.change|kill|...
  target     TEXT,
  detail_json TEXT,
  risk       INTEGER DEFAULT 0,
  task_id    TEXT
);
CREATE INDEX idx_audit_ts ON audit_log(ts);

CREATE TABLE schedules (
  id          TEXT PRIMARY KEY,
  name        TEXT NOT NULL,
  cron        TEXT,                            -- cron expr OR null
  run_at      TEXT,                            -- one-shot ISO time OR null
  prompt      TEXT NOT NULL,                   -- task text to run
  enabled     INTEGER NOT NULL DEFAULT 1,
  last_run_at TEXT,
  created_at  TEXT NOT NULL
);

CREATE TABLE watchers (                        -- screen.watch conditions
  id          TEXT PRIMARY KEY,
  name        TEXT NOT NULL,
  region_json TEXT,                            -- null = full screen
  interval_ms INTEGER NOT NULL DEFAULT 2000,
  condition   TEXT NOT NULL,                   -- natural-language or "text_contains:..."
  on_match    TEXT NOT NULL,                   -- prompt/task to run or "notify"
  enabled     INTEGER NOT NULL DEFAULT 1,
  created_at  TEXT NOT NULL
);

CREATE TABLE settings (key TEXT PRIMARY KEY, value_json TEXT NOT NULL, updated_at TEXT NOT NULL);

CREATE TABLE tool_stats (                      -- for debugging/perf
  tool_name TEXT PRIMARY KEY,
  calls INTEGER DEFAULT 0, failures INTEGER DEFAULT 0,
  avg_ms REAL DEFAULT 0, last_error TEXT, last_called_at TEXT
);
