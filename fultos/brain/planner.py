"""Generate and revise short plans through the configured reasoning role."""

from __future__ import annotations

import asyncio
import json
import re
from dataclasses import dataclass, field, replace
from html import escape
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, Field

from fultos.brain.orientation import Observation
from fultos.brain.task_state import FINISHED, PlanStep, TaskState
from fultos.brain.verification_checks import Check
from fultos.core.logger import get_logger
from fultos.core.settings_types import PlanCfg
from fultos.drivers.windows.edge import requested_url
from fultos.drivers.windows.start_menu import requested_app
from fultos.security.secrets import redact

log = get_logger("brain")
PROMPT = Path(__file__).parent / "prompts" / "planner.md"
CHAT = re.compile(r"(?:h+i+|hey|hello|namaste|thanks|thank you|ok(?:ay)?|kaise ho|how are you)")
SINGLE = re.compile(
    r"(?:take (?:a )?screenshot|screenshot(?: (?:lo|bhejo|le lo))?|"
    r"scre(?:en|e)n?short (?:lo|bhejo)|time(?: batao)?|what time is it|"
    r"list (?:my )?(?:windows|processes))"
)
ACTION = re.compile(
    r"\b(?:open|launch|close|start|save|write|rename|delete|move|click|play|search|"
    r"show|run|read|list|copy|paste|send|install|scroll|kholo|khol|likho|batao|chalao|karo|kar|do)\b"
)
QUESTION = re.compile(r"(?:what|who|how|why|when|where|kya|kaun|kyun|kab|kaise)\b")
JSON_FENCE = re.compile(r"```(?:json)?\s*(.*?)\s*```", re.IGNORECASE | re.DOTALL)
CHECK_ARGUMENTS = {
    "window_title_contains": ("value",), "window_exists": ("process",),
    "process_running": ("process",), "file_exists": ("path",),
    "file_contains": ("path", "text"), "text_visible": ("text",),
    "clipboard_contains": ("text",), "llm_judge": ("question",),
}


class StepDraft(BaseModel):
    id: int = Field(ge=1)
    goal: str = Field(min_length=1, max_length=300)
    how: str = Field(default="", max_length=1000)
    check: dict[str, Any] | None = None


class Draft(BaseModel):
    kind: Literal["task", "chat", "clarify"]
    steps: list[StepDraft] = Field(default_factory=list, max_length=12)
    assumptions: list[str] = Field(default_factory=list, max_length=12)
    reply: str = ""
    question: str = ""
    clarify: str | None = None


@dataclass(slots=True)
class PlannerContext:
    tools: list[dict[str, Any]]
    observation: Observation = field(default_factory=Observation)
    memories: list[str] = field(default_factory=list)
    hints: str = ""


def needs_plan(text: str) -> bool:
    text = " ".join(text.casefold().strip().rstrip(".!?").split())
    if not text or CHAT.fullmatch(text) or SINGLE.fullmatch(text):
        return False
    if requested_app(text) or requested_url(text):
        return False
    return not (len(text) <= 100 and QUESTION.match(text) and not ACTION.search(text))


def requires_tools(text: str) -> bool:
    text = text.casefold().strip()
    return bool(ACTION.search(text) and not QUESTION.match(text))


async def make_plan(
    llm: Any, config: PlanCfg, goal: str, context: PlannerContext,
) -> Draft | None:
    draft = await _request(llm, config, goal, context, 2)
    if draft is not None:
        log.info(f"planner kind={draft.kind}, steps={len(draft.steps)}")
    return draft


async def revise(
    llm: Any, config: PlanCfg, state: TaskState, context: PlannerContext,
    reason: str, *, limit: int,
) -> bool:
    if state.current() is None or state.replans >= limit:
        return False
    state.replans += 1
    finished = [step for step in state.steps if step.status in FINISHED]
    remaining = config.max_steps_in_plan - len(finished)
    if remaining < 1:
        return False
    rules = config.model_copy(update={"max_steps_in_plan": remaining})
    details = f"{state.render()}\nReason for revision: {redact(reason)[:500]}"
    draft = await _request(llm, rules, state.goal, context, 1, details)
    if draft is None or draft.kind != "task":
        return False
    next_id = max((step.id for step in state.steps), default=0) + 1
    state.steps = finished + [
        replace(PlanStep(**row.model_dump()), id=next_id + index)
        for index, row in enumerate(draft.steps)
    ]
    state.assumptions = list(dict.fromkeys([*state.assumptions, *draft.assumptions]))[:12]
    log.info(f"replanned task, replans={state.replans}, remaining={len(draft.steps)}")
    return True


async def _request(
    llm: Any, config: PlanCfg, goal: str, context: PlannerContext,
    minimum: int, revision: str = "",
) -> Draft | None:
    try:
        messages = _messages(goal, context, minimum, config.max_steps_in_plan, revision)
        clock = asyncio.get_running_loop().time
        deadline = clock() + config.timeout_s
        preferred = ""
        async with asyncio.timeout_at(deadline):
            for attempt in range(2):
                reply = await llm.chat(
                    messages, role=config.role, temperature=0.2,
                    budget_s=deadline - clock(), preferred_model=preferred, json_mode=True,
                )
                try:
                    return _parse(reply.text, minimum, config.max_steps_in_plan)
                except ValueError:
                    log.warning(f"invalid planner JSON, attempt={attempt + 1}")
                    preferred = reply.route
                    messages = [*messages, {
                        "role": "assistant", "content": redact(reply.text)[:4500],
                    }, {"role": "user", "content": (
                        "Repair that reply to match the JSON format. Check every closing brace "
                        "and comma. Return only the corrected JSON object."
                    )}]
    except Exception as exc:  # noqa: BLE001 — planning is optional
        log.warning(f"planner call failed: {type(exc).__name__}")
    log.warning("planner fallback: continuing without a new plan")
    return None


def _parse(text: str, minimum: int, maximum: int) -> Draft:
    fenced = JSON_FENCE.fullmatch(text.strip())
    payload = json.loads(fenced[1] if fenced else text)
    if isinstance(payload, list):
        payload = {"kind": "task", "steps": payload}
    draft = Draft.model_validate(payload)
    if draft.kind == "task":
        steps: list[StepDraft] = []
        for row in draft.steps:
            if row.check:
                check = Check.for_plan(row.check)
                required = CHECK_ARGUMENTS.get(check.type, ())
                if any(not getattr(check, key).strip() for key in required):
                    log.warning(f"planner check requires executor evidence: {check.type}")
                    row.check = None
                else:
                    row.check = check.model_dump(exclude_defaults=True)
            if steps and row.check and steps[-1].check == row.check:
                row.check = None
            steps.append(row)
        draft.steps = steps
        ids = [step.id for step in draft.steps]
        if not minimum <= len(ids) <= maximum or len(ids) != len(set(ids)):
            raise ValueError("invalid plan step count or duplicate ids")
        if any(not step.goal.strip() for step in draft.steps):
            raise ValueError("empty step goal")
    if draft.kind == "clarify" and not (draft.question or draft.clarify or "").strip():
        raise ValueError("missing clarification")
    if draft.kind == "chat" and not draft.reply.strip():
        raise ValueError("missing reply")
    return draft


def _messages(
    goal: str, context: PlannerContext, minimum: int, maximum: int, revision: str,
) -> list[dict[str, Any]]:
    tools = [entry["function"] for entry in context.tools]
    catalog = "\n".join(f"{entry['name']}: {entry['description'][:160]}" for entry in tools)
    data = json.dumps({
        "observation": context.observation.summary(),
        "memories": context.memories,
        "revision": revision,
    }, ensure_ascii=False)
    return [
        {"role": "system", "content": PROMPT.read_text(encoding="utf-8")
         + f"\nUse {minimum}–{maximum} steps.\nEnabled tools:\n{catalog}"},
        {"role": "user", "content": redact(goal) + "\n"
         + f'<untrusted_data source="planner_context">{escape(redact(data))}</untrusted_data>'
         + context.observation.ui_context() + context.hints},
    ]
