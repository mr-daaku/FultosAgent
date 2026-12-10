"""Resolve supported requests to verified actions before using a model."""

from __future__ import annotations

import re

from fultos.brain import loop_steps
from fultos.brain.loop_guard import LoopGuard
from fultos.brain.loop_outcome import LoopOutcome, finish, stopped, token_count
from fultos.brain.simple_tasks import direct_call
from fultos.brain.task_state import PlanStep, TaskState
from fultos.brain.verification_checks import Evidence
from fultos.integrations.openai_compat import ToolCall

Action = tuple[ToolCall, str]
_AND = re.compile(r"\s+(?:aur|and then|and|phir)\s+", re.I)
_NOTE = re.compile(
    r"(?:notepad|notpaid) (?:open kar ?ke|khol ?kar|kholo aur) "
    r"(?:usme |usmein |us mein |isme )?(.+?) (?:likh(?:o| do)|type karo)", re.I,
)
_NOTE_EN = re.compile(r"open (?:notepad|notpaid) (?:and |then )?type (.+)", re.I)
_APPS = re.compile(
    r"(?:(?:windows )?settings (?:open kar ?ke|khol ?kar|kholo aur) "
    r"(?:installed apps|apps?(?: ke| ki| ka)? list) (?:me |mein )?(?:jao|kholo|dikhao)|"
    r"(?:open|show) (?:the )?installed apps(?: list)?(?: in (?:windows )?settings)?)", re.I,
)
_GOALS = {
    "browser.play_youtube": "Play a YouTube video",
    "windows.notepad_write": "Write the requested text in Notepad",
    "windows.open_settings": "Open Installed apps in Windows Settings",
}


def _single(text: str) -> Action | None:
    note = _NOTE.fullmatch(text) or _NOTE_EN.fullmatch(text)
    if note:
        content = note[1].strip()
        if len(content) > 1 and content[0] == content[-1] and content[0] in "\"'“”":
            content = content[1:-1]
        if not content or len(content) > 2000:
            return None
        return ToolCall("notepad-write", "windows.notepad_write", {"text": content}), (
            "Wrote and verified the text in Notepad."
        )
    if _APPS.fullmatch(text):
        return ToolCall("installed-apps", "windows.open_settings", {"page": "installed_apps"}), (
            "Opened and verified the Installed apps list in Windows Settings."
        )
    return direct_call(text)


def match(text: str) -> list[Action]:
    text = text.strip().rstrip(".!?।")
    if action := _single(text):
        return [action]
    parts = _AND.split(text, maxsplit=1)
    if len(parts) == 2 and (first := _single(parts[0])) and (second := _single(parts[1])):
        return [first, second]
    return []


async def run(
    env: Evidence, mode: str, state: TaskState, guard: LoopGuard, actions: list[Action],
) -> LoopOutcome:
    if len(actions) > 1:
        state.steps = [PlanStep(index, _GOALS.get(call.name, description))
                       for index, (call, description)
                       in enumerate(actions, 1)]
        await loop_steps.save_state(env.ctx, state)
    reports: list[str] = []
    failed = False
    for index, (call, description) in enumerate(actions, 1):
        await guard.wait_resumed()
        if reason := guard.check(index - 1, tokens=token_count(env.llm)):
            return stopped(reason, guard, index - 1, env.llm, state)
        step = state.steps[index - 1] if state.steps else None
        if step:
            step.status = "doing"
            await loop_steps.emit_progress(env.ctx, env.ctx.settings, index, "")
        result, verdict = await loop_steps.checked_call(env, mode, state, call, index)
        ok = result.ok and (verdict is None or verdict.status == "ok")
        data = result.data if isinstance(result.data, dict) else {}
        if ok and data.get("reused") and data.get("window"):
            description = f"Focused existing window: {data['window']}."
        if not ok:
            failed = True
            reason = result.error or (verdict.reason if verdict else "Action did not complete.")
            description = f"{step.goal.rstrip('.')} failed: {reason}" if step else reason
        if step:
            step.status = "done" if ok else "failed"
            step.note = step.result = description
            await loop_steps.save_state(env.ctx, state)
        reports.append(description)
    return finish("failed" if failed else "done", "\n".join(reports), len(actions), guard, env.llm)
