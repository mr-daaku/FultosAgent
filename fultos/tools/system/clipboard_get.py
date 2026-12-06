"""system.clipboard_get — read the Windows clipboard text (PRD FR-7).

Read-only (SAFE); the gate still applies its deny/redaction rules to whatever
comes back via the audit log (11 §7).
"""

from __future__ import annotations

import asyncio
import time

from pydantic import BaseModel, Field

from fultos.tools.base import Risk, Tool, ToolContext, ToolResult

MAX_CHARS = 20_000  # clipboard can hold megabytes — never return a blob (10 §2)


def _read_clipboard() -> str:
    import win32clipboard

    last_error: Exception | None = None
    for _ in range(10):  # clipboard is often busy — retry briefly, then give up
        try:
            win32clipboard.OpenClipboard()
        except Exception as exc:  # noqa: BLE001 — pywinauto raises varied types
            last_error = exc
            time.sleep(0.05)
            continue
        try:
            try:
                text = win32clipboard.GetClipboardData(win32clipboard.CF_UNICODETEXT)
            except Exception:  # noqa: BLE001 — no CF_UNICODETEXT (image/files) → empty
                text = ""
            return text
        finally:
            win32clipboard.CloseClipboard()
    raise RuntimeError(f"clipboard busy: {last_error}")


class ClipboardGetParams(BaseModel):
    max_chars: int = Field(MAX_CHARS, ge=1, le=100_000, description="Truncate limit")


class ClipboardGet(Tool[ClipboardGetParams]):
    name = "system.clipboard_get"
    description = "Read the current clipboard text (truncated). Read-only."
    risk = Risk.SAFE
    Params = ClipboardGetParams
    timeout_s = 5

    async def run(self, args: ClipboardGetParams, ctx: ToolContext) -> ToolResult:
        try:
            text = await asyncio.to_thread(_read_clipboard)
        except Exception as exc:  # noqa: BLE001
            return ToolResult(ok=False, error=f"{type(exc).__name__}: {exc}")
        truncated = len(text) > args.max_chars
        data = {"text": text[: args.max_chars], "truncated": truncated,
                "length": len(text), "empty": not text.strip()}
        if ctx.log:
            ctx.log.debug(f"clipboard_get {len(text)} chars truncated={truncated}")
        return ToolResult(ok=True, data=data)


TOOL = ClipboardGet()
