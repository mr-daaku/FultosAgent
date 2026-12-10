"""memories_repo — long-term facts/preferences (04 §1). FTS5 search lands in T2.2."""

from __future__ import annotations

from typing import Any

from fultos.storage.db import Database
from fultos.utils.time import utcnow_iso


async def add(
    db: Database,
    *,
    kind: str,
    content: str,
    key: str | None = None,
    importance: int = 3,
) -> int:
    cur = await db.execute(
        "INSERT INTO memories(kind, key, content, importance, created_at) VALUES (?, ?, ?, ?, ?)",
        (kind, key, content, importance, utcnow_iso()),
    )
    row_id = int(cur.lastrowid or 0)
    # keep the FTS index in sync (external-content table)
    await db.execute(
        "INSERT INTO memories_fts(rowid, content, key) VALUES (?, ?, ?)",
        (row_id, content, key),
    )
    return row_id


async def get(db: Database, memory_id: int) -> dict[str, Any] | None:
    return await db.fetchone("SELECT * FROM memories WHERE id = ?", (memory_id,))


async def search(db: Database, query: str, limit: int = 5) -> list[dict[str, Any]]:
    """Top `limit` memories matching `query` (LIKE now; FTS5 ranking in T2.2)."""
    like = f"%{query}%"
    return await db.fetchall(
        "SELECT * FROM memories WHERE kind <> 'ui_selector' AND (content LIKE ? OR key LIKE ?)"
        " ORDER BY importance DESC, id DESC LIMIT ?",
        (like, like, limit),
    )


async def ui_selector(db: Database, key: str) -> str:
    row = await db.fetchone(
        "SELECT content FROM memories WHERE kind = 'ui_selector' AND key = ?"
        " ORDER BY id DESC LIMIT 1", (key,),
    )
    return row["content"] if row else ""


async def remember_selector(db: Database, key: str, automation_id: str) -> None:
    if automation_id and automation_id != await ui_selector(db, key):
        await add(db, kind="ui_selector", key=key, content=automation_id, importance=1)


async def touch(db: Database, memory_id: int) -> None:
    await db.execute(
        "UPDATE memories SET last_used_at = ?, use_count = use_count + 1 WHERE id = ?",
        (utcnow_iso(), memory_id),
    )


async def delete(db: Database, memory_id: int) -> int:
    old = await db.fetchone("SELECT content, key FROM memories WHERE id = ?", (memory_id,))
    if old is not None:
        # external-content FTS5 requires the 'delete' command with the old values
        await db.execute(
            "INSERT INTO memories_fts(memories_fts, rowid, content, key)"
            " VALUES ('delete', ?, ?, ?)",
            (memory_id, old["content"], old["key"]),
        )
    cur = await db.execute("DELETE FROM memories WHERE id = ?", (memory_id,))
    return cur.rowcount


async def list_memories(db: Database, limit: int = 50) -> list[dict[str, Any]]:
    return await db.fetchall("SELECT * FROM memories ORDER BY id DESC LIMIT ?", (limit,))
