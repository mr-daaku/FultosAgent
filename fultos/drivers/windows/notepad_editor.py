"""Focus a blank Notepad document, type into it, and read the text back."""

from __future__ import annotations

from collections.abc import Callable
from time import monotonic, sleep
from typing import TypeVar

from fultos.core import latency
from fultos.core.logger import get_logger
from fultos.drivers.input import selector, user_activity
from fultos.drivers.input.base import InputError
from fultos.drivers.windows import builtin_apps, start_menu, uia_walk, win_api

T = TypeVar("T")
log = get_logger("windows")


def wait_for(probe: Callable[[], T | None], seconds: float) -> T | None:
    deadline = monotonic() + seconds
    while True:
        if (result := probe()) is not None or monotonic() >= deadline:
            return result
        sleep(0.10)


def _normalized(value: str) -> str:
    return value.replace("\r\n", "\n").replace("\r", "\n").rstrip("\n")


def _editor(hwnd: int, *, focus: bool = False, set_text: str | None = None) -> str | None:
    from comtypes import COMError
    from pywinauto.uia_defines import NoPatternInterfaceError, get_elem_interface

    with uia_walk.automation_thread():
        root = uia_walk._root(hwnd)
        for kind in ("Document", "Edit"):
            for control in root.descendants(control_type=kind)[:12]:
                cls = control.class_name.casefold()
                if ("richedit" not in cls and control.automation_id not in {"TextEditor", "15"}
                        or control.element.CurrentIsOffscreen or not control.enabled):
                    continue
                try:
                    pattern = get_elem_interface(control.element, "Text")
                    value = _normalized(pattern.DocumentRange.GetText(8192) or "")
                except (COMError, NoPatternInterfaceError, AttributeError):
                    continue
                if set_text is not None and not value:
                    return _set_value(control.element, set_text)
                if focus:
                    control.element.SetFocus()
                    if not control.element.CurrentHasKeyboardFocus:
                        return None
                return value
    return None


def _set_value(element: object, text: str) -> str | None:
    from comtypes import COMError
    from pywinauto.uia_defines import NoPatternInterfaceError, get_elem_interface

    stopping = selector.shutdown_event.get()
    if stopping and stopping.is_set():
        raise InputError("Notepad input cancelled during agent shutdown.")
    try:
        value = get_elem_interface(element, "Value")
        if value.CurrentIsReadOnly or _normalized(value.CurrentValue or ""):
            return None
        value.SetValue(text)
        return _normalized(value.CurrentValue or "")
    except (COMError, NoPatternInterfaceError, AttributeError):
        return None


def write(text: str, mode: str, pause: bool) -> tuple[int, str]:
    def window() -> tuple[int, str] | None:
        return next(iter(start_menu.open_windows("Notepad")), None)

    existing = window()
    if existing is None:
        with latency.measure("app_load", "Notepad"):
            existing = wait_for(window, 4) if builtin_apps.launch("Notepad") else None
        if existing is None:
            raise OSError("Could not open and identify Notepad.")
    hwnd, title = existing
    if pause and mode in {"auto", "real"}:
        user_activity.wait_until_idle()
    if win_api.foreground_window() != hwnd and not win_api.activate_window(hwnd):
        raise OSError("Could not focus Notepad.")
    content = wait_for(lambda: _editor(hwnd), 2)
    if content is None:
        raise RuntimeError("Could not identify the Notepad editor.")
    if content:
        selector.perform("hotkey", mode=mode, args=("ctrl", "n"))
    blank = wait_for(lambda: True if _editor(hwnd) == "" else None, 1.5)
    if not blank or win_api.foreground_window() != hwnd:
        raise RuntimeError("Could not verify a blank Notepad editor for the new text.")
    expected = _normalized(text)
    if mode in {"auto", "uia"} and _editor(hwnd, set_text=text) == expected:
        if wait_for(lambda: True if _editor(hwnd) == expected else None, 1):
            log.info("Notepad editor value verified via UI Automation")
            return hwnd, title
    if mode == "uia" or _editor(hwnd, focus=True) != "" or win_api.foreground_window() != hwnd:
        raise RuntimeError("Could not safely enter text in a blank Notepad editor.")
    selector.perform("type_text", mode=mode, text=text)
    if not wait_for(lambda: True if _editor(hwnd) == expected else None, 2):
        raise RuntimeError("The requested text could not be read back from Notepad.")
    log.info("Notepad editor text verified after typing")
    return hwnd, title
