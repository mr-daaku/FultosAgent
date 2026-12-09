from unittest.mock import AsyncMock

import pytest

from fultos.drivers.windows import edge_tabs, youtube
from fultos.tools.base import ToolContext
from fultos.tools.browser import youtube_control as control

ORIGINAL = "aB1cD2eF3-_"
NEXT = "nextID12345"


async def test_pause_checks_the_player_after_single_click(monkeypatch: pytest.MonkeyPatch) -> None:
    states = iter([youtube.Player(12, True, False, (3, 4), None),
                   youtube.Player(12, False, False, (3, 4), None, True)])
    monkeypatch.setattr(youtube, "player", lambda hwnd, vid: next(states))
    pointer = AsyncMock()
    monkeypatch.setattr(control, "_pointer", pointer)
    result = await control._pause(ToolContext(), 42, ORIGINAL)
    assert result["paused"] and result["video_id"] == ORIGINAL
    pointer.assert_awaited_once()


async def test_next_uses_recommendation_and_existing_tab(monkeypatch: pytest.MonkeyPatch) -> None:
    tabs = edge_tabs.BrowserTabs()
    selected = edge_tabs.Tab(42, (1, 2), "YouTube", True)
    monkeypatch.setattr(tabs, "choose", lambda *, youtube=False: selected if youtube else None)
    monkeypatch.setattr(tabs, "remember", lambda *args: None)
    monkeypatch.setattr(edge_tabs, "focus", lambda tab: None)
    monkeypatch.setattr(edge_tabs, "address", lambda hwnd: f"https://youtube.com/watch?v={ORIGINAL}")
    monkeypatch.setattr(control.youtube_sidebar, "recommendation", lambda hwnd, cur: (NEXT, (7, 8)))
    monkeypatch.setattr(control, "_pointer", AsyncMock())
    verify = AsyncMock(return_value=(1, 2))
    monkeypatch.setattr(control, "_verify_playing", verify)
    ctx = ToolContext(extra={"browser_tabs": tabs})
    result = await control.TOOL.run(control.YouTubeControlParams(action="next"), ctx)
    assert result.ok and result.data["video_id"] == NEXT
    verify.assert_awaited_once_with(42, NEXT, ctx)
