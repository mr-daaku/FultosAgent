"""drivers/input/postmsg_driver.py — background PostMessage input (03 §6 item 2).

Posts WM_MOUSEMOVE / WM_LBUTTONDOWN+UP / WM_MOUSEWHEEL / WM_CHAR / WM_KEYDOWN to
the window under the point (screen → client via ScreenToClient), so it works
without focus. Many modern apps (Electron, games) ignore posted input — those
actions fail with `Unsupported` and the chain falls through to
`sendinput_driver` (15 §3).
"""

from __future__ import annotations

import ctypes
from ctypes import wintypes

from fultos.drivers.input.base import Button, InputDriver, Unsupported
from fultos.drivers.input.sendinput_driver import WHEEL_DELTA, vk_for
from fultos.drivers.windows import win_api

WM_KEYDOWN, WM_KEYUP, WM_CHAR = 0x0100, 0x0101, 0x0102
WM_MOUSEMOVE = 0x0200
WM_LBUTTONDOWN, WM_LBUTTONUP = 0x0201, 0x0202
WM_RBUTTONDOWN, WM_RBUTTONUP = 0x0204, 0x0205
WM_MBUTTONDOWN, WM_MBUTTONUP = 0x0207, 0x0208
WM_MOUSEWHEEL = 0x020A

_BUTTONS: dict[str, tuple[int, int]] = {
    "left": (WM_LBUTTONDOWN, WM_LBUTTONUP),
    "right": (WM_RBUTTONDOWN, WM_RBUTTONUP),
    "middle": (WM_MBUTTONDOWN, WM_MBUTTONUP),
}

#: keys whose VK needs the extended bit in lparam (arrows, nav cluster)
_EXTENDED = frozenset({0x21, 0x22, 0x23, 0x24, 0x25, 0x26, 0x27, 0x28, 0x2D, 0x2E})


class POINT(ctypes.Structure):
    _fields_ = [("x", wintypes.LONG), ("y", wintypes.LONG)]


user32 = win_api.user32  # shared handle — win_api declares the common prototypes
user32.WindowFromPoint.argtypes = [POINT]  # passed by value
user32.WindowFromPoint.restype = wintypes.HWND
user32.ScreenToClient.argtypes = [wintypes.HWND, ctypes.POINTER(POINT)]
user32.ScreenToClient.restype = wintypes.BOOL
user32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT,
                                wintypes.WPARAM, wintypes.LPARAM]
user32.PostMessageW.restype = wintypes.BOOL


def _lparam(x: int, y: int) -> int:
    """MAKELPARAM — signed screen/client coords pack into the two words."""
    return ((y & 0xFFFF) << 16) | (x & 0xFFFF)


def _hwnd_at(x: int, y: int) -> int:
    hwnd = user32.WindowFromPoint(POINT(int(x), int(y)))
    if not hwnd:
        raise Unsupported("postmsg: no window at point")
    return int(hwnd)


def _client(hwnd: int, x: int, y: int) -> tuple[int, int]:
    point = POINT(int(x), int(y))
    if not user32.ScreenToClient(wintypes.HWND(hwnd), ctypes.byref(point)):
        raise Unsupported("postmsg: ScreenToClient failed")
    return int(point.x), int(point.y)


def _post(hwnd: int, msg: int, wparam: int = 0, lparam: int = 0) -> None:
    ok = user32.PostMessageW(wintypes.HWND(hwnd), msg, wparam, lparam)
    if not ok:
        raise Unsupported(f"postmsg: PostMessage 0x{msg:04X} refused")


def _foreground() -> int:
    hwnd = user32.GetForegroundWindow()
    if not hwnd:
        raise Unsupported("postmsg: no foreground window")
    return int(hwnd)


def _key_lparam(vk: int, *, up: bool) -> int:
    lparam = 1 | (vk << 16) | ((1 << 24) if vk in _EXTENDED else 0)
    return lparam | 0xC0000000 if up else lparam


class PostMsgDriver(InputDriver):
    """Background input via posted messages — no focus, no cursor movement."""

    name = "postmsg"
    background = True

    def move(self, x: int, y: int) -> None:
        hwnd = _hwnd_at(x, y)
        cx, cy = _client(hwnd, x, y)
        _post(hwnd, WM_MOUSEMOVE, 0, _lparam(cx, cy))

    def click(self, x: int, y: int, button: Button = "left", clicks: int = 1) -> None:
        pair = _BUTTONS.get(button)
        if pair is None:
            raise Unsupported(f"postmsg: unknown button {button!r}")
        hwnd = _hwnd_at(x, y)
        cx, cy = _client(hwnd, x, y)
        lparam = _lparam(cx, cy)
        down, up = pair
        _post(hwnd, WM_MOUSEMOVE, 0, lparam)
        for _ in range(max(clicks, 1)):
            _post(hwnd, down, 0, lparam)
            _post(hwnd, up, 0, lparam)

    def scroll(self, x: int, y: int, amount: int) -> None:
        hwnd = _hwnd_at(x, y)
        cx, cy = _client(hwnd, x, y)
        _post(hwnd, WM_MOUSEMOVE, 0, _lparam(cx, cy))
        notches = max(min(int(amount), 10), -10)
        # WM_MOUSEWHEEL: delta in HIWORD(wparam), SCREEN coords in lparam
        _post(hwnd, WM_MOUSEWHEEL, ((-notches * WHEEL_DELTA) & 0xFFFF) << 16,
              _lparam(int(x), int(y)))

    def drag(self, x0: int, y0: int, x1: int, y1: int, steps: int = 12) -> None:
        """Posted press-drag: move → LBUTTONDOWN → path moves → LBUTTONUP."""
        hwnd = _hwnd_at(x0, y0)
        if _hwnd_at(x1, y1) != hwnd:
            raise Unsupported("postmsg: drag crosses two windows")
        steps = max(int(steps), 2)
        _post(hwnd, WM_MOUSEMOVE, 0, _lparam(*_client(hwnd, x0, y0)))
        _post(hwnd, WM_LBUTTONDOWN, 0, _lparam(*_client(hwnd, x0, y0)))
        for i in range(1, steps + 1):
            t = i / steps
            x, y = int(x0 + (x1 - x0) * t), int(y0 + (y1 - y0) * t)
            _post(hwnd, WM_MOUSEMOVE, 0, _lparam(*_client(hwnd, x, y)))
        _post(hwnd, WM_LBUTTONUP, 0, _lparam(*_client(hwnd, x1, y1)))

    def type_text(self, text: str) -> None:
        hwnd = _foreground()  # posted chars land in whatever the owner focuses
        for char in text:
            if char in ("\n", "\r"):
                self.press_key("enter")
                continue
            _post(hwnd, WM_CHAR, ord(char), 1)

    def press_key(self, key: str) -> None:
        hwnd = _foreground()
        vk = vk_for(key)
        _post(hwnd, WM_KEYDOWN, vk, _key_lparam(vk, up=False))
        _post(hwnd, WM_KEYUP, vk, _key_lparam(vk, up=True))

    def hotkey(self, *keys: str) -> None:
        if len(keys) < 2:
            return self.press_key(keys[0]) if keys else None
        hwnd = _foreground()
        vks = [vk_for(k) for k in keys]
        for vk in vks:
            _post(hwnd, WM_KEYDOWN, vk, _key_lparam(vk, up=False))
        for vk in reversed(vks):
            _post(hwnd, WM_KEYUP, vk, _key_lparam(vk, up=True))


TOOL = PostMsgDriver()
