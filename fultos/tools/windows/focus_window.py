"""windows.focus_window — bring a window to the foreground (PRD FR-4).

Glides the overlay to the window's center first so the owner SEES what got
focused (02 §2), then activates it (Alt-key trick for background processes).
"""

from __future__ import annotations

import asyncio

from pydantic import BaseModel, Field

from fultos.drivers.windows import win_api, win_state
from fultos.tools.base import Risk, Tool, ToolContext, ToolResult, show_intent


class FocusWindowParams(BaseModel):
    hwnd: int | None = Field(None, description="Window handle from list_windows")
    title_contains: str | None = Field(None, description="Or: title substring")


class FocusWindow(Tool[FocusWindowParams]):
    name = "windows.focus_window"
    description = (
        "Bring a window to the foreground (hwnd or title substring). Call "
        "list_windows first — never target a window from memory (06 §2)."
    )
    risk = Risk.LOW
    Params = FocusWindowParams
    timeout_s = 10

    async def run(self, args: FocusWindowParams, ctx: ToolContext) -> ToolResult:
        hwnd = win_state.resolve_window(args)
        if hwnd is None:
            return ToolResult(ok=False,
                              error="no window matches — call windows.list_windows")
        center = win_state.overlay_target(hwnd)
        if center:
            show_intent(ctx, *center)  # overlay first (09 T1.9)
        try:
            ok = await asyncio.to_thread(win_api.activate_window, hwnd)
        except Exception as exc:  # noqa: BLE001 — errors are data (03 §10)
            return ToolResult(ok=False, error=f"{type(exc).__name__}: {exc}")
        if not ok:
            return ToolResult(ok=False, error=f"could not focus hwnd={hwnd}")
        if ctx.log:
            ctx.log.info(f"windows.focus_window hwnd={hwnd} via overlay+Alt trick")
        return ToolResult(ok=True, data={"hwnd": hwnd,
                                         "title": win_api.window_title(hwnd)})


TOOL = FocusWindow()
