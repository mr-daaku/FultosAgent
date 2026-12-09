"""Run desktop tasks on one FIFO worker and publish their state changes."""

from __future__ import annotations

import asyncio
import uuid
from collections.abc import Awaitable, Callable
from contextlib import suppress
from threading import Event
from typing import Any

from fultos.brain import agent_loop
from fultos.brain.agent_loop import LoopOutcome
from fultos.brain.llm_client import LLMClient
from fultos.brain.loop_guard import LoopGuard
from fultos.core import inbound
from fultos.core.logger import get_logger
from fultos.drivers.input import selector, user_activity
from fultos.drivers.windows.edge_tabs import BrowserTabs
from fultos.security.gate import LOW_TRUST_ACTORS
from fultos.storage.db import Database
from fultos.storage.repositories import tasks_repo
from fultos.tools.base import ToolContext

log = get_logger("agent")
Runner = Callable[[str, str, LoopGuard, ToolContext], Awaitable[LoopOutcome]]


class TaskManager:
    def __init__(
        self,
        db: Database,
        *,
        settings: Any,
        bus: Any = None,
        llm: Any = None,
        registry: Any = None,
        overlay: Any = None, desktop: Any = None,
        runner: Runner | None = None,
    ) -> None:
        self.db, self.settings = db, settings
        self.bus = bus
        self.overlay, self.desktop = overlay, desktop
        self._llm, self._registry = llm, registry
        self._runner = runner
        self._queue: asyncio.Queue[str] = asyncio.Queue()
        self._worker: asyncio.Task[None] | None = None
        self._active_id: str | None = None
        self._active_guard: LoopGuard | None = None
        self._active_ctx: ToolContext | None = None
        self._shutdown = Event()
        self._browser_tabs = BrowserTabs()

    def start(self) -> None:
        if self._worker is None:
            self._shutdown = Event()
            self._worker = asyncio.create_task(self._work())
            log.info("task worker started (max_parallel_tasks=1)")

    async def stop(self) -> None:
        self._shutdown.set()
        if self._active_guard is not None:
            self._active_guard.cancel("shutting down")
        if self._worker is not None:
            self._worker.cancel()
            with suppress(asyncio.CancelledError):
                await self._worker
            self._worker = None
        while not self._queue.empty():
            await tasks_repo.cancel_pending(self.db, self._queue.get_nowait(), "Agent stopped.")

    async def submit(self, text: str, *, channel: str, user_ref: str | None = None) -> str:
        task_id = str(uuid.uuid4())
        await tasks_repo.create(self.db, id=task_id, channel=channel, user_ref=user_ref,
                                input_text=text)
        await self._emit("task.created", task_id=task_id, channel=channel)
        if self._shutdown.is_set():
            await tasks_repo.cancel_pending(self.db, task_id, "Agent stopped.")
        else:
            self._queue.put_nowait(task_id)
        return task_id

    async def run_now(self, task_id: str) -> LoopOutcome | None:
        row = await tasks_repo.get(self.db, task_id)
        if row is None or row["status"] != "queued":
            return None
        return await self._execute(row)

    async def cancel(self, task_id: str) -> bool:
        if task_id == self._active_id and self._active_guard is not None:
            self._active_guard.cancel()
            return True
        return await self._finish_queued(task_id, "cancelled")

    async def pause(self, task_id: str) -> bool:
        if task_id == self._active_id and self._active_guard is not None:
            self._active_guard.pause()
            return True
        return await self._finish_queued(task_id, "paused")

    def active_task_id(self) -> str | None:
        return self._active_id

    async def control_active(self, action: str) -> bool:
        guard = self._active_guard
        if guard is None:
            return False
        if action == "stop_task":
            guard.cancel()
        else:
            guard.suspend(action == "pause")
            await self._emit("agent.paused" if action == "pause" else "agent.resumed",
                             task_id=self._active_id)
        return True

    def plan_views(self) -> tuple[str, str]:
        return inbound.plan_views(self._active_ctx)

    def deliver_answer(self, text: str) -> bool:
        return inbound.deliver_answer(self._active_ctx, text)

    async def _work(self) -> None:
        while True:
            task_id = await self._queue.get()
            try:
                await self.run_now(task_id)
            except asyncio.CancelledError:
                await tasks_repo.cancel_pending(self.db, task_id, "Agent stopped.")
                raise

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
                settings=self.settings, ctx=ctx, guard=guard, task_id=task_id, actor=ctx.actor,
            )

        return runner

    async def _execute(self, row: dict[str, Any]) -> LoopOutcome:
        task_id = str(row["id"])
        guard = LoopGuard(
            max_steps=self.settings.agent.max_steps,
            max_task_seconds=self.settings.agent.max_task_seconds,
        )
        self._active_id, self._active_guard = task_id, guard
        ctx = ToolContext(task_id=task_id, settings=self.settings, db=self.db, bus=self.bus,
                          cursor=self.overlay, log=log, drivers=self.desktop,
                          actor=row["channel"] if row["channel"] in LOW_TRUST_ACTORS else "agent",
                          extra={"offline": row["channel"] == "dev",
                                 "browser_tabs": self._browser_tabs})
        self._active_ctx = ctx
        token = selector.shutdown_event.set(self._shutdown)
        try:
            await tasks_repo.mark_started(self.db, task_id)
            await self._emit("task.started", task_id=task_id, title=str(row["input_text"]))
            outcome = await self._runner_for()(task_id, str(row["input_text"]), guard, ctx)
        except Exception as exc:  # noqa: BLE001 — runner must never crash the worker
            log.exception(f"task {task_id} runner crashed")
            outcome = LoopOutcome("failed", f"{type(exc).__name__}: {exc}")
        finally:
            selector.shutdown_event.reset(token)
            if getattr(getattr(self.settings, "input", None), "restore_cursor_position", True):
                user_activity.restore_cursor()
            self._active_id, self._active_guard, self._active_ctx = None, None, None

        await tasks_repo.finish(
            self.db, task_id, status=outcome.status, summary=outcome.summary,
            error=None if outcome.status == "done" else outcome.stop_reason or outcome.summary)
        await tasks_repo.add_usage(self.db, task_id, steps=outcome.steps,
                                   tokens_in=outcome.tokens_in, tokens_out=outcome.tokens_out)
        await self._emit(f"task.{'failed' if outcome.status == 'failed' else 'finished'}",
                         task_id=task_id, status=outcome.status,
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
        if self.bus is not None:
            try:
                await self.bus.emit(event_type, **data)
            except Exception as exc:  # noqa: BLE001 — events must never break a task
                log.error(f"bus emit {event_type} failed: {type(exc).__name__}: {exc}")
