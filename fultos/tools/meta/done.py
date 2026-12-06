"""meta.done — end the current task with a short summary (06 §2: always end here)."""

from __future__ import annotations

from pydantic import BaseModel, Field

from fultos.tools.base import Risk, Tool, ToolContext, ToolResult


class DoneParams(BaseModel):
    summary: str = Field(
        ..., max_length=500, description="What happened, <= 2 sentences (06 §2)"
    )
    success: bool = Field(True, description="False when the task failed/aborted")


class Done(Tool[DoneParams]):
    name = "meta.done"
    description = (
        "End the task now. Call exactly once, last, with a <= 2 sentence summary. "
        "The loop stops on this tool."
    )
    risk = Risk.SAFE
    Params = DoneParams
    timeout_s = 5

    async def run(self, args: DoneParams, ctx: ToolContext) -> ToolResult:
        summary = args.summary.strip()
        if not summary:
            return ToolResult(ok=False, error="summary must not be empty")
        if ctx.log:
            ctx.log.info(f"task finished success={args.success}: {summary}")
        # `finished: True` is the brain-loop stop signal (06 §2, wired in T1.5)
        return ToolResult(
            ok=True,
            data={"finished": True, "success": args.success, "summary": summary},
        )


TOOL = Done()
