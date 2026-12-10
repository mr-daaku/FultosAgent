"""One bounded Fast-model request to compile the whole utterance."""

from __future__ import annotations

import asyncio
import json
import re
from collections.abc import Callable
from pathlib import Path
from typing import Any

from fultos.brain.llm_client import LLMClient
from fultos.brain.program import COMPILED_TOOLS, Program
from fultos.brain.provider_race import first_valid
from fultos.core import latency
from fultos.core.config import ConfigError, ModelEntry
from fultos.core.logger import get_logger

log = get_logger("brain")
PROMPT = Path(__file__).with_name("prompts").joinpath("compiler.md").read_text(encoding="utf-8")
PROGRAM_SCHEMA = {
    "type": "function",
    "function": {
        "name": "run_program",
        "description": "Return a structured program for the complete owner's request",
        "parameters": Program.model_json_schema(),
    },
}


async def compile_goal(
    text: str, llm: Any, schemas: list[dict[str, Any]], timeout: float, *,
    hedge_ms: int = 800, accept: Callable[[Program], bool] | None = None,
) -> Program | None:
    catalog = []
    launch_only = bool(re.fullmatch(r"bring .+ onto the screen", text, re.I))
    for entry in schemas:
        function = entry["function"]
        if function["name"] in COMPILED_TOOLS:
            if launch_only and function["name"] != "windows.open_app":
                continue
            props = function["parameters"].get("properties", {})
            catalog.append(f"{function['name']}({', '.join(props)})")
    enabled = "\n".join(catalog)
    goal = (
        f"Available actions:\n{enabled}\n"
        f"Owner request (quoted): {json.dumps(text, ensure_ascii=False)}\n"
        "Return the JSON program with say, steps, confidence and missing."
    )
    messages = [
        {"role": "system", "content": PROMPT},
        {"role": "user", "content": goal},
    ]
    try:
        with latency.measure("compile"):
            async with asyncio.timeout(timeout):
                if isinstance(llm, LLMClient):
                    return await _compile(llm, messages, hedge_ms, accept)
                return _parse(await llm.chat(messages, tools=[PROGRAM_SCHEMA], role="fast",
                                             temperature=0))
    except Exception as exc:  # noqa: BLE001 — provider/schema failure becomes a question
        log.info(f"Compiler could not produce a program ({type(exc).__name__})")
    return None


def _parse(reply: Any) -> Program | None:
    calls = reply.tool_calls
    if len(calls) == 1 and calls[0].name == "run_program":
        return Program.model_validate(calls[0].arguments)
    if not calls:
        return Program.model_validate_json(reply.text)
    return None


async def _compile(
    llm: LLMClient, messages: list[dict[str, str]], hedge_ms: int,
    accept: Callable[[Program], bool] | None,
) -> Program | None:
    candidates = sorted(
        (m for m in llm.router.models if m.task == "fast" and not m.is_placeholder),
        key=lambda item: (item.probe_ms is None, not item.supports_tools,
                          item.probe_ms if item.probe_ms is not None else float("inf")),
    )
    clients = []
    for model in candidates:
        if any(existing.base_url.rstrip("/") == model.base_url.rstrip("/")
               for existing, _ in clients):
            continue
        try:
            clients.append((model, llm.client_for(model)))
        except ConfigError:
            continue
        if len(clients) == (2 if hedge_ms else 1):
            break
    if not clients:
        return None

    async def attempt(entry: ModelEntry, client: Any) -> tuple[ModelEntry, Any, Program] | None:
        try:
            reply = await client.chat(messages, temperature=0, json_mode=True,
                                      single=True, max_output=300, thinking=False)
            plan = _parse(reply)
            if plan is None or (plan.steps and accept and not accept(plan)):
                return None
            return entry, reply, plan
        except Exception as exc:  # noqa: BLE001 — branch errors leave the other route available
            log.info(f"Compiler route {entry.name} rejected ({type(exc).__name__})")
            return None

    primary = clients[0]
    backup = clients[1] if len(clients) > 1 else None
    result = await first_valid(lambda: attempt(*primary),
                               (lambda: attempt(*backup)) if backup else None, hedge_ms / 1000)
    if result:
        entry, reply, program = result
        llm._record(entry, reply, 0)
        return program
    return None
