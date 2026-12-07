"""Read the current interactive accessibility tree."""

from pydantic import BaseModel, Field

from fultos.tools.base import Risk, Tool, ToolContext, ToolResult
from fultos.tools.desktop._common import invoke, options


class SnapshotParams(BaseModel):
    app: str = Field(min_length=1, max_length=260, description="App name or process")
    skeleton: bool = False
    compact: bool = True
    root: str | None = Field(default=None, max_length=128)
    window_id: str | int | None = Field(default=None, description="Window ID, e.g. w-1234")


class Snapshot(Tool[SnapshotParams]):
    name = "desktop.snapshot"
    description = "Read interactive UI rows with refs. Use skeleton first for a dense window."
    risk = Risk.SAFE
    Params = SnapshotParams
    timeout_s = 20

    async def run(self, args: SnapshotParams, ctx: ToolContext) -> ToolResult:
        argv = ("snapshot", "-i", *options(app=args.app, root=args.root, window_id=args.window_id))
        if args.skeleton:
            argv += ("--skeleton",)
        if args.compact:
            argv += ("--compact",)
        return await invoke(ctx, argv, ref=args.root)


TOOL = Snapshot()
