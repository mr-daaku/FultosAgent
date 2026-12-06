"""tool_stats_repo — per-tool call/failure/latency stats for debugging (04 §1)."""

from __future__ import annotations

from typing import Any

from fultos.storage.db import Database
from fultos.utils.time import utcnow_iso


async def record_call(
    db: Database,
    tool_name: str,
    *,
    ok: bool,
    duration_ms: float,
    error: str | None = None,
) -> None:
    """Upsert one call: increments counters and keeps a rolling average latency."""
    await db.execute(
        """
        INSERT INTO tool_stats(tool_name, calls, failures, avg_ms, last_error, last_called_at)
        VALUES (?, 1, ?, ?, ?, ?)
        ON CONFLICT(tool_name) DO UPDATE SET
          calls = tool_stats.calls + 1,
          failures = tool_stats.failures + excluded.failures,
          avg_ms = (tool_stats.avg_ms * tool_stats.calls + excluded.avg_ms)
                   / (tool_stats.calls + 1),
          last_error = excluded.last_error,
          last_called_at = excluded.last_called_at
        """,
        (tool_name, 0 if ok else 1, float(duration_ms), error, utcnow_iso()),
    )


async def list_stats(db: Database) -> list[dict[str, Any]]:
    return await db.fetchall("SELECT * FROM tool_stats ORDER BY calls DESC")
