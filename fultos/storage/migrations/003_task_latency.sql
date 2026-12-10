ALTER TABLE tasks ADD COLUMN perf_json TEXT;
ALTER TABLE task_steps ADD COLUMN stage TEXT;
ALTER TABLE task_steps ADD COLUMN started_offset_ms REAL;
