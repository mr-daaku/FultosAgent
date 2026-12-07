from unittest.mock import patch

from fultos.drivers.windows import edge
from fultos.tools.base import ToolContext
from fultos.tools.browser import web_search
from fultos.tools.windows import open_app


async def test_browser_launches_and_youtube_searches_are_directed_to_edge() -> None:
    with (patch.object(edge, "_existing_page", return_value=None),
          patch.object(edge, "_executable", return_value=None),
          patch.object(edge.os, "startfile") as launch):
        result = await open_app.TOOL.run(
            open_app.OpenAppParams(app_path="https://example.com/"), ToolContext(),
        )
        music = await web_search.TOOL.run(
            web_search.SearchParams(query="lofi music", site="youtube"), ToolContext(),
        )
    assert result.ok and music.ok
    assert [call.args[0] for call in launch.call_args_list] == [
        "microsoft-edge:https://example.com/",
        "microsoft-edge:https://www.youtube.com/results?search_query=lofi+music",
    ]


async def test_search_passes_url_as_one_argument_to_registered_edge() -> None:
    executable = r"C:\Apps\msedge.exe"
    with (patch.object(edge, "_existing_page", return_value=None),
          patch.object(edge, "_executable", return_value=executable),
          patch.object(edge.subprocess, "Popen") as launch):
        result = await web_search.TOOL.run(
            web_search.SearchParams(query="lofi music", site="youtube"), ToolContext(),
        )
    assert result.ok
    launch.assert_called_once_with([
        executable, "https://www.youtube.com/results?search_query=lofi+music",
    ])


async def test_requested_edge_page_reuses_existing_window() -> None:
    with (patch.object(edge, "_existing_page", return_value=42),
          patch.object(edge.win_api, "foreground_window", return_value=16),
          patch.object(edge.win_api, "activate_window", return_value=True) as focus,
          patch.object(edge.subprocess, "Popen") as launch,
          patch.object(edge.os, "startfile") as fallback):
        result = await web_search.TOOL.run(
            web_search.SearchParams(query="lofi", site="youtube"), ToolContext(),
        )
    assert result.ok
    focus.assert_called_once_with(42)
    launch.assert_not_called()
    fallback.assert_not_called()
