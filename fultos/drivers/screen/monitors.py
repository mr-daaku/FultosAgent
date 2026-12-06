"""drivers/screen/monitors.py — physical-pixel monitor geometry (03 §6, 15 §2).

All app coordinates are physical pixels in virtual-desktop space. The process must
be DPI-aware (`lifecycle.set_dpi_awareness()` at startup) or mss/win32 report scaled
values; this module is the single place that knows the monitor layout, so a click
landing off-target (15 §2) is debugged here.
"""

from __future__ import annotations

from dataclasses import dataclass

from fultos.core.logger import get_logger

log = get_logger("screen")

# GetSystemMetrics indices for the virtual screen (union of all monitors)
_SM_X, _SM_Y, _SM_CX, _SM_CY = 76, 77, 78, 79


@dataclass(frozen=True)
class Monitor:
    """One display in physical pixels (left/top can be negative)."""

    index: int
    left: int
    top: int
    width: int
    height: int

    @property
    def right(self) -> int:
        return self.left + self.width

    @property
    def bottom(self) -> int:
        return self.top + self.height

    @property
    def center(self) -> tuple[int, int]:
        return (self.left + self.width // 2, self.top + self.height // 2)

    def contains(self, x: int, y: int) -> bool:
        return self.left <= x < self.right and self.top <= y < self.bottom


def list_monitors() -> list[Monitor]:
    """All displays, physical px (mss skips its index-0 'everything' entry)."""
    import mss  # lazy: only capture paths pay for it

    with mss.MSS() as sct:
        boxes = list(sct.monitors[1:])
    monitors = [
        Monitor(i + 1, m["left"], m["top"], m["width"], m["height"])
        for i, m in enumerate(boxes)
    ]
    log.debug(f"monitors: {[(m.index, m.left, m.top, m.width, m.height) for m in monitors]}")
    return monitors


def virtual_bounds() -> tuple[int, int, int, int]:
    """Union of all displays: (left, top, width, height) in physical pixels."""
    import win32api

    return (
        win32api.GetSystemMetrics(_SM_X),
        win32api.GetSystemMetrics(_SM_Y),
        win32api.GetSystemMetrics(_SM_CX),
        win32api.GetSystemMetrics(_SM_CY),
    )


def monitor_at(x: int, y: int) -> Monitor | None:
    """The display containing the point (first match wins on exact borders)."""
    for monitor in list_monitors():
        if monitor.contains(x, y):
            return monitor
    return None


def is_on_screen(x: int, y: int) -> bool:
    left, top, width, height = virtual_bounds()
    return left <= x < left + width and top <= y < top + height


def clamp(x: int, y: int) -> tuple[int, int]:
    """Pull a point back inside the virtual screen (off-screen clicks → edge)."""
    left, top, width, height = virtual_bounds()
    return (min(max(x, left), left + width - 1), min(max(y, top), top + height - 1))


def dpi_scale(x: int, y: int) -> float:
    """Per-monitor DPI scale at a point (1.0 = 100%). Best effort, never raises."""
    try:
        import ctypes
        from ctypes import wintypes

        point = wintypes.POINT(int(x), int(y))
        monitor = ctypes.windll.user32.MonitorFromPoint(point, 2)  # MONITOR_DEFAULTTONEAREST
        dpi = wintypes.UINT()
        # shcore.GetDpiForMonitor(hmon, MDT_EFFECTIVE_DPI=0, dpiX, dpiY)
        if ctypes.windll.shcore.GetDpiForMonitor(monitor, 0, ctypes.byref(dpi), None) == 0:
            return round(dpi.value / 96.0, 3)
    except Exception:  # noqa: BLE001 — older Windows / non-aware process
        pass
    return 1.0
