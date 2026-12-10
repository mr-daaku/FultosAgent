"""Resolve and launch registered Start applications from a warm local catalog."""

from __future__ import annotations

import asyncio
import os
import re
import subprocess
from dataclasses import dataclass
from pathlib import Path
from time import monotonic

from rapidfuzz.fuzz import ratio

from fultos.core.logger import get_logger
from fultos.drivers.windows import start_menu, uia_walk, win_api

log = get_logger("winapi")
_APP_ID = re.compile(r"[A-Za-z0-9_!.$(){}-]{1,200}")


@dataclass(frozen=True, slots=True)
class App:
    name: str
    identifier: str


def read_catalog() -> tuple[App, ...]:
    from win32com.client import Dispatch

    with uia_walk.automation_thread():
        folder = Dispatch("Shell.Application").NameSpace("shell:AppsFolder")
        rows = [App(str(item.Name).strip(), str(item.Path)) for item in folder.Items()]
    return tuple(item for item in rows if item.name and _APP_ID.fullmatch(item.identifier))


def resolve(phrase: str, entries: tuple[App, ...]) -> App | None:
    query = " ".join(phrase.casefold().split())
    exact = [entry for entry in entries if entry.name.casefold() == query]
    if exact:
        return exact[0] if len(exact) == 1 else None
    if len(query) < 5:
        return None
    ranked = sorted(((ratio(query, item.name.casefold()), item) for item in entries),
                    key=lambda row: -row[0])
    if ranked and ranked[0][0] >= 90 and (len(ranked) == 1 or ranked[0][0] - ranked[1][0] >= 12):
        return ranked[0][1]
    return None


def visible(target: App) -> tuple[int, str] | None:
    if matched := start_menu.open_windows(target.name):
        return matched[0]
    ending = " - " + target.name.casefold()
    matches = [(hwnd, title) for hwnd, title in win_api.list_windows()
               if title.casefold() == target.name.casefold() or title.casefold().endswith(ending)]
    return matches[0] if len(matches) == 1 else None


def launch(target: App) -> None:
    if not _APP_ID.fullmatch(target.identifier):
        raise ValueError("Windows returned an invalid application registration.")
    root = os.environ.get("SystemRoot")
    if not root:
        raise OSError("Windows system directory unavailable.")
    executable = Path(root) / "explorer.exe"
    subprocess.Popen([str(executable), rf"shell:AppsFolder\{target.identifier}"])  # noqa: S603


class InstalledApps:
    def __init__(self) -> None:
        self.entries: tuple[App, ...] = ()
        self._refresh_at = 0.0
        self._job: asyncio.Task[None] | None = None

    def warm(self) -> None:
        if monotonic() >= self._refresh_at and (not self._job or self._job.done()):
            self._job = asyncio.create_task(self._refresh())

    def get(self, name: str) -> App | None:
        return resolve(name, self.entries) if self.entries else None

    def name(self, name: str) -> str | None:
        found = self.get(name)
        return found.name if found else None

    async def _refresh(self) -> None:
        start = monotonic()
        try:
            entries = await asyncio.to_thread(read_catalog)
        except Exception as exc:  # noqa: BLE001 — old Start menu remains available
            log.warning(f"Start app index temporarily unavailable: {type(exc).__name__}")
            self._refresh_at = monotonic() + 120
        else:
            self.entries = entries
            self._refresh_at = monotonic() + 86400
            elapsed = (monotonic() - start) * 1000
            log.info(f"Start app index warmed apps={len(entries)} ms={elapsed:.0f}")

    async def close(self) -> None:
        if self._job:
            self._job.cancel()
            await asyncio.gather(self._job, return_exceptions=True)
