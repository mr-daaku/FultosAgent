"""steps_repo — task_steps table access (04 §1). No business logic."""

from __future__ import annotations

from typing import Any

from fultos.storage.db import Database
from fultos.utils.time import utcnow_iso


async def add(
    db: Database,
    *,
    task_id: str,
    idx: int,
    role: str,
    tool_name: str | None = None,
    args_json: str | None = None,
    result_json: str | None = None,
    ok: bool | None = None,
    duration_ms: int | None = None,
    screenshot_path: str | None = None,
) -> int:
    cur = await db.execute(
        "INSERT INTO task_steps(task_id, idx, role, tool_name, args_json, result_json,"
        " ok, duration_ms, screenshot_path, created_at)"
        " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            task_id,
            idx,
            role,
            tool_name,
            args_json,
            result_json,
            None if ok is None else int(ok),
            duration_ms,
            screenshot_path,
            utcnow_iso(),
        ),
    )
    return int(cur.lastrowid or 0)


async def list_for_task(db: Database, task_id: str) -> list[dict[str, Any]]:
    return await db.fetchall(
        "SELECT * FROM task_steps WHERE task_id = ? ORDER BY idx ASC", (task_id,)
    )
