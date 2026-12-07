ALTER TABLE tasks ADD COLUMN replans INTEGER NOT NULL DEFAULT 0;
ALTER TABLE tasks ADD COLUMN verify_failures INTEGER NOT NULL DEFAULT 0;

CREATE TABLE task_plans (
    task_id TEXT PRIMARY KEY REFERENCES tasks(id) ON DELETE CASCADE,
    plan_json TEXT NOT NULL,
    state_json TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TRIGGER task_plans_insert_counts AFTER INSERT ON task_plans BEGIN
    UPDATE tasks SET
        replans = COALESCE(json_extract(NEW.state_json, '$.replans'), 0),
        verify_failures = COALESCE(json_extract(NEW.state_json, '$.verify_failures'), 0)
    WHERE id = NEW.task_id;
END;

CREATE TRIGGER task_plans_update_counts AFTER UPDATE OF state_json ON task_plans BEGIN
    UPDATE tasks SET
        replans = COALESCE(json_extract(NEW.state_json, '$.replans'), 0),
        verify_failures = COALESCE(json_extract(NEW.state_json, '$.verify_failures'), 0)
    WHERE id = NEW.task_id;
END;
