# 04 — DATABASE

SQLite, file `data/fultos.db`, WAL mode, foreign keys ON, accessed via `aiosqlite` through `storage/db.py`. One repository file per table in `storage/repositories/`. Migrations = numbered SQL files in `storage/migrations/` (`001_init.sql`, …) applied in order at startup, version in `schema_version`.

Migration `003_task_latency.sql` adds `tasks.perf_json`, `task_steps.stage` and
`task_steps.started_offset_ms`. Timing rows contain the stage, an optional tool
or role label, and the duration. Offsets share the task's monotonic input origin.

## 1. Tables (DDL for `001_init.sql`)
```sql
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
```

### Migration 002: task plans

```sql
ALTER TABLE tasks ADD COLUMN replans INTEGER NOT NULL DEFAULT 0;
ALTER TABLE tasks ADD COLUMN verify_failures INTEGER NOT NULL DEFAULT 0;

CREATE TABLE task_plans (
  task_id    TEXT PRIMARY KEY REFERENCES tasks(id) ON DELETE CASCADE,
  plan_json  TEXT NOT NULL,
  state_json TEXT NOT NULL,
  updated_at TEXT NOT NULL
);
```

`task_plans_repo.py` upserts the current plan and its mutable state. The migration
keeps the task's recovery and verification counters in sync with the saved state.

## 2. Rules
- Timestamps: ISO-8601 UTC strings (`datetime.utcnow().isoformat()`).
- IDs: uuid4 strings for tasks/confirmations/schedules/watchers.
- **Never store secrets** (API keys, bot token) in DB. They live in `.env` / Windows Credential Manager (`keyring`).
- `audit_log` is append-only; repository exposes only `add()` and `query()`.
- Command output / file contents in `result_json` are truncated to 20 KB; full output saved under `data/artifacts/<task_id>/` and referenced by path.
- Screenshots live in `data/screenshots/YYYY-MM-DD/…png`, only the path is in DB. Purge job deletes files older than `storage.screenshot_retention_days` (default 7).
- Context window helper `messages` keeps last N=20 rows per channel for the prompt.

## 3. Repositories (one file each)
`storage/repositories/tasks_repo.py`, `steps_repo.py`, `messages_repo.py`, `memories_repo.py`, `confirmations_repo.py`, `audit_repo.py`, `schedules_repo.py`, `watchers_repo.py`, `settings_repo.py`, `tool_stats_repo.py`. Each exposes small async functions; no business logic.

## 4. Backup & maintenance
- `scripts/backup_db.py` copies DB to `data/backups/` daily (keep 7).
- `VACUUM` weekly via scheduler. Corrupt DB → rename to `.corrupt`, create fresh, notify owner.
