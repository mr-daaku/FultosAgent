"""OpenAI SDK adapter with retries, streaming, usage and ReAct JSON (13 §1)."""

from __future__ import annotations

import asyncio
import json
import random
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

import httpx
from openai import (
    APIConnectionError,
    APIStatusError,
    APITimeoutError,
    AsyncOpenAI,
    RateLimitError,
)

from fultos.core import latency
from fultos.core.config import ModelEntry, require_model_key
from fultos.core.logger import get_logger
from fultos.integrations.fast_options import neutral_reasoning
from fultos.integrations.tool_calls import ToolCall
from fultos.integrations.tool_calls import encode_messages as _encode_messages
from fultos.integrations.tool_calls import encode_tools as _encode_tools
from fultos.integrations.tool_calls import finish_reply as _finish

log = get_logger("brain")
RETRIES = 2  # 13 §1: initial attempt + 2 retries, jittered backoff
RETRYABLE = (RateLimitError, APITimeoutError, APIConnectionError)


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
    reasoning_tokens: int | None = None
    route: str = ""


class CompatClient:
    """Chat client for one model profile. The SDK's own retries stay off."""

    def __init__(self, entry: ModelEntry) -> None:
        self.entry = entry
        key = require_model_key(entry)
        self._client = AsyncOpenAI(
            base_url=entry.base_url, timeout=entry.timeout_s, max_retries=0,
            api_key=key, http_client=httpx.AsyncClient(http2=True, follow_redirects=False,
                limits=httpx.Limits(max_connections=8, max_keepalive_connections=4,
                                    keepalive_expiry=60)))

    async def close(self) -> None:
        await self._client.close()

    async def chat(self, messages: list[dict[str, Any]],
                   tools: list[dict[str, Any]] | None = None, *,
                   on_delta: Callable[[str], None] | None = None,
                   temperature: float | None = None, json_mode: bool = False,
                   single: bool = False, max_output: int | None = None,
                   thinking: bool | None = None) -> ChatReply:
        """One completion with retry/backoff; `on_delta` switches to streaming."""
        modern_openai = (
            self.entry.base_url.rstrip("/") == "https://api.openai.com/v1"
            and self.entry.model_id.startswith(("gpt-5", "o1", "o3", "o4"))
        )
        generation = (
            {"max_completion_tokens": self.entry.max_tokens} if modern_openai
            else {"temperature": self.entry.temperature, "max_tokens": self.entry.max_tokens}
        )
        payload: dict[str, Any] = {"model": self.entry.model_id,
                                   "messages": [dict(m) for m in messages],
                                   **generation,
                                   **self.entry.extra_body}
        if temperature is not None and not modern_openai:
            payload["temperature"] = temperature
        if max_output is not None:
            payload["max_completion_tokens" if modern_openai else "max_tokens"] = max_output
        if json_mode:
            payload.setdefault("response_format", {"type": "json_object"})
        if thinking is False and (extra := neutral_reasoning(self.entry)):
            payload["extra_body"] = {**(payload.get("extra_body") or {}), **extra}
        payload["messages"] = _encode_messages(payload["messages"])
        tools = _encode_tools(tools)
        if tools and self.entry.supports_tools:
            payload["tools"], payload["tool_choice"] = tools, "auto"
        elif tools:  # ReAct JSON fallback: tools described in-prompt (13 §1)
            payload["messages"] = _react_messages(payload["messages"], tools)

        last_error: Exception | None = None
        retries = 0 if single else RETRIES
        for attempt in range(retries + 1):
            try:
                with latency.measure("llm", self.entry.task):
                    return await self._call(payload, on_delta, tools)
            except RETRYABLE as exc:
                last_error = exc
            except APIStatusError as exc:
                if not single and json_mode and exc.status_code in (400, 422) and (
                    "response_format" in str(exc)
                ):
                    payload.pop("response_format", None)
                    json_mode = False
                    continue
                if exc.status_code < 500 and exc.status_code != 429:
                    raise  # 4xx (except 429) = our fault; retrying cannot help
                last_error = exc
            if attempt < retries:
                delay = _backoff(attempt)
                log.warning(f"{self.entry.name}: attempt {attempt + 1} failed "
                            f"({type(last_error).__name__}) — retry in {delay:.1f}s")
                await asyncio.sleep(delay)
        raise last_error  # type: ignore[misc]  # always set when the loop ends

    async def _call(self, payload: dict[str, Any],
                    on_delta: Callable[[str], None] | None,
                    tools: list[dict[str, Any]] | None) -> ChatReply:
        started = time.perf_counter()
        if on_delta is None:
            response = await self._client.chat.completions.create(**payload)
            choice = response.choices[0]
            text, calls = _finish(choice.message.content, choice.message.tool_calls, tools)
            u = getattr(response, "usage", None)
            return ChatReply(text=text, tool_calls=calls,
                             usage=Usage(getattr(u, "prompt_tokens", 0) or 0,
                                         getattr(u, "completion_tokens", 0) or 0),
                             finish_reason=choice.finish_reason or "", model=response.model,
                             latency_ms=(time.perf_counter() - started) * 1000,
                             reasoning_tokens=getattr(
                                 getattr(u, "completion_tokens_details", None),
                                 "reasoning_tokens", None,
                             ))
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
        text, calls = _finish("".join(text_parts), raw_calls, tools)
        return ChatReply(text=text, tool_calls=calls, usage=usage, finish_reason=finish,
                         model=model, latency_ms=(time.perf_counter() - started) * 1000)


def _backoff(attempt: int) -> float:
    """Jittered exponential backoff, capped at 8 s (13 §1); split out so tests pin it."""
    return min(2**attempt + random.uniform(0, 1), 8.0)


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
