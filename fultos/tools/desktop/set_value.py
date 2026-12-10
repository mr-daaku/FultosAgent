"""Set a current accessibility value with text on stdin."""

from pydantic import Field

from fultos.tools.base import Risk, Tool, ToolContext, ToolResult
from fultos.tools.desktop._actions import RefParams, deliver


class SetValueParams(RefParams):
    text: str = Field(max_length=16_384, description="Text to enter")


class SetValue(Tool[SetValueParams]):
    name = "desktop.set_value"
    description = "Set an editable control's value using a current ref."
    Params = SetValueParams
    risk = Risk.MEDIUM
    timeout_s = 12

    async def run(self, args: SetValueParams, ctx: ToolContext) -> ToolResult:
        return await deliver(ctx, args, ("set-value", args.ref, "--stdin"), text=args.text)


TOOL = SetValue()
