"""Save a bounded, redacted trace for an owner's Telegram result reply."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from uuid import UUID

from fultos.core.logger import get_logger
from fultos.security.secrets import redact_obj
from fultos.storage.db import Database
from fultos.storage.repositories import task_plans_repo, tasks_repo
from fultos.utils import paths

log = get_logger("agent")


async def save(db: Database | None, task_id: str | None, note: str = "",
               directory: Path | None = None) -> str:
    if not db or not task_id:
        return "Reply to a Fultos task result with /bad."
    try:
        identifier = str(UUID(task_id))
    except ValueError:
        return "That result could not be located."
    row = await tasks_repo.get(db, identifier)
    if not row or row["channel"] != "telegram":
        return "That Telegram task could not be located."
    plan = await task_plans_repo.get(db, identifier) or {}
    history = (plan.get("state") or {}).get("history", [])
    spans = await db.fetchall(
        "SELECT stage, tool_name, started_offset_ms, duration_ms"
        " FROM task_steps WHERE task_id=? ORDER BY idx LIMIT 100", (identifier,),
    )
    payload = redact_obj({
        "task_id": identifier, "text": row["input_text"], "status": row["status"],
        "summary": row["summary"], "note": note[:300], "spans": spans,
        "history": [{key: step.get(key) for key in ("tool", "observation", "verification", "ok")}
                    for step in history[-15:]],
    })
    root = directory or paths.DATA_DIR / "feedback"

    def write() -> None:
        root.mkdir(parents=True, exist_ok=True)
        with (root / f"{identifier}.json").open("x", encoding="utf-8") as output:
            json.dump(payload, output, ensure_ascii=False, indent=2)

    try:
        await asyncio.to_thread(write)
    except FileExistsError:
        return "Feedback for this task is already saved."
    except OSError:
        return "Feedback could not be saved on the PC."
    log.info(f"Owner feedback saved task={identifier}")
    return "Feedback saved on the PC."
