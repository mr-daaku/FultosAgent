from unittest.mock import AsyncMock

import pytest

from fultos.drivers.windows import edge_tabs, youtube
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


async def test_repeat_generic_playback_verifies_the_same_video_without_search(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    tab = edge_tabs.Tab(42, (1,), "YouTube", True)
    url = f"https://www.youtube.com/watch?v={VIDEO}"
    tabs = edge_tabs.BrowserTabs()
    tabs.visited[tab.ident] = edge_tabs.Visit(url, "playing", "song")
    monkeypatch.setattr(tabs, "choose", lambda **_: tab)
    monkeypatch.setattr(tabs, "remember", lambda *_, **__: None)
    focus = []
    monkeypatch.setattr(edge_tabs, "focus", focus.append)
    monkeypatch.setattr(edge_tabs, "address", lambda _hwnd: url)
    monkeypatch.setattr(youtube, "player", lambda *_: youtube.Player(10, True, False, None, None))
    verify = AsyncMock(return_value=(10, 11))
    load = AsyncMock()
    monkeypatch.setattr(play, "_verify_playing", verify)
    monkeypatch.setattr(play, "open_page", load)
    ctx = ToolContext(extra={"browser_tabs": tabs})
    result = await play.TOOL.run(play.PlayYoutubeParams(query="song"), ctx)
    assert result.ok and result.data["reused"]
    assert focus == [tab]
    verify.assert_awaited_once_with(tab.hwnd, VIDEO, ctx, timeout_s=3)
    load.assert_not_called()


async def test_a_stalled_reused_video_checks_a_fresh_result(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    verify = AsyncMock(side_effect=[RuntimeError("playhead stuck"), (5, 6)])
    load = AsyncMock()
    monkeypatch.setattr(play, "_reusable", lambda *_: (42, VIDEO))
    monkeypatch.setattr(play, "_verify_playing", verify)
    monkeypatch.setattr(play, "_select", AsyncMock(return_value=(42, VIDEO)))
    monkeypatch.setattr(play, "open_page", load)
    tabs = edge_tabs.BrowserTabs()
    monkeypatch.setattr(tabs, "remember", lambda *_, **__: None)
    ctx = ToolContext(extra={"browser_tabs": tabs})
    result = await play.TOOL.run(play.PlayYoutubeParams(query="song"), ctx)
    assert result.ok and not result.data["reused"]
    load.assert_awaited_once()
    assert verify.await_count == 2


async def test_pointer_refuses_to_click_a_covered_window(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(_player.user_activity, "wait_until_idle", lambda: True)
    monkeypatch.setattr(_player.win_api, "foreground_window", lambda: 42)
    monkeypatch.setattr(_player.selector, "window_at", lambda x, y: 123)
    with pytest.raises(RuntimeError, match="covered"):
        await play._pointer(ToolContext(), 42, (3, 4), "Play video")
