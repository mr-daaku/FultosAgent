"""Tool dispatch and context helpers used by the agent loop."""
from __future__ import annotations

import json
from typing import Any, cast

from fultos.brain import ask_policy, context_builder, orientation, planner, playbooks, verifier
from fultos.brain.loop_guard import LoopGuard
from fultos.brain.plan_hooks import allowed_recovery, finish_report, outstanding_checks
from fultos.brain.plan_hooks import bind as bind_plan
from fultos.brain.task_state import ActionRecord, PlanStep, TaskState
from fultos.brain.verification_checks import Evidence, Verdict
from fultos.core import latency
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


async def init_state(ctx: ToolContext, goal: str, max_iterations: int = 15) -> TaskState:
    state = TaskState(goal, max_iterations=max_iterations)
    ctx.extra["task_state"] = state
    ctx.extra.pop("persist_plan", None)
    if (not ctx.extra.get("subprogram") and ctx.db is not None
            and ctx.task_id and await tasks_repo.get(ctx.db, ctx.task_id)):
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
    ctx: ToolContext, state: TaskState, call: ToolCall, result: ToolResult,
    previous: PlanStep | None, verdict: Verdict | None, iteration: int,
) -> None:
    state.iteration_count = iteration
    observation = (json.dumps(result.data, ensure_ascii=False, default=str) if result.ok
                   else result.error or "Tool failed.")
    verification = verdict.render() if verdict else ""
    recorded = (dict(call.arguments, text="[private]") if call.name == "desktop.set_value"
                else call.arguments)
    arguments = cast(dict[str, Any], redact_obj(recorded))
    if len(serialized := json.dumps(arguments, ensure_ascii=False, default=str)) > 1400:
        arguments = {"preview": serialized[:1400]}
    state.history.append(ActionRecord(
        previous.id if previous else None, redact(previous.goal if previous else state.goal)[:240],
        call.name, arguments, redact(observation)[:1400], redact(verification),
        result.ok and (verdict is None or verdict.status != "failed"),
    ))
    state.record(call.name, redact(verification if result.ok and verification else observation))
    await save_state(ctx, state)


async def prepare_plan(
    ctx: ToolContext, llm: Any, state: TaskState, tools: list[dict[str, Any]],
) -> planner.Draft | None:
    config = getattr(ctx.settings.agent, "plan", None)
    if not config or not config.enabled or not planner.needs_plan(state.goal):
        return None
    with latency.measure("observe"):
        observed = await orientation.observe(ctx)
    recalled = await memories_repo.search(ctx.db, state.goal, limit=4) if ctx.db else []
    planning = planner.PlannerContext(tools, observed, [row["content"][:300] for row in recalled])
    planning.hints = context_builder.browser_context(ctx.extra.get("browser_tabs"), state.goal)
    books = playbooks.retrieve(state.goal, observed.apps)
    if books:
        log.info("planner playbooks: " + ", ".join(book.name for book in books))
        planning.hints += "\n" + playbooks.render(books)
    with latency.measure("plan_llm"):
        draft = await planner.make_plan(llm, config, state.goal, planning)
    if draft and draft.kind == "clarify":
        ctx.extra["planner_question"] = draft.question or draft.clarify
        state.record("planner", f"Essential detail missing: {ctx.extra['planner_question']}")
        await save_state(ctx, state)
        return draft
    if draft and draft.kind == "task":
        state.assumptions = draft.assumptions
        state.steps = [PlanStep(**row.model_dump()) for row in draft.steps]
    elif planner.requires_tools(state.goal):
        how = "Use the relevant tools and verify the final effect."
        state.steps = [PlanStep(1, state.goal, how)]
        log.info("planner fallback retained one verified action step")
    else:
        return draft
    state.steps[0].status = "doing"
    bind_plan(ctx, llm, state, planning, config)
    await save_state(ctx, state)
    if getattr(ctx.settings.agent, "progress_mode", None) == "plan":
        await emit_progress(ctx, ctx.settings, 0, "")
    return draft if draft and draft.kind == "task" else None


async def execute_call(ctx: ToolContext, registry: Any, mode: str, call: ToolCall,
                       step: int) -> ToolResult:
    if not allowed_recovery(ctx, call):
        return ToolResult(ok=False, error="Recovery is limited to the original step.")
    denied = ctx.extra.setdefault("denied_calls", {})
    key = (call.name, json.dumps(call.arguments, sort_keys=True))
    if key in denied:
        return ToolResult(ok=False, error=denied[key])
    decision = await gate.check(
        call.name, call.arguments, db=ctx.db, task_id=ctx.task_id,
        actor=ctx.actor, registry=registry, mode=mode, permit=ctx.extra.get("approval_permit"),
    )
    if not decision.allowed:
        log.warning(f"gate denied {call.name}: {decision.reason}")
        denied[key] = f"{call.name} denied by security gate: {decision.reason}"
        ctx.extra["last_denial"] = denied[key]
        return ToolResult(ok=False, error=denied[key])
    if call.name == "meta.ask_user" and (reason := ask_policy.rejection(ctx, call.arguments)):
        log.info("suppressed an executor question under the owner-ask policy")
        return ToolResult(ok=False, error=reason)
    state = ctx.extra.get("task_state")
    if call.name == "meta.done" and outstanding_checks(ctx):
        return await finish_report(ctx, state, registry, call.arguments)
    if state and state.steps and state.current() is None and call.name != "meta.done":
        return ToolResult(ok=False, error="The plan is complete. Summarize the verified result.")
    if ctx.bus is not None and not call.name.startswith("meta."):
        await ctx.bus.emit("tool.started", task_id=ctx.task_id, tool=call.name, step=step)
    if (interrupt := ctx.extra.get("interrupt")) is not None and interrupt.is_set():
        return ToolResult(ok=False, error="Task cancelled before tool dispatch.")
    return await registry.execute(call.name, call.arguments, ctx)


async def checked_call(
    env: Evidence, mode: str, state: TaskState, call: ToolCall, step: int,
) -> tuple[ToolResult, Verdict | None]:
    previous, result = state.current(), await execute_call(env.ctx, env.registry, mode, call, step)
    with latency.measure("verify", call.name):
        verdict = await verifier.verify_action(state, call, result, env)
    if verdict and verdict.status == "ok":
        latency.mark("first_verified")
    if previous is not state.current() and result.ok:
        env.ctx.extra.pop("last_denial", None)
    await record_result(env.ctx, state, call, result, previous, verdict, step)
    if verdict and verdict.status == "ok":
        env.ctx.extra["last_verification"] = verdict.reason
    await emit_progress(env.ctx, env.ctx.settings, step, call.name)
    return result, verdict


async def emit_progress(
    ctx: ToolContext, settings: Any, step: int, tool_name: str
) -> None:
    if ctx.bus is None or ctx.extra.get("subprogram"):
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
