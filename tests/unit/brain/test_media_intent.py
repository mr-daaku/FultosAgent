import pytest

from fultos.brain.simple_tasks import direct_call


@pytest.mark.parametrize(("text", "name", "args"), [
    ("song chalao", "browser.play_youtube", {"query": "song"}),
    ("गाना चलाओ", "browser.play_youtube", {"query": "song"}),
    ("BbY WOW song chalao", "browser.play_youtube", {"query": "BbY WOW"}),
    ("YouTube pe BbY WOW search karo", "browser.web_search",
     {"query": "BbY WOW", "site": "youtube"}),
    ("Dusra song bajao ye hatao", "browser.youtube_control", {"action": "next"}),
    ("Dusra bajao ye band ho jayega, youtube open hi hai", "browser.youtube_control",
     {"action": "next"}),
    ("Dusra song batao", "browser.youtube_control", {"action": "next"}),
    ("Stop song", "browser.youtube_control", {"action": "pause"}),
    ("गाना बंद करो", "browser.youtube_control", {"action": "pause"}),
    ("YouTube par neeche scrool karo", "browser.scroll_page", {"amount": 1, "site": "youtube"}),
])
def test_single_command_preserves_intent(text: str, name: str, args: dict[str, object]) -> None:
    result = direct_call(text)
    assert result is not None
    assert (result[0].name, result[0].arguments) == (name, args)


def test_multiple_commands_are_not_consumed_by_direct_route() -> None:
    assert direct_call("stop song aur Downloads kholo") is None
    assert direct_call("YouTube pe song mat chalao") is None
