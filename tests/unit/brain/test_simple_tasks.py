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
