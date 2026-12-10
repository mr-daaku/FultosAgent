from pathlib import Path

import pytest

from fultos.channels.voice import spoken_progress, tts
from fultos.core.event_bus import Event
from fultos.core.link_settings import TtsCfg
from fultos.drivers.windows import speech
from fultos.storage.db import Database

DAVID = speech.Voice("m", "David", ("en",), "male")
ZIRA = speech.Voice("f", "Zira", ("en",), "female")
HINDI = speech.Voice("h", "Hindi voice", ("hi",), "male")


def test_voice_matches_language_then_gender() -> None:
    assert speech.choose((DAVID, ZIRA, HINDI), "hi", "female") == HINDI
    assert speech.choose((DAVID, ZIRA), "hi", "female") == ZIRA
    assert spoken_progress.detect("YouTube par song chao") == "hinglish"
    assert spoken_progress.detect("वीडियो चलाओ") == "hi"


async def test_local_spoken_progress_is_paced_and_mutable(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path,
) -> None:
    db = Database(tmp_path / "voice.db")
    await db.connect()
    spoke: list[tuple[str, str]] = []
    monkeypatch.setattr(speech, "available", lambda: True)
    monkeypatch.setattr(speech, "voices", lambda: (DAVID, ZIRA))
    monkeypatch.setattr(speech, "speak", lambda text, _stop, token: spoke.append((text, token)))
    clock = [0.0]
    monkeypatch.setattr(tts, "monotonic", lambda: clock[0])
    speaker = tts.Speaker(db)
    await speaker.load()
    speaker.config = TtsCfg(language="hi", gender="female")
    assert "Hindi voice unavailable" in speaker.output_status()
    try:
        play = Event(type="tool.started", data={"tool": "browser.play_youtube"})
        write = Event(type="tool.started", data={"tool": "windows.notepad_write"})
        await speaker.on_tool(play)
        assert speaker._job
        await speaker._job
        await speaker.on_tool(write)
        await speaker.on_tool(play)
        clock[0] = 2.0
        await speaker.on_tool(write)
        await speaker._job
        await speaker.command("off")
        await speaker.on_tool(play)
        assert spoke == [("YouTube chala raha hoon.", "f"),
                         ("Notepad mein likh raha hoon.", "f")]
        restored = tts.Speaker(db)
        await restored.load()
        assert await restored.status() == "off"
    finally:
        await speaker.stop()
        await db.close()
