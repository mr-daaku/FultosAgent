"""Launch a fixed Windows app or Settings page using OS registrations."""

from __future__ import annotations

import os
from pathlib import Path

_EXECUTABLES = {"Notepad": "notepad.exe", "Calculator": "calc.exe"}
INSTALLED_APPS_URI = "ms-settings:appsfeatures"


def launch(target: str) -> bool:
    if target == "Settings":
        os.startfile("ms-settings:")
        return True
    if program := _EXECUTABLES.get(target):
        root = os.environ.get("SystemRoot")
        if root:
            path = Path(root) / "System32" / program
            if path.is_file():
                os.startfile(path)
                return True
    return False


def installed_apps() -> None:
    os.startfile(INSTALLED_APPS_URI)
