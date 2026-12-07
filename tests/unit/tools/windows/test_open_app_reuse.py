from unittest.mock import patch

from fultos.tools.base import ToolContext
from fultos.tools.windows import open_app


async def test_existing_notepad_reuses_the_window() -> None:
    with (patch.object(open_app.start_menu, "open_windows", return_value=[(42, "Notepad")]),
          patch.object(open_app.win_api, "foreground_window", return_value=11),
          patch.object(open_app.win_api, "activate_window", return_value=True) as focus,
          patch.object(open_app, "_open_from_start") as launch):
        result = await open_app.TOOL.run(open_app.OpenAppParams(app_path="notepad"), ToolContext())
    assert result.ok and result.data == {"window": "Notepad", "hwnd": 42, "reused": True}
    focus.assert_called_once_with(42)
    launch.assert_not_called()


async def test_failed_focus_does_not_launch_a_duplicate() -> None:
    with (patch.object(open_app.start_menu, "open_windows", return_value=[(42, "Notepad")]),
          patch.object(open_app.win_api, "foreground_window", return_value=11),
          patch.object(open_app.win_api, "activate_window", return_value=False),
          patch.object(open_app, "_open_from_start") as launch):
        result = await open_app.TOOL.run(open_app.OpenAppParams(app_path="notepad"), ToolContext())
    assert result.error and "refused to focus" in result.error
    assert not result.ok
    launch.assert_not_called()


async def test_open_folder_is_focused_without_shell_execute() -> None:
    with (patch.object(open_app.os.path, "isdir", return_value=True),
          patch.object(open_app.open_paths, "find", return_value=(42, "Downloads")),
          patch.object(open_app.win_api, "foreground_window", return_value=42),
          patch.object(open_app.win_api, "activate_window") as focus,
          patch.object(open_app.os, "startfile") as launch):
        params = open_app.OpenAppParams(app_path=r"C:\Example\Downloads")
        result = await open_app.TOOL.run(params, ToolContext())
    assert result.ok and result.data["reused"] is True
    focus.assert_not_called()
    launch.assert_not_called()
