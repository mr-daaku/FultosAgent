"""drivers/input/sendinput_driver.py — real SendInput (03 §6 item 3).

Moves the real mouse (absolute, virtual-desktop coords), types Unicode text and
presses keys. Every action is one `SendInput` batch so apps see a coherent
input stream (15 §2). The owner's cursor is saved on the first mouse action
(`user_activity.save_cursor`) and restored by the tool layer when the task
ends; `selector.py pause=` waits for the owner to stop using the PC first.
"""

from __future__ import annotations

import ctypes
import time
from ctypes import wintypes

from fultos.drivers.input import user_activity
from fultos.drivers.input.base import Button, InputDriver, InputError, Unsupported
from fultos.drivers.screen import monitors

# --- constants --------------------------------------------------------------

INPUT_MOUSE, INPUT_KEYBOARD = 0, 1
MOUSEEVENTF_MOVE = 0x0001
MOUSEEVENTF_LEFTDOWN, MOUSEEVENTF_LEFTUP = 0x0002, 0x0004
MOUSEEVENTF_RIGHTDOWN, MOUSEEVENTF_RIGHTUP = 0x0008, 0x0010
MOUSEEVENTF_MIDDLEDOWN, MOUSEEVENTF_MIDDLEUP = 0x0020, 0x0040
MOUSEEVENTF_WHEEL = 0x0800
MOUSEEVENTF_VIRTUALDESK, MOUSEEVENTF_ABSOLUTE = 0x4000, 0x8000
KEYEVENTF_KEYUP, KEYEVENTF_UNICODE = 0x0002, 0x0004
WHEEL_DELTA = 120

#: button → (down flag, up flag)
_BUTTON_FLAGS: dict[str, tuple[int, int]] = {
    "left": (MOUSEEVENTF_LEFTDOWN, MOUSEEVENTF_LEFTUP),
    "right": (MOUSEEVENTF_RIGHTDOWN, MOUSEEVENTF_RIGHTUP),
    "middle": (MOUSEEVENTF_MIDDLEDOWN, MOUSEEVENTF_MIDDLEUP),
}

#: key name → virtual-key code (15 §3: tools speak names, not VK codes)
VK: dict[str, int] = {
    **{c: ord(c.upper()) for c in "abcdefghijklmnopqrstuvwxyz0123456789"},
    "enter": 0x0D, "return": 0x0D, "tab": 0x09, "esc": 0x1B, "escape": 0x1B,
    "space": 0x20, "backspace": 0x08, "delete": 0x2E, "del": 0x2E,
    "insert": 0x2D, "ins": 0x2D, "home": 0x24, "end": 0x23,
    "pageup": 0x21, "pagedown": 0x22, "up": 0x26, "down": 0x28,
    "left": 0x25, "right": 0x27, "ctrl": 0x11, "control": 0x11,
    "alt": 0x12, "shift": 0x10, "win": 0x5B, "cmd": 0x5B,
    "capslock": 0x14, "pause": 0x13, "printscreen": 0x2C,
    "multiply": 0x6A, "add": 0x6B, "subtract": 0x6D, "divide": 0x6F,
    **{f"f{i}": 0x70 + i - 1 for i in range(1, 13)},
}


def vk_for(key: str) -> int:
    """Key name → VK code; unknown names raise (never guess, 15 §3)."""
    code = VK.get(key.lower())
    if code is None:
        raise InputError(f"unknown key: {key!r} (try one of {len(VK)} known names)")
    return code


# --- ctypes plumbing --------------------------------------------------------


class MOUSEINPUT(ctypes.Structure):
    _fields_ = [("dx", wintypes.LONG), ("dy", wintypes.LONG),
                ("mouseData", wintypes.DWORD), ("dwFlags", wintypes.DWORD),
                ("time", wintypes.DWORD), ("dwExtraInfo", ctypes.c_size_t)]


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [("wVk", wintypes.WORD), ("wScan", wintypes.WORD),
                ("dwFlags", wintypes.DWORD), ("time", wintypes.DWORD),
                ("dwExtraInfo", ctypes.c_size_t)]


class _INPUTUNION(ctypes.Union):
    _fields_ = [("mi", MOUSEINPUT), ("ki", KEYBDINPUT)]


class INPUT(ctypes.Structure):
    _anonymous_ = ("u",)
    _fields_ = [("type", wintypes.DWORD), ("u", _INPUTUNION)]


user32 = ctypes.windll.user32
user32.SendInput.argtypes = [wintypes.UINT, ctypes.c_void_p, ctypes.c_int]
user32.SendInput.restype = wintypes.UINT


def _abs_coords(x: int, y: int) -> tuple[int, int]:
    """Physical pixel → 0..65535 absolute units over the virtual desktop."""
    left, top, width, height = monitors.virtual_bounds()
    width, height = max(width - 1, 1), max(height - 1, 1)
    return (int((x - left) * 65535 / width), int((y - top) * 65535 / height))


def _move_input(x: int, y: int) -> INPUT:
    dx, dy = _abs_coords(x, y)
    flags = MOUSEEVENTF_MOVE | MOUSEEVENTF_ABSOLUTE | MOUSEEVENTF_VIRTUALDESK
    return INPUT(type=INPUT_MOUSE,
                 mi=MOUSEINPUT(dx, dy, 0, flags, 0, 0))


def _button_input(flags: int, data: int = 0) -> INPUT:
    return INPUT(type=INPUT_MOUSE,
                 mi=MOUSEINPUT(0, 0, data, flags | MOUSEEVENTF_ABSOLUTE, 0, 0))


def _key_input(vk: int = 0, scan: int = 0, flags: int = 0) -> INPUT:
    return INPUT(type=INPUT_KEYBOARD,
                 ki=KEYBDINPUT(vk, scan, flags, 0, 0))


def _emit(inputs: list[INPUT]) -> None:
    """One SendInput batch; a partial send is an error, never silent (15 §2)."""
    if not inputs:
        return
    array = (INPUT * len(inputs))(*inputs)
    sent = user32.SendInput(len(inputs), ctypes.byref(array), ctypes.sizeof(INPUT))
    if sent != len(inputs):
        raise InputError(f"SendInput sent {sent}/{len(inputs)} (elevated target?)")


# --- driver -----------------------------------------------------------------


class SendInputDriver(InputDriver):
    """Real input: moves the real mouse, types Unicode, presses keys."""

    name = "sendinput"
    background = False  # needs the desktop session, not focus

    def move(self, x: int, y: int) -> None:
        user_activity.save_cursor()
        _emit([_move_input(int(x), int(y))])

    def click(self, x: int, y: int, button: Button = "left", clicks: int = 1) -> None:
        flags = _BUTTON_FLAGS.get(button)
        if flags is None:
            raise Unsupported(f"sendinput: unknown button {button!r}")
        user_activity.save_cursor()
        down, up = flags
        inputs = [_move_input(int(x), int(y))]
        for i in range(max(clicks, 1)):
            if i:
                time.sleep(0.01)  # give Windows a double-click window
            inputs += [_button_input(down), _button_input(up)]
        _emit(inputs)

    def scroll(self, x: int, y: int, amount: int) -> None:
        user_activity.save_cursor()
        notches = max(min(int(amount), 10), -10)  # ±10 notches per action
        _emit([_move_input(int(x), int(y)),
               _button_input(MOUSEEVENTF_WHEEL, -notches * WHEEL_DELTA)])

    def drag(self, x0: int, y0: int, x1: int, y1: int, steps: int = 12) -> None:
        """Press-drag with interpolated moves — one coherent input stream."""
        flags = _BUTTON_FLAGS["left"]
        down, up = flags
        steps = max(int(steps), 2)
        inputs = [_move_input(int(x0), int(y0)), _button_input(down)]
        for i in range(1, steps + 1):
            t = i / steps
            inputs.append(_move_input(int(x0 + (x1 - x0) * t),
                                      int(y0 + (y1 - y0) * t)))
            if i < steps:
                time.sleep(0.008)  # let the target app process the drag path
        inputs.append(_button_input(up))
        user_activity.save_cursor()
        _emit(inputs)

    def type_text(self, text: str) -> None:
        inputs: list[INPUT] = []
        for char in text:
            if char in ("\n", "\r"):  # a newline must submit, not insert LF
                inputs += [_key_input(vk=vk_for("enter")),
                           _key_input(vk=vk_for("enter"), flags=KEYEVENTF_KEYUP)]
                continue
            inputs += [_key_input(scan=ord(char), flags=KEYEVENTF_UNICODE),
                       _key_input(scan=ord(char),
                                  flags=KEYEVENTF_UNICODE | KEYEVENTF_KEYUP)]
        _emit(inputs)

    def press_key(self, key: str) -> None:
        vk = vk_for(key)
        _emit([_key_input(vk=vk), _key_input(vk=vk, flags=KEYEVENTF_KEYUP)])

    def hotkey(self, *keys: str) -> None:
        if len(keys) < 2:
            return self.press_key(keys[0]) if keys else None
        vks = [vk_for(k) for k in keys]
        _emit([_key_input(vk=vk) for vk in vks]
              + [_key_input(vk=vk, flags=KEYEVENTF_KEYUP) for vk in reversed(vks)])


TOOL = SendInputDriver()
