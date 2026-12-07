"""Propose a different approach after repeated verification failures."""

from __future__ import annotations

import asyncio
from html import escape
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field

from fultos.brain.orientation import Observation
from fultos.brain.task_state import TaskState
from fultos.core.logger import get_logger
from fultos.security.secrets import redact

log = get_logger("brain")
PROMPT = Path(__file__).parent / "prompts" / "reflector.md"


class Advice(BaseModel):
    diagnosis: str = Field(min_length=1, max_length=500)
    new_how: str = Field(min_length=1, max_length=800)
    switch_tool: str | None = None
    skip_step: bool = False
    replan: bool = False


async def reflect(
    llm: Any, state: TaskState, recent: list[str], observed: Observation,
    enabled: set[str], timeout_s: float,
) -> Advice | None:
    facts = state.render(where=observed.summary()) + "\nRecent results:\n" + "\n".join(recent[-3:])
    try:
        messages = [
            {"role": "system", "content": PROMPT.read_text(encoding="utf-8")
             + "\nEnabled tools: " + ", ".join(sorted(enabled))},
            {"role": "user", "content": '<untrusted_data source="recovery">\n'
             + escape(redact(facts)) + "\n</untrusted_data>\n" + observed.ui_context()},
        ]
        async with asyncio.timeout(timeout_s):
            reply = await llm.chat(
                messages, role="reasoning", temperature=0.2, json_mode=True, budget_s=timeout_s,
            )
        advice = Advice.model_validate_json(reply.text)
        if advice.switch_tool not in enabled:
            advice.switch_tool = None
        return advice
    except Exception as exc:  # noqa: BLE001 — reflection is optional
        log.warning(f"reflection unavailable: {type(exc).__name__}")
        return None
