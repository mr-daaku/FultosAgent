"""audit_repo — append-only audit trail (04 §1 §2: ONLY add() and query())."""

from __future__ import annotations

from typing import Any

from fultos.storage.db import Database
from fultos.utils.time import utcnow_iso


async def add(
    db: Database,
    *,
    actor: str,
    action: str,
    target: str | None = None,
    detail_json: str | None = None,
    risk: int = 0,
    task_id: str | None = None,
) -> int:
    cur = await db.execute(
        "INSERT INTO audit_log(ts, actor, action, target, detail_json, risk, task_id)"
        " VALUES (?, ?, ?, ?, ?, ?, ?)",
        (utcnow_iso(), actor, action, target, detail_json, risk, task_id),
    )
    return int(cur.lastrowid or 0)


async def query(
    db: Database, *, limit: int = 100, action: str | None = None, actor: str | None = None
) -> list[dict[str, Any]]:
    """Newest-first audit rows, optionally filtered by action/actor (read-only)."""
    sql = "SELECT * FROM audit_log"
    clauses: list[str] = []
    params: list[Any] = []
    if action:
        clauses.append("action = ?")
        params.append(action)
    if actor:
        clauses.append("actor = ?")
        params.append(actor)
    if clauses:
        sql += " WHERE " + " AND ".join(clauses)
    sql += " ORDER BY id DESC LIMIT ?"
    params.append(limit)
    return await db.fetchall(sql, tuple(params))
