"""Agent loop results and budget stop summaries."""

from dataclasses import dataclass
from typing import Any

from fultos.brain.loop_guard import LoopGuard
from fultos.brain.recovery import stall_summary
from fultos.brain.task_state import TaskState
from fultos.core.logger import get_logger
from fultos.security.secrets import redact
from fultos.tools.base import ToolContext

log = get_logger("agent")


@dataclass
class LoopOutcome:
    """What the channel reports back, with task usage."""

    status: str
    summary: str
    steps: int = 0
    stop_reason: str = ""
    tokens_in: int = 0
    tokens_out: int = 0


def token_count(llm: Any) -> int:
    usage = getattr(llm, "usage", None)
    return int(getattr(usage, "tokens_in", 0) + getattr(usage, "tokens_out", 0))


def finish(status: str, summary: str, steps: int, guard: LoopGuard, llm: Any) -> LoopOutcome:
    usage = getattr(llm, "usage", None)
    outcome = LoopOutcome(status, summary, steps, guard.stop_reason or "",
                          int(getattr(usage, "tokens_in", 0)), int(getattr(usage, "tokens_out", 0)))
    log.info(f"task {status} after {steps} step(s): {summary[:120]}")
    return outcome


def stopped(
    reason: str, guard: LoopGuard, steps: int, llm: Any, state: TaskState | None = None,
) -> LoopOutcome:
    detail = guard.stop_detail
    if reason in {"cancelled", "paused"}:
        return finish(reason, detail or f"Task {reason}.", steps, guard, llm)
    progress = f" {stall_summary(state)}" if state and state.steps else ""
    summary = f"Stopped: {reason} ({detail}).{progress} Reply to continue or stop here."
    log.warning(f"loop stopped at step {steps}: {reason} — {detail}")
    return finish("failed", summary, steps, guard, llm)


def with_evidence(ctx: ToolContext, summary: str) -> str:
    evidence = ctx.extra.get("last_verification", "")
    if not evidence or evidence.casefold().rstrip(".") in summary.casefold():
        return summary
    return f"{summary}\nVerified: {redact(evidence)[:240]}"
