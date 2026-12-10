"""drivers/windows/win_api.py — Win32 helpers every driver shares (03 §6).

Window find/activate/focus, DPI-aware entry point, and the Alt-key foreground
trick (15 §3: Windows blocks SetForegroundWindow from background processes).
All coordinates are physical pixels — DPI awareness is set once in
`lifecycle.set_dpi_awareness()` at startup.
"""

from __future__ import annotations

import ctypes
import time
from ctypes import wintypes
from typing import Any

from fultos.core.logger import get_logger

log = get_logger("winapi")

user32 = ctypes.windll.user32

WNDENUMPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

# x64 prototypes (live bug, DECISIONS): without argtypes/restype ctypes passes
# HWND as a 32-bit int — handles get truncated, so EnumWindows callbacks see
# garbage and `list_windows()` came back empty on a busy desktop.
user32.EnumWindows.argtypes = [WNDENUMPROC, wintypes.LPARAM]
user32.EnumWindows.restype = wintypes.BOOL
user32.IsWindowVisible.argtypes = [wintypes.HWND]
user32.IsWindowVisible.restype = wintypes.BOOL
user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
user32.GetWindowTextW.restype = ctypes.c_int
user32.FindWindowW.argtypes = [wintypes.LPCWSTR, wintypes.LPCWSTR]
user32.FindWindowW.restype = wintypes.HWND
user32.GetForegroundWindow.argtypes = []
user32.GetForegroundWindow.restype = wintypes.HWND
user32.SetForegroundWindow.argtypes = [wintypes.HWND]
user32.SetForegroundWindow.restype = wintypes.BOOL
user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
user32.ShowWindow.restype = wintypes.BOOL
user32.IsIconic.argtypes = [wintypes.HWND]
user32.IsIconic.restype = wintypes.BOOL
user32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
user32.GetWindowRect.restype = wintypes.BOOL
user32.GetClientRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
user32.GetClientRect.restype = wintypes.BOOL
user32.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND, ctypes.c_int,
                                ctypes.c_int, ctypes.c_int, ctypes.c_int,
                                wintypes.UINT]
user32.SetWindowPos.restype = wintypes.BOOL

HWND_TOPMOST = -1
HWND_NOTOPMOST = -2
SWP_NOMOVE = 0x0002
SWP_NOSIZE = 0x0001
SWP_SHOWWINDOW = 0x0040
PROCESS_ALL_ACCESS = 0x1F0FFF
DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2 = ctypes.c_void_p(-4)


def set_dpi_awareness() -> None:
    """Per-monitor DPI awareness v2, fallback v1, fallback shcore (15 §2).

    Must run before any window/screenshot API call, or coordinates come back
    scaled and clicks land off-target.
    """
    try:
        ctypes.windll.user32.SetProcessDpiAwarenessContext(
            DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2
        )
        log.debug("DPI awareness: per-monitor v2")
        return
    except Exception:  # noqa: BLE001 — older Windows
        pass
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)  # PROCESS_PER_MONITOR_DPI_AWARE
        log.debug("DPI awareness: shcore per-monitor")
    except Exception:  # noqa: BLE001
        try:
            ctypes.windll.user32.SetProcessDPIAware()
            log.debug("DPI awareness: system")
        except Exception:  # noqa: BLE001
            log.warning("could not set DPI awareness — clicks may land off-target (15 §2)")


def _enum_windows(handler: Any) -> None:
    """Walk top-level windows, calling `handler(hwnd)` per window.

    The ctypes callback is guarded: an exception (bad hwnd, unexpected shape)
    would otherwise be swallowed by ctypes and silently end the enumeration —
    the observed "0 windows" live bug. A failure is logged, the walk continues.
    """
    def _wrapped(hwnd: int, _param: int) -> bool:
        try:
            return bool(handler(int(hwnd)))
        except Exception:  # noqa: BLE001 — never let a callback kill EnumWindows
            log.exception(f"EnumWindows callback failed for hwnd={hwnd}")
            return True  # keep enumerating

    user32.EnumWindows(WNDENUMPROC(_wrapped), 0)


def find_window(title: str | None = None, class_name: str | None = None) -> int | None:
    """First top-level window matching title (substring) or class name."""
    if class_name:
        hwnd = user32.FindWindowW(class_name, None)
        return int(hwnd) if hwnd else None
    if title is None:
        return None
    found: list[int] = []

    def _enum(hwnd: int) -> bool:
        if user32.IsWindowVisible(hwnd):
            if title.lower() in window_title(hwnd).lower():
                found.append(hwnd)
                return False
        return True

    _enum_windows(_enum)
    return found[0] if found else None


def foreground_window() -> int:
    return int(user32.GetForegroundWindow() or 0)


def window_title(hwnd: int) -> str:
    buf = ctypes.create_unicode_buffer(512)
    user32.GetWindowTextW(hwnd, buf, 512)
    return buf.value


def is_visible(hwnd: int) -> bool:
    return bool(user32.IsWindowVisible(hwnd))


def activate_window(hwnd: int, retries: int = 3, delay: float = 0.15) -> bool:
    """Bring a window to the foreground; Alt-key trick if Windows refuses (15 §3)."""
    for attempt in range(retries):
        try:
            if user32.IsIconic(hwnd):
                user32.ShowWindow(hwnd, 9)
        except Exception:  # noqa: BLE001
            pass
        user32.SetForegroundWindow(hwnd)
        if user32.GetForegroundWindow() == hwnd:
            return True
        # background-process workaround: fake input so the OS allows focus
        try:
            user32.keybd_event(0x12, 0, 0, 0)          # Alt down
            user32.keybd_event(0x12, 0, 0x0002, 0)      # Alt up
        except Exception:  # noqa: BLE001
            pass
        time.sleep(delay * (attempt + 1))
    ok = user32.GetForegroundWindow() == hwnd
    if not ok:
        log.warning(f"could not activate window hwnd={hwnd} (title={window_title(hwnd)!r})")
    return ok


def bring_to_front(hwnd: int) -> None:
    """Force topmost briefly so the window paints over others, then un-topmost."""
    user32.SetWindowPos(hwnd, HWND_TOPMOST, 0, 0, 0, 0, SWP_NOMOVE | SWP_NOSIZE | SWP_SHOWWINDOW)
    user32.SetWindowPos(hwnd, HWND_NOTOPMOST, 0, 0, 0, 0, SWP_NOMOVE | SWP_NOSIZE | SWP_SHOWWINDOW)


def rect(hwnd: int) -> tuple[int, int, int, int] | None:
    """Window rectangle (left, top, right, bottom) in physical pixels."""
    box = wintypes.RECT()
    if not user32.GetWindowRect(hwnd, ctypes.byref(box)):
        return None
    return (box.left, box.top, box.right, box.bottom)


def client_size(hwnd: int) -> tuple[int, int] | None:
    box = wintypes.RECT()
    if not user32.GetClientRect(hwnd, ctypes.byref(box)):
        return None
    return (box.right - box.left, box.bottom - box.top)


def list_windows() -> list[tuple[int, str]]:
    """All visible top-level windows: (hwnd, title) — for `windows.list_windows`."""
    found: list[tuple[int, str]] = []

    def _enum(hwnd: int) -> bool:
        if user32.IsWindowVisible(hwnd):
            title = window_title(hwnd)
            if title.strip():
                found.append((hwnd, title))
        return True

    _enum_windows(_enum)
    return found
