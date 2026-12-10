"""Use current desktop refs to scope and show optional CLI actions."""

from __future__ import annotations

from pydantic import BaseModel, Field

from fultos.drivers.screen import monitors
from fultos.drivers.ui.matching import sensitive
from fultos.tools.base import ToolContext, ToolResult, click_feedback, point_before_click
from fultos.tools.desktop._common import invoke, refs_for, unknown_ref


class RefParams(BaseModel):
    ref: str = Field(min_length=1, max_length=128, description="Ref from the current snapshot")
    confirmed_sensitive: bool = Field(
        False, strict=True, description="Request approval for a sensitive control",
    )


async def deliver(
    ctx: ToolContext, args: RefParams, argv: tuple[str, ...], *, headed: bool = False,
    text: str | None = None,
) -> ToolResult:
    config = getattr(ctx.drivers, "config", None)
    if headed and not getattr(config, "allow_headed", False):
        return ToolResult(ok=False, error="Headed desktop actions are disabled.")
    refs = refs_for(ctx)
    if not refs.valid(args.ref) or args.ref not in refs.details:
        return unknown_ref()
    row = refs.details[args.ref]
    if any(sensitive(str(row.get(key, ""))) for key in ("role", "name")):
        if not args.confirmed_sensitive:
            return ToolResult(ok=False, error="This control requires separate owner approval.")
    bounds = row.get("bounds")
    point = None
    if isinstance(bounds, dict) and 0 < bounds["width"] < 16384 and 0 < bounds["height"] < 16384:
        x = bounds["x"] + bounds["width"] // 2
        y = bounds["y"] + bounds["height"] // 2
        if monitors.is_on_screen(x, y):
            point = x, y
            await point_before_click(ctx, x, y, str(row.get("name", ""))[:80])
    interrupt = ctx.extra.get("interrupt")
    if interrupt and interrupt.is_set():
        return ToolResult(ok=False, error="Task stopped before input.")
    flags = ("--headed",) if headed else ()
    result = await invoke(ctx, (*argv, *flags), ref=args.ref, stdin=text)
    if result.ok and point:
        click_feedback(ctx, *point)
    return result
