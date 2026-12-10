"""Apply a named UI Automation pattern to a current agent-desktop ref."""

from typing import Literal

from pydantic import Field

from fultos.tools.base import Risk, Tool, ToolContext, ToolResult
from fultos.tools.desktop._actions import RefParams, deliver


class ActParams(RefParams):
    action: Literal["toggle", "check", "uncheck", "expand", "collapse", "select",
                    "scroll", "scroll-to"]
    headed: bool = Field(False, strict=True)
    direction: Literal["up", "down", "left", "right"] = "down"
    amount: int = Field(3, ge=1, le=20)


class Act(Tool[ActParams]):
    name = "desktop.act"
    description = "Use a current ref to toggle, select, expand, collapse or scroll an element."
    Params = ActParams
    risk = Risk.MEDIUM
    timeout_s = 12

    async def run(self, args: ActParams, ctx: ToolContext) -> ToolResult:
        argv = (args.action, args.ref)
        if args.action == "scroll":
            argv += (f"--direction={args.direction}", f"--amount={args.amount}")
        return await deliver(ctx, args, argv, headed=args.headed)


TOOL = Act()
