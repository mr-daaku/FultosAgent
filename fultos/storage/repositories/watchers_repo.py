"""watchers_repo — screen.watch conditions (04 §1). Runner lives in scheduler/."""

from __future__ import annotations

from typing import Any

from fultos.storage.db import Database
from fultos.utils.time import utcnow_iso


async def create(
    db: Database,
    *,
    id: str,
    name: str,
    condition: str,
    on_match: str,
    region_json: str | None = None,
    interval_ms: int = 2000,
) -> str:
    await db.execute(
        "INSERT INTO watchers(id, name, region_json, interval_ms, condition, on_match, created_at)"
        " VALUES (?, ?, ?, ?, ?, ?, ?)",
        (id, name, region_json, interval_ms, condition, on_match, utcnow_iso()),
    )
    return id


async def get(db: Database, watcher_id: str) -> dict[str, Any] | None:
    return await db.fetchone("SELECT * FROM watchers WHERE id = ?", (watcher_id,))


async def list_all(db: Database, *, enabled_only: bool = False) -> list[dict[str, Any]]:
    if enabled_only:
        return await db.fetchall("SELECT * FROM watchers WHERE enabled = 1 ORDER BY created_at ASC")
    return await db.fetchall("SELECT * FROM watchers ORDER BY created_at ASC")


async def set_enabled(db: Database, watcher_id: str, enabled: bool) -> None:
    await db.execute("UPDATE watchers SET enabled = ? WHERE id = ?", (int(enabled), watcher_id))


async def delete(db: Database, watcher_id: str) -> int:
    cur = await db.execute("DELETE FROM watchers WHERE id = ?", (watcher_id,))
    return cur.rowcount
