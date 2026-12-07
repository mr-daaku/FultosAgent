"""Wait for an accessibility predicate with a bounded timeout."""

from pydantic import BaseModel, Field

from fultos.tools.base import Risk, Tool, ToolContext, ToolResult
from fultos.tools.desktop._common import invoke, options


class WaitParams(BaseModel):
    app: str | None = Field(default=None, min_length=1, max_length=260)
    ref: str | None = Field(default=None, min_length=1, max_length=128)
    text: str | None = Field(default=None, min_length=1, max_length=260)
    window: str | None = Field(default=None, min_length=1, max_length=260)
    timeout_s: int = Field(default=5, gt=0, le=15)


class Wait(Tool[WaitParams]):
    name = "desktop.wait"
    description = "Wait for a current ref, text, or a named window. At most 15 seconds."
    risk = Risk.SAFE
    Params = WaitParams
    timeout_s = 20

    async def run(self, args: WaitParams, ctx: ToolContext) -> ToolResult:
        if not any((args.ref, args.text, args.window)):
            return ToolResult(ok=False, error="Give a ref, text, or window to wait for.")
        flags = options(app=args.app, element=args.ref, text=args.text, window=args.window,
                        timeout=args.timeout_s * 1000)
        return await invoke(ctx, ("wait", *flags), ref=args.ref, timeout=args.timeout_s + 2)


TOOL = Wait()
