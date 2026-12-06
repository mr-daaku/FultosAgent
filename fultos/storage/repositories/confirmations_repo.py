"""confirmations_repo — pending HIGH/CRITICAL confirmations (04 §1, 11 §4)."""

from __future__ import annotations

from typing import Any

from fultos.storage.db import Database
from fultos.utils.time import utcnow_iso


async def create(
    db: Database,
    *,
    id: str,
    task_id: str,
    tool_name: str,
    args_json: str,
    risk: int,
) -> str:
    await db.execute(
        "INSERT INTO confirmations(id, task_id, tool_name, args_json, risk, status, created_at)"
        " VALUES (?, ?, ?, ?, ?, 'pending', ?)",
        (id, task_id, tool_name, args_json, risk, utcnow_iso()),
    )
    return id


async def get(db: Database, confirmation_id: str) -> dict[str, Any] | None:
    return await db.fetchone("SELECT * FROM confirmations WHERE id = ?", (confirmation_id,))


async def pending(db: Database, task_id: str | None = None) -> list[dict[str, Any]]:
    if task_id:
        return await db.fetchall(
            "SELECT * FROM confirmations WHERE status = 'pending' AND task_id = ?"
            " ORDER BY created_at ASC",
            (task_id,),
        )
    return await db.fetchall(
        "SELECT * FROM confirmations WHERE status = 'pending' ORDER BY created_at ASC"
    )


async def resolve(db: Database, confirmation_id: str, status: str) -> None:
    """Set a terminal status: allowed_once | allowed_task | denied | expired."""
    await db.execute(
        "UPDATE confirmations SET status = ?, resolved_at = ? WHERE id = ?",
        (status, utcnow_iso(), confirmation_id),
    )
