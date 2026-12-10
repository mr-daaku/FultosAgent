"""Play speech on the default Windows audio device using SAPI."""

from __future__ import annotations

import sys
from dataclasses import dataclass
from importlib.util import find_spec
from locale import windows_locale
from threading import Event

ASYNC = 1
PURGE = 2
PLAIN_TEXT = 16


@dataclass(frozen=True)
class Voice:
    token: str
    name: str
    languages: tuple[str, ...]
    gender: str


def available() -> bool:
    return sys.platform == "win32" and find_spec("win32com") is not None


def voices() -> tuple[Voice, ...]:
    if not available():
        return ()
    import pythoncom
    from win32com.client import Dispatch

    pythoncom.CoInitialize()
    try:
        entries = Dispatch("SAPI.SpVoice").GetVoices()
        return tuple(
            Voice(str(token.Id), token.GetDescription(), _languages(token.GetAttribute("Language")),
                  token.GetAttribute("Gender").lower())
            for token in entries
        )
    finally:
        pythoncom.CoUninitialize()


def _languages(value: str) -> tuple[str, ...]:
    return tuple(
        windows_locale.get(int(item, 16), "").split("_")[0]
        for item in value.split(";") if item.strip()
    )


def choose(voices: tuple[Voice, ...], language: str, gender: str) -> Voice | None:
    matching = [voice for voice in voices if language in voice.languages]
    if not matching:
        matching = [voice for voice in voices if "en" in voice.languages]
    choices = matching or list(voices)
    return next((voice for voice in choices if voice.gender == gender),
                choices[0] if choices else None)


def speak(text: str, interrupted: Event, token_id: str = "") -> None:
    import pythoncom
    from win32com.client import Dispatch

    pythoncom.CoInitialize()
    voice = None
    try:
        if interrupted.is_set():
            return
        voice = Dispatch("SAPI.SpVoice")
        if token_id:
            for token in voice.GetVoices():
                if str(token.Id) == token_id:
                    voice.Voice = token
                    break
        voice.Speak(text, ASYNC | PLAIN_TEXT)
        while not voice.WaitUntilDone(100):
            if interrupted.is_set():
                voice.Speak("", ASYNC | PURGE)
                break
    finally:
        voice = None
        pythoncom.CoUninitialize()
