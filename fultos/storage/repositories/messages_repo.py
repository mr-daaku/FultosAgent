"""messages_repo — short-term chat history (04 §1 §2: last N rows per channel)."""

from __future__ import annotations

from typing import Any

from fultos.storage.db import Database
from fultos.utils.time import utcnow_iso

DEFAULT_RECENT = 20


async def add(
    db: Database,
    *,
    channel: str,
    role: str,
    content: str,
    task_id: str | None = None,
) -> int:
    cur = await db.execute(
        "INSERT INTO messages(channel, role, content, task_id, created_at) VALUES (?, ?, ?, ?, ?)",
        (channel, role, content, task_id, utcnow_iso()),
    )
    return int(cur.lastrowid or 0)


async def recent(db: Database, channel: str, limit: int = DEFAULT_RECENT) -> list[dict[str, Any]]:
    """Last `limit` messages of a channel, oldest first (context-window helper)."""
    rows = await db.fetchall(
        "SELECT * FROM messages WHERE channel = ? ORDER BY id DESC LIMIT ?",
        (channel, limit),
    )
    return list(reversed(rows))


async def clear(db: Database, channel: str) -> int:
    cur = await db.execute("DELETE FROM messages WHERE channel = ?", (channel,))
    return cur.rowcount
