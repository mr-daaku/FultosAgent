"""Launch a fixed Windows app or Settings page using OS registrations."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

_EXECUTABLES = {"Notepad": "notepad.exe", "Calculator": "calc.exe"}
INSTALLED_APPS_URI = "ms-settings:appsfeatures"
PARALLEL_APPS = frozenset({"Notepad", "Calculator", "Microsoft Edge", "Settings"})


def launch(target: str) -> bool:
    if target == "Settings":
        os.startfile("ms-settings:")
        return True
    if target == "Microsoft Edge":
        os.startfile("microsoft-edge:")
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


def launch_path(target: str, extra: list[str]) -> None:
    """ShellExecute the target. Arguments only attach to a real file."""
    if not extra:
        os.startfile(target)  # noqa: S605 — uses ShellExecute directly
    elif os.path.isfile(target):
        subprocess.Popen([target, *extra])  # noqa: S603 — argv list, no shell
    else:
        raise ValueError("args only apply when app_path is an existing file")
