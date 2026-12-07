"""windows.close_app — close every window of a process by name (PRD FR-4).

Graceful first: each visible window of matching processes gets WM_CLOSE, so
apps can prompt about unsaved work (11 §3: losing unsaved work is HIGH →
this tool is HIGH and asks the owner). Processes that survive WM_CLOSE are
reported, not killed — kill_process is a separate, explicit tool.
"""

from __future__ import annotations

import asyncio

from pydantic import BaseModel, Field

from fultos.drivers.windows import processes, win_state
from fultos.tools.base import Risk, Tool, ToolContext, ToolResult, show_intent


class CloseAppParams(BaseModel):
    name: str = Field(..., min_length=1, max_length=120,
                      description="Process name substring (e.g. \"notepad\")")


class CloseApp(Tool[CloseAppParams]):
    name = "windows.close_app"
    description = (
        "Close an app: sends WM_CLOSE to every window of processes whose name "
        "matches. The app may ask to save unsaved work — answer it. Does NOT "
        "force-kill; use windows.kill_process for that (confirm required)."
    )
    risk = Risk.HIGH
    Params = CloseAppParams
    timeout_s = 30

    async def run(self, args: CloseAppParams, ctx: ToolContext) -> ToolResult:
        show_intent(ctx)  # surface the overlay before acting (09 T1.9)
        needle = args.name.strip().lower()
        try:
            found = await asyncio.to_thread(processes.find_process, name=needle)
            closed, survivors = await asyncio.to_thread(_close_all, found)
        except Exception as exc:  # noqa: BLE001 — errors are data (03 §10)
            return ToolResult(ok=False, error=f"{type(exc).__name__}: {exc}")
        if not closed and not survivors:
            return ToolResult(ok=False,
                              error=f"no process matches {args.name!r} — "
                                    "windows.list_processes to check names")
        if ctx.log:
            ctx.log.info(f"windows.close_app {args.name!r} closed={len(closed)} "
                         f"survivors={survivors}")
        return ToolResult(ok=True, data={"closed_windows": closed,
                                         "survivors": survivors})


def _close_all(found: list) -> tuple[list[int], list[int]]:
    """WM_CLOSE each window of each matched pid → (closed hwnds, live pids)."""
    closed: list[int] = []
    survivors: list[int] = []
    for proc in found:
        pid = int(getattr(proc, "pid", 0))
        wins = win_state.windows_for_pid(pid)
        if not wins:
            continue
        for hwnd in wins:
            if win_state.close_window(hwnd):
                closed.append(hwnd)
        if win_state.windows_for_pid(pid):  # still there → app declined/deferred
            survivors.append(pid)
    return closed, survivors


TOOL = CloseApp()
