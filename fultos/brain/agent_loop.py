"""brain/agent_loop.py — the observe→think→act loop, implemented from 06 §2.

Per step: budget check → route+chat → gate → execute → append messages →
screenshot after UI actions. Ends on `meta.done` (06 §2), a text-only reply,
or a loop-guard stop (06 §7). Never raises: every failure = a `LoopOutcome`.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from fultos.brain import context_builder
from fultos.brain.loop_guard import LoopGuard
from fultos.core.logger import get_logger
from fultos.drivers.windows.edge import requested_url
from fultos.drivers.windows.start_menu import requested_app
from fultos.integrations.openai_compat import ToolCall
from fultos.security import gate, permissions
from fultos.tools.base import ToolContext, ToolResult

log = get_logger("agent")

#: tools after which a fresh screenshot is attached (06 §2: verify after UI changes)
VISUAL_PREFIXES = (
    "mouse.", "keyboard.", "ui.", "windows.ui_click", "windows.focus", "windows.minimize",
    "windows.maximize", "windows.close", "windows.open_app", "windows.close_app",
)

#: guard stop reason → task status (everything else is a budget stop = failed)
STOP_STATUS = {"cancelled": "cancelled", "paused": "paused"}


@dataclass
class LoopOutcome:
    """What the channel reports back: status + owner-facing summary + usage."""

    status: str       # done | failed | cancelled | paused
    summary: str
    steps: int = 0
    stop_reason: str = ""
    tokens_in: int = 0
    tokens_out: int = 0


def needs_visual_check(tool_names: list[str]) -> bool:
    """True when this step changed the UI (06 §2: verify after UI changes)."""
    return any(name.startswith(VISUAL_PREFIXES) for name in tool_names)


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
    mode = getattr(getattr(settings, "security", None), "mode", "normal")
    url = requested_url(task_text)
    target = requested_app(task_text) if url is None else None
    if url or target:
        if stop := guard.check(0, tokens=_tokens(llm)):
            return _stopped(stop, guard, 0, llm)
        if url:
            call = ToolCall("open-page", "browser.open_url", {"url": url})
            summary = f"Opened {url} in Microsoft Edge."
        else:
            call = ToolCall("open-app", "windows.open_app", {"app_path": target})
            summary = f"Opened {target}."
        result = await _execute_call(ctx, registry, mode, call, 1)
        if result.ok:
            return _finish("done", summary, 1, guard, llm)
        return _finish("failed", result.error or f"Could not open {url or target}.", 1, guard, llm)
    messages = context_builder.build(task_text)
    tools = registry.schemas(exclude=_disabled_tools())
    image_pending = False
    steps = 0

    for step in range(guard.max_steps):
        stop = guard.check(step, tokens=_tokens(llm))
        if stop:
            return _stopped(stop, guard, steps, llm)
        steps = step + 1
        try:
            reply = await llm.chat(
                messages, task_text=task_text, step=step, tools=tools,
                failures=guard.failures, needs_image=image_pending,
            )
        except Exception as exc:  # noqa: BLE001 — LLM failure = outcome, not crash
            log.error(f"step {step}: LLM failed: {type(exc).__name__}: {exc}")
            return _finish("failed", f"LLM error: {type(exc).__name__}: {exc}", steps, guard, llm)
        image_pending = False
        if not reply.tool_calls:  # plain text = final answer (06 §2)
            return _finish("done", reply.text or "(empty reply)", steps, guard, llm)
        messages.append(context_builder.assistant_message(reply))

        executed: list[str] = []
        done_summary: str | None = None
        for call in reply.tool_calls:
            guard.note_call(call.name, call.arguments)
            result = await _execute_call(ctx, registry, mode, call, steps)
            guard.note_result(result.ok)
            messages.append(context_builder.tool_message(call, result))
            executed.append(call.name)
            if call.name == "meta.done" and result.ok:  # terminal tool (06 §2)
                done_summary = str((result.data or {}).get("summary", ""))
                break

        if done_summary is not None:
            return _finish("done", done_summary, steps, guard, llm)
        screen = getattr(settings, "screen", None)
        if getattr(screen, "share_with_models", False) and needs_visual_check(executed):
            image_pending = await _attach_screenshot(messages, settings, guard, llm)

    reason = guard.stop_reason or "step limit"
    return _stopped(reason, guard, steps, llm)


# --- helpers ----------------------------------------------------------------


async def _execute_call(
    ctx: ToolContext, registry: Any, mode: str, call: ToolCall, step: int
) -> ToolResult:
    decision = await gate.check(
        call.name, call.arguments, db=ctx.db, task_id=ctx.task_id,
        actor=ctx.actor, registry=registry, mode=mode,
    )
    if not decision.allowed:
        log.warning(f"gate denied {call.name}: {decision.reason}")
        return ToolResult(ok=False, error=f"denied by security gate: {decision.reason}")
    result = await registry.execute(call.name, call.arguments, ctx)
    await _emit_progress(ctx, ctx.settings, step, call.name)
    return result


async def _emit_progress(
    ctx: ToolContext, settings: Any, step: int, tool_name: str
) -> None:
    """Narrate a step (02 §4): `off` silent, `key_steps` UI tools, else all."""
    if ctx.bus is None:
        return
    mode = getattr(getattr(settings, "agent", None), "progress_mode", "key_steps")
    if mode == "off":
        return
    if mode == "key_steps" and not tool_name.startswith(VISUAL_PREFIXES):
        return
    await ctx.bus.emit("task.progress", task_id=ctx.task_id,
                       step=step, tool=tool_name, msg=tool_name)


def _tokens(llm: Any) -> int:
    usage = getattr(llm, "usage", None)
    return int(getattr(usage, "tokens_in", 0) + getattr(usage, "tokens_out", 0))


def _disabled_tools() -> set[str]:
    """Hidden tools are never exposed (10 §5); best-effort — gate still denies."""
    try:
        return set(permissions.load().disabled)
    except Exception:  # noqa: BLE001 — missing permissions.yaml must not kill the loop
        return set()


def _finish(status: str, summary: str, steps: int, guard: LoopGuard, llm: Any) -> LoopOutcome:
    usage = getattr(llm, "usage", None)
    outcome = LoopOutcome(
        status=status, summary=summary, steps=steps,
        stop_reason=guard.stop_reason or "",
        tokens_in=int(getattr(usage, "tokens_in", 0)),
        tokens_out=int(getattr(usage, "tokens_out", 0)))
    log.info(f"task {status} after {steps} step(s): {summary[:120]}")
    return outcome


def _stopped(reason: str, guard: LoopGuard, steps: int, llm: Any) -> LoopOutcome:
    detail = guard.stop_detail
    if reason in STOP_STATUS:
        status, summary = STOP_STATUS[reason], detail or f"Task {reason}."
    else:  # budget limit → stop, report, ask whether to continue (06 §7)
        status = "failed"
        summary = (f"Stopped: {reason} ({detail}). Report to the owner "
                   "and ask whether to continue.")
    log.warning(f"loop stopped at step {steps}: {reason} — {detail}")
    return _finish(status, summary, steps, guard, llm)


async def _attach_screenshot(
    messages: list[dict[str, Any]], settings: Any, guard: LoopGuard, llm: Any
) -> bool:
    """Visual check for the next step (06 §2); False when skipped or failed.

    Loop's own observation via drivers (03 §3: brain never calls a tool without
    the gate), like `screenshot_message(ctx)` in 06 §2.
    """
    router = getattr(llm, "router", None)
    if router is not None and hasattr(router, "has") and not router.has("vision"):
        log.debug("visual check skipped: no vision role configured")
        return False
    max_edge = getattr(getattr(settings, "screen", None), "max_image_edge", 1280)
    path = await context_builder.attach_screenshot(messages, max_edge)
    if path is None:
        return False
    guard.note_screenshot(path)  # identical screens 3× → no-progress stop
    log.debug(f"visual check attached: {path}")
    return True
