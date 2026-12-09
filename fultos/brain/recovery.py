"""Review a stalled plan and decide how to recover."""

from __future__ import annotations

import asyncio
from collections import deque
from dataclasses import dataclass, field
from typing import Any

from fultos.brain import reflector
from fultos.brain.loop_guard import LoopGuard
from fultos.brain.task_state import PlanStep, TaskState
from fultos.brain.verification_checks import Evidence
from fultos.core.logger import get_logger
from fultos.core.settings_types import RecoverCfg
from fultos.drivers.windows import win_api
from fultos.security.secrets import redact

log = get_logger("brain")


@dataclass
class Recovery:
    config: RecoverCfg
    recent: deque[str] = field(default_factory=lambda: deque(maxlen=3))
    reflections: dict[int, int] = field(default_factory=dict)
    last_attempt: dict[int, int] = field(default_factory=dict)
    previous_step: int | None = None
    asked: bool = False
    lost_windows: set[int] = field(default_factory=set)

    def record(self, state: TaskState) -> None:
        self.recent.append(redact(f"{state.last_action}: {state.last_result}")[:280])

    async def review(
        self, env: Evidence, state: TaskState, guard: LoopGuard, tools: list[dict[str, Any]],
    ) -> str | None:
        step = state.current()
        if step is None:
            return None
        if self.previous_step is not None and self.previous_step != step.id:
            guard.reset_progress()
        self.previous_step = step.id
        guard.note_screen_hash(env.before.screen_hash, step.id)
        if await self._restore_prerequisite(env, state, step):
            guard.reset_progress()
            return None
        count = self.reflections.get(step.id, 0)
        stuck = (guard.same_screen_steps >= guard.max_same_screenshot or
                 guard.repeated_calls >= guard.max_repeat)
        threshold = self.last_attempt.get(step.id, 0) + self.config.reflect_after_failures
        if count and step.attempts >= self.config.ask_after_failures:
            return await self._revise_or_stall(env, state, guard)
        if not stuck and step.attempts < threshold:
            return None
        if count >= self.config.max_reflections_per_step:
            return await self._revise_or_stall(env, state, guard)
        self.reflections[step.id] = count + 1
        self.last_attempt[step.id] = step.attempts
        guard.reset_progress()
        await self._reflect(env, state, step, tools)
        return None

    async def _revise_or_stall(
        self, env: Evidence, state: TaskState, guard: LoopGuard,
    ) -> str | None:
        summary = stall_summary(state)
        revise = env.ctx.extra.get("revise_plan")
        if revise and not env.ctx.extra.get("last_denial"):
            if (await revise(f"Change the approach for the unfinished steps. {summary}")).ok:
                guard.reset_progress()
                log.info("replanned after repeated execution failures")
                return None
        return summary

    async def _restore_prerequisite(self, env: Evidence, state: TaskState, step: PlanStep) -> bool:
        kind = (step.check or {}).get("type")
        revise = env.ctx.extra.get("revise_plan")
        hwnd = int(state.facts.get("target_hwnd", "0"))
        if kind not in {"text_visible", "file_contains"} or not revise or not hwnd:
            return False
        if hwnd in self.lost_windows or await asyncio.to_thread(win_api.window_title, hwnd):
            return False
        self.lost_windows.add(hwnd)
        process = state.facts.pop("target_process", "app")
        state.facts.pop("target_hwnd", None)
        log.info(f"verified window closed before step {step.id}, process={process}")
        result = await revise(f"The verified {process} window closed. Reopen it before continuing.")
        return result.ok

    async def _reflect(
        self, env: Evidence, state: TaskState, step: PlanStep, tools: list[dict[str, Any]],
    ) -> None:
        enabled = {entry["function"]["name"] for entry in tools}
        timeout = getattr(getattr(env.ctx.settings.agent, "plan", None), "timeout_s", 25)
        log.info(f"reflect step={step.id} attempts={step.attempts}")
        advice = await reflector.reflect(env.llm, state, list(self.recent), env.before,
                                         enabled, timeout)
        if advice is None:
            step.note = "Reflection unavailable. Recheck the foreground before retrying."
            return
        revise = env.ctx.extra.get("revise_plan")
        if advice.replan and "meta.replan" in enabled and revise:
            if (await revise(advice.diagnosis)).ok:
                return
        step.note = advice.diagnosis
        step.how = ": ".join(filter(None, (advice.switch_tool, advice.new_how)))


def stall_summary(state: TaskState) -> str:
    total = len(state.steps)
    done = sum(step.status == "done" for step in state.steps)
    active = state.current()
    details = f" Current step: {active.goal}." if active else ""
    last = f" Tried {state.last_action}. {state.last_result}" if state.last_action else ""
    return redact(f"{done}/{total} steps done.{details}{last}")[:500]
