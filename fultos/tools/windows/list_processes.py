"""windows.list_processes — running processes via psutil (PRD FR-7-adjacent)."""

from __future__ import annotations

import asyncio

from pydantic import BaseModel, Field

from fultos.drivers.windows import processes
from fultos.tools.base import Risk, Tool, ToolContext, ToolResult


class ListProcessesParams(BaseModel):
    name: str | None = Field(None, description="Case-insensitive name substring filter")
    limit: int = Field(50, ge=1, le=200, description="Max rows (biggest memory first)")


class ListProcesses(Tool[ListProcessesParams]):
    name = "windows.list_processes"
    description = (
        "List running processes as [{pid, name, memory_mb, status}], biggest first. "
        "Filter by name substring to find a target before kill_process."
    )
    risk = Risk.SAFE
    Params = ListProcessesParams
    timeout_s = 10

    async def run(self, args: ListProcessesParams, ctx: ToolContext) -> ToolResult:
        try:
            found = await asyncio.to_thread(processes.find_process, name=args.name)
        except Exception as exc:  # noqa: BLE001
            return ToolResult(ok=False, error=f"{type(exc).__name__}: {exc}")
        rows = [p.as_dict() for p in found[: args.limit]]
        if ctx.log:
            ctx.log.debug(f"list_processes → {len(rows)} (filter={args.name!r})")
        return ToolResult(
            ok=True,
            data={"count": len(rows), "processes": rows, "truncated": len(found) > len(rows)},
        )


TOOL = ListProcesses()
