"""Inspect, select and reuse existing Edge tabs through Windows accessibility."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from functools import partial
from time import monotonic, sleep
from urllib.parse import parse_qs, urlsplit

from fultos.drivers.input import user_activity
from fultos.drivers.windows import edge, edge_tab_input, start_menu, uia_walk, win_api

_YOUTUBE = {"youtube.com", "www.youtube.com", "m.youtube.com", "youtu.be"}


@dataclass(frozen=True)
class Tab:
    hwnd: int
    ident: tuple[int, ...]
    title: str
    selected: bool


@dataclass(frozen=True)
class Visit:
    url: str
    outcome: str


def is_youtube(url: str) -> bool:
    try:
        return urlsplit(url).hostname in _YOUTUBE
    except ValueError:
        return False


def _same_url(first: str, second: str) -> bool:
    if not first or not second:
        return False
    if first.rstrip("/") == second.rstrip("/"):
        return True
    a, b = urlsplit(first), urlsplit(second)
    terms = parse_qs(a.query).get("search_query")
    return bool(
        terms and is_youtube(first) and is_youtube(second) and a.path == b.path == "/results"
        and terms == parse_qs(b.query).get("search_query")
    )


def scan(hwnds: list[int] | None = None) -> list[Tab]:
    from comtypes import COMError
    from pywinauto.uia_defines import NoPatternInterfaceError, get_elem_interface

    if hwnds is None:
        hwnds = [hwnd for hwnd, _ in start_menu.open_windows("Microsoft Edge")]
    tabs = []
    with uia_walk.automation_thread():
        for hwnd in hwnds:
            try:
                for item in uia_walk._root(hwnd).descendants(control_type="TabItem"):
                    if item.class_name != "EdgeTab":
                        continue
                    pattern = get_elem_interface(item.element, "SelectionItem")
                    tabs.append(Tab(hwnd, tuple(item.element.GetRuntimeId()), item.name,
                                    bool(pattern.CurrentIsSelected)))
            except (COMError, NoPatternInterfaceError, OSError, RuntimeError):
                continue
    return tabs


def address(hwnd: int) -> str:
    from comtypes import COMError

    try:
        with uia_walk.automation_thread():
            for doc in uia_walk._root(hwnd).descendants(control_type="Document")[:8]:
                if not doc.element.CurrentIsOffscreen:
                    url = uia_walk._pattern_text(doc, "Value")
                    if url.startswith(("https://", "http://")):
                        return url
    except (COMError, OSError, RuntimeError):
        pass
    return ""


def focus(tab: Tab) -> None:
    from pywinauto.uia_defines import get_elem_interface

    if win_api.foreground_window() != tab.hwnd and not win_api.activate_window(tab.hwnd):
        raise OSError("Could not focus the existing Edge window.")
    with uia_walk.automation_thread():
        for item in uia_walk._root(tab.hwnd).descendants(control_type="TabItem"):
            if tuple(item.element.GetRuntimeId()) == tab.ident:
                pattern = get_elem_interface(item.element, "SelectionItem")
                if not pattern.CurrentIsSelected:
                    pattern.Select()
                return
    raise OSError("The selected Edge tab is gone.")


class BrowserTabs:
    """One task worker's bounded memory of tabs it has acted on."""

    def __init__(self) -> None:
        self.visited: dict[tuple[int, ...], Visit] = {}
        self.last: tuple[int, ...] | None = None

    def _tabs(self) -> list[Tab]:
        tabs = scan()
        live = {tab.ident for tab in tabs}
        self.visited = {key: visit for key, visit in self.visited.items() if key in live}
        foreground = win_api.foreground_window()
        return sorted(tabs, key=lambda tab: (
            not (tab.hwnd == foreground and tab.selected), tab.ident != self.last, not tab.selected,
        ))

    def choose(self, *, youtube: bool = False) -> Tab | None:
        for tab in self._tabs():
            if not youtube:
                return tab
            if tab.selected:
                url = address(tab.hwnd)
                if url:
                    if is_youtube(url):
                        return tab
                    continue
            visit = self.visited.get(tab.ident)
            if "youtube" in tab.title.casefold() or (visit and is_youtube(visit.url)):
                return tab
        return None

    def context(self) -> str:
        recent = list(self.visited.values())[-3:]
        return "\n".join(f"{urlsplit(visit.url).hostname}: {visit.outcome}" for visit in recent)

    def remember(self, hwnd: int, outcome: str, url: str = "") -> None:
        tab = next((tab for tab in scan([hwnd]) if tab.selected), None)
        actual = address(hwnd)
        if tab and actual and (not url or _same_url(actual, url)):
            self.visited.pop(tab.ident, None)
            self.visited[tab.ident] = Visit(actual, outcome)
            if len(self.visited) > 32:
                self.visited.pop(next(iter(self.visited)))
            self.last = tab.ident

    def open(self, value: str, mode: str, pause: bool, *, reuse_youtube: bool = False) -> str:
        url = edge.normalize_url(value)
        for tab in self._tabs():
            visit = self.visited.get(tab.ident)
            candidate = address(tab.hwnd) if tab.selected else (visit.url if visit else "")
            if _same_url(candidate, url):
                focus(tab)
                if _wait_for(tab.hwnd, lambda active: _same_url(active, url), 1.0):
                    self.remember(tab.hwnd, "reused", url)
                    return url
        if reuse_youtube and (tab := self.choose(youtube=True)):
            if mode in {"auto", "real"} and pause:
                user_activity.wait_until_idle()
            focus(tab)
            if not _wait_for(tab.hwnd, is_youtube, 1.5):
                raise OSError("The selected tab is no longer a YouTube page.")
            _navigate(tab, url, mode)
            if not _wait_for(tab.hwnd, lambda active: _same_url(active, url), 5.0):
                raise OSError("Could not verify the requested address in the existing YouTube tab.")
            self.remember(tab.hwnd, "navigated", url)
            return url
        edge.open_url(url)
        deadline = monotonic() + 2.0
        while monotonic() < deadline:
            hwnd = win_api.foreground_window()
            if hwnd and _same_url(address(hwnd), url):
                self.remember(hwnd, "opened", url)
                break
            sleep(0.15)
        return url


def _wait_for(hwnd: int, match: Callable[[str], bool], seconds: float) -> bool:
    deadline = monotonic() + seconds
    while monotonic() < deadline:
        if match(address(hwnd)):
            return True
        sleep(0.12)
    return False


def _navigate(tab: Tab, url: str, mode: str) -> None:
    edge_tab_input.enter_url(url, mode, partial(_require_active, tab))


def _require_active(tab: Tab) -> None:
    if win_api.foreground_window() != tab.hwnd or not any(
        item.selected and item.ident == tab.ident for item in scan([tab.hwnd])
    ):
        raise OSError("The YouTube tab lost focus during navigation.")


