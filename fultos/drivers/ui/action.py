"""Resolve native controls and invoke only revalidated accessibility elements."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import psutil
import win32gui

from fultos.drivers.input import selector
from fultos.drivers.ui import index
from fultos.drivers.windows import start_menu, uia_walk, win_api, win_state


class ControlChanged(OSError):
    """The selector disappeared before any input was delivered."""


def app_name(hwnd: int) -> str:
    try:
        return psutil.Process(win_state.window_pid(hwnd)).name().casefold()
    except (psutil.Error, ValueError):
        return ""


def target_window(app: str | None, hwnd: int | None) -> int:
    if hwnd:
        return hwnd if win_api.is_visible(hwnd) else 0
    if not app:
        return win_api.foreground_window()
    if app == "Taskbar":
        return int(win32gui.FindWindow("Shell_TrayWnd", None))
    windows = start_menu.open_windows(app)
    if len(windows) == 1:
        return windows[0][0]
    front = win_api.foreground_window()
    return front if any(window == front for window, _ in windows) else 0


def currently_at(hwnd: int, pid: int, target: index.Element) -> bool:
    x, y = target.center
    left, top, right, bottom = target.rect
    if win_state.window_pid(hwnd) != pid or right <= left or bottom <= top:
        return False
    if selector.window_at(x, y) != hwnd:
        return False
    with uia_walk.automation_thread():
        node = index.reacquire(hwnd, target)
        if not node:
            return False
        rect = node.CurrentBoundingRectangle
        return (rect.left, rect.top, rect.right, rect.bottom) == target.rect


def invoke(hwnd: int, pid: int, target: index.Element) -> str:
    from pywinauto.uia_defines import NoPatternInterfaceError, get_elem_interface

    if win_state.window_pid(hwnd) != pid:
        raise OSError("The target window changed.")
    methods = {
        "Invoke": "Invoke", "Toggle": "Toggle", "SelectionItem": "Select",
        "ExpandCollapse": "Expand",
    }
    order = ("ExpandCollapse", "Invoke", "Toggle", "SelectionItem") if target.role in {
        "MenuItem", "TreeItem", "ComboBox",
    } else ("Toggle", "SelectionItem", "Invoke", "ExpandCollapse")
    with uia_walk.automation_thread():
        node = index.reacquire(hwnd, target)
        if node is None:
            raise ControlChanged("The control changed before input.")
        for pattern in order:
            if pattern not in target.patterns:
                continue
            try:
                interface = get_elem_interface(node, pattern)
            except NoPatternInterfaceError:
                continue
            if pattern == "ExpandCollapse" and interface.CurrentExpandCollapseState != 0:
                continue
            getattr(interface, methods[pattern])()
            return f"uia:{pattern}"
    return ""


@dataclass(frozen=True, slots=True)
class View:
    snapshot: index.Snapshot
    windows: tuple[tuple[int, str], ...]
    foreground: int

    @classmethod
    def read(cls, hwnd: int, *, fresh: bool = False) -> View:
        return cls(index.snapshot(hwnd, fresh=fresh), tuple(sorted(win_api.list_windows())),
                   win_api.foreground_window())

    def change(self, target: index.Element | None, before: View) -> str | None:
        if self.snapshot.pid != before.snapshot.pid:
            return None
        if self.snapshot.title != before.snapshot.title:
            return "Window title changed."
        if any(entry not in before.windows and (
            win_state.window_pid(entry[0]) == self.snapshot.pid
            or win32gui.GetWindow(entry[0], win32gui.GW_OWNER) == self.snapshot.hwnd
        ) for entry in self.windows):
            return "A new window or dialog appeared."
        rows = self.snapshot.elements
        previous: tuple[Any, ...] = tuple(
            (e.path, e.name, e.enabled, e.state) for e in before.snapshot.elements if e.actionable
        )
        current = tuple((e.path, e.name, e.enabled, e.state) for e in rows if e.actionable)
        if current != previous:
            return "Accessible control state changed."
        if target and target.name == "Start" and start_menu.active_surface():
            return "Start menu opened."
        return None
