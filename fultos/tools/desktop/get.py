"""Read an accessible element from a current snapshot ref."""

from pydantic import BaseModel, Field

from fultos.tools.base import Risk, Tool, ToolContext, ToolResult
from fultos.tools.desktop._common import invoke


class GetParams(BaseModel):
    ref: str = Field(min_length=1, max_length=128, description="Ref from desktop.snapshot or find")


class Get(Tool[GetParams]):
    name = "desktop.get"
    description = "Read an element's accessibility details using a current ref."
    risk = Risk.SAFE
    Params = GetParams
    timeout_s = 20

    async def run(self, args: GetParams, ctx: ToolContext) -> ToolResult:
        return await invoke(ctx, ("get", args.ref), ref=args.ref)


TOOL = Get()
