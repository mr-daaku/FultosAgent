"""tasks_repo — tasks table access (04 §1). No business logic."""

from __future__ import annotations

from typing import Any

from fultos.storage.db import Database
from fultos.utils.time import utcnow_iso


async def create(
    db: Database,
    *,
    id: str,
    channel: str,
    input_text: str,
    user_ref: str | None = None,
    status: str = "queued",
) -> str:
    await db.execute(
        "INSERT INTO tasks(id, channel, user_ref, input_text, status, created_at)"
        " VALUES (?, ?, ?, ?, ?, ?)",
        (id, channel, user_ref, input_text, status, utcnow_iso()),
    )
    return id


async def get(db: Database, task_id: str) -> dict[str, Any] | None:
    return await db.fetchone("SELECT * FROM tasks WHERE id = ?", (task_id,))


async def list_tasks(
    db: Database, *, status: str | None = None, limit: int = 50, offset: int = 0
) -> list[dict[str, Any]]:
    if status:
        return await db.fetchall(
            "SELECT * FROM tasks WHERE status = ? ORDER BY created_at DESC LIMIT ? OFFSET ?",
            (status, limit, offset),
        )
    return await db.fetchall(
        "SELECT * FROM tasks ORDER BY created_at DESC LIMIT ? OFFSET ?", (limit, offset)
    )


async def mark_started(db: Database, task_id: str, model_used: str | None = None) -> bool:
    cursor = await db.execute(
        "UPDATE tasks SET status = 'running', started_at = ?, model_used = ?"
        " WHERE id = ? AND status = 'queued'",
        (utcnow_iso(), model_used, task_id),
    )
    return cursor.rowcount == 1


async def finish_queued(db: Database, task_id: str, status: str) -> bool:
    cursor = await db.execute(
        "UPDATE tasks SET status = ?, summary = ?, finished_at = ?"
        " WHERE id = ? AND status = 'queued'",
        (status, f"Task {status}.", utcnow_iso(), task_id),
    )
    return cursor.rowcount == 1


async def finish(
    db: Database,
    task_id: str,
    *,
    status: str,
    summary: str | None = None,
    error: str | None = None,
) -> None:
    """Close a task with a terminal status (done|failed|cancelled)."""
    await db.execute(
        "UPDATE tasks SET status = ?, summary = ?, error = ?, finished_at = ? WHERE id = ?",
        (status, summary, error, utcnow_iso(), task_id),
    )


async def add_usage(
    db: Database, task_id: str, *, steps: int = 0, tokens_in: int = 0, tokens_out: int = 0
) -> None:
    await db.execute(
        "UPDATE tasks SET steps_count = steps_count + ?, tokens_in = tokens_in + ?,"
        " tokens_out = tokens_out + ? WHERE id = ?",
        (steps, tokens_in, tokens_out, task_id),
    )


async def cancel_pending(db: Database, task_id: str, reason: str) -> None:
    await db.execute(
        "UPDATE tasks SET status = 'cancelled', summary = ?, error = ?, finished_at = ?"
        " WHERE id = ? AND status IN ('queued', 'running')",
        (reason, reason, utcnow_iso(), task_id),
    )
