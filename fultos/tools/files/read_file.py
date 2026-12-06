"""files.read_file — read a text file with truncation (SAFE, 11 §3).

Deny-listed paths (.env, .ssh, wallets…) are blocked by the gate before this
runs (11 §4 step 3) — the tool itself only does mechanical reading.
"""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field

from fultos.tools.base import Risk, Tool, ToolContext, ToolResult

DEFAULT_MAX_BYTES = 64_000  # ~16k tokens: enough context, never a blob (10 §2)


def _read(path: Path, max_bytes: int) -> dict[str, Any]:
    raw = path.read_bytes()
    total = len(raw)
    chunk = raw[:max_bytes]
    if b"\x00" in chunk[:8000]:
        raise ValueError(f"binary file ({total} bytes) — use OCR/screen tools instead")
    text = chunk.decode("utf-8", errors="replace")
    return {
        "path": str(path),
        "text": text,
        "bytes_read": len(chunk),
        "total_bytes": total,
        "truncated": total > len(chunk),
        "lines": text.count("\n") + (1 if text else 0),
    }


class ReadFileParams(BaseModel):
    path: str = Field(..., description="File to read (absolute or ~ expanded)")
    max_bytes: int = Field(
        DEFAULT_MAX_BYTES, ge=1, le=1_000_000, description="Max bytes returned"
    )


class ReadFile(Tool[ReadFileParams]):
    name = "files.read_file"
    description = "Read a text file (truncated at max_bytes, default 64 kB). Read-only."
    risk = Risk.SAFE
    Params = ReadFileParams
    timeout_s = 10

    async def run(self, args: ReadFileParams, ctx: ToolContext) -> ToolResult:
        path = Path(args.path).expanduser()
        if path.is_dir():  # Windows raises PermissionError on read_bytes(dir) — check first
            return ToolResult(ok=False, error=f"is a directory: {path} (use files.list_dir)")
        try:
            data = await asyncio.to_thread(_read, path, args.max_bytes)
        except FileNotFoundError:
            return ToolResult(ok=False, error=f"no such file: {path}")
        except IsADirectoryError:
            return ToolResult(ok=False, error=f"is a directory: {path} (use files.list_dir)")
        except PermissionError:
            return ToolResult(ok=False, error=f"access denied: {path}")
        except ValueError as exc:  # binary file → clean, actionable error
            return ToolResult(ok=False, error=str(exc))
        except OSError as exc:
            return ToolResult(ok=False, error=f"{type(exc).__name__}: {exc}")
        if ctx.log:
            ctx.log.debug(f"read_file {path} → {data['bytes_read']}B truncated={data['truncated']}")
        return ToolResult(ok=True, data=data)


TOOL = ReadFile()
