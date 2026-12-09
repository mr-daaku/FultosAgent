"""Observe, plan, act through the gate, and verify the outcome."""

from __future__ import annotations

from typing import Any

from fultos.brain import context_builder, loop_steps, orientation, playbooks
from fultos.brain.loop_guard import LoopGuard
from fultos.brain.loop_outcome import LoopOutcome as LoopOutcome
from fultos.brain.loop_outcome import finish as _finish
from fultos.brain.loop_outcome import stopped as _stopped
from fultos.brain.loop_outcome import token_count as _tokens
from fultos.brain.loop_outcome import with_evidence
from fultos.brain.loop_steps import attach_screenshot as _attach_screenshot
from fultos.brain.loop_steps import emit_progress as _emit_progress  # noqa: F401
from fultos.brain.loop_steps import needs_visual_check as needs_visual_check
from fultos.brain.recovery import Recovery
from fultos.brain.simple_tasks import direct_call
from fultos.brain.verification_checks import Evidence
from fultos.core.logger import get_logger
from fultos.integrations.openai_compat import ToolCall
from fultos.tools.base import ToolContext, ToolResult

log = get_logger("agent")

async def run(
    task_text: str,
    *,
    llm: Any,
    registry: Any,
    db: Any,
    settings: Any,
    ctx: ToolContext | None = None,
    guard: LoopGuard | None = None,
    task_id: str | None = None,
    actor: str = "agent",
) -> LoopOutcome:
    """Run one task to completion (06 §2 pseudocode). Never raises."""
    guard = guard or LoopGuard(
        max_steps=settings.agent.max_steps,
        max_task_seconds=settings.agent.max_task_seconds,
    )
    if ctx is None:
        ctx = ToolContext(task_id=task_id, settings=settings, db=db, log=log)
    else:
        ctx.task_id = ctx.task_id or task_id
        ctx.settings = ctx.settings or settings
        ctx.db = ctx.db or db
        ctx.log = ctx.log or log
    ctx.actor = actor
    await guard.wait_resumed()
    if stop := guard.check(0, tokens=_tokens(llm)):
        return _stopped(stop, guard, 0, llm)
    state = await loop_steps.init_state(ctx, task_text, guard.max_steps)
    mode = getattr(getattr(settings, "security", None), "mode", "normal")
    if direct := direct_call(task_text):
        call, summary = direct
        env = Evidence(ctx, registry, llm, orientation.Observation())
        await guard.wait_resumed()
        if stop := guard.check(0, tokens=_tokens(llm)):
            return _stopped(stop, guard, 0, llm, state)
        result, verdict = await loop_steps.checked_call(env, mode, state, call, 1)
        if result.ok and verdict and verdict.status != "ok":
            return _finish("failed", verdict.reason, 1, guard, llm)
        if result.ok:
            if isinstance(result.data, dict) and result.data.get("reused"):
                summary = f"Focused existing window: {result.data['window']}."
            return _finish("done", summary, 1, guard, llm)
        return _finish("failed", result.error or "Could not complete the action.", 1, guard, llm)
    messages = context_builder.build(task_text)
    hidden = loop_steps.disabled_tools(ctx, registry)
    tools = registry.schemas(exclude=hidden)
    draft = await loop_steps.prepare_plan(ctx, llm, state, tools)
    if draft is not None and draft.kind == "chat":
        return _finish("done", draft.reply, 0, guard, llm)
    if not state.steps:
        tools = registry.schemas(exclude=hidden | loop_steps.PLAN_TOOLS)
    recover = getattr(settings.agent, "recover", None)
    recovery = Recovery(recover) if recover else None
    image_pending = False
    steps = 0
    depth: orientation.Depth = "light"

    for step in range(guard.max_steps):
        await guard.wait_resumed()
        stop = guard.check(step, tokens=_tokens(llm))
        if stop:
            return _stopped(stop, guard, steps, llm, state)
        steps = step + 1
        state.iteration_count = steps
        observed = await orientation.observe(ctx, depth)
        ctx.extra["observation"] = observed
        current = state.current()
        env = Evidence(ctx, registry, llm, observed)
        if recovery and current:
            stalled = await recovery.review(env, state, guard, tools)
            await loop_steps.save_state(ctx, state)
            if stalled:
                if await _ask_retry(env, mode, recovery, stalled, steps):
                    guard.reset_progress()
                    continue
                summary = ctx.extra.get("last_denial", stalled + " Retry or stop here.")
                return _finish("failed", summary, steps, guard, llm)
        else:
            guard.note_screen_hash(observed.screen_hash, current.id if current else None)
        if stop := guard.check(step, tokens=_tokens(llm)):
            return _stopped(stop, guard, steps, llm, state)
        books = playbooks.retrieve(task_text, observed.apps) if state.steps else ()
        block = state.render(where=observed.summary(), hints=books[0].label() if books else "")
        notes = "\n\n".join(filter(None, (
            observed.ui_context(), playbooks.render(books),
            context_builder.browser_context(ctx.extra.get("browser_tabs"), task_text),
            context_builder.prior_observations(state.previous_observations()),
        )))
        outgoing = context_builder.with_task_state(messages, block, notes)
        allowed = [item for item in tools if item["function"]["name"] == "meta.done"] if (
            state.steps and current is None
        ) else tools
        try:
            reply = await llm.chat(
                outgoing, task_text=task_text, step=step, tools=allowed,
                failures=guard.failures, needs_image=image_pending,
                role="fast" if recovery else None,
                escalate=bool(recover and guard.failures >= recover.reflect_after_failures),
            )
        except Exception as exc:  # noqa: BLE001 — LLM failure = outcome, not crash
            log.error(f"step {step}: LLM failed: {type(exc).__name__}: {exc}")
            return _finish("failed", f"LLM error: {type(exc).__name__}: {exc}", steps, guard, llm)
        image_pending = False
        if not reply.tool_calls:
            if recovery and (denial := ctx.extra.get("last_denial")):
                return _finish("failed", denial, steps, guard, llm)
            if not loop_steps.outstanding_checks(ctx):
                summary = with_evidence(ctx, reply.text or "(empty reply)")
                return _finish("done", summary, steps, guard, llm)
            guard.note_call("final reply before verification", {}, stop_on_repeat=not recovery)
            messages.extend([context_builder.assistant_message(reply), {
                "role": "user", "content": "Continue. The current plan step is still incomplete.",
            }])
            await loop_steps.save_state(ctx, state)
            continue
        messages.append(context_builder.assistant_message(reply))

        executed: list[str] = []
        done_summary: str | None = None
        for index, call in enumerate(reply.tool_calls):
            await guard.wait_resumed()
            if stop := guard.check(step, tokens=_tokens(llm)):
                return _stopped(stop, guard, steps - 1, llm, state)
            if index and state.steps:
                skipped = ToolResult(ok=False, error="Use one tool per planned step iteration.")
                messages.append(context_builder.tool_message(call, skipped))
                continue
            guard.note_call(call.name, call.arguments,
                            stop_on_repeat=not (recovery and state.current()))
            result, verdict = await loop_steps.checked_call(env, mode, state, call, steps)
            guard.note_result(result.ok and (verdict is None or verdict.status != "failed"))
            if recovery:
                recovery.record(state)
            verification = verdict.render() if verdict else ""
            messages.append(context_builder.tool_message(call, result, verification))
            if result.ok:
                executed.append(call.name)
            if call.name == "meta.done" and recovery and (denial := ctx.extra.get("last_denial")):
                return _finish("failed", denial, steps, guard, llm)
            if call.name == "meta.done" and result.ok:  # terminal tool (06 §2)
                done_summary = str((result.data or {}).get("summary", ""))
                break

        if done_summary is not None:
            return _finish("done", with_evidence(ctx, done_summary), steps, guard, llm)
        if steps == guard.max_steps and state.steps and state.current() is None:
            return _finish("done", with_evidence(ctx, state.steps[-1].result), steps, guard, llm)
        depth = "ui" if needs_visual_check(executed) else "light"
        screen = getattr(settings, "screen", None)
        if getattr(screen, "share_with_models", False) and depth == "ui" and not observed.outline:
            image_pending = await _attach_screenshot(messages, settings, guard, llm)

    reason = guard.stop_reason or "step limit"
    return _stopped(reason, guard, steps, llm, state)


# --- helpers ----------------------------------------------------------------


async def _ask_retry(env: Evidence, mode: str, recovery: Recovery, summary: str, step: int) -> bool:
    ctx = env.ctx
    revise = ctx.extra.get("revise_plan")
    if recovery.asked or ctx.bus is None or ctx.extra.get("offline") or not revise:
        return False
    recovery.asked = True
    ctx.extra["recovery_stuck"] = True
    call = ToolCall("recovery", "meta.ask_user", {
        "question": summary, "reason": "stuck", "options": ["Retry differently", "Stop here"],
    })
    result = await loop_steps.execute_call(ctx, env.registry, mode, call, step)
    answer = (result.data or {}).get("answer") or ""
    return answer.strip().casefold() in {"retry", "retry differently", "1"} and (
        await revise("Owner requested a different recovery approach.")
    ).ok
