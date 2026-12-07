"""mouse.move — glide the (overlay) cursor to a point (01 FR-1, 03 §6).

In `auto` mode the system cursor itself does not move: UIA has no move, so
PostMessage(WM_MOUSEMOVE) triggers hovers. `input.mode: real` moves the real
cursor via SendInput (owner-active pause applies).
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
    show_intent,
)


class MoveParams(BaseModel):
    x: int = Field(..., ge=-20000, le=40000, description="Target X (physical px)")
    y: int = Field(..., ge=-20000, le=40000, description="Target Y (physical px)")


class Move(Tool[MoveParams]):
    name = "mouse.move"
    description = (
        "Move the agent cursor to (x, y) without clicking — glides the overlay "
        "there and posts a hover. Use before click/drag when the target must "
        "see the cursor arrive."
    )
    risk = Risk.LOW
    Params = MoveParams
    timeout_s = 10

    async def run(self, args: MoveParams, ctx: ToolContext) -> ToolResult:
        show_intent(ctx, args.x, args.y)  # overlay first (09 T1.9)
        try:
            via = await asyncio.to_thread(
                selector.perform, "move", mode=input_mode(ctx),
                pause=pause_for_owner(ctx), x=args.x, y=args.y,
            )
        except Exception as exc:  # noqa: BLE001 — errors are data (03 §10)
            return ToolResult(ok=False, error=str(exc))
        if ctx.log:
            ctx.log.debug(f"mouse.move ({args.x},{args.y}) via {via}")
        return ToolResult(ok=True, data={"x": args.x, "y": args.y, "via": via})


TOOL = Move()
