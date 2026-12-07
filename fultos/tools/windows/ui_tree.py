"""windows.ui_tree — inspect a window's UI Automation tree (06 §2 look-first).

Read-only (SAFE): returns depth-limited rows so the LLM can pick a control
by automation id/name before ui_click targets it — no blind clicking.
"""

from __future__ import annotations

import asyncio
from typing import Any

from pydantic import BaseModel, Field

from fultos.drivers.windows import uia_walk, win_state
from fultos.tools.base import Risk, Tool, ToolContext, ToolResult, show_intent


class UiTreeParams(BaseModel):
    hwnd: int | None = Field(None, description="Window handle from list_windows")
    title_contains: str | None = Field(None, description="Or: title substring")
    depth: int = Field(3, ge=1, le=8, description="Tree depth to walk")
    limit: int = Field(100, ge=1, le=500, description="Max rows returned")


class UiTree(Tool[UiTreeParams]):
    name = "windows.ui_tree"
    description = (
        "List a window's UI elements as [{depth, name, automation_id, "
        "control_type, rect, enabled}]. Use before ui_click to find the exact "
        "control — never guess coordinates for buttons (06 §2)."
    )
    risk = Risk.SAFE
    Params = UiTreeParams
    timeout_s = 20

    async def run(self, args: UiTreeParams, ctx: ToolContext) -> ToolResult:
        hwnd = win_state.resolve_window(args)
        if hwnd is None:
            return ToolResult(ok=False,
                              error="no window matches — call windows.list_windows")
        center = win_state.overlay_target(hwnd)
        if center:
            show_intent(ctx, *center)  # overlay first (09 T1.9)
        try:
            rows: list[dict[str, Any]] = await asyncio.to_thread(
                uia_walk.walk, hwnd, depth=args.depth, limit=args.limit,
            )
        except Exception as exc:  # noqa: BLE001 — errors are data (03 §10)
            return ToolResult(ok=False, error=str(exc))
        if ctx.log:
            ctx.log.debug(f"windows.ui_tree hwnd={hwnd} rows={len(rows)}")
        return ToolResult(ok=True, data={"hwnd": hwnd, "count": len(rows),
                                         "elements": rows,
                                         "truncated": len(rows) >= args.limit})


TOOL = UiTree()
