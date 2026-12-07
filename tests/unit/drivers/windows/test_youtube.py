from contextlib import nullcontext
from types import SimpleNamespace

import pytest

from fultos.drivers.windows import youtube


@pytest.mark.parametrize("url", [
    "https://www.youtube.com.evil.test/watch?v=aB1cD2eF3-_",
    "https://www.youtube.com@evil.test/watch?v=aB1cD2eF3-_",
    "https://www.youtube.com/results?v=aB1cD2eF3-_",
    "https://youtu.be/short",
])
def test_video_id_rejects_other_destinations(url: str) -> None:
    assert youtube.video_id(url) is None


def test_result_selection_ignores_ads_and_offscreen_links(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    rect = SimpleNamespace(left=20, top=40, right=400, bottom=600)

    def item(automation_id: str, url: str, *, offscreen: bool = False) -> SimpleNamespace:
        return SimpleNamespace(
            automation_id=automation_id, url=url, enabled=True, rectangle=rect,
            element=SimpleNamespace(CurrentIsOffscreen=offscreen),
        )

    doc = item("", "https://www.youtube.com/results?search_query=Lofi+Girl")
    links = [
        item("", "https://www.youtube.com/watch?v=__aB1cD2eF3"),
        item("video-title", "https://www.youtube.com/watch?v=aB1cD2eF3--", offscreen=True),
        item("video-title", "https://evil.test/watch?v=aB1cD2eF3-_"),
        item("video-title-link", "https://www.youtube.com/watch?v=aB1cD2eF3-_"),
    ]
    doc.descendants = lambda **_: links
    monkeypatch.setattr(youtube, "_documents", lambda hwnd: [doc])
    monkeypatch.setattr(youtube.uia_walk, "automation_thread", nullcontext)
    monkeypatch.setattr(youtube.uia_walk, "_pattern_text", lambda info, pattern: info.url)
    assert youtube.search_page(42, "different search") is None
    assert youtube.search_page(42, "Lofi Girl") == youtube.SearchPage(
        (210, 320), ("aB1cD2eF3-_", (210, 320)),
    )
