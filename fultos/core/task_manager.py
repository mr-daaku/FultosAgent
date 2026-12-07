"""core/task_manager.py — create/queue/run/cancel/pause tasks (03 §5, 06 §9).

One worker, one active task (`agent.max_parallel_tasks=1` — one screen); extra
submissions wait in an FIFO queue. `cancel`/`pause` act on the running task
through its LoopGuard, or on a still-queued row directly. Every transition lands
in the `tasks` table and on the event bus (task.created|finished|failed).
"""

from __future__ import annotations

import asyncio
import uuid
from collections.abc import Awaitable, Callable
from typing import Any

from fultos.brain import agent_loop
from fultos.brain.agent_loop import LoopOutcome
from fultos.brain.llm_client import LLMClient
from fultos.brain.loop_guard import LoopGuard
from fultos.core.logger import get_logger
from fultos.drivers.input import user_activity
from fultos.storage.db import Database
from fultos.storage.repositories import tasks_repo
from fultos.tools.base import ToolContext

log = get_logger("agent")
#: (task_id, text, guard, ctx) -> outcome — agent_loop.run matches this shape.
Runner = Callable[[str, str, LoopGuard, ToolContext], Awaitable[LoopOutcome]]


class TaskManager:
    """Task lifecycle + serial execution (03 §5 steps 3–7)."""

    def __init__(
        self,
        db: Database,
        *,
        settings: Any,
        bus: Any = None,
        llm: Any = None,
        registry: Any = None,
        overlay: Any = None,
        runner: Runner | None = None,
    ) -> None:
        self.db = db
        self.settings = settings
        self.bus = bus
        self.overlay = overlay  # → ToolContext.cursor (overlay_client)
        self._llm = llm
        self._registry = registry
        self._runner = runner
        self._queue: asyncio.Queue[str] = asyncio.Queue()
        self._worker: asyncio.Task[None] | None = None
        self._active_id: str | None = None
        self._active_guard: LoopGuard | None = None
        self._active_ctx: ToolContext | None = None

    # --- lifecycle ----------------------------------------------------------

    def start(self) -> None:
        """Start the queue worker (idempotent)."""
        if self._worker is None:
            self._worker = asyncio.create_task(self._work())
            log.info("task worker started (max_parallel_tasks=1)")

    async def stop(self) -> None:
        """Stop the worker; a running task is cancelled first (app shutdown)."""
        if self._active_guard is not None:
            self._active_guard.cancel("shutting down")
        if self._worker is not None:
            self._worker.cancel()
            try:
                await self._worker
            except asyncio.CancelledError:
                pass
            self._worker = None

    # --- API ---------------------------------------------------------------

    async def submit(self, text: str, *, channel: str, user_ref: str | None = None) -> str:
        """Queue a task; returns its id immediately (row status = queued)."""
        task_id = str(uuid.uuid4())
        await tasks_repo.create(
            self.db, id=task_id, channel=channel, user_ref=user_ref,
            input_text=text, status="queued",
        )
        await self._emit("task.created", task_id=task_id, channel=channel)
        log.info(f"task queued {task_id} channel={channel}: {text[:80]!r}")
        await self._queue.put(task_id)
        return task_id

    async def run_now(self, task_id: str) -> LoopOutcome | None:
        """Run one queued task immediately (tests / direct API use)."""
        row = await tasks_repo.get(self.db, task_id)
        if row is None or row["status"] != "queued":
            return None
        return await self._execute(row)

    async def cancel(self, task_id: str) -> bool:
        """Cancel the running task (guard flag) or a queued row. False if not found."""
        if task_id == self._active_id and self._active_guard is not None:
            self._active_guard.cancel()
            return True
        return await self._finish_queued(task_id, "cancelled")

    async def pause(self, task_id: str) -> bool:
        """Pause the running task (guard flag) or a queued row. False if not found."""
        if task_id == self._active_id and self._active_guard is not None:
            self._active_guard.pause()
            return True
        return await self._finish_queued(task_id, "paused")

    def active_task_id(self) -> str | None:
        return self._active_id

    def deliver_answer(self, text: str) -> bool:
        """Give the owner's reply to the parked meta.ask_user (T1.6 channel).

        Newest question wins; False when nothing is waiting (caller should treat
        the text as a normal task instead).
        """
        pending: dict[str, Any] = (
            self._active_ctx.extra.get("ask_user_pending") if self._active_ctx else None
        ) or {}
        if not pending:
            return False
        qid = next(reversed(pending))
        from fultos.tools.meta import ask_user  # core → tools is downward (03 §3)

        return ask_user.resolve(pending, qid, text)

    # --- internals ----------------------------------------------------------

    async def _work(self) -> None:
        while True:
            task_id = await self._queue.get()
            row = await tasks_repo.get(self.db, task_id)
            if row is None or row["status"] != "queued":
                continue  # cancelled/paused while waiting in the queue
            await self._execute(row)

    def _runner_for(self) -> Runner:
        if self._runner is not None:
            return self._runner
        if self._llm is None or self._registry is None:
            raise RuntimeError("TaskManager needs runner=… or llm=+registry=")

        async def runner(
            task_id: str, text: str, guard: LoopGuard, ctx: ToolContext
        ) -> LoopOutcome:
            if isinstance(self._llm, LLMClient):
                await self._llm.begin_task()
            return await agent_loop.run(
                text, llm=self._llm, registry=self._registry, db=self.db,
                settings=self.settings, ctx=ctx, guard=guard, task_id=task_id,
            )

        return runner

    async def _execute(self, row: dict[str, Any]) -> LoopOutcome:
        task_id = str(row["id"])
        guard = LoopGuard(
            max_steps=self.settings.agent.max_steps,
            max_task_seconds=self.settings.agent.max_task_seconds,
        )
        self._active_id, self._active_guard = task_id, guard
        ctx = ToolContext(task_id=task_id, settings=self.settings, db=self.db,
                          bus=self.bus, cursor=self.overlay, log=log)
        self._active_ctx = ctx
        await tasks_repo.mark_started(self.db, task_id)
        await self._emit("task.started", task_id=task_id, title=str(row["input_text"]))
        try:
            outcome = await self._runner_for()(task_id, str(row["input_text"]), guard, ctx)
        except Exception as exc:  # noqa: BLE001 — runner must never crash the worker
            log.exception(f"task {task_id} runner crashed")
            outcome = LoopOutcome("failed", f"{type(exc).__name__}: {exc}")
        finally:
            if getattr(getattr(self.settings, "input", None), "restore_cursor_position", True):
                user_activity.restore_cursor()
            self._active_id, self._active_guard, self._active_ctx = None, None, None

        await tasks_repo.finish(
            self.db, task_id, status=outcome.status, summary=outcome.summary,
            error=None if outcome.status == "done" else outcome.stop_reason or outcome.summary)
        await tasks_repo.add_usage(self.db, task_id, steps=outcome.steps,
                                   tokens_in=outcome.tokens_in, tokens_out=outcome.tokens_out)
        event = "task.failed" if outcome.status == "failed" else "task.finished"
        await self._emit(event, task_id=task_id, status=outcome.status,
                         summary=outcome.summary, channel=row["channel"])
        log.info(f"task {task_id} → {outcome.status} ({outcome.steps} steps)")
        return outcome

    async def _finish_queued(self, task_id: str, status: str) -> bool:
        row = await tasks_repo.get(self.db, task_id)
        if row is None or row["status"] != "queued":
            return False
        await tasks_repo.finish(self.db, task_id, status=status, summary=f"Task {status}.")
        await self._emit("task.finished", task_id=task_id, status=status)
        return True

    async def _emit(self, event_type: str, **data: Any) -> None:
        if self.bus is None:
            return
        try:
            await self.bus.emit(event_type, **data)
        except Exception as exc:  # noqa: BLE001 — events must never break a task
            log.error(f"bus emit {event_type} failed: {type(exc).__name__}: {exc}")
