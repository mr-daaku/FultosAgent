"""meta.wait — sleep between steps (watch downloads, let apps settle; 06 §2)."""

from __future__ import annotations

import asyncio

from pydantic import BaseModel, Field

from fultos.tools.base import Risk, Tool, ToolContext, ToolResult

MAX_WAIT_S = 300  # 5 min cap: longer waits belong in meta.ask_user / schedules


class WaitParams(BaseModel):
    seconds: float = Field(..., gt=0, description="How long to wait (max 300)")


class Wait(Tool[WaitParams]):
    name = "meta.wait"
    description = "Pause for N seconds (max 300) — e.g. wait for a download or app to settle."
    risk = Risk.LOW
    Params = WaitParams
    timeout_s = MAX_WAIT_S + 5

    async def run(self, args: WaitParams, ctx: ToolContext) -> ToolResult:
        seconds = min(args.seconds, MAX_WAIT_S)
        await asyncio.sleep(seconds)
        if ctx.log:
            ctx.log.debug(f"waited {seconds}s")
        return ToolResult(ok=True, data={"waited_s": seconds, "capped": seconds < args.seconds})


TOOL = Wait()
