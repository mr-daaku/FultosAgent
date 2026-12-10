"""Persist terminal worker state and its timing summary."""

from __future__ import annotations

from typing import TYPE_CHECKING

from fultos.core.latency import Latency
from fultos.storage.db import Database
from fultos.storage.repositories import perf_repo, tasks_repo

if TYPE_CHECKING:
    from fultos.brain.loop_outcome import LoopOutcome


async def finish(db: Database, task_id: str, channel: str, outcome: LoopOutcome,
                 timing: Latency) -> str:
    await tasks_repo.finish(
        db, task_id, status=outcome.status, summary=outcome.summary,
        error=None if outcome.status == "done" else outcome.stop_reason or outcome.summary,
    )
    await tasks_repo.add_usage(db, task_id, steps=outcome.steps,
                               tokens_in=outcome.tokens_in, tokens_out=outcome.tokens_out)
    return await perf_repo.record(db, task_id, channel, timing)
