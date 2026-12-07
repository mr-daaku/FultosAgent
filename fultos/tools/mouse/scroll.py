"""mouse.scroll — wheel-scroll at a point (01 FR-1, 03 §6).

Negative = scroll up (content moves down), positive = scroll down.
Drivers translate this to Windows wheel deltas and clamp to ±10 notches.
"""

from __future__ import annotations

import asyncio

from pydantic import BaseModel, Field

from fultos.drivers.input import selector
from fultos.tools.base import (
    Risk,
    Tool,
    ToolContext,
    ToolResult,
    input_mode,
    pause_for_owner,
    point_before_click,
)


class ScrollParams(BaseModel):
    x: int = Field(..., ge=-20000, le=40000, description="Where to scroll (X)")
    y: int = Field(..., ge=-20000, le=40000, description="Where to scroll (Y)")
    amount: int = Field(..., ge=-50, le=50,
                        description="Notches: +down, -up (max ±10/action)")


class Scroll(Tool[ScrollParams]):
    name = "mouse.scroll"
    description = (
        "Scroll the wheel at (x, y): amount > 0 scrolls down, < 0 scrolls up. "
        "Use a point inside the content area you want to scroll."
    )
    risk = Risk.LOW
    Params = ScrollParams
    timeout_s = 10

    async def run(self, args: ScrollParams, ctx: ToolContext) -> ToolResult:
        await point_before_click(ctx, args.x, args.y)
        try:
            via = await asyncio.to_thread(
                selector.perform, "scroll", mode=input_mode(ctx),
                pause=pause_for_owner(ctx), x=args.x, y=args.y,
                amount=args.amount,
            )
        except Exception as exc:  # noqa: BLE001 — errors are data (03 §10)
            return ToolResult(ok=False, error=str(exc))
        if ctx.log:
            ctx.log.info(f"mouse.scroll ({args.x},{args.y}) {args.amount:+d} via {via}")
        return ToolResult(ok=True, data={"x": args.x, "y": args.y,
                                         "amount": args.amount, "via": via})


TOOL = Scroll()
