"""mouse.right_click — context-menu click at a point (01 FR-1, 03 §6)."""

from __future__ import annotations

import asyncio

from pydantic import BaseModel, Field

from fultos.drivers.input import selector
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


class RightClickParams(BaseModel):
    x: int = Field(..., ge=-20000, le=40000, description="Target X (physical px)")
    y: int = Field(..., ge=-20000, le=40000, description="Target Y (physical px)")


class RightClick(Tool[RightClickParams]):
    name = "mouse.right_click"
    description = (
        "Right-click at (x, y) to open a context menu. Close it afterwards "
        "with mouse.click elsewhere or press_key esc."
    )
    risk = Risk.MEDIUM
    Params = RightClickParams
    timeout_s = 15

    async def run(self, args: RightClickParams, ctx: ToolContext) -> ToolResult:
        await point_before_click(ctx, args.x, args.y)
        try:
            via = await asyncio.to_thread(
                selector.perform, "click", mode=input_mode(ctx),
                pause=pause_for_owner(ctx), x=args.x, y=args.y,
                button="right", clicks=1,
            )
        except Exception as exc:  # noqa: BLE001 — errors are data (03 §10)
            return ToolResult(ok=False, error=str(exc))
        click_feedback(ctx, args.x, args.y, "right")
        if ctx.log:
            ctx.log.info(f"mouse.right_click ({args.x},{args.y}) via {via}")
        return ToolResult(ok=True, data={"x": args.x, "y": args.y, "via": via})


TOOL = RightClick()
