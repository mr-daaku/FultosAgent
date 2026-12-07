"""drivers/input/base.py — input-driver contract (03 §6).

Three interchangeable drivers behind one interface: `uia_driver` (preferred,
background-safe Invoke), `postmsg_driver` (background PostMessage) and
`sendinput_driver` (real input). `selector.py` walks them in 03 §6 order for
`input.mode: auto|uia|postmsg|real`.

Coordinates are physical pixels in virtual-desktop space (03 §6). Drivers are
synchronous — the ctypes/win32 calls are microseconds — tools may wrap them in
`asyncio.to_thread`. A driver that cannot perform an action raises
`Unsupported` so the chain falls through; `InputError` = every driver failed.
"""

from __future__ import annotations

from typing import ClassVar, Literal

Button = Literal["left", "right", "middle"]


class Unsupported(Exception):
    """This driver can't do that action — selector tries the next one."""


class InputError(Exception):
    """No driver in the chain could perform the action."""


class InputDriver:
    """One way of feeding input. Every action raises `Unsupported` by default."""

    name: ClassVar[str] = "?"
    #: True when the driver works without focus (background windows, 03 §6)
    background: ClassVar[bool] = False

    # --- mouse ------------------------------------------------------------
    def move(self, x: int, y: int) -> None:
        raise Unsupported(f"{self.name}: move")

    def click(self, x: int, y: int, button: Button = "left", clicks: int = 1) -> None:
        raise Unsupported(f"{self.name}: click")

    def drag(self, x0: int, y0: int, x1: int, y1: int, steps: int = 12) -> None:
        raise Unsupported(f"{self.name}: drag")

    def scroll(self, x: int, y: int, amount: int) -> None:
        raise Unsupported(f"{self.name}: scroll")

    # --- keyboard ---------------------------------------------------------
    def type_text(self, text: str) -> None:
        raise Unsupported(f"{self.name}: type_text")

    def press_key(self, key: str) -> None:
        raise Unsupported(f"{self.name}: press_key")

    def hotkey(self, *keys: str) -> None:
        raise Unsupported(f"{self.name}: hotkey")
