from pathlib import Path

import pytest

from fultos.brain import simple_tasks


@pytest.mark.parametrize(
    "text", ["Downloads", "Downloads folder kholo", "open the Downloads folder"],
)
def test_downloads_is_a_standalone_gated_open(text: str, monkeypatch: pytest.MonkeyPatch) -> None:
    destination = Path("redirected") / "Downloads"
    monkeypatch.setattr(simple_tasks.known_folders, "downloads", lambda: destination)
    direct = simple_tasks.direct_call(text)
    assert direct is not None
    call, _ = direct
    assert call.name == "windows.open_app" and call.arguments == {"app_path": str(destination)}


def test_compound_downloads_is_not_shortcut() -> None:
    assert simple_tasks.direct_call("Downloads kholo aur newest file ka naam batao") is None


def test_single_youtube_search_uses_edge() -> None:
    request = simple_tasks.direct_call("Edge me YouTube pe lofi search karo.")
    assert request is not None
    call, _ = request
    assert call.name == "browser.web_search"
    assert call.arguments == {"query": "lofi", "site": "youtube"}


@pytest.mark.parametrize(
    ("text", "query"),
    [
        ("YouTube par lofi hip hop music chalao", "lofi hip hop music"),
        ("Edge me YouTube pe Arijit Singh chala do!", "Arijit Singh"),
        ("Play ambient jazz on YouTube", "ambient jazz"),
        ("Play https://youtu.be/aB1cD2eF3-_", "https://youtu.be/aB1cD2eF3-_"),
        ("Relaxing music baja do", "Relaxing music"),
    ],
)
def test_single_youtube_play_uses_the_gated_player(text: str, query: str) -> None:
    direct = simple_tasks.direct_call(text)
    assert direct is not None
    assert direct[0].name == "browser.play_youtube"
    assert direct[0].arguments == {"query": query}


def test_compound_youtube_request_keeps_regular_planning() -> None:
    assert simple_tasks.direct_call("YouTube pe lofi chalao aur volume badhao") is None
    assert simple_tasks.direct_call("YouTube pe lofi mat chalao") is None


@pytest.mark.parametrize(("text", "site", "amount"), [
    ("YouTube par neeche scroll karo", "youtube", 1),
    ("Scroll up on YouTube", "youtube", -1),
    ("Edge me scroll down karo", "edge", 1),
])
def test_explicit_edge_or_youtube_scroll_is_direct(text: str, site: str, amount: int) -> None:
    direct = simple_tasks.direct_call(text)
    assert direct is not None
    assert direct[0].name == "browser.scroll_page"
    assert direct[0].arguments == {"site": site, "amount": amount}


def test_bare_scroll_routes_only_when_edge_has_focus(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(simple_tasks.start_menu, "open_windows", lambda app: [(42, "Edge")])
    monkeypatch.setattr(simple_tasks.win_api, "foreground_window", lambda: 19)
    assert simple_tasks.direct_call("scroll karo") is None
    monkeypatch.setattr(simple_tasks.win_api, "foreground_window", lambda: 42)
    direct = simple_tasks.direct_call("upar scroll karo")
    assert direct is not None
    assert direct[0].arguments == {"site": "edge", "amount": -1}
    page = simple_tasks.direct_call("page ko neeche scrool karo")
    assert page is not None and page[0].arguments == {"site": "edge", "amount": 1}
