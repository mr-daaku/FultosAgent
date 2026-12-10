"""Use a blank Notepad editor for an explicit text-entry request."""

import asyncio

from pydantic import BaseModel, Field

from fultos.drivers.windows import notepad_editor
from fultos.tools.base import Risk, Tool, ToolContext, ToolResult, input_mode, pause_for_owner


class NotepadWriteParams(BaseModel):
    text: str = Field(min_length=1, max_length=2000)


class NotepadWrite(Tool[NotepadWriteParams]):
    name = "windows.notepad_write"
    description = "Write explicit text in a blank Notepad document and verify the editor content."
    risk = Risk.MEDIUM
    Params = NotepadWriteParams
    timeout_s = 13

    async def run(self, args: NotepadWriteParams, ctx: ToolContext) -> ToolResult:
        if ctx.cursor:
            ctx.cursor.state("typing")
        try:
            hwnd, title = await asyncio.to_thread(
                notepad_editor.write, args.text, input_mode(ctx), pause_for_owner(ctx),
            )
        except Exception as exc:  # noqa: BLE001 — native failure is a tool observation
            return ToolResult(ok=False, error=str(exc))
        return ToolResult(ok=True, data={"hwnd": hwnd, "window": title, "text_verified": True})


TOOL = NotepadWrite()
