"""T1.4 — windows.list_windows: safe read-only window discovery (06 §2)."""

from __future__ import annotations

from fultos.tools.base import ToolContext
from fultos.tools.windows import list_windows


def test_tool_contract() -> None:
    assert list_windows.TOOL.name == "windows.list_windows"
    assert int(list_windows.TOOL.risk) == 0  # SAFE (11 §3)


async def test_list_windows_returns_titled_rows() -> None:
    result = await list_windows.TOOL.run(
        list_windows.ListWindowsParams(), ToolContext(task_id="t-1")
    )
    assert result.ok, result.error
    data = result.data
    assert data["count"] == len(data["windows"])
    for row in data["windows"][:5]:
        assert isinstance(row["hwnd"], int) and row["title"].strip()


async def test_list_windows_title_filter() -> None:
    everything = await list_windows.TOOL.run(
        list_windows.ListWindowsParams(limit=200), ToolContext(task_id="t-1")
    )
    titles = [w["title"] for w in everything.data["windows"]]
    if titles:
        needle = titles[0][:4].lower()
        filtered = await list_windows.TOOL.run(
            list_windows.ListWindowsParams(title_contains=needle), ToolContext(task_id="t-1")
        )
        assert filtered.ok
        assert all(needle in w["title"].lower() for w in filtered.data["windows"])


async def test_list_windows_limit_marks_truncated() -> None:
    result = await list_windows.TOOL.run(
        list_windows.ListWindowsParams(limit=1), ToolContext(task_id="t-1")
    )
    assert result.ok
    assert len(result.data["windows"]) <= 1
    assert result.data["truncated"] == (result.data["count"] >= 1)
