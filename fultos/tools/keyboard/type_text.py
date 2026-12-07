"""keyboard.type_text — type a string into the focused element (01 FR-1).

The driver owns the method: SendInput sends Unicode per char (newline → Enter),
PostMessage posts WM_CHAR. Long/paste-heavy typing is a future optimization
noted in 15 §65 — not needed for correctness.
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


class TypeTextParams(BaseModel):
    text: str = Field(..., min_length=1, max_length=5000,
                      description="Text to type (focus must be in a field)")


class TypeText(Tool[TypeTextParams]):
    name = "keyboard.type_text"
    description = (
        "Type `text` into whatever has focus. Focus the right field first "
        "(windows.focus_window + mouse.click) — never type blind (06 §2)."
    )
    risk = Risk.MEDIUM
    Params = TypeTextParams
    timeout_s = 30

    async def run(self, args: TypeTextParams, ctx: ToolContext) -> ToolResult:
        show_intent(ctx)  # surface the overlay before acting (09 T1.9)
        try:
            via = await asyncio.to_thread(
                selector.perform, "type_text", mode=input_mode(ctx),
                pause=pause_for_owner(ctx), text=args.text,
            )
        except Exception as exc:  # noqa: BLE001 — errors are data (03 §10)
            return ToolResult(ok=False, error=str(exc))
        if ctx.log:
            ctx.log.info(f"keyboard.type_text {len(args.text)} chars via {via}")
        return ToolResult(ok=True, data={"chars": len(args.text), "via": via})


TOOL = TypeText()
