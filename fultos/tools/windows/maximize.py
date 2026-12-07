"""windows.maximize — maximize/restore a window (PRD FR-4, reversible → LOW)."""

from __future__ import annotations

import asyncio

from pydantic import BaseModel, Field

from fultos.drivers.windows import win_state
from fultos.tools.base import Risk, Tool, ToolContext, ToolResult, show_intent


class MaximizeParams(BaseModel):
    hwnd: int | None = Field(None, description="Window handle from list_windows")
    title_contains: str | None = Field(None, description="Or: title substring")


class Maximize(Tool[MaximizeParams]):
    name = "windows.maximize"
    description = "Maximize a window to fill the screen (hwnd or title substring)."
    risk = Risk.LOW
    Params = MaximizeParams
    timeout_s = 10

    async def run(self, args: MaximizeParams, ctx: ToolContext) -> ToolResult:
        hwnd = win_state.resolve_window(args)
        if hwnd is None:
            return ToolResult(ok=False,
                              error="no window matches — call windows.list_windows")
        center = win_state.overlay_target(hwnd)
        if center:
            show_intent(ctx, *center)  # overlay first (09 T1.9)
        try:
            ok = await asyncio.to_thread(win_state.maximize, hwnd)
        except Exception as exc:  # noqa: BLE001 — errors are data (03 §10)
            return ToolResult(ok=False, error=f"{type(exc).__name__}: {exc}")
        if ctx.log:
            ctx.log.info(f"windows.maximize hwnd={hwnd} ok={ok}")
        return ToolResult(ok=True, data={"hwnd": hwnd, "maximized": ok})


TOOL = Maximize()
