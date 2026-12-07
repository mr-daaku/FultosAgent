"""windows.close_window — ask a window to close gracefully (PRD FR-4).

Posts WM_CLOSE: the app may show an unsaved-work dialog, which is exactly
what we want over a kill (11 §3 treats losing unsaved work as HIGH — the
agent can then answer the dialog with press_key/click).
"""

from __future__ import annotations

import asyncio

from pydantic import BaseModel, Field

from fultos.drivers.windows import win_state
from fultos.tools.base import Risk, Tool, ToolContext, ToolResult, show_intent


class CloseWindowParams(BaseModel):
    hwnd: int | None = Field(None, description="Window handle from list_windows")
    title_contains: str | None = Field(None, description="Or: title substring")


class CloseWindow(Tool[CloseWindowParams]):
    name = "windows.close_window"
    description = (
        "Close ONE window (hwnd or title substring). Sends a polite WM_CLOSE — "
        "the app may ask about unsaved work; answer it, don't kill the process."
    )
    risk = Risk.MEDIUM
    Params = CloseWindowParams
    timeout_s = 15

    async def run(self, args: CloseWindowParams, ctx: ToolContext) -> ToolResult:
        hwnd = win_state.resolve_window(args)
        if hwnd is None:
            return ToolResult(ok=False,
                              error="no window matches — call windows.list_windows")
        center = win_state.overlay_target(hwnd)
        if center:
            show_intent(ctx, *center)  # overlay first (09 T1.9)
        title = await asyncio.to_thread(_safe_title, hwnd)
        try:
            ok = await asyncio.to_thread(win_state.close_window, hwnd)
        except Exception as exc:  # noqa: BLE001 — errors are data (03 §10)
            return ToolResult(ok=False, error=f"{type(exc).__name__}: {exc}")
        if ctx.log:
            ctx.log.info(f"windows.close_window hwnd={hwnd} ok={ok} title={title!r}")
        return ToolResult(ok=True, data={"hwnd": hwnd, "closed": ok, "title": title})


def _safe_title(hwnd: int) -> str:
    from fultos.drivers.windows import win_api

    try:
        return win_api.window_title(hwnd)
    except Exception:  # noqa: BLE001 — title is informational only
        return ""


TOOL = CloseWindow()
