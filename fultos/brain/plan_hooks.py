"""Run explicit executor plan updates against recorded evidence."""

from __future__ import annotations

import re
from typing import Any

from fultos.brain import planner
from fultos.brain.task_state import StepStatus, TaskState
from fultos.core.logger import get_logger
from fultos.core.settings_types import PlanCfg
from fultos.integrations.openai_compat import ToolCall
from fultos.security.secrets import redact
from fultos.tools.base import ToolContext, ToolResult

log = get_logger("brain")
_REPORT = re.compile(r"^(?:report|summari[sz]e|return)\b.+\b(?:from|verified|both|prior)\b", re.I)
_RECOVERY_READS = {"windows.list_windows", "windows.ui_tree", "desktop.snapshot", "desktop.find",
                   "desktop.get", "meta.done", "meta.plan_update", "meta.wait"}


def allowed_recovery(ctx: ToolContext, call: ToolCall) -> bool:
    scope = ctx.extra.get("recovery_call")
    return not scope or scope == (call.name, call.arguments) or call.name in _RECOVERY_READS


def outstanding_checks(ctx: ToolContext) -> bool:
    state = ctx.extra.get("task_state")
    return bool(state and state.current())


async def finish_report(
    ctx: ToolContext, state: TaskState, registry: Any, args: dict[str, Any],
) -> ToolResult:
    summary = args.get("summary")
    step = state.current()
    error = "The plan still has outstanding checks or incomplete steps."
    if (ctx.extra.get("last_denial") or step is None or step is not state.steps[-1] or step.check
            or not isinstance(summary, str) or not summary.strip()
            or not _REPORT.search(step.goal) or not state.has_evidence()):
        return ToolResult(ok=False, error=error)
    if re.search(r"\b(?:and|then|aur|phir) (?:open|read|save|check|verify|calculate|scroll)\b",
                 step.goal, re.I):
        return ToolResult(ok=False, error=error)
    result = await registry.execute("meta.done", args, ctx)
    if result.ok:
        step.note = step.result = redact(summary.strip())[:600]
        state.advance()
        log.info(f"plan step {step.id} reported from earlier tool evidence")
    return result


def bind(
    ctx: ToolContext, llm: Any, state: TaskState, planning: planner.PlannerContext, config: PlanCfg,
) -> None:
    def update(step_id: int, status: StepStatus, note: str) -> ToolResult:
        step = state.current()
        if step is None or step.id != step_id:
            return ToolResult(ok=False, error="Only the current step can be updated.")
        if status == "skipped":
            return ToolResult(ok=False, error="Revise the plan to remove an unnecessary step.")
        if status == "done":
            verify = getattr(ctx.settings.agent, "verify", None)
            if step.check and verify and verify.enabled:
                return ToolResult(ok=False, error="Complete the check for this step first.")
            if not note.strip() or not state.has_evidence(step_id):
                return ToolResult(ok=False, error="Observe and describe the step's outcome first.")
            step.note = step.result = redact(note.strip())
            state.advance()
        else:
            state.mark(step_id, status, redact(note))
        log.info(f"plan step {step.id} marked {status}")
        return ToolResult(ok=True, data={"step_id": step.id, "status": status})

    async def revise(reason: str) -> ToolResult:
        planning.observation = ctx.extra.get("observation", planning.observation)
        limit = getattr(getattr(ctx.settings.agent, "recover", None), "max_replans", 3)
        if not await planner.revise(llm, config, state, planning, reason, limit=limit):
            return ToolResult(ok=False, error="No revised plan. Keep the existing plan.")
        return ToolResult(ok=True, data={"replans": state.replans})

    ctx.extra.update(update_plan=update, revise_plan=revise)
