"""Let the executor report the current step's progress through the gate."""

from typing import Literal

from pydantic import BaseModel, Field

from fultos.tools.base import Risk, Tool, ToolContext, ToolResult


class PlanUpdateParams(BaseModel):
    step_id: int = Field(gt=0)
    status: Literal["pending", "doing", "done", "failed", "skipped"]
    note: str = Field(default="", max_length=600)


class PlanUpdate(Tool[PlanUpdateParams]):
    name = "meta.plan_update"
    description = "Update the current plan step with a short note about what was checked."
    risk = Risk.SAFE
    Params = PlanUpdateParams

    async def run(self, args: PlanUpdateParams, ctx: ToolContext) -> ToolResult:
        update = ctx.extra.get("update_plan")
        if update is None:
            return ToolResult(ok=False, error="No active plan.")
        try:
            return update(args.step_id, args.status, args.note)
        except Exception as exc:  # noqa: BLE001 — report failure as data
            return ToolResult(ok=False, error=f"Could not update plan: {type(exc).__name__}")


TOOL = PlanUpdate()
