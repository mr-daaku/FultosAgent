"""T1.4 — screen.screenshot: full/region/monitor capture, saved under data/ (FR-3)."""

from __future__ import annotations

from pathlib import Path

from PIL import Image

from fultos.tools.base import ToolContext
from fultos.tools.screen import screenshot as shot_mod


def test_screenshot_tool_contract() -> None:
    assert shot_mod.TOOL.name == "screen.screenshot"
    assert int(shot_mod.TOOL.risk) == 0  # SAFE (11 §3)


async def test_full_screenshot_returns_path_and_size() -> None:
    ctx = ToolContext(task_id="t-1")
    result = await shot_mod.TOOL.run(shot_mod.ScreenshotParams(), ctx)
    assert result.ok, result.error
    path = Path(result.data["path"])
    assert path.is_file() and path.suffix == ".png"
    assert path.parts[-2].count("-") == 2  # data/screenshots/<YYYY-MM-DD>/
    assert result.data["width"] > 0 and result.data["height"] > 0
    assert result.screenshot_path == str(path)
    assert Image.open(path).size == (result.data["width"], result.data["height"])


async def test_region_screenshot_is_exactly_region() -> None:
    ctx = ToolContext(task_id="t-1")
    result = await shot_mod.TOOL.run(shot_mod.ScreenshotParams(region=[0, 0, 64, 48]), ctx)
    assert result.ok, result.error
    assert (result.data["width"], result.data["height"]) == (64, 48)


async def test_monitor_screenshot_matches_monitor_size() -> None:
    from fultos.drivers.screen.monitors import list_monitors

    primary = list_monitors()[0]
    params = shot_mod.ScreenshotParams(monitor=1)
    result = await shot_mod.TOOL.run(params, ToolContext(task_id="t-1"))
    assert result.ok, result.error
    assert (result.data["width"], result.data["height"]) == (primary.width, primary.height)


async def test_invalid_monitor_is_a_clean_error() -> None:
    params = shot_mod.ScreenshotParams(monitor=99)
    result = await shot_mod.TOOL.run(params, ToolContext(task_id="t-1"))
    assert not result.ok and "not found" in (result.error or "")


async def test_jpg_and_downscale() -> None:
    result = await shot_mod.TOOL.run(
        shot_mod.ScreenshotParams(fmt="jpg", max_edge=200), ToolContext(task_id="t-1")
    )
    assert result.ok, result.error
    path = Path(result.data["path"])
    assert path.suffix == ".jpg"
    assert max(result.data["width"], result.data["height"]) <= 200
    assert Image.open(path).format == "JPEG"
