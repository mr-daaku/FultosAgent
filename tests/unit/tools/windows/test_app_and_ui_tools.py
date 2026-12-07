"""T1.9 — open_app / close_app / ui_tree / ui_click (PRD FR-4, 06 §2)."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import patch

from fultos.tools.base import ToolContext
from fultos.tools.browser import web_search
from fultos.tools.windows import close_app as close_app_mod
from fultos.tools.windows import open_app as open_mod
from fultos.tools.windows import ui_click as ui_click_mod
from fultos.tools.windows import ui_tree as ui_tree_mod
from tests.fakes.fake_cursor import FakeCursor


async def test_open_explicit_path_preserves_startfile_support() -> None:
    launched: list[str] = []
    target = r"C:\Apps\example.exe"
    with patch.object(open_mod.os, "startfile",
                      side_effect=lambda t: launched.append(t)):
        result = await open_mod.TOOL.run(
            open_mod.OpenAppParams(app_path=target),
            ToolContext(task_id="t"),
        )
    assert result.ok, result.error
    assert launched == [target] and result.data["launched"] == target


async def test_browser_launches_and_youtube_searches_are_directed_to_edge() -> None:
    with patch.object(open_mod.edge.os, "startfile") as launch:
        result = await open_mod.TOOL.run(
            open_mod.OpenAppParams(app_path="https://example.com/"), ToolContext(),
        )
        music = await web_search.TOOL.run(
            web_search.SearchParams(query="lofi music", site="youtube"), ToolContext(),
        )
    assert result.ok and music.ok
    assert [call.args[0] for call in launch.call_args_list] == [
        "microsoft-edge:https://example.com/",
        "microsoft-edge:https://www.youtube.com/results?search_query=lofi+music",
    ]


async def test_named_app_uses_visible_windows_ui_steps() -> None:
    events: list = []

    def input_action(action: str, **options) -> str:
        events.append((action, options.get("x"), options.get("y")))
        return "uia"

    menu = open_mod.start_menu
    with (
        patch.object(menu, "active_surface", side_effect=[None, 9, 9]),
        patch.object(menu, "start_button", return_value=(100, 200)),
        patch.object(menu, "search_box", return_value=(110, 210)),
        patch.object(menu, "app_result", return_value=(120, 220)),
        patch.object(menu, "visible_window", return_value="Visual Studio Code"),
        patch.object(open_mod.selector, "perform", side_effect=input_action),
        patch.object(open_mod.os, "startfile") as direct_launch,
    ):
        result = await open_mod.TOOL.run(
            open_mod.OpenAppParams(app_path="vs code"), ToolContext(cursor=FakeCursor(events)),
        )
    assert result.ok and result.data["window"] == "Visual Studio Code"
    direct_launch.assert_not_called()
    for x, y in [(100, 200), (110, 210), (120, 220)]:
        assert events.index(("move", x, y)) < events.index(("click", x, y))
        assert events.index(("click", x, y)) < events.index(("click", x, y, "left"))


async def test_open_app_reports_launch_failure() -> None:
    with patch.object(open_mod, "_open_from_start",
                      side_effect=OSError("app not found in Start")):
        result = await open_mod.TOOL.run(
            open_mod.OpenAppParams(app_path="missing_app"),
            ToolContext(task_id="t"),
        )
    assert result.ok is False and "cannot launch" in result.error


async def test_open_app_args_only_for_existing_files() -> None:
    with patch.object(open_mod.os.path, "isfile", return_value=False):
        result = await open_mod.TOOL.run(
            open_mod.OpenAppParams(app_path="notepad", args=["/a"]),
            ToolContext(task_id="t"),
        )
    assert result.ok is False and "existing file" in result.error


async def test_close_app_closes_windows_of_matched_processes() -> None:
    proc = SimpleNamespace(pid=42)
    closed: list[int] = []
    with (
        patch.object(close_app_mod.processes, "find_process",
                     return_value=[proc]),
        patch.object(close_app_mod.win_state, "windows_for_pid",
                     side_effect=lambda pid: [10, 11] if not closed else []),
        patch.object(close_app_mod.win_state, "close_window",
                     side_effect=lambda h: closed.append(h) or True),
    ):
        result = await close_app_mod.TOOL.run(
            close_app_mod.CloseAppParams(name="notepad"),
            ToolContext(task_id="t"),
        )
    assert result.ok, result.error
    assert result.data["closed_windows"] == [10, 11]
    assert result.data["survivors"] == []  # both windows accepted WM_CLOSE


async def test_close_app_no_match_is_an_error() -> None:
    with patch.object(close_app_mod.processes, "find_process", return_value=[]):
        result = await close_app_mod.TOOL.run(
            close_app_mod.CloseAppParams(name="ghost"),
            ToolContext(task_id="t"),
        )
    assert result.ok is False and "list_processes" in result.error


async def test_close_app_survivor_pid_is_reported_not_killed() -> None:
    proc = SimpleNamespace(pid=7)
    with (
        patch.object(close_app_mod.processes, "find_process",
                     return_value=[proc]),
        patch.object(close_app_mod.win_state, "windows_for_pid",
                     return_value=[99]),  # always there → app declined
        patch.object(close_app_mod.win_state, "close_window", return_value=True),
    ):
        result = await close_app_mod.TOOL.run(
            close_app_mod.CloseAppParams(name="stuck"), ToolContext(task_id="t")
        )
    assert result.ok and result.data["survivors"] == [7]  # reported, not killed


async def test_ui_tree_returns_rows_and_marks_truncated() -> None:
    rows = [{"depth": 1, "name": "OK", "automation_id": "ok",
             "control_type": "Button", "rect": [0, 0, 10, 10], "enabled": True}]
    events: list = []
    with (
        patch("fultos.drivers.windows.win_state.resolve_window", return_value=5),
        patch("fultos.drivers.windows.win_state.overlay_target",
              return_value=(1, 2)),
        patch("fultos.drivers.windows.uia_walk.walk", return_value=rows),
    ):
        result = await ui_tree_mod.TOOL.run(
            ui_tree_mod.UiTreeParams(hwnd=5, limit=1),
            ToolContext(task_id="t", cursor=FakeCursor(events)),
        )
    assert result.ok, result.error
    assert result.data["elements"] == rows and result.data["truncated"] is True
    assert events[0] == ("show",) and events[1] == ("move", 1, 2)


async def test_ui_tree_walk_failure_is_a_tool_error() -> None:
    with (
        patch("fultos.drivers.windows.win_state.resolve_window", return_value=5),
        patch("fultos.drivers.windows.uia_walk.walk",
              side_effect=RuntimeError("UIA walk failed: RPC unavailable")),
    ):
        result = await ui_tree_mod.TOOL.run(ui_tree_mod.UiTreeParams(hwnd=5),
                                            ToolContext(task_id="t"))
    assert result.ok is False and "UIA walk failed" in result.error


async def test_ui_click_requires_an_identifier() -> None:
    result = await ui_click_mod.TOOL.run(ui_click_mod.UiClickParams(hwnd=3),
                                         ToolContext(task_id="t"))
    assert result.ok is False and "ui_tree" in result.error


async def test_ui_click_finds_element_and_clicks_its_center() -> None:
    element = SimpleNamespace(name="OK", rectangle=SimpleNamespace(
        left=10, top=10, right=30, bottom=30))
    calls: list[dict] = []
    events: list = []

    def fake_perform(action: str, **kwargs) -> str:
        calls.append({"action": action, **kwargs})
        return "uia"

    with (
        patch("fultos.drivers.windows.win_state.resolve_window", return_value=5),
        patch("fultos.drivers.windows.uia_walk.find", return_value=element),
        patch("fultos.drivers.input.selector.perform", side_effect=fake_perform),
    ):
        result = await ui_click_mod.TOOL.run(
            ui_click_mod.UiClickParams(automation_id="ok", hwnd=5),
            ToolContext(task_id="t", cursor=FakeCursor(events)),
        )
    assert result.ok, result.error
    assert events[0] == ("show",) and events[1] == ("move", 20, 20)  # center
    assert calls[0]["action"] == "click" and calls[0]["x"] == 20
    assert result.data["via"] == "uia"


async def test_ui_click_missing_element_is_a_tool_error() -> None:
    with (
        patch("fultos.drivers.windows.win_state.resolve_window", return_value=5),
        patch("fultos.drivers.windows.uia_walk.find", return_value=None),
    ):
        result = await ui_click_mod.TOOL.run(
            ui_click_mod.UiClickParams(name="ghost", hwnd=5),
            ToolContext(task_id="t"),
        )
    assert result.ok is False and "not found" in result.error


def test_risks_match_policy_table() -> None:
    """11 §3: open_app/ui_click MEDIUM, close_app HIGH, ui_tree SAFE."""
    assert int(open_mod.TOOL.risk) == 2
    assert int(close_app_mod.TOOL.risk) == 3
    assert int(ui_click_mod.TOOL.risk) == 2
    assert int(ui_tree_mod.TOOL.risk) == 0
