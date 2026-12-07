"""Request a revised plan for the unfinished work."""

from pydantic import BaseModel, Field

from fultos.tools.base import Risk, Tool, ToolContext, ToolResult


class ReplanParams(BaseModel):
    reason: str = Field(min_length=1, max_length=600)


class Replan(Tool[ReplanParams]):
    name = "meta.replan"
    description = "Request a new plan for unfinished steps when the current approach is blocked."
    risk = Risk.SAFE
    Params = ReplanParams

    async def run(self, args: ReplanParams, ctx: ToolContext) -> ToolResult:
        revise = ctx.extra.get("revise_plan")
        if revise is None:
            return ToolResult(ok=False, error="No active plan to revise.")
        try:
            return await revise(args.reason)
        except Exception as exc:  # noqa: BLE001 — report failure as data
            return ToolResult(ok=False, error=f"Could not revise plan: {type(exc).__name__}")


TOOL = Replan()
