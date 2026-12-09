"""Tool dispatch and context helpers used by the agent loop."""

from __future__ import annotations

import json
from typing import Any, cast

from fultos.brain import ask_policy, context_builder, orientation, planner, playbooks, verifier
from fultos.brain.loop_guard import LoopGuard
from fultos.brain.task_state import PlanStep, StepStatus, TaskState
from fultos.brain.verification_checks import Evidence, Verdict
from fultos.core.logger import get_logger
from fultos.integrations.openai_compat import ToolCall
from fultos.security import gate, permissions
from fultos.security.secrets import redact, redact_obj
from fultos.storage.repositories import memories_repo, task_plans_repo, tasks_repo
from fultos.tools.base import ToolContext, ToolResult

log = get_logger("agent")
PLAN_TOOLS = {"meta.plan_update", "meta.replan"}


def needs_visual_check(tool_names: list[str]) -> bool:
    return any(verifier.changes_ui(name) for name in tool_names)


async def init_state(ctx: ToolContext, goal: str) -> TaskState:
    state = TaskState(goal)
    ctx.extra["task_state"] = state
    ctx.extra.pop("persist_plan", None)
    if ctx.db is not None and ctx.task_id and await tasks_repo.get(ctx.db, ctx.task_id):
        ctx.extra["persist_plan"] = True
    await save_state(ctx, state)
    return state


async def save_state(ctx: ToolContext, state: TaskState) -> None:
    if ctx.extra.get("persist_plan") and ctx.task_id:
        await task_plans_repo.save(
            ctx.db, ctx.task_id,
            cast(dict[str, Any], redact_obj(state.plan_dict())),
            cast(dict[str, Any], redact_obj(state.to_dict())),
        )


async def record_result(
    ctx: ToolContext, state: TaskState, name: str, result: ToolResult, verification: str = "",
) -> None:
    state.record(name, verification or ("ok" if result.ok else result.error or "failed"))
    await save_state(ctx, state)


async def prepare_plan(
    ctx: ToolContext, llm: Any, state: TaskState, tools: list[dict[str, Any]],
) -> planner.Draft | None:
    config = getattr(ctx.settings.agent, "plan", None)
    if not config or not config.enabled or not planner.needs_plan(state.goal):
        return None
    observed = await orientation.observe(ctx)
    recalled = await memories_repo.search(ctx.db, state.goal, limit=4) if ctx.db else []
    planning = planner.PlannerContext(tools, observed, [row["content"][:300] for row in recalled])
    books = playbooks.retrieve(state.goal, observed.apps)
    if books:
        log.info("planner playbooks: " + ", ".join(book.name for book in books))
        planning.hints = "\n" + playbooks.render(books)
    draft = await planner.make_plan(llm, config, state.goal, planning)
    if draft is None:
        return None
    if draft.kind == "clarify":
        ctx.extra["planner_question"] = draft.question or draft.clarify
        state.record("planner", f"Essential detail missing: {ctx.extra['planner_question']}")
        await save_state(ctx, state)
    if draft.kind != "task":
        return draft

    state.assumptions = draft.assumptions
    state.steps = [PlanStep(**row.model_dump()) for row in draft.steps]
    state.steps[0].status = "doing"

    def update(step_id: int, status: StepStatus, note: str) -> ToolResult:
        step = state.current()
        if step is None or step.id != step_id:
            return ToolResult(ok=False, error="Only the current step can be updated.")
        verify = getattr(ctx.settings.agent, "verify", None)
        if status == "done" and step.check and verify and verify.enabled:
            return ToolResult(ok=False, error="Complete the check before marking this step done.")
        state.mark(step.id, status, note)
        log.info(f"plan step {step.id} marked {status}")
        return ToolResult(ok=True, data={"step_id": step.id, "status": status})

    async def revise(reason: str) -> ToolResult:
        planning.observation = ctx.extra.get("observation", planning.observation)
        limit = getattr(getattr(ctx.settings.agent, "recover", None), "max_replans", 3)
        if not await planner.revise(llm, config, state, planning, reason, limit=limit):
            return ToolResult(ok=False, error="No revised plan. Keep the existing plan.")
        return ToolResult(ok=True, data={"replans": state.replans})

    ctx.extra.update(update_plan=update, revise_plan=revise)
    await save_state(ctx, state)
    if getattr(ctx.settings.agent, "progress_mode", None) == "plan":
        await emit_progress(ctx, ctx.settings, 0, "")
    return draft


async def execute_call(
    ctx: ToolContext, registry: Any, mode: str, call: ToolCall, step: int
) -> ToolResult:
    denied = ctx.extra.setdefault("denied_calls", {})
    key = (call.name, json.dumps(call.arguments, sort_keys=True))
    if key in denied:
        return ToolResult(ok=False, error=denied[key])
    decision = await gate.check(
        call.name, call.arguments, db=ctx.db, task_id=ctx.task_id,
        actor=ctx.actor, registry=registry, mode=mode,
    )
    if not decision.allowed:
        log.warning(f"gate denied {call.name}: {decision.reason}")
        denied[key] = f"{call.name} denied by security gate: {decision.reason}"
        ctx.extra["last_denial"] = denied[key]
        return ToolResult(ok=False, error=denied[key])
    if call.name == "meta.ask_user" and (reason := ask_policy.rejection(ctx, call.arguments)):
        log.info("suppressed an executor question under the owner-ask policy")
        return ToolResult(ok=False, error=reason)
    if call.name == "meta.done" and outstanding_checks(ctx):
        return ToolResult(ok=False, error="The plan still has outstanding checks.")
    return await registry.execute(call.name, call.arguments, ctx)


async def checked_call(
    env: Evidence, mode: str, state: TaskState, call: ToolCall, step: int,
) -> tuple[ToolResult, Verdict | None]:
    result = await execute_call(env.ctx, env.registry, mode, call, step)
    previous = state.current()
    verdict = await verifier.verify_action(state, call, result, env)
    if previous is not state.current() and verdict and verdict.status == "ok":
        env.ctx.extra.pop("last_denial", None)
    message = verdict.render() if verdict and result.ok else ""
    await record_result(env.ctx, state, call.name, result, message)
    if verdict and verdict.status == "ok":
        env.ctx.extra["last_verification"] = verdict.reason
    await emit_progress(env.ctx, env.ctx.settings, step, call.name)
    return result, verdict


def outstanding_checks(ctx: ToolContext) -> bool:
    state = ctx.extra.get("task_state")
    verify = getattr(getattr(ctx.settings, "agent", None), "verify", None)
    return bool(verify and verify.enabled and state and any(
        step.check and step.status not in {"done", "skipped"} for step in state.steps
    ))


async def emit_progress(
    ctx: ToolContext, settings: Any, step: int, tool_name: str
) -> None:
    if ctx.bus is None:
        return
    mode = getattr(getattr(settings, "agent", None), "progress_mode", "key_steps")
    if mode == "off" or (mode == "key_steps" and not needs_visual_check([tool_name])):
        return
    state = ctx.extra.get("task_state")
    checklist = state.checklist() if mode == "plan" and state and state.steps else ""
    items = [{"id": item.id, "goal": redact(item.goal), "status": item.status}
             for item in state.steps if item.status != "skipped"] if state else []
    await ctx.bus.emit("task.progress", task_id=ctx.task_id,
                       step=step, tool=tool_name, msg=tool_name, plan=checklist, items=items,
                       title=state.goal if state else "",
                       position=state.position() if state else "")


def disabled_tools(ctx: ToolContext, registry: Any) -> set[str]:
    try:
        hidden = set(permissions.load().disabled)
    except Exception:  # noqa: BLE001 — the gate still applies
        hidden = set()
    if not getattr(ctx.drivers, "available", False):
        hidden.update(name for name in registry.names() if name.startswith("desktop."))
    return hidden


async def attach_screenshot(
    messages: list[dict[str, Any]], settings: Any, guard: LoopGuard, llm: Any
) -> bool:
    router = getattr(llm, "router", None)
    if router is not None and hasattr(router, "has") and not router.has("vision"):
        log.debug("visual check skipped: no vision role configured")
        return False
    max_edge = getattr(getattr(settings, "screen", None), "max_image_edge", 1280)
    path = await context_builder.attach_screenshot(messages, max_edge)
    if path is None:
        return False
    guard.note_screenshot(path)
    log.debug(f"visual check attached: {path}")
    return True
