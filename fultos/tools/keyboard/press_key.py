"""keyboard.press_key — tap one key (enter, esc, tab, f5, …) (01 FR-1)."""

from __future__ import annotations

import asyncio

from pydantic import BaseModel, Field

from fultos.drivers.input import selector
from fultos.tools.base import (
    Risk,
    Tool,
    ToolContext,
    ToolResult,
    input_mode,
    pause_for_owner,
    show_intent,
)


class PressKeyParams(BaseModel):
    key: str = Field(..., min_length=1, max_length=32,
                     description="Key name: enter, esc, tab, space, f5, down…")


class PressKey(Tool[PressKeyParams]):
    name = "keyboard.press_key"
    description = (
        "Tap a single key (e.g. enter to confirm, esc to close a dialog). "
        "The driver rejects unknown key names with an error listing the map."
    )
    risk = Risk.MEDIUM
    Params = PressKeyParams
    timeout_s = 10

    async def run(self, args: PressKeyParams, ctx: ToolContext) -> ToolResult:
        show_intent(ctx)  # surface the overlay before acting (09 T1.9)
        key = args.key.strip().lower()
        try:
            via = await asyncio.to_thread(
                selector.perform, "press_key", mode=input_mode(ctx),
                pause=pause_for_owner(ctx), key=key,
            )
        except Exception as exc:  # noqa: BLE001 — errors are data (03 §10)
            return ToolResult(ok=False, error=str(exc))
        if ctx.log:
            ctx.log.info(f"keyboard.press_key {key} via {via}")
        return ToolResult(ok=True, data={"key": key, "via": via})


TOOL = PressKey()
