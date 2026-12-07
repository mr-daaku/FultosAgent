"""keyboard.hotkey — hold a chord, e.g. ctrl+s / alt+tab (01 FR-1).

Keys are pressed in order and released in reverse; `perform` passes them
positionally (`hotkey(*keys)`), which is why selector.perform takes `args`.
"""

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


class HotkeyParams(BaseModel):
    keys: list[str] = Field(..., min_length=2, max_length=4,
                            description='Ordered chord, e.g. ["ctrl", "s"]')


class Hotkey(Tool[HotkeyParams]):
    name = "keyboard.hotkey"
    description = (
        "Press a key combination in order: ctrl+s, alt+tab, ctrl+shift+esc. "
        "First key is the modifier held down."
    )
    risk = Risk.MEDIUM
    Params = HotkeyParams
    timeout_s = 10

    async def run(self, args: HotkeyParams, ctx: ToolContext) -> ToolResult:
        show_intent(ctx)  # surface the overlay before acting (09 T1.9)
        keys = [k.strip().lower() for k in args.keys]
        try:
            via = await asyncio.to_thread(
                selector.perform, "hotkey", mode=input_mode(ctx),
                pause=pause_for_owner(ctx), args=tuple(keys),
            )
        except Exception as exc:  # noqa: BLE001 — errors are data (03 §10)
            return ToolResult(ok=False, error=str(exc))
        if ctx.log:
            ctx.log.info(f"keyboard.hotkey {'+'.join(keys)} via {via}")
        return ToolResult(ok=True, data={"keys": keys, "via": via})


TOOL = Hotkey()
