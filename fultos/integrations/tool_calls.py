"""Normalize native, ReAct JSON, and tagged tool calls from model replies."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Any
from uuid import uuid4

_FUNCTION = re.compile(
    r"<tool_call>\s*<function=([\w.-]+)>(.*?)</function>\s*</tool_call>",
    re.DOTALL,
)
_PARAMETER = re.compile(r"<parameter=(\w+)>(.*?)</parameter>", re.DOTALL)
_TOOL_MARKUP = re.compile(r"<tool_call>.*?(?:</tool_call>|\Z)", re.DOTALL)
_DONE_LINE = re.compile(
    r"(?m)^[ \t]*\x60?meta(?:\.|__)done\([ \t]*summary[ \t]*[:=][ \t]*(.*?)\)\x60?[.!]?[ \t]*$"
)


@dataclass
class ToolCall:
    id: str
    name: str
    arguments: dict[str, Any]


def _wire(name: str) -> str:
    return name.replace(".", "__")


def encode_tools(tools: list[dict[str, Any]] | None) -> list[dict[str, Any]] | None:
    if not tools:
        return tools
    encoded = []
    for tool in tools:
        function = dict(tool.get("function", {}))
        if isinstance(function.get("name"), str):
            function["name"] = _wire(function["name"])
        encoded.append({**tool, "function": function})
    return encoded


def encode_messages(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    encoded = []
    for message in messages:
        message = dict(message)
        if isinstance(message.get("name"), str):
            message["name"] = _wire(message["name"])
        if isinstance(message.get("tool_calls"), list):
            calls = []
            for call in message["tool_calls"]:
                if isinstance(call, dict) and isinstance(call.get("function"), dict):
                    function = dict(call["function"])
                    function["name"] = _wire(str(function.get("name", "")))
                    call = {**call, "function": function}
                calls.append(call)
            message["tool_calls"] = calls
        encoded.append(message)
    return encoded


def finish_reply(
    content: str | None,
    raw_calls: Any,
    tools: list[dict[str, Any]] | None = None,
) -> tuple[str, list[ToolCall]]:
    """Return assistant text and internal tool names, preferring native calls."""
    calls, text = _collect_calls(raw_calls), content or ""
    if not calls and text.lstrip().startswith("{"):
        parsed = _try_react_json(text)
        if parsed is not None:
            text, calls = parsed
    if tools and not calls and text.lstrip().startswith("<tool_call>"):
        calls = _tagged_calls(text, tools)
        if calls:
            return "", calls
    if tools is not None:
        text = _clean_text(text, has_calls=bool(calls))
    return text, [ToolCall(c.id, _unwire(c.name), c.arguments) for c in calls]


def _unwire(name: str) -> str:
    return name.replace("__", ".")


def _collect_calls(raw: Any) -> list[ToolCall]:
    """Merge indexed streaming fragments or read a single native message."""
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
            args = None
        if not isinstance(args, dict):
            args = {"_raw": slot["args"]}
        calls.append(ToolCall(slot["id"], slot["name"], args))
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


def _tagged_calls(text: str, tools: list[dict[str, Any]]) -> list[ToolCall]:
    """Only interpret a standalone sequence of calls to advertised tools."""
    functions = [tool.get("function", {}) for tool in tools]
    schemas = {
        _unwire(fn["name"]): fn.get("parameters", {}).get("properties", {})
        for fn in functions if isinstance(fn.get("name"), str)
    }
    calls, offset = [], 0
    for match in _FUNCTION.finditer(text):
        name = _unwire(match[1])
        if text[offset:match.start()].strip() or name not in schemas:
            return []
        args = _tagged_arguments(match[2], schemas[name])
        if args is None:
            return []
        calls.append(ToolCall(f"call_{uuid4().hex}", name, args))
        offset = match.end()
    return calls if not text[offset:].strip() else []


def _tagged_arguments(body: str, schema: dict[str, Any]) -> dict[str, Any] | None:
    args, offset = {}, 0
    for match in _PARAMETER.finditer(body):
        key, raw = match.groups()
        if body[offset:match.start()].strip() or key not in schema or key in args:
            return None
        args[key] = _decode_value(raw.strip(), schema[key])
        offset = match.end()
    return args if not body[offset:].strip() else None


def _decode_value(raw: str, schema: dict[str, Any]) -> Any:
    try:
        value = json.loads(raw)
    except json.JSONDecodeError:
        return raw
    types = {choice.get("type") for choice in schema.get("anyOf", [schema])}
    if "string" in types and not isinstance(value, str):
        if value is not None or "null" not in types:
            return raw
    return value


def _clean_text(text: str, *, has_calls: bool) -> str:
    if "<tool_call>" in text:
        text = _TOOL_MARKUP.sub("", text).strip()
        if not text and not has_calls:
            raise ValueError("The model returned an invalid tool call.")
    done = _DONE_LINE.search(text)
    if done is None:
        return text
    clean = _DONE_LINE.sub("", text).strip()
    if clean or has_calls:
        return clean
    return _decode_value(done[1].strip(), {"type": "string"})
