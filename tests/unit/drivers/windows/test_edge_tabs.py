import pytest

from fultos.drivers.windows import edge_scroll, edge_tabs


def test_youtube_search_finds_background_tab_and_reuses_it(monkeypatch: pytest.MonkeyPatch) -> None:
    tab = edge_tabs.Tab(42, (1, 3), "YouTube", False)
    other = edge_tabs.Tab(42, (1, 2), "Example", True)
    url = "https://www.youtube.com/results?search_query=BbY+WOW"
    active = ["https://example.com/"]
    focused = []

    def switch(item: edge_tabs.Tab) -> None:
        focused.append(item)
        active[0] = "https://www.youtube.com/watch?v=aB1cD2eF3-_"

    def navigate(item: edge_tabs.Tab, target: str, mode: str) -> None:
        assert item == tab and mode == "auto"
        active[0] = target

    tabs = edge_tabs.BrowserTabs()
    monkeypatch.setattr(edge_tabs, "scan", lambda: [other, tab])
    monkeypatch.setattr(edge_tabs, "address", lambda hwnd: active[0])
    monkeypatch.setattr(edge_tabs, "focus", switch)
    monkeypatch.setattr(edge_tabs, "_navigate", navigate)
    monkeypatch.setattr(edge_tabs.user_activity, "wait_until_idle", lambda: True)
    monkeypatch.setattr(tabs, "remember", lambda *args: None)
    assert tabs.open(url, "auto", True, reuse_youtube=True) == url
    assert focused == [tab] and active[0] == url


def test_scroll_landmark_verification_tracks_direction_and_url() -> None:
    start = edge_scroll.Viewport((10, 10), "https://example.com", {"first": 80, "second": 110})
    moved = edge_scroll.Viewport((10, 10), start.url, {"first": 50, "second": 80})
    assert start.movement(moved, 1) == 30
    assert start.movement(moved, -1) is None
    assert start.movement(edge_scroll.Viewport(moved.point, "other", moved.rows), 1) is None
