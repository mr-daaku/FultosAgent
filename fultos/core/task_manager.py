"""Run bounded, prioritized tasks and publish their state changes."""

from __future__ import annotations

import asyncio
import uuid
from threading import Event
from typing import Any

from fultos.brain.loop_outcome import LoopOutcome
from fultos.core import inbound, latency, task_runner
from fultos.core.logger import get_logger
from fultos.core.resource_locks import ResourceLocks
from fultos.core.task_control import Active, TaskQueue
from fultos.core.task_runner import Runner
from fultos.drivers.browser.edge_cdp import EdgeCDP
from fultos.drivers.windows.app_index import InstalledApps
from fultos.drivers.windows.edge_tabs import BrowserTabs
from fultos.security.confirmation import Confirmations
from fultos.storage.db import Database
from fultos.storage.repositories import tasks_repo
from fultos.tools.base import ToolContext

log = get_logger("agent")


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
        self._queue = TaskQueue()
        self._timings: dict[str, latency.Latency] = {}
        self._workers: list[asyncio.Task[None]] = []
        self._active: dict[str, Active] = {}
        self._shutdown = Event()
        self._browser_tabs = BrowserTabs()
        self._browser_cdp = EdgeCDP()
        self._installed = InstalledApps()
        self._locks = ResourceLocks()
        self.approvals = Confirmations(db, bus)

    @property
    def parallel(self) -> bool:
        path = getattr(self.settings.agent, "fast_path", None)
        return bool(path and path.enabled and path.parallel)

    def start(self) -> None:
        if not self._workers:
            self._shutdown = Event()
            if self.launch_index:
                self._installed.warm()
            limit = self.settings.agent.max_parallel_tasks if self.parallel else 1
            self._workers = [asyncio.create_task(self._work()) for _ in range(limit)]
            log.info(f"task workers started (max_parallel_tasks={limit})")

    async def stop(self) -> None:
        self._shutdown.set()
        await self.cancel_all()
        for worker in self._workers:
            worker.cancel()
        await asyncio.gather(*self._workers, return_exceptions=True)
        self._workers.clear()
        self._timings.clear()
        await self._browser_cdp.close()
        await self._installed.close()

    @property
    def launch_index(self) -> bool:
        path = getattr(self.settings.agent, "fast_path", None)
        return bool(path and path.enabled and path.launch_index)

    async def submit(
        self, text: str, *, channel: str, user_ref: str | None = None,
        timing: latency.Latency | None = None,
    ) -> str:
        timing = timing or latency.Latency()
        text, priority = self._queue.parse(text, self.parallel)
        generation = self._queue.generation
        task_id = str(uuid.uuid4())
        await tasks_repo.create(self.db, id=task_id, channel=channel, user_ref=user_ref,
                                input_text=text)
        timing.mark("ack")
        await self._emit("task.created", task_id=task_id, channel=channel, title=text)
        if self._shutdown.is_set() or generation != self._queue.generation:
            await self._finish_queued(task_id, "cancelled")
        else:
            self._timings[task_id] = timing
            self._queue.put(task_id, priority)
        return task_id

    async def run_now(self, task_id: str) -> LoopOutcome | None:
        generation = self._queue.generation
        row = await tasks_repo.get(self.db, task_id)
        if self._shutdown.is_set() or generation != self._queue.generation:
            await self._finish_queued(task_id, "cancelled")
            return None
        if row is None or row["status"] != "queued" or task_id in self._active:
            return None
        return await self._execute(row)

    async def cancel(self, task_id: str) -> bool:
        if active := self._active.get(task_id):
            active.cancel()
            self.approvals.cancel(task_id)
            return True
        return await self._finish_queued(task_id, "cancelled")

    async def pause(self, task_id: str) -> bool:
        if active := self._active.get(task_id):
            active.guard.pause()
            return True
        return await self._finish_queued(task_id, "paused")

    def active_task_id(self) -> str | None:
        return next(reversed(self._active), None)

    async def cancel_all(self) -> int:
        selected = self._queue.stop()
        active = list(self._active.values())
        for entry in active:
            entry.cancel()
            if entry.ctx.task_id:
                self.approvals.cancel(entry.ctx.task_id)
        results = await asyncio.gather(*(self.cancel(task_id) for task_id in selected))
        return len(active) + sum(results)

    async def control_active(self, action: str) -> bool:
        if action == "stop_task":
            return bool(await self.cancel_all())
        task_id = self.active_task_id()
        if not task_id:
            return False
        self._active[task_id].guard.suspend(action == "pause")
        await self._emit("agent.paused" if action == "pause" else "agent.resumed", task_id=task_id)
        return True

    def _context(self) -> ToolContext | None:
        entry = self._active.get(self.active_task_id() or "")
        return entry.ctx if entry else None

    def plan_views(self) -> tuple[str, str]:
        return inbound.plan_views(self._context())

    def deliver_answer(self, text: str) -> bool:
        return inbound.deliver_answer(self._context(), text)

    async def _work(self) -> None:
        while True:
            task_id = await self._queue.get()
            try:
                await self.run_now(task_id)
            except asyncio.CancelledError:
                await tasks_repo.cancel_pending(self.db, task_id, "Agent stopped.")
                raise

    def _runner_for(self) -> Runner:
        return self._runner or task_runner.bind(self._llm, self._registry)

    async def _execute(self, row: dict[str, Any]) -> LoopOutcome | None:
        return await task_runner.execute(self, row)

    async def _finish_queued(self, task_id: str, status: str) -> bool:
        if not await tasks_repo.finish_queued(self.db, task_id, status):
            return False
        self._timings.pop(task_id, None)
        await self._emit("task.finished", task_id=task_id, status=status)
        return True

    async def _emit(self, event_type: str, **data: Any) -> None:
        if self.bus is not None:
            await self.bus.emit(event_type, **data)
