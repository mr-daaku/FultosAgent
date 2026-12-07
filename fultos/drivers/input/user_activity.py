"""drivers/input/user_activity.py — is the owner at the keyboard? (03 §6).

`GetLastInputInfo` gives global idle time: the real-mouse driver pauses when
the owner is active so the agent never fights the human for the cursor.
Also holds the owner's cursor save/restore — 03 §6: sendinput "saves and
restores the owner's cursor position".
"""

from __future__ import annotations

import ctypes
import time
from ctypes import wintypes

from fultos.core.logger import get_logger

log = get_logger("mouse")

#: owner counts as "active" when they moved/typed inside this window (s)
IDLE_THRESHOLD_S = 2.0
#: how long the agent waits for the owner to pause before acting (s)
WAIT_TIMEOUT_S = 2.0

user32 = ctypes.windll.user32
kernel32 = ctypes.windll.kernel32


class LASTINPUTINFO(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.UINT), ("dwTime", wintypes.DWORD)]


user32.GetLastInputInfo.argtypes = [ctypes.POINTER(LASTINPUTINFO)]
user32.GetLastInputInfo.restype = wintypes.BOOL
user32.GetCursorPos.argtypes = [ctypes.POINTER(wintypes.POINT)]
user32.GetCursorPos.restype = wintypes.BOOL
user32.SetCursorPos.argtypes = [ctypes.c_int, ctypes.c_int]
user32.SetCursorPos.restype = wintypes.BOOL

_saved: tuple[int, int] | None = None


def idle_seconds() -> float:
    """Seconds since the owner's last input (0 if the API fails)."""
    info = LASTINPUTINFO()
    info.cbSize = ctypes.sizeof(LASTINPUTINFO)
    if not user32.GetLastInputInfo(ctypes.byref(info)):
        return 0.0
    # GetTickCount wraps every ~49.7 days → a wrapped value reads as "just now"
    elapsed = (kernel32.GetTickCount() - info.dwTime) & 0xFFFFFFFF
    return min(elapsed, 2**31) / 1000.0


def owner_active(threshold_s: float = IDLE_THRESHOLD_S) -> bool:
    """True when the owner used input less than `threshold_s` ago."""
    return idle_seconds() < threshold_s


def wait_until_idle(timeout: float = WAIT_TIMEOUT_S, poll_s: float = 0.05) -> bool:
    """Block until the owner stops inputting (or `timeout`). True = idle."""
    deadline = time.monotonic() + timeout
    while owner_active():
        if time.monotonic() >= deadline:
            log.debug("owner still active after timeout — proceeding")
            return False
        time.sleep(poll_s)
    return True


def cursor_pos() -> tuple[int, int]:
    point = wintypes.POINT()
    if not user32.GetCursorPos(ctypes.byref(point)):
        return (0, 0)
    return (int(point.x), int(point.y))


def save_cursor() -> None:
    """Remember the owner's cursor once (sendinput's first mouse action)."""
    global _saved
    if _saved is None:
        _saved = cursor_pos()


def restore_cursor() -> bool:
    """Put the cursor back where the owner left it. False when nothing saved."""
    global _saved
    if _saved is None:
        return False
    x, y = _saved
    _saved = None
    return bool(user32.SetCursorPos(x, y))
