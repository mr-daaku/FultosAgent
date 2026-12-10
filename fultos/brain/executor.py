"""Execute validated steps and retain their verified evidence."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

from fultos.brain import loop_steps, orientation
from fultos.brain.loop_guard import LoopGuard
from fultos.brain.loop_outcome import LoopOutcome, finish, stopped, token_count
from fultos.brain.program import Program, Step
from fultos.brain.task_state import PlanStep
from fultos.brain.verification_checks import Evidence, Verdict
from fultos.core import latency
from fultos.drivers.ui import events
from fultos.drivers.windows import win_api
from fultos.integrations.openai_compat import ToolCall
from fultos.security.secrets import redact
from fultos.tools.base import ToolContext, ToolResult


@dataclass(frozen=True)
class Run:
    outcome: LoopOutcome
    recovery: Step | None = None
    evidence: tuple[str, ...] = ()


def _independent_check(step: Step, result: ToolResult, verdict: Verdict | None) -> Verdict:
    if not result.ok:
        return Verdict("failed", result.error or "The tool did not complete.")
    data = result.data if isinstance(result.data, dict) else {}
    if step.do == "screen.screenshot":
        saved = result.screenshot_path
        if saved and Path(saved).is_file():
            return Verdict("ok", "Screenshot saved on the PC.")
    if step.do == "windows.open_app" and step.args.get("focus", True):
        if hwnd := data.get("hwnd"):
            if win_api.foreground_window() != hwnd:
                return Verdict("failed", "The requested window did not get focus.")
    if step.do == "windows.minimize" and data.get("hwnd"):
        import win32gui

        if win32gui.IsIconic(data["hwnd"]):
            return Verdict("ok", "The requested window is minimized.")
    if step.do == "system.volume" and data.get("level") == step.args.get("level"):
        return Verdict("ok", f"Volume verified at {data['level']}%.")
    if step.do == "windows.save_note" and data.get("verified"):
        return Verdict("ok", data["verified"])
    if step.do == "windows.close_window" and data.get("hwnd"):
        if not win_api.is_visible(data["hwnd"]):
            return Verdict("ok", "The requested window closed.")
        return Verdict("uncertain", "Close was sent. Check for an unsaved-work dialog.")
    return verdict or Verdict("uncertain", "The action did not provide an objective check.")


async def execute(
    text: str, program: Program, ctx: ToolContext, registry: Any, llm: Any, guard: LoopGuard,
) -> Run:
    state = await loop_steps.init_state(ctx, text, guard.max_steps)
    ordered = program.order()
    for index, step in enumerate(ordered, 1):
        check = step.check()
        state.steps.append(PlanStep(index, step.do, check=check.model_dump() if check else None))
    await loop_steps.save_state(ctx, state)
    evidence: list[str] = []
    mode = getattr(getattr(ctx.settings, "security", None), "mode", "normal")
    env = Evidence(ctx, registry, llm, orientation.Observation())
    count = 0
    budget = ctx.extra.get("shared_budget", [0])
    for index, step in enumerate(ordered, 1):
        planned = state.steps[index - 1]
        call = ToolCall(step.id, step.do, step.args)
        for attempt in range(2):
            await guard.wait_resumed()
            if reason := guard.check(budget[0], tokens=token_count(llm)):
                return Run(stopped(reason, guard, count, llm, state))
            planned.status = "doing"
            state.iteration_count = count = count + 1
            budget[0] += 1
            if count == 1 or attempt == 0:
                await loop_steps.emit_progress(ctx, ctx.settings, index, "")
            result, observed = await loop_steps.checked_call(env, mode, state, call, index)
            if step.do == "windows.close_window" and result.ok and result.data.get("hwnd"):
                closed = result.data["hwnd"]
                await events.appeared(
                    lambda hwnd=closed: True if not win_api.is_visible(hwnd) else None, .5,
                )
            verdict = _independent_check(step, result, observed)
            planned.note = planned.result = redact(verdict.reason)
            if verdict.status == "ok":
                planned.status = "done"
                latency.mark("first_verified")
                evidence.append(planned.result)
                await loop_steps.save_state(ctx, state)
                break
            planned.status = "failed"
            await loop_steps.save_state(ctx, state)
            if not result.ok or ctx.extra.get("last_denial") or not _safe_retry(step):
                report = "\n".join([*evidence, planned.result])
                data = result.data if isinstance(result.data, dict) else {}
                if data.get("clarify"):
                    if options := data.get("choices"):
                        report += "\nOptions: " + ", ".join(redact(item) for item in options)
                    return Run(finish("paused", report, count, guard, llm))
                return Run(finish("failed", report, count, guard, llm))
            if attempt == 0:
                await events.changed(.25)
        else:
            report = finish("failed", "\n".join([*evidence, planned.result]), count, guard, llm)
            return Run(report, step, tuple(evidence))
    return Run(finish("done", "\n".join(evidence), count, guard, llm))


def _safe_retry(step: Step) -> bool:
    # An uncertain repeat of non-idempotent input can type, scroll or toggle twice.
    if step.do == "browser.youtube_control":
        return step.args.get("action") == "pause"
    if step.do == "browser.open_url" and step.args.get("new_tab"):
        return False
    return step.do in {"windows.open_app", "browser.open_url", "windows.open_settings"}
