"""Store timing-only task and span records and render the recent summary."""

from __future__ import annotations

import json
from sqlite3 import Error

from fultos.core.latency import NS_PER_MS, Latency, compact
from fultos.core.logger import get_logger
from fultos.security.secrets import redact
from fultos.storage.db import Database
from fultos.utils.time import utcnow_iso

log = get_logger("perf")


async def record(db: Database, task_id: str, channel: str, trace: Latency) -> str:
    trace.mark("done")
    data = trace.summary()
    summary = compact(data)
    encoded = json.dumps(data, separators=(",", ":"))
    spans = [[span.stage, redact(span.label)[:80], trace.offset(span.start),
              round((span.end - span.start) / NS_PER_MS)]
             for span in sorted(trace.spans, key=lambda span: span.start)]
    try:
        await db.execute("UPDATE tasks SET perf_json = ? WHERE id = ?", (encoded, task_id))
        if spans:
            await db.execute(
                "INSERT INTO task_steps(task_id,idx,role,stage,tool_name,started_offset_ms,"
                " duration_ms,created_at) SELECT ?, key, 'system', value->>0, value->>1,"
                " value->>2, value->>3, ? FROM json_each(?)",
                (task_id, utcnow_iso(), json.dumps(spans)),
            )
    except Error as exc:
        log.warning(f"Could not persist timing for task={task_id}: {type(exc).__name__}")
    stages = " ".join(f"{name}/{label}@{offset}+{ms}" for name, label, offset, ms in spans)
    backend = f" stt_backend={trace.backend}" if trace.backend else ""
    log.info(f"task={task_id} channel={channel} {summary}{backend} spans={stages}")
    return summary


async def recent(db: Database | None) -> str:
    if db is None:
        return "Task timings are unavailable."
    rows = await db.fetchall(
        "SELECT id,channel,status,perf_json FROM tasks WHERE perf_json IS NOT NULL"
        " ORDER BY finished_at DESC, rowid DESC LIMIT 10",
    )
    if not rows:
        return "No measured tasks yet."
    return "\n".join(
        f"{row['id'][:8]} {row['channel']} {row['status']} · "
        f"{compact(json.loads(row['perf_json']))}"
        for row in rows
    )
