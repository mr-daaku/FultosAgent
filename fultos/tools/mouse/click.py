"""mouse.click — click at a point (01 FR-1, 03 §6 driver chain)."""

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


class ClickParams(BaseModel):
    x: int = Field(..., ge=-20000, le=40000, description="Target X (physical px)")
    y: int = Field(..., ge=-20000, le=40000, description="Target Y (physical px)")
    button: str = Field("left", pattern="^(left|right|middle)$",
                        description="Which button")
    clicks: int = Field(1, ge=1, le=2, description="1 = single, 2 = double")


class Click(Tool[ClickParams]):
    name = "mouse.click"
    description = (
        "Click at (x, y) with the chosen button (default left, 1 click). "
        "Screenshots are in physical pixels — click what you can see (06 §2)."
    )
    risk = Risk.MEDIUM
    Params = ClickParams
    timeout_s = 15

    async def run(self, args: ClickParams, ctx: ToolContext) -> ToolResult:
        await point_before_click(ctx, args.x, args.y)
        try:
            via = await asyncio.to_thread(
                selector.perform, "click", mode=input_mode(ctx),
                pause=pause_for_owner(ctx), x=args.x, y=args.y,
                button=args.button, clicks=args.clicks,
            )
        except Exception as exc:  # noqa: BLE001 — errors are data (03 §10)
            return ToolResult(ok=False, error=str(exc))
        click_feedback(ctx, args.x, args.y, args.button)
        if ctx.log:
            ctx.log.info(f"mouse.click ({args.x},{args.y}) "
                         f"{args.button}x{args.clicks} via {via}")
        return ToolResult(ok=True, data={"x": args.x, "y": args.y,
                                         "button": args.button,
                                         "clicks": args.clicks, "via": via})


TOOL = Click()
