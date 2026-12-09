from unittest.mock import AsyncMock

import pytest

from fultos.drivers.windows import youtube
from fultos.tools.base import ToolContext
from fultos.tools.browser import _player
from fultos.tools.browser import play_youtube as play

VIDEO = "aB1cD2eF3-_"


async def test_search_follows_one_result_and_checks_content_time(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    opened: list[str] = []
    monkeypatch.setattr(play.edge, "open_url", opened.append)
    monkeypatch.setattr(play, "_youtube_windows", lambda: [42])
    monkeypatch.setattr(youtube, "search_page",
                        lambda hwnd, query: youtube.SearchPage((1, 1), (VIDEO, (3, 4))))
    pointer = AsyncMock()
    monkeypatch.setattr(play, "_pointer", pointer)
    monkeypatch.setattr(play, "POLL_SECONDS", 0)
    states = iter([
        youtube.Player(60, True, True, None, None),
        youtube.Player(61, True, True, None, None),
        youtube.Player(0, True, False, None, None),
        youtube.Player(1, True, False, None, None),
    ])

    def read(hwnd: int, expected_id: str) -> youtube.Player:
        assert (hwnd, expected_id) == (42, VIDEO)
        return next(states)

    monkeypatch.setattr(youtube, "player", read)
    ctx = ToolContext()
    actual = await play.TOOL.run(play.PlayYoutubeParams(query="Lofi Girl"), ctx)
    assert actual.ok, actual.error
    assert opened == ["https://www.youtube.com/results?search_query=Lofi+Girl"]
    pointer.assert_awaited_once()
    assert pointer.await_args.args == (ctx, 42, (3, 4), "Play YouTube result")
    assert (actual.data["position_from_s"], actual.data["position_to_s"]) == (0, 1)


async def test_stationary_playhead_does_not_count_as_success(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    ticks = iter(range(0, 100, 5))
    monkeypatch.setattr(_player, "monotonic", lambda: next(ticks))
    monkeypatch.setattr(_player, "POLL_SECONDS", 0)
    monkeypatch.setattr(youtube, "player",
                        lambda hwnd, video_id: youtube.Player(12, True, False, None, None))
    with pytest.raises(RuntimeError, match="timer did not advance"):
        await play._verify_playing(42, VIDEO, ToolContext())


async def test_pointer_refuses_to_click_a_covered_window(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(_player.user_activity, "wait_until_idle", lambda: True)
    monkeypatch.setattr(_player.win_api, "foreground_window", lambda: 42)
    monkeypatch.setattr(_player.selector, "window_at", lambda x, y: 123)
    with pytest.raises(RuntimeError, match="covered"):
        await play._pointer(ToolContext(), 42, (3, 4), "Play video")
