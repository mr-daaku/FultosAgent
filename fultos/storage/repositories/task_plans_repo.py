"""Save and load a task's current plan with its execution state."""

from __future__ import annotations

import json
from typing import Any

from fultos.core.logger import get_logger
from fultos.storage.db import Database
from fultos.utils.time import utcnow_iso

log = get_logger("storage")


async def save(
    db: Database, task_id: str, plan: dict[str, Any], state: dict[str, Any]
) -> None:
    cursor = await db.execute(
        "INSERT INTO task_plans(task_id, plan_json, state_json, updated_at) VALUES (?, ?, ?, ?)"
        " ON CONFLICT(task_id) DO UPDATE SET plan_json = excluded.plan_json,"
        " state_json = excluded.state_json, updated_at = excluded.updated_at",
        (task_id, json.dumps(plan, ensure_ascii=False), json.dumps(state, ensure_ascii=False),
         utcnow_iso()),
    )
    await cursor.close()
    log.debug(f"task plan saved: {task_id}")


async def get(db: Database, task_id: str) -> dict[str, Any] | None:
    row = await db.fetchone("SELECT * FROM task_plans WHERE task_id = ?", (task_id,))
    if row is None:
        return None
    return {
        "task_id": row["task_id"],
        "plan": json.loads(row["plan_json"]),
        "state": json.loads(row["state_json"]),
        "updated_at": row["updated_at"],
    }
