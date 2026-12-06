"""files.list_dir — list a directory (SAFE, 11 §3)."""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field

from fultos.tools.base import Risk, Tool, ToolContext, ToolResult

MAX_ENTRIES = 200


def _scan(path: Path, limit: int) -> dict[str, Any]:
    rows: list[dict[str, Any]] = []
    total = 0
    for entry in path.iterdir():
        total += 1
        if len(rows) >= limit:
            continue  # keep counting for `total`
        try:
            stat = entry.stat()
            rows.append({
                "name": entry.name,
                "is_dir": entry.is_dir(),
                "size": None if entry.is_dir() else stat.st_size,
                "modified": int(stat.st_mtime),
            })
        except OSError:
            rows.append({"name": entry.name, "is_dir": False, "size": None,
                         "modified": None, "error": "unreadable"})
    return {"path": str(path), "count": len(rows), "total": total,
            "entries": rows, "truncated": total > len(rows)}


class ListDirParams(BaseModel):
    path: str = Field(..., description="Directory to list (absolute or ~ expanded)")
    limit: int = Field(100, ge=1, le=MAX_ENTRIES, description="Max entries returned")


class ListDir(Tool[ListDirParams]):
    name = "files.list_dir"
    description = "List a directory: [{name, is_dir, size, modified}]. Read-only."
    risk = Risk.SAFE
    Params = ListDirParams
    timeout_s = 10

    async def run(self, args: ListDirParams, ctx: ToolContext) -> ToolResult:
        path = Path(args.path).expanduser()
        try:
            data = await asyncio.to_thread(_scan, path, args.limit)
        except NotADirectoryError:
            return ToolResult(ok=False, error=f"not a directory: {path}")
        except FileNotFoundError:
            return ToolResult(ok=False, error=f"no such directory: {path}")
        except PermissionError:
            return ToolResult(ok=False, error=f"access denied: {path}")
        except OSError as exc:
            return ToolResult(ok=False, error=f"{type(exc).__name__}: {exc}")
        if ctx.log:
            ctx.log.debug(f"list_dir {path} → {data['count']}/{data['total']}")
        return ToolResult(ok=True, data=data)


TOOL = ListDir()
