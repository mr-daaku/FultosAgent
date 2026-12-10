"""Shared validation and privacy handling for desktop CLI tools."""

from __future__ import annotations

from collections.abc import Iterator
from itertools import islice
from typing import Any

from fultos.drivers.desktop.agent_desktop import AgentDesktop
from fultos.drivers.desktop.envelope import ADVICE, Envelope
from fultos.drivers.desktop.refs import REF, Refs
from fultos.security.secrets import redact
from fultos.tools.base import ToolContext, ToolResult


def options(**values: str | int | None) -> tuple[str, ...]:
    """Use literal option values, even when a UI label begins with a dash."""
    return tuple(f"--{key.replace('_', '-')}={value}" for key, value in values.items()
                 if value is not None)


def refs_for(ctx: ToolContext) -> Refs:
    if "desktop_refs" not in ctx.extra:
        ctx.extra["desktop_refs"] = Refs()
    return ctx.extra["desktop_refs"]


def unknown_ref() -> ToolResult:
    return ToolResult(ok=False, error="STALE_REF — take a fresh snapshot and use a returned ref.")


async def invoke(
    ctx: ToolContext, args: tuple[str, ...], *, timeout: float | None = None,
    ref: str | None = None, stdin: str | None = None,
) -> ToolResult:
    backend = ctx.drivers
    if not isinstance(backend, AgentDesktop) or not backend.available:
        return ToolResult(ok=False, error="Desktop backend unavailable. Use native Windows tools.")
    refs = refs_for(ctx)
    if ref and not refs.valid(ref):
        return unknown_ref()
    try:
        reply = await backend.run(args, timeout=timeout, stdin=stdin)
        if not reply.ok:
            return await _error(ctx, backend, refs, reply)
        data = _public(ctx, reply)
        if args[0] in {"snapshot", "find"}:
            _remember(refs, args, data)
        if args[0] == "get" and ref and isinstance(element := data.get("element"), dict):
            refs.details[ref] = {**refs.details.get(ref, {}), **element}
        if ctx.log:
            ctx.log.debug(f"desktop.{args[0]} delivered {len(data.get('rows', []))} UI rows")
        return ToolResult(ok=True, data=data)
    except Exception as exc:  # noqa: BLE001 — tools always return errors as data
        return ToolResult(ok=False, error=f"Desktop command failed ({type(exc).__name__}).")


def _remember(refs: Refs, args: tuple[str, ...], data: dict[str, Any]) -> None:
    snapshot_id = data.get("snapshot_id")
    if not isinstance(snapshot_id, str):
        return
    ids = {row["ref"] for row in data.get("rows", []) if isinstance(row.get("ref"), str)}
    if args[0] == "snapshot":
        refs.remember(snapshot_id, ids, args)
    elif refs.snapshot_id == snapshot_id:
        refs.remember(snapshot_id, refs.refs | ids, refs.snapshot_args)
    else:
        refs.remember(snapshot_id, ids, ())
    refs.details.update({row["ref"]: row for row in data.get("rows", [])
                         if row.get("ref") in refs.refs})


async def _error(
    ctx: ToolContext, backend: AgentDesktop, refs: Refs, reply: Envelope,
) -> ToolResult:
    error = reply.error
    if error is None:
        return ToolResult(ok=False, error="Desktop CLI did not describe its error.")
    advice = ADVICE.get(error.code, "Use native Windows tools or verify the current UI.")
    data: dict[str, Any] = {"code": error.code, "retry": "safe" if error.safe_retry else "never"}
    if not refs.snapshot_args:
        return ToolResult(ok=False, data=data, error=f"{error.code} — {advice}")
    args = refs.snapshot_args
    fresh = await refs.refresh_stale(reply, backend.run)
    if fresh and fresh.ok:
        updated = _public(ctx, fresh)
        _remember(refs, args, updated)
        data["fresh_snapshot"] = updated
        advice = "The snapshot was refreshed. Select a ref from its new rows."
    return ToolResult(ok=False, data=data, error=f"{error.code} — {advice}")


def _public(ctx: ToolContext, reply: Envelope) -> dict[str, Any]:
    screen = getattr(ctx.settings, "screen", None)
    sharing = bool(getattr(screen, "share_with_models", False))
    limit = ctx.drivers.config.snapshot_max_rows
    raw = reply.data if isinstance(reply.data, dict) else {"rows": reply.data}
    public: dict[str, Any] = {}
    if isinstance(raw.get("snapshot_id"), str):
        public["snapshot_id"] = raw["snapshot_id"][:96]
    rows = raw.get("rows", raw.get("matches"))
    if not isinstance(rows, list) and "tree" in raw:
        rows = list(islice(_tree_rows(raw["tree"]), limit + 1))
    if isinstance(rows, list):
        public["rows"] = [_row(row, sharing) for row in rows[:limit] if isinstance(row, dict)]
        public["truncated"] = len(rows) > limit or raw.get("truncated") is True
    if isinstance(raw.get("element"), dict):
        public["element"] = _row(raw["element"], sharing)
    elif "role" in raw or "name" in raw:
        public["element"] = _row(raw, sharing)
    if reply.command == "wait":
        matched = raw.get("matched")
        public["matched"] = matched if isinstance(matched, bool) else reply.ok
    return public


def _tree_rows(root: object) -> Iterator[dict[str, Any]]:
    stack = [root]
    while stack:
        node = stack.pop()
        if isinstance(node, list):
            stack.extend(reversed(node))
        elif isinstance(node, dict):
            if node.get("ref_id") or node.get("ref"):
                yield node
            if isinstance(children := node.get("children"), list):
                stack.extend(reversed(children))


def _row(raw: dict[str, Any], sharing: bool) -> dict[str, Any]:
    fields = ("role", "name", "value", "text") if sharing else ("role", "name")
    row = {field: redact(raw[field])[:220] for field in fields if isinstance(raw.get(field), str)}
    ref = raw.get("ref_id") or raw.get("ref")
    if isinstance(ref, str) and REF.fullmatch(ref):
        row["ref"] = ref
    if isinstance(bounds := raw.get("bounds"), dict):
        allowed = ("x", "y", "width", "height")
        if all(type(bounds.get(key)) is int for key in allowed):
            row["bounds"] = {key: bounds[key] for key in allowed}
    if sharing:
        for field in ("enabled", "checked", "selected"):
            if isinstance(raw.get(field), bool):
                row[field] = raw[field]
    return row
