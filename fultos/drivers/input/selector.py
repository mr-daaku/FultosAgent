"""drivers/input/selector.py — driver chain per input.mode (03 §6, 15 §3).

`auto` tries uia → postmsg → sendinput per action; the explicit modes run
exactly one driver. Success logs `<action> via <driver>` into logs/mouse.log
(15 §3: "Click does nothing → mouse.log ('via …')"). `pause=True` waits for
the owner to stop using the PC before the real-mouse driver acts (03 §6:
sendinput "pauses if owner is active").
"""

from __future__ import annotations

from contextvars import ContextVar
from threading import Event
from typing import Any

from fultos.core.logger import get_logger
from fultos.drivers.input import postmsg_driver, sendinput_driver, uia_driver, user_activity
from fultos.drivers.input.base import InputDriver, InputError, Unsupported

log = get_logger("mouse")

DRIVERS: dict[str, InputDriver] = {
    "uia": uia_driver.TOOL,
    "postmsg": postmsg_driver.TOOL,
    "sendinput": sendinput_driver.TOOL,
}

#: 03 §6: auto = 1 → 2 → 3; explicit modes run exactly that driver
CHAINS: dict[str, tuple[str, ...]] = {
    "auto": ("uia", "postmsg", "sendinput"),
    "uia": ("uia",),
    "postmsg": ("postmsg",),
    "real": ("sendinput",),
}

#: actions that move the real mouse → owner may need to pause first
MOVES_MOUSE = frozenset({"move", "click", "scroll"})
KEYBOARD_ACTIONS = frozenset({"type_text", "press_key", "hotkey"})
shutdown_event: ContextVar[Event | None] = ContextVar("input_shutdown_event", default=None)


def window_at(x: int, y: int) -> int:
    """Get the top-level window that receives mouse input at a screen point."""
    import win32gui

    hwnd = win32gui.WindowFromPoint((x, y))
    return win32gui.GetAncestor(hwnd, 2) if hwnd else 0  # GA_ROOT


def _chromium_pointer(action: str, coords: dict[str, Any]) -> bool:
    if action not in {"click", "scroll"} or "x" not in coords or "y" not in coords:
        return False
    import win32gui

    try:
        hwnd = window_at(coords["x"], coords["y"])
        return bool(hwnd and win32gui.GetClassName(hwnd).startswith("Chrome_WidgetWin_"))
    except win32gui.error:
        return False


def chain_for(mode: str) -> tuple[str, ...]:
    """Ordered driver names for `input.mode` (unknown mode = auto, 03 §6)."""
    return CHAINS.get(mode, CHAINS["auto"])


def perform(action: str, *, mode: str = "auto", pause: bool = False,
            args: tuple[Any, ...] = (), **kwargs: Any) -> str:
    """Run `action(*args, **kwargs)` on the first driver that can; return name.

    Positional `args` exist for variadic driver methods (`hotkey(*keys)`).
    Raises `InputError` when every driver in the chain refused or failed —
    the caller (tool) turns that into an owner-facing error message.
    """
    last: Exception | None = None
    stopping = shutdown_event.get()
    foreground_keys = mode == "auto" and action in KEYBOARD_ACTIONS
    skip_posted = foreground_keys or (mode == "auto" and _chromium_pointer(action, kwargs))
    for name in chain_for(mode):
        if skip_posted and name == "postmsg":
            continue  # Posting can succeed even when the focused control ignores the input.
        if pause and name == "sendinput" and (foreground_keys or action in MOVES_MOUSE):
            user_activity.wait_until_idle()  # never fight the human (03 §6)
        if stopping is not None and stopping.is_set():
            raise InputError("Input cancelled during agent shutdown.")
        method = getattr(DRIVERS[name], action, None)
        if method is None:
            continue
        try:
            method(*args, **kwargs)
        except Unsupported as exc:
            last = exc
            log.debug(f"{action} skipped by {name}: {exc}")
        except Exception as exc:  # noqa: BLE001 — one bad driver ≠ dead task
            last = exc
            log.warning(f"{action} via {name} failed: {type(exc).__name__}: {exc}")
        else:
            log.info(f"{action} via {name}")
            return name
    raise InputError(f"{action} failed (mode={mode}) — last driver: {last}")
