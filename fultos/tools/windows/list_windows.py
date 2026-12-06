"""windows.list_windows — visible top-level windows (06 §2: look before you click)."""

from __future__ import annotations

import asyncio

from pydantic import BaseModel, Field

from fultos.drivers.windows import win_api
from fultos.tools.base import Risk, Tool, ToolContext, ToolResult

MAX_WINDOWS = 50


class ListWindowsParams(BaseModel):
    title_contains: str | None = Field(None, description="Case-insensitive title filter")
    limit: int = Field(50, ge=1, le=200, description="Max rows returned")


class ListWindows(Tool[ListWindowsParams]):
    name = "windows.list_windows"
    description = (
        "List visible windows as [{hwnd, title}]. Use before focusing/closing/"
        "clicking anything — never target a window from memory (06 §2)."
    )
    risk = Risk.SAFE
    Params = ListWindowsParams
    timeout_s = 10

    async def run(self, args: ListWindowsParams, ctx: ToolContext) -> ToolResult:
        try:
            windows = await asyncio.to_thread(win_api.list_windows)
        except Exception as exc:  # noqa: BLE001
            return ToolResult(ok=False, error=f"{type(exc).__name__}: {exc}")
        needle = args.title_contains.lower() if args.title_contains else None
        rows = [
            {"hwnd": hwnd, "title": title}
            for hwnd, title in windows
            if needle is None or needle in title.lower()
        ][: args.limit]
        if ctx.log:
            ctx.log.debug(f"list_windows → {len(rows)}")
        return ToolResult(
            ok=True,
            data={"count": len(rows), "windows": rows, "truncated": len(rows) >= args.limit},
        )


TOOL = ListWindows()
