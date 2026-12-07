"""Find elements by accessibility role or name."""

from pydantic import BaseModel, Field

from fultos.tools.base import Risk, Tool, ToolContext, ToolResult
from fultos.tools.desktop._common import invoke, options


class FindParams(BaseModel):
    app: str | None = Field(default=None, min_length=1, max_length=260)
    name: str | None = Field(default=None, min_length=1, max_length=260)
    role: str | None = Field(default=None, min_length=1, max_length=80)
    text: str | None = Field(default=None, min_length=1, max_length=260)
    window_id: str | int | None = Field(default=None, description="Window ID, e.g. w-1234")


class Find(Tool[FindParams]):
    name = "desktop.find"
    description = "Find accessible UI elements by role, name, or text. Returns matching refs."
    risk = Risk.SAFE
    Params = FindParams
    timeout_s = 20

    async def run(self, args: FindParams, ctx: ToolContext) -> ToolResult:
        if not any((args.name, args.role, args.text)):
            return ToolResult(ok=False, error="Give a role, name, or text to find.")
        return await invoke(ctx, ("find", *options(**args.model_dump())))


TOOL = Find()
