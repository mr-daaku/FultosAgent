"""Worker entry point for the planner and execution loop."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from threading import Event
from typing import TYPE_CHECKING, Any

from fultos.brain import agent_loop, fast_path
from fultos.brain.llm_client import LLMClient
from fultos.brain.loop_guard import LoopGuard
from fultos.brain.loop_outcome import LoopOutcome
from fultos.core import latency, task_results
from fultos.core.logger import get_logger
from fultos.core.task_control import Active
from fultos.drivers.input import selector, user_activity
from fultos.security.gate import LOW_TRUST_ACTORS
from fultos.storage.repositories import tasks_repo
from fultos.tools.base import ToolContext

if TYPE_CHECKING:
    from fultos.core.task_manager import TaskManager

Runner = Callable[[str, str, LoopGuard, ToolContext], Awaitable[LoopOutcome]]
log = get_logger("agent")


async def run_traced(
    get_runner: Callable[[], Runner], ctx: ToolContext, guard: LoopGuard, goal: str,
    trace: latency.Latency, *, restore_cursor: bool,
) -> LoopOutcome | None:
    assert ctx.task_id
    trace.mark("start")
    timer = latency.current.set(trace)
    token = selector.shutdown_event.set(ctx.extra["interrupt"])
    try:
        if not await tasks_repo.mark_started(ctx.db, ctx.task_id):
            return None
        if ctx.bus:
            await ctx.bus.emit("task.started", task_id=ctx.task_id, title=goal)
        return await get_runner()(ctx.task_id, goal, guard, ctx)
    except Exception as exc:  # noqa: BLE001 — runner must never crash the worker
        log.exception(f"task {ctx.task_id} runner crashed")
        return LoopOutcome("failed", f"{type(exc).__name__}: {exc}")
    finally:
        latency.current.reset(timer)
        selector.shutdown_event.reset(token)
        if restore_cursor:
            user_activity.restore_cursor()


def bind(llm: Any, registry: Any) -> Runner:
    if llm is None or registry is None:
        raise RuntimeError("TaskManager needs runner or llm and registry")

    async def run(task_id: str, text: str, guard: LoopGuard, ctx: ToolContext) -> LoopOutcome:
        if isinstance(llm, LLMClient):
            await llm.begin_task()

        async def legacy(goal: str, *, context: ToolContext | None = None) -> LoopOutcome:
            target = context or ctx
            locks = target.extra.get("locks")
            if locks:
                async with locks.hold({"input"}):
                    return await _legacy(goal, target)
            return await _legacy(goal, target)

        async def _legacy(goal: str, target: ToolContext) -> LoopOutcome:
            return await agent_loop.run(
                goal, llm=llm, registry=registry, db=ctx.db, settings=ctx.settings,
                ctx=target, guard=guard, task_id=task_id, actor=ctx.actor,
            )

        config = getattr(ctx.settings.agent, "fast_path", None)
        if config and config.enabled:
            return await fast_path.run(text, ctx, registry, llm, guard, config, legacy)
        return await legacy(text)

    return run


async def execute(manager: TaskManager, row: dict[str, Any]) -> LoopOutcome | None:
    if manager.launch_index:
        manager._installed.warm()
    task_id = str(row["id"])
    guard = LoopGuard(
        max_steps=manager.settings.agent.max_steps,
        max_task_seconds=manager.settings.agent.max_task_seconds,
    )
    ctx = ToolContext(task_id=task_id, settings=manager.settings, db=manager.db, bus=manager.bus,
                      cursor=manager.overlay, log=log, drivers=manager.desktop,
                      actor=row["channel"] if row["channel"] in LOW_TRUST_ACTORS else "agent",
                      extra={"offline": row["channel"] == "dev",
                             "browser_tabs": manager._browser_tabs, "locks": manager._locks,
                             "edge_cdp": manager._browser_cdp,
                             "installed_apps": manager._installed if manager.launch_index else None,
                             "approvals": manager.approvals})
    active = Active(guard, ctx, Event())
    ctx.extra["interrupt"] = active.interrupt
    manager._active[task_id] = active
    trace = manager._timings.pop(task_id, None) or latency.Latency()
    restore = not manager.parallel and getattr(
        getattr(manager.settings, "input", None), "restore_cursor_position", True,
    )
    try:
        outcome = await run_traced(
            manager._runner_for, ctx, guard, str(row["input_text"]), trace,
            restore_cursor=restore,
        )
    finally:
        manager._active.pop(task_id, None)
    if outcome is None:
        return None
    timing = await task_results.finish(manager.db, task_id, str(row["channel"]), outcome, trace)
    await manager._emit(f"task.{'failed' if outcome.status == 'failed' else 'finished'}",
                     task_id=task_id, status=outcome.status,
                     summary=outcome.summary, channel=row["channel"], timing=timing)
    log.info(f"task {task_id} → {outcome.status} ({outcome.steps} steps)")
    return outcome
