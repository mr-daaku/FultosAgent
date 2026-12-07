"""Locate visible Start controls and confirm that an app window opened."""

from __future__ import annotations

import re
from typing import Any

import psutil
import win32gui

from fultos.drivers.screen import monitors
from fultos.drivers.windows import uia_walk, win_api, win_state

_ALIASES = {
    "vs code": "Visual Studio Code",
    "vscode": "Visual Studio Code",
    "code": "Visual Studio Code",
    "code.exe": "Visual Studio Code",
    "notpaid": "Notepad",
    "notepad": "Notepad",
    "notepad.exe": "Notepad",
    "calc": "Calculator",
    "calc.exe": "Calculator",
    "chrome": "Google Chrome",
    "edge": "Microsoft Edge",
    "browser": "Microsoft Edge",
    "web browser": "Microsoft Edge",
    "explorer": "File Explorer",
}
_PROCESSES = {
    "visual studio code": ("code.exe",),
    "notepad": ("notepad.exe",),
    "calculator": ("calculatorapp.exe", "calculator.exe"),
    "file explorer": ("explorer.exe",),
}
_SURFACES = frozenset({
    "startmenuexperiencehost.exe", "searchhost.exe", "searchapp.exe", "searchui.exe",
})
_OPEN = re.compile(
    r"(?:please )?(?:(?:open|launch|start) (?:app )?(.+?)|"
    r"(.+?) (?:open(?: karo| kro| kar do| kar de| kr do| karna)?|kholo|khol do|kholna|chalao))"
    r"(?: please)?",
    re.IGNORECASE,
)
_NAME = re.compile(r"[\w .&()+-]{1,72}")
_COMPOUND = re.compile(r"\b(?:and|then|aur|using|with|via|se|ke baad|kar ke)\b", re.IGNORECASE)


def app_name(text: str) -> str:
    name = " ".join(text.split())
    return _ALIASES.get(name.casefold(), name)


def requested_app(text: str) -> str | None:
    """A standalone open request can run without an LLM."""
    match = _OPEN.fullmatch(" ".join(text.strip().rstrip(".!?").split()))
    if match is None:
        return None
    target = (match[1] or match[2]).strip("'\" ")
    if not _NAME.fullmatch(target) or _COMPOUND.search(target):
        return None
    if "." in target and not target.lower().endswith(".exe"):
        return None
    name = app_name(target)
    known = set(_PROCESSES) | {value.casefold() for value in _ALIASES.values()}
    return name if name.casefold() in known else None


def _rows(hwnd: int) -> list[dict[str, Any]]:
    import pythoncom

    initialized = False
    try:
        pythoncom.CoInitializeEx(pythoncom.COINIT_MULTITHREADED)
        initialized = True
    except pythoncom.com_error as exc:
        if exc.hresult != -2147417850:  # RPC_E_CHANGED_MODE: COM is already usable
            raise
    try:
        return uia_walk.walk(hwnd, depth=12, limit=500)
    except RuntimeError:
        return []
    finally:
        if initialized:
            pythoncom.CoUninitialize()


def _center(rect: list[int] | tuple[int, ...]) -> tuple[int, int] | None:
    left, top, right, bottom = rect
    x, y = (left + right) // 2, (top + bottom) // 2
    return (x, y) if right > left and bottom > top and monitors.is_on_screen(x, y) else None


def _process_name(hwnd: int) -> str:
    pid = win_state.window_pid(hwnd)
    if pid:
        try:
            return psutil.Process(pid).name().casefold()
        except psutil.Error:
            pass
    return ""


def active_surface() -> int | None:
    hwnd = win32gui.GetForegroundWindow()
    if hwnd and _process_name(hwnd) in _SURFACES:
        return hwnd
    return None


def start_button() -> tuple[int, int] | None:
    taskbar = win_api.find_window(class_name="Shell_TrayWnd")
    if not taskbar:
        return None
    for row in _rows(taskbar):
        labels = (row["automation_id"].casefold(), row["class_name"].casefold())
        if row["enabled"] and ("startbutton" in labels or (
            row["name"].casefold() == "start" and row["control_type"] == "Button"
        )):
            if point := _center(row["rect"]):
                return point
    try:
        child = win32gui.FindWindowEx(taskbar, 0, "Start", None)
    except win32gui.error:
        return None
    rect = win_api.rect(child) if child else None
    return _center(rect) if rect else None


def search_box(hwnd: int) -> tuple[int, int] | None:
    for row in _rows(hwnd):
        identifier = row["automation_id"].casefold()
        name = row["name"].casefold()
        control = row["control_type"]
        if row["enabled"] and (
            (control == "Edit" and ("search" in name or "search" in identifier))
            or ("searchbox" in identifier and control in ("Edit", "Button"))
        ):
            if point := _center(row["rect"]):
                return point
    return None


def app_result(target: str) -> tuple[int, int] | None:
    hwnd = active_surface()
    if hwnd is None:
        return None
    wanted = target.casefold()
    rows = _rows(hwnd)
    preview = any(
        row["control_type"] == "Text" and row["name"].strip().casefold() == wanted
        for row in rows
    )
    app = None
    for row in rows:
        if not row["enabled"] or row["control_type"] not in (
            "ListItem", "Button", "DataItem", "MenuItem",
        ):
            continue
        name = " ".join(row["name"].casefold().split())
        if preview and row["automation_id"].casefold() == "pp_s_open":
            if point := _center(row["rect"]):
                return point
        if name.startswith(f"{wanted}, app") or name.startswith(f"{wanted}, desktop app"):
            app = _center(row["rect"]) or app
    return app


def visible_window(target: str) -> str | None:
    if active_surface() is not None:
        return None
    wanted = target.casefold()
    programs = _PROCESSES.get(wanted, ())
    for hwnd, title in win_api.list_windows():
        if title.casefold() == wanted or title.casefold().endswith(f" - {wanted}"):
            return title
        if programs and _process_name(hwnd) in programs:
            return title
    return None
