"""Schedule ready steps while serializing access to shared desktop input."""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from dataclasses import replace
from typing import Any

from fultos.brain import executor, loop_steps
from fultos.brain.loop_guard import LoopGuard
from fultos.brain.loop_outcome import finish
from fultos.brain.program import Program, Step
from fultos.brain.task_state import PlanStep
from fultos.core.resource_locks import ResourceLocks, for_call
from fultos.drivers.input import user_activity
from fultos.drivers.windows.builtin_apps import PARALLEL_APPS
from fultos.tools.base import ToolContext

Recover = Callable[[executor.Run, ToolContext], Awaitable[executor.Run]]

async def run(
    text: str, program: Program, ctx: ToolContext, registry: Any, llm: Any, guard: LoopGuard,
    recover: Recover | None = None,
) -> executor.Run:
    locks: ResourceLocks = ctx.extra["locks"]
    if len(program.steps) == 1:
        step = program.steps[0]
        keys = for_call(step.do, step.args, ctx.extra)
        async with locks.hold(keys):
            try:
                outcome = await executor.execute(text, program, ctx, registry, llm, guard)
            finally:
                if "input" in keys:
                    user_activity.restore_cursor()
        return await recover(outcome, ctx) if outcome.recovery and recover else outcome

    parent = await loop_steps.init_state(ctx, text, guard.max_steps)
    ordered = program.order()
    parent.steps = [PlanStep(number, step.do) for number, step in enumerate(ordered, 1)]
    planned = dict(zip((step.id for step in ordered), parent.steps, strict=True))
    complete: set[str] = set()
    remaining = list(ordered)
    budget = [0]
    outcomes: list[executor.Run] = []

    async def invoke(step: Step, launch_group: bool) -> tuple[Step, executor.Run, ToolContext]:
        args = {**step.args, "focus": False} if launch_group else step.args
        action = step.model_copy(update={"after": [], "args": args})
        child = replace(ctx, extra={**ctx.extra, "subprogram": True, "shared_budget": budget})
        keys = for_call(action.do, args, ctx.extra)
        if launch_group:
            keys.discard("input")
        async with locks.hold(keys):
            try:
                outcome = await executor.execute(
                    text, Program(confidence=1, steps=[action]), child, registry, llm, guard,
                )
            finally:
                if "input" in keys:
                    user_activity.restore_cursor()
        return step, outcome, child

    while remaining:
        ready = [step for step in remaining if set(step.after) <= complete]
        if not ready:
            for step in remaining:
                planned[step.id].status = "skipped"
                planned[step.id].note = "A dependency did not complete."
            break
        parallel_launch = not ctx.extra.get("approval_permit") and len(ready) > 1 and all(
            step.do == "windows.open_app" and step.args.get("app_path") in PARALLEL_APPS
            for step in ready
        )
        for step in ready:
            planned[step.id].status = "doing"
        await loop_steps.save_state(ctx, parent)
        await loop_steps.emit_progress(ctx, ctx.settings, budget[0] + 1, "")
        if parallel_launch:
            async with locks.hold({"input"}):
                batch = await asyncio.gather(*(invoke(step, True) for step in ready))
        else:
            batch = await asyncio.gather(*(invoke(step, False) for step in ready))
        for step, result, child in batch:
            if result.recovery and recover and not guard.check(budget[0]):
                prior_steps = result.outcome.steps
                result = await recover(result, child)
                budget[0] += max(0, result.outcome.steps - prior_steps)
                parent.replans += 1
            if state := child.extra.get("task_state"):
                parent.history.extend(state.history)
            remaining.remove(step)
            outcomes.append(result)
            plan_step = planned[step.id]
            ok = result.outcome.status == "done"
            plan_step.status = "done" if ok else "failed"
            plan_step.result = plan_step.note = result.outcome.summary
            if ok:
                complete.add(step.id)
        parent.iteration_count = budget[0]
        await loop_steps.save_state(ctx, parent)
    await loop_steps.save_state(ctx, parent)
    status = "done" if len(complete) == len(ordered) else "failed"
    if any(result.outcome.status == "paused" for result in outcomes):
        status = "paused"
    if guard.stop_reason in {"paused", "cancelled"}:
        status = guard.stop_reason
    notes = [result.outcome.summary for result in outcomes]
    if any(step.status == "skipped" for step in parent.steps):
        notes.append("Dependent actions were skipped.")
    return executor.Run(finish(status, "\n".join(notes), budget[0], guard, llm))
