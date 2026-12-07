"""Find existing Explorer folders and windows for explicit executable paths."""

from __future__ import annotations

import os

import psutil
from pywintypes import com_error

from fultos.drivers.windows import uia_walk, win_api, win_state


def find(target: str, *, folder: bool) -> tuple[int, str] | None:
    wanted = _path_key(target)
    if folder:
        return _folder_window(wanted)
    if not target.casefold().endswith(".exe"):
        return None
    foreground = win_api.foreground_window()
    windows = sorted(win_api.list_windows(), key=lambda window: window[0] != foreground)
    for hwnd, title in windows:
        try:
            executable = psutil.Process(win_state.window_pid(hwnd)).exe()
        except psutil.Error:
            continue
        if executable and _path_key(executable) == wanted:
            return hwnd, title
    return None


def _folder_window(wanted: str) -> tuple[int, str] | None:
    from win32com.client import Dispatch

    titles = dict(win_api.list_windows())
    try:
        with uia_walk.automation_thread():
            windows = Dispatch("Shell.Application").Windows()
            for window in windows:
                try:
                    hwnd = int(window.HWND)
                    folder = str(window.Document.Folder.Self.Path)
                except (AttributeError, TypeError, ValueError, com_error):
                    continue
                if hwnd in titles and os.path.isabs(folder) and _path_key(folder) == wanted:
                    return hwnd, titles[hwnd]
    except (AttributeError, OSError, TypeError, com_error):
        return None
    return None


def _path_key(path: str) -> str:
    return os.path.normcase(os.path.abspath(path))
