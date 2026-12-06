"""integrations/openai_compat.py — the ONLY file importing the `openai` SDK (13 §1).

Any OpenAI-compatible endpoint (NIM default): timeout, 2 jittered retries on 429/5xx,
streaming via `on_delta`, tool-call parsing, usage, ReAct-JSON fallback for
`supports_tools=false`. Secrets come from `entry.api_key_env`, never hard-coded.
"""

from __future__ import annotations

import asyncio
import json
import random
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from openai import (
    APIConnectionError,
    APIStatusError,
    APITimeoutError,
    AsyncOpenAI,
    RateLimitError,
)

from fultos.core.config import ModelEntry, require_env
from fultos.core.logger import get_logger

log = get_logger("brain")
RETRIES = 2  # 13 §1: initial attempt + 2 retries, jittered backoff
RETRYABLE = (RateLimitError, APITimeoutError, APIConnectionError)


@dataclass
class ToolCall:
    id: str
    name: str
    arguments: dict[str, Any]


@dataclass
class Usage:
    tokens_in: int = 0
    tokens_out: int = 0


@dataclass
class ChatReply:
    """text and/or tool_calls + token usage — the uniform LLM reply (06 §2)."""
    text: str = ""
    tool_calls: list[ToolCall] = field(default_factory=list)
    usage: Usage = field(default_factory=Usage)
    finish_reason: str = ""
    model: str = ""
    latency_ms: float = 0.0


class CompatClient:
    """Chat client for one models.json entry; key from `entry.api_key_env` (SDK retries off)."""

    def __init__(self, entry: ModelEntry) -> None:
        self.entry = entry
        self._client = AsyncOpenAI(
            base_url=entry.base_url, timeout=entry.timeout_s, max_retries=0,
            api_key=require_env(entry.api_key_env))  # ConfigError names missing key

    async def chat(self, messages: list[dict[str, Any]],
                   tools: list[dict[str, Any]] | None = None, *,
                   on_delta: Callable[[str], None] | None = None) -> ChatReply:
        """One completion with retry/backoff; `on_delta` switches to streaming."""
        payload: dict[str, Any] = {"model": self.entry.model_id,
                                   "messages": [dict(m) for m in messages],
                                   "temperature": self.entry.temperature,
                                   "max_tokens": self.entry.max_tokens,
                                   **self.entry.extra_body}
        payload["messages"] = _encode_messages(payload["messages"])
        tools = _encode_tools(tools)
        if tools and self.entry.supports_tools:
            payload["tools"], payload["tool_choice"] = tools, "auto"
        elif tools:  # ReAct JSON fallback: tools described in-prompt (13 §1)
            payload["messages"] = _react_messages(payload["messages"], tools)

        last_error: Exception | None = None
        for attempt in range(RETRIES + 1):
            try:
                return await self._call(payload, on_delta)
            except RETRYABLE as exc:
                last_error = exc
            except APIStatusError as exc:
                if exc.status_code < 500 and exc.status_code != 429:
                    raise  # 4xx (except 429) = our fault; retrying cannot help
                last_error = exc
            if attempt < RETRIES:
                delay = _backoff(attempt)
                log.warning(f"{self.entry.name}: attempt {attempt + 1} failed "
                            f"({type(last_error).__name__}) — retry in {delay:.1f}s")
                await asyncio.sleep(delay)
        raise last_error  # type: ignore[misc]  # always set when the loop ends

    async def _call(self, payload: dict[str, Any],
                    on_delta: Callable[[str], None] | None) -> ChatReply:
        started = time.perf_counter()
        if on_delta is None:
            response = await self._client.chat.completions.create(**payload)
            choice = response.choices[0]
            text, calls = _finish(choice.message.content, choice.message.tool_calls)
            u = getattr(response, "usage", None)
            return ChatReply(text=text, tool_calls=calls,
                             usage=Usage(getattr(u, "prompt_tokens", 0) or 0,
                                         getattr(u, "completion_tokens", 0) or 0),
                             finish_reason=choice.finish_reason or "", model=response.model,
                             latency_ms=(time.perf_counter() - started) * 1000)
        # streaming: forward text deltas, accumulate, rebuild the reply at the end
        text_parts: list[str] = []
        raw_calls: list[Any] = []
        finish, model, usage = "", "", Usage()
        stream = await self._client.chat.completions.create(**payload, stream=True)
        async for chunk in stream:
            model = model or chunk.model
            if not chunk.choices:
                u = getattr(chunk, "usage", None)
                usage = Usage(u.prompt_tokens, u.completion_tokens) if u else usage
                continue
            choice = chunk.choices[0]
            delta = choice.delta
            if delta and delta.content:
                text_parts.append(delta.content)
                on_delta(delta.content)
            if delta and delta.tool_calls:
                raw_calls.extend(delta.tool_calls)
            finish = finish or (choice.finish_reason or "")
        text, calls = _finish("".join(text_parts), raw_calls)
        return ChatReply(text=text, tool_calls=calls, usage=usage, finish_reason=finish,
                         model=model, latency_ms=(time.perf_counter() - started) * 1000)


# --- parsing helpers ---------------------------------------------------------


def _backoff(attempt: int) -> float:
    """Jittered exponential backoff, capped at 8 s (13 §1); split out so tests pin it."""
    return min(2**attempt + random.uniform(0, 1), 8.0)


def _wire(name: str) -> str:
    """NIM & most providers reject '.' in function names: category.feature -> category__feature."""
    return name.replace(".", "__")
def _unwire(name: str) -> str:
    return name.replace("__", ".")
def _encode_tools(tools: list[dict[str, Any]] | None) -> list[dict[str, Any]] | None:
    if not tools:
        return tools
    out = []
    for t in tools:
        fn = dict(t.get("function", {}))
        if isinstance(fn.get("name"), str):
            fn["name"] = _wire(fn["name"])
        out.append({**t, "function": fn})
    return out
def _encode_messages(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    out = []
    for m in messages:
        m = dict(m)
        if isinstance(m.get("name"), str):
            m["name"] = _wire(m["name"])
        if isinstance(m.get("tool_calls"), list):
            calls = []
            for c in m["tool_calls"]:
                if isinstance(c, dict) and isinstance(c.get("function"), dict):
                    fn = dict(c["function"])
                    fn["name"] = _wire(str(fn.get("name", "")))
                    c = {**c, "function": fn}
                calls.append(c)
            m["tool_calls"] = calls
        out.append(m)
    return out
def _finish(content: Any, raw_calls: Any) -> tuple[str, list[ToolCall]]:
    """Text + tool calls from one message; a bare-JSON ReAct reply is unwrapped."""
    calls, text = _collect_calls(raw_calls), content or ""
    if not calls and text.lstrip().startswith("{"):
        parsed = _try_react_json(text)
        if parsed is not None:
            text, calls = parsed
    return text, [ToolCall(c.id, _unwire(c.name), c.arguments) for c in calls]


def _collect_calls(raw: Any) -> list[ToolCall]:
    """Merge tool-call fragments (streaming index-based or a single message's)."""
    by_index: dict[int, dict[str, str]] = {}
    for i, item in enumerate(raw or []):
        slot = by_index.setdefault(getattr(item, "index", i), {"id": "", "name": "", "args": ""})
        if getattr(item, "id", None):
            slot["id"] = item.id
        fn = getattr(item, "function", None)
        if fn is not None:
            slot["name"] = fn.name or slot["name"]
            slot["args"] += fn.arguments or ""
    calls = []
    for slot in by_index.values():
        try:
            args = json.loads(slot["args"] or "{}")
        except json.JSONDecodeError:
            args = {"_raw": slot["args"]}  # keep the raw text, never lose data
        calls.append(ToolCall(id=slot["id"], name=slot["name"], arguments=args))
    return calls


def _try_react_json(text: str) -> tuple[str, list[ToolCall]] | None:
    body = text[text.find("{") : text.rfind("}") + 1]
    try:
        data = json.loads(body)
    except json.JSONDecodeError:
        return None
    if not isinstance(data, dict):
        return None
    if isinstance(data.get("tool_calls"), list):
        calls = [ToolCall(f"react-{i}", c.get("name", ""), c.get("arguments", {}))
                 for i, c in enumerate(data["tool_calls"]) if isinstance(c, dict)]
        return str(data.get("text", "")), calls
    return (str(data["text"]), []) if "text" in data else None


def _react_messages(messages: list[dict[str, Any]], tools: list[dict[str, Any]]) -> list:
    """Describe tools in-prompt for supports_tools=false models (13 §1)."""
    fns = [t.get("function", {}) for t in tools]
    spec = json.dumps([{k: f.get(k) for k in ("name", "description", "parameters")}
                       for f in fns], ensure_ascii=False)
    note = {"role": "system", "content": (
        "Available tools (reply JSON only, no prose):\n" + spec + "\n"
        'Call: {"tool_calls":[{"name":"...","arguments":{...}}]}\n'
        'Answer: {"text":"..."}')}
    if messages and messages[0].get("role") == "system":
        return [messages[0], note, *messages[1:]]
    return [note, *messages]
