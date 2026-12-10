"""Create an explicitly requested text document and read its exact content back."""

from __future__ import annotations

import asyncio
from pathlib import Path

from pydantic import BaseModel, Field

from fultos.tools.base import Risk, Tool, ToolContext, ToolResult


class SaveNoteParams(BaseModel):
    path: str = Field(min_length=1, max_length=500)
    text: str = Field(min_length=1, max_length=2000)


def _save(path: Path, text: str) -> bool:
    if not path.is_absolute() or path.suffix.casefold() != ".txt":
        raise ValueError("Choose an absolute path for a .txt file.")
    with path.open("x", encoding="utf-8", newline="") as output:
        output.write(text)
    return path.read_bytes() == text.encode("utf-8")


class SaveNote(Tool[SaveNoteParams]):
    name = "windows.save_note"
    description = "Save the requested text into a new .txt document. Preserves existing files."
    risk = Risk.HIGH
    Params = SaveNoteParams
    timeout_s = 5

    async def run(self, args: SaveNoteParams, ctx: ToolContext) -> ToolResult:
        try:
            if await asyncio.to_thread(_save, Path(args.path), args.text):
                if ctx.log:
                    ctx.log.info("New text document created and read back")
                return ToolResult(ok=True, data={"verified": "New text file read back exactly."})
        except FileExistsError:
            return ToolResult(ok=False, data={"clarify": True},
                              error="That file already exists. Which new file name should I use?")
        except (OSError, ValueError) as exc:
            return ToolResult(ok=False, error=f"Could not save text: {type(exc).__name__}.")
        return ToolResult(ok=False, error="The saved text could not be verified.")


TOOL = SaveNote()
