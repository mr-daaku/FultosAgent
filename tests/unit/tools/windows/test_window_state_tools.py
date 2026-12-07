"""T1.9 — window state tools: resolve → overlay → action, clean errors."""

from __future__ import annotations

from unittest.mock import patch

from fultos.tools.base import ToolContext
from fultos.tools.windows import (
    close_window as close_mod,
)
from fultos.tools.windows import (
    focus_window as focus_mod,
)
from fultos.tools.windows import (
    maximize as max_mod,
)
from fultos.tools.windows import (
    minimize as min_mod,
)
from tests.fakes.fake_cursor import FakeCursor

STATE_TOOLS = [
    (focus_mod, focus_mod.FocusWindowParams(hwnd=7), "activate"),
    (min_mod, min_mod.MinimizeParams(hwnd=7), "minimize"),
    (max_mod, max_mod.MaximizeParams(hwnd=7), "maximize"),
    (close_mod, close_mod.CloseWindowParams(hwnd=7), "close"),
]


async def test_each_state_tool_resolves_then_overlays_then_acts() -> None:
    events: list = []
    cursor = FakeCursor(events)
    with (
        patch("fultos.drivers.windows.win_state.resolve_window", return_value=7),
        patch("fultos.drivers.windows.win_state.overlay_target",
              return_value=(100, 200)),
        patch("fultos.drivers.windows.win_api.activate_window",
              return_value=True) as activate,
        patch("fultos.drivers.windows.win_state.minimize", return_value=True),
        patch("fultos.drivers.windows.win_state.maximize", return_value=True),
        patch("fultos.drivers.windows.win_state.close_window",
              return_value=True) as close,
    ):
        for mod, params, _kind in STATE_TOOLS:
            events.clear()
            result = await mod.TOOL.run(params, ToolContext(task_id="t",
                                                            cursor=cursor))
            assert result.ok, f"{mod.TOOL.name}: {result.error}"
            assert events[0] == ("show",)  # overlay first (09 T1.9)
            assert events[1] == ("move", 100, 200)  # glide to window center
        activate.assert_called_once_with(7)
        close.assert_called_once_with(7)


async def test_unresolvable_window_is_a_clear_error() -> None:
    with patch("fultos.drivers.windows.win_state.resolve_window",
               return_value=None):
        result = await focus_mod.TOOL.run(
            focus_mod.FocusWindowParams(title_contains="nope"),
            ToolContext(task_id="t"),
        )
    assert result.ok is False and "list_windows" in result.error


async def test_focus_reports_failure_without_raising() -> None:
    with (
        patch("fultos.drivers.windows.win_state.resolve_window", return_value=7),
        patch("fultos.drivers.windows.win_state.overlay_target",
              return_value=None),
        patch("fultos.drivers.windows.win_api.activate_window",
              return_value=False),
    ):
        result = await focus_mod.TOOL.run(focus_mod.FocusWindowParams(hwnd=7),
                                          ToolContext(task_id="t"))
    assert result.ok is False and "could not focus" in result.error


def test_risks_match_policy_table() -> None:
    """11 §3: focus/min/max reversible = LOW; close_window may lose state."""
    assert int(focus_mod.TOOL.risk) == 1
    assert int(min_mod.TOOL.risk) == 1
    assert int(max_mod.TOOL.risk) == 1
    assert int(close_mod.TOOL.risk) == 2  # MEDIUM — may prompt to save


def test_close_window_posts_wm_close_never_kills() -> None:
    """11 §3 — close_window must be a polite WM_CLOSE, not a process kill."""
    import inspect

    source = inspect.getsource(close_mod)
    assert "WM_CLOSE" in source  # graceful post, per win_state.close_window
    assert "kill_process" not in source  # killing is a separate explicit tool
    assert "don't kill" in close_mod.CloseWindow.description  # owner-facing
