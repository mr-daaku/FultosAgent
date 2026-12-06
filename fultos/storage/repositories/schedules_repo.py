"""schedules_repo — scheduler entries (04 §1). Cron evaluation lives in scheduler/."""

from __future__ import annotations

from typing import Any

from fultos.storage.db import Database
from fultos.utils.time import utcnow_iso


async def create(
    db: Database,
    *,
    id: str,
    name: str,
    prompt: str,
    cron: str | None = None,
    run_at: str | None = None,
) -> str:
    await db.execute(
        "INSERT INTO schedules(id, name, cron, run_at, prompt, created_at)"
        " VALUES (?, ?, ?, ?, ?, ?)",
        (id, name, cron, run_at, prompt, utcnow_iso()),
    )
    return id


async def get(db: Database, schedule_id: str) -> dict[str, Any] | None:
    return await db.fetchone("SELECT * FROM schedules WHERE id = ?", (schedule_id,))


async def list_all(db: Database, *, enabled_only: bool = False) -> list[dict[str, Any]]:
    if enabled_only:
        return await db.fetchall(
            "SELECT * FROM schedules WHERE enabled = 1 ORDER BY created_at ASC"
        )
    return await db.fetchall("SELECT * FROM schedules ORDER BY created_at ASC")


async def set_enabled(db: Database, schedule_id: str, enabled: bool) -> None:
    await db.execute(
        "UPDATE schedules SET enabled = ? WHERE id = ?", (int(enabled), schedule_id)
    )


async def mark_run(db: Database, schedule_id: str) -> None:
    await db.execute(
        "UPDATE schedules SET last_run_at = ? WHERE id = ?", (utcnow_iso(), schedule_id)
    )


async def delete(db: Database, schedule_id: str) -> int:
    cur = await db.execute("DELETE FROM schedules WHERE id = ?", (schedule_id,))
    return cur.rowcount
