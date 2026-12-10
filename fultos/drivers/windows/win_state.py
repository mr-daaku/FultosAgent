"""drivers/windows/win_state.py — window state operations (03 §6).

Split out of `win_api.py` (200-line cap): minimize/maximize via ShowWindow,
graceful close via PostMessage(WM_CLOSE) — never a kill, so apps can prompt
about unsaved work (11 §3 lists `close_app with unsaved` as HIGH) — and
`windows_for_pid` so `windows.close_app` can find every window of a process.
"""

from __future__ import annotations

import ctypes
from ctypes import wintypes
from typing import Any

from fultos.core.logger import get_logger
from fultos.drivers.windows import win_api

log = get_logger("winapi")

user32 = win_api.user32  # shared handle — win_api declares the common prototypes
user32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT,
                                wintypes.WPARAM, wintypes.LPARAM]
user32.PostMessageW.restype = wintypes.BOOL
user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND,
                                            ctypes.POINTER(wintypes.DWORD)]
user32.GetWindowThreadProcessId.restype = wintypes.DWORD
user32.GetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int]
user32.GetWindowLongW.restype = ctypes.c_long
user32.SetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_long]
user32.SetWindowLongW.restype = ctypes.c_long

WM_CLOSE = 0x0010
SW_MINIMIZE, SW_MAXIMIZE, SW_RESTORE = 6, 3, 9
GWL_EXSTYLE = -20

_enum_windows = win_api._enum_windows  # same guarded callback walk (bugfix)


def add_extended_style(hwnd: int, flags: int) -> None:
    style = user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
    user32.SetWindowLongW(hwnd, GWL_EXSTYLE, style | flags)


def minimize(hwnd: int) -> bool:
    """Minimize a window (ShowWindow SW_MINIMIZE)."""
    return bool(user32.ShowWindow(hwnd, SW_MINIMIZE))


def maximize(hwnd: int) -> bool:
    """Maximize a window (ShowWindow SW_MAXIMIZE)."""
    return bool(user32.ShowWindow(hwnd, SW_MAXIMIZE))


def restore(hwnd: int) -> bool:
    """Restore a minimized/maximized window (SW_RESTORE)."""
    return bool(user32.ShowWindow(hwnd, SW_RESTORE))


def close_window(hwnd: int) -> bool:
    """Ask a window to close gracefully (WM_CLOSE — app may prompt, 11 §3)."""
    ok = bool(user32.PostMessageW(wintypes.HWND(hwnd), WM_CLOSE, 0, 0))
    if not ok:
        log.warning(f"WM_CLOSE refused for hwnd={hwnd}")
    return ok


def window_pid(hwnd: int) -> int:
    """Owning process id of a window (0 when the API fails)."""
    pid = wintypes.DWORD(0)
    user32.GetWindowThreadProcessId(wintypes.HWND(hwnd), ctypes.byref(pid))
    return int(pid.value)


def top_level(hwnd: int) -> int:
    from win32gui import GetAncestor

    return int(GetAncestor(hwnd, 2) or hwnd)


def windows_for_pid(pid: int) -> list[int]:
    """Visible top-level windows owned by `pid` — for `windows.close_app`."""
    found: list[int] = []

    def _walk(hwnd: int) -> bool:
        if user32.IsWindowVisible(hwnd) and window_pid(hwnd) == int(pid):
            found.append(hwnd)
        return True

    _enum_windows(_walk)
    return found


def overlay_target(hwnd: int) -> tuple[int, int] | None:
    """Center of the window — where the overlay cursor should glide first."""
    box = win_api.rect(hwnd)
    if box is None:
        return None
    left, top, right, bottom = box
    return ((left + right) // 2, (top + bottom) // 2)


def resolve_window(args: Any) -> int | None:
    """`hwnd` if given, else first visible window whose title contains the
    needle. Shared by every window-targeting tool (06 §2: look before act)."""
    hwnd = getattr(args, "hwnd", None)
    if hwnd:
        return int(hwnd)
    needle = getattr(args, "title_contains", None)
    if not needle:
        return None
    return win_api.find_window(title=str(needle))
