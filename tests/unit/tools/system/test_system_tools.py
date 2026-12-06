"""T1.4 — system.system_info / clipboard_get: read-only system tools (PRD FR-7)."""

from __future__ import annotations

from fultos.tools.base import ToolContext
from fultos.tools.system import clipboard_get, system_info


def test_tool_contracts() -> None:
    assert system_info.TOOL.name == "system.system_info"
    assert clipboard_get.TOOL.name == "system.clipboard_get"
    assert int(system_info.TOOL.risk) == 0
    assert int(clipboard_get.TOOL.risk) == 0


async def test_system_info_snapshot_shape() -> None:
    result = await system_info.TOOL.run(system_info.SystemInfoParams(), ToolContext(task_id="t-1"))
    assert result.ok, result.error
    data = result.data
    assert set(data) == {"os", "python", "cpu", "ram", "disks", "battery", "uptime_h"}
    assert data["cpu"]["logical_cores"] >= 1
    assert data["ram"]["total_gb"] > 0 and 0 <= data["ram"]["percent"] <= 100
    assert data["disks"] and data["disks"][0]["total_gb"] > 0
    assert isinstance(data["uptime_h"], float)
    if data["battery"] is not None:
        assert 0 <= data["battery"]["percent"] <= 100


async def test_clipboard_get_roundtrip() -> None:
    import win32clipboard

    from fultos.drivers.shell import powershell

    # set the clipboard via PowerShell so we don't fight other tests' OpenClipboard
    await powershell.run("Set-Clipboard 'hello from fultos'")
    result = await clipboard_get.TOOL.run(
        clipboard_get.ClipboardGetParams(), ToolContext(task_id="t-1")
    )
    assert result.ok, result.error
    assert "hello from fultos" in result.data["text"]
    assert result.data["empty"] is False
    assert isinstance(win32clipboard.CF_UNICODETEXT, int)


async def test_clipboard_get_truncates() -> None:
    from fultos.drivers.shell import powershell

    await powershell.run("Set-Clipboard ('x' * 500)")
    result = await clipboard_get.TOOL.run(
        clipboard_get.ClipboardGetParams(max_chars=100), ToolContext(task_id="t-1")
    )
    assert result.ok
    assert len(result.data["text"]) == 100 and result.data["truncated"] is True
    assert result.data["length"] == 500
