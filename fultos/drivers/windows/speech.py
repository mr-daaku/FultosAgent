"""Play speech on the default Windows audio device using SAPI."""

from __future__ import annotations

import sys
from importlib.util import find_spec
from threading import Event

ASYNC = 1
PURGE = 2
PLAIN_TEXT = 16


def available() -> bool:
    return sys.platform == "win32" and find_spec("win32com") is not None


def speak(text: str, interrupted: Event) -> None:
    import pythoncom
    from win32com.client import Dispatch

    pythoncom.CoInitialize()
    voice = None
    try:
        if interrupted.is_set():
            return
        voice = Dispatch("SAPI.SpVoice")
        voice.Speak(text, ASYNC | PLAIN_TEXT)
        while not voice.WaitUntilDone(100):
            if interrupted.is_set():
                voice.Speak("", ASYNC | PURGE)
                break
    finally:
        voice = None
        pythoncom.CoUninitialize()
