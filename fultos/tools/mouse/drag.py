"""mouse.drag — press-drag from one point to another (01 FR-1, 03 §6)."""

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
    show_intent,
)


class DragParams(BaseModel):
    x1: int = Field(..., ge=-20000, le=40000, description="Start X (physical px)")
    y1: int = Field(..., ge=-20000, le=40000, description="Start Y (physical px)")
    x2: int = Field(..., ge=-20000, le=40000, description="End X (physical px)")
    y2: int = Field(..., ge=-20000, le=40000, description="End Y (physical px)")


class Drag(Tool[DragParams]):
    name = "mouse.drag"
    description = (
        "Left-press at (x1, y1), drag to (x2, y2), release. The overlay cursor "
        "shows the path. For sliders, selections, or moving a window."
    )
    risk = Risk.MEDIUM
    Params = DragParams
    timeout_s = 20

    async def run(self, args: DragParams, ctx: ToolContext) -> ToolResult:
        show_intent(ctx, args.x1, args.y1)  # overlay first (09 T1.9)
        try:
            via = await asyncio.to_thread(
                selector.perform, "drag", mode=input_mode(ctx),
                pause=pause_for_owner(ctx),
                x0=args.x1, y0=args.y1, x1=args.x2, y1=args.y2,
            )
        except Exception as exc:  # noqa: BLE001 — errors are data (03 §10)
            return ToolResult(ok=False, error=str(exc))
        if ctx.log:
            ctx.log.info(
                f"mouse.drag ({args.x1},{args.y1})→({args.x2},{args.y2}) via {via}"
            )
        return ToolResult(ok=True, data={"from": [args.x1, args.y1],
                                         "to": [args.x2, args.y2], "via": via})


TOOL = Drag()
