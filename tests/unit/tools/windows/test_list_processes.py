"""T1.4 — windows.list_processes: safe read-only process discovery."""

from __future__ import annotations

import os

from fultos.tools.base import ToolContext
from fultos.tools.windows import list_processes


def test_tool_contract() -> None:
    assert list_processes.TOOL.name == "windows.list_processes"
    assert int(list_processes.TOOL.risk) == 0  # SAFE (11 §3)


async def test_list_processes_includes_self() -> None:
    result = await list_processes.TOOL.run(
        list_processes.ListProcessesParams(limit=200), ToolContext(task_id="t-1")
    )
    assert result.ok, result.error
    pids = [p["pid"] for p in result.data["processes"]]
    assert os.getpid() in pids
    for row in result.data["processes"][:3]:
        assert set(row) == {"pid", "name", "cpu_percent", "memory_mb", "status"}


async def test_list_processes_name_filter() -> None:
    result = await list_processes.TOOL.run(
        list_processes.ListProcessesParams(name="python"), ToolContext(task_id="t-1")
    )
    assert result.ok
    assert all("python" in p["name"].lower() for p in result.data["processes"])
    empty = await list_processes.TOOL.run(
        list_processes.ListProcessesParams(name="zzz-no-such-proc"), ToolContext(task_id="t-1")
    )
    assert empty.ok and empty.data["count"] == 0
