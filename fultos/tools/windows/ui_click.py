"""windows.ui_click — click a control found in the UI tree (06 §2, 09 T1.9).

Resolves the element by automation id (preferred) or exact name, glides the
overlay to its center, then runs the normal click through the driver chain
(uia Invoke → postmsg → sendinput) — same path as mouse.click.
"""

from __future__ import annotations

import asyncio
from typing import Any

from pydantic import BaseModel, Field

from fultos.drivers.input import selector
from fultos.drivers.windows import uia_walk, win_state
from fultos.tools.base import (
    Risk,
    Tool,
    ToolContext,
    ToolResult,
    click_feedback,
    input_mode,
    pause_for_owner,
    point_before_click,
)


class UiClickParams(BaseModel):
    automation_id: str | None = Field(
        None, description="AutomationId from ui_tree (preferred — stable)")
    name: str | None = Field(None, description="Exact element name (fallback)")
    hwnd: int | None = Field(None, description="Window handle from list_windows")
    title_contains: str | None = Field(None, description="Or: title substring")


class UiClick(Tool[UiClickParams]):
    name = "windows.ui_click"
    description = (
        "Click the control identified by automation_id (or exact name) inside "
        "a window. Run windows.ui_tree first to get the id — coordinates are "
        "last resort. Falls back to a real click at the element's center."
    )
    risk = Risk.MEDIUM
    Params = UiClickParams
    timeout_s = 20

    async def run(self, args: UiClickParams, ctx: ToolContext) -> ToolResult:
        if not args.automation_id and not args.name:
            return ToolResult(ok=False,
                              error="need automation_id or name — "
                                    "windows.ui_tree first (06 §2)")
        hwnd = win_state.resolve_window(args)
        if hwnd is None:
            return ToolResult(ok=False,
                              error="no window matches — call windows.list_windows")
        try:
            element = await asyncio.to_thread(
                uia_walk.find, hwnd,
                automation_id=args.automation_id, name=args.name,
            )
        except Exception as exc:  # noqa: BLE001 — errors are data (03 §10)
            return ToolResult(ok=False, error=str(exc))
        if element is None:
            return ToolResult(ok=False, error="element not found in window tree "
                                              "— windows.ui_tree to refresh")
        x, y = uia_walk.center(element)
        await point_before_click(ctx, x, y)
        try:
            via = await asyncio.to_thread(
                selector.perform, "click", mode=input_mode(ctx),
                pause=pause_for_owner(ctx), x=x, y=y, button="left", clicks=1,
            )
        except Exception as exc:  # noqa: BLE001 — errors are data (03 §10)
            return ToolResult(ok=False, error=str(exc))
        click_feedback(ctx, x, y)
        if ctx.log:
            ctx.log.info(f"windows.ui_click id={args.automation_id!r} "
                         f"name={args.name!r} at ({x},{y}) via {via}")
        data: dict[str, Any] = {"x": x, "y": y, "via": via,
                                "name": getattr(element, "name", "")}
        return ToolResult(ok=True, data=data)


TOOL = UiClick()
