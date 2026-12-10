"""Invoke the press action for a current agent-desktop ref."""

from pydantic import Field

from fultos.tools.base import Risk, Tool, ToolContext, ToolResult
from fultos.tools.desktop._actions import RefParams, deliver


class ClickParams(RefParams):
    headed: bool = Field(False, strict=True)


class Click(Tool[ClickParams]):
    name = "desktop.click"
    description = "Press a current accessibility ref and inspect the resulting UI."
    Params = ClickParams
    risk = Risk.MEDIUM
    timeout_s = 12

    async def run(self, args: ClickParams, ctx: ToolContext) -> ToolResult:
        return await deliver(ctx, args, ("click", args.ref), headed=args.headed)


TOOL = Click()
