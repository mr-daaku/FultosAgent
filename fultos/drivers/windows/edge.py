"""Open web pages in the installed Microsoft Edge browser."""

from __future__ import annotations

import os
import re
import subprocess
import winreg
from dataclasses import dataclass
from urllib.parse import parse_qs, quote_plus, urlsplit

from fultos.drivers.windows import start_menu, uia_walk, win_api

_DOMAIN = re.compile(r"(?:[\w-]+\.)+[a-z]{2,}(?::\d+)?(?:[/#?]\S*)?", re.I)
_OPEN = re.compile(
    r"(?:please )?(?:(?:open|visit|go to) (?:the )?(?:website )?(.+?)|"
    r"(.+?) (?:open(?: karo| kro| kar do)?|kholo|khol do))(?: in (?:microsoft )?edge)?",
    re.I,
)
_SITES = {"youtube": "youtube.com", "you tube": "youtube.com"}
_YOUTUBE = {"youtube.com", "www.youtube.com", "m.youtube.com"}


def is_youtube(url: str) -> bool:
    try:
        return urlsplit(url).hostname in _YOUTUBE | {"youtu.be"}
    except ValueError:
        return False


def same_url(first: str, second: str) -> bool:
    if not first or not second:
        return False
    if first.rstrip("/") == second.rstrip("/"):
        return True
    try:
        a, b = urlsplit(first), urlsplit(second)
        if (
            a.scheme in {"http", "https"} and b.scheme in {"http", "https"}
            and a.hostname == b.hostname and a.port == b.port
            and (a.path.rstrip("/"), parse_qs(a.query), a.fragment)
            == (b.path.rstrip("/"), parse_qs(b.query), b.fragment)
        ):
            return True
    except ValueError:
        return False
    if {a.hostname, b.hostname} <= _YOUTUBE and a.path in {"", "/"} and b.path in {"", "/"}:
        return not (a.query or b.query)
    terms = parse_qs(a.query).get("search_query")
    return bool(
        terms and is_youtube(first) and is_youtube(second) and a.path == b.path == "/results"
        and terms == parse_qs(b.query).get("search_query")
    )


def normalize_url(value: str) -> str:
    url = value.strip()
    if _DOMAIN.fullmatch(url):
        url = "https://" + url
    parts = urlsplit(url)
    if (
        parts.scheme.lower() not in ("http", "https")
        or not parts.hostname
        or parts.username is not None
        or parts.password is not None
        or any(character.isspace() or ord(character) < 32 for character in url)
        or "\\" in url
    ):
        raise ValueError("Enter a valid HTTP or HTTPS web address.")
    return url


def requested_url(text: str) -> str | None:
    """Recognize a standalone 'open this site' command."""
    match = _OPEN.fullmatch(" ".join(text.strip().split()))
    if match is None:
        return None
    url = (match[1] or match[2]).strip("'\" ")
    url = _SITES.get(url.casefold(), url)
    if "://" not in url:
        file_suffixes = (".exe", ".txt", ".md", ".docx", ".ps1", ".csv", ".json")
        if not _DOMAIN.fullmatch(url) or url.casefold().endswith(file_suffixes):
            return None
    try:
        return normalize_url(url)
    except ValueError:
        return None


def open_url(value: str) -> str:
    url = normalize_url(value)
    if hwnd := _existing_page(url):
        if win_api.foreground_window() != hwnd and not win_api.activate_window(hwnd):
            raise OSError("The requested Edge page is open. Windows refused to focus it.")
        return url
    return open_new(url)


def open_new(value: str) -> str:
    url = normalize_url(value)
    if executable := _executable():
        subprocess.Popen([executable, url])  # noqa: S603 — fixed executable
    else:
        os.startfile(f"microsoft-edge:{url}")
    return url


def _existing_page(url: str) -> int | None:
    address = url.removeprefix("https://").removeprefix("http://").rstrip("/")
    for hwnd, _ in start_menu.open_windows("Microsoft Edge"):
        try:
            if uia_walk.contains_text(hwnd, address, address_bar=True):
                return hwnd
        except (OSError, RuntimeError):
            continue
    return None


def _executable() -> str | None:
    key = r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\msedge.exe"
    try:
        candidate = winreg.QueryValue(winreg.HKEY_LOCAL_MACHINE, key)
    except OSError:
        return None
    return candidate if os.path.isabs(candidate) and os.path.isfile(candidate) else None


def search_url(query: str, youtube: bool = False, *, google: bool = False) -> str:
    encoded = quote_plus(query)
    if google:
        return f"https://www.google.com/search?q={encoded}"
    if youtube:
        return f"https://www.youtube.com/results?search_query={encoded}"
    return f"https://www.bing.com/search?q={encoded}"


@dataclass(frozen=True)
class ScrollPosition:
    point: tuple[int, int]
    percent: float


def document_scroll(hwnd: int, *, pages: int = 0, youtube: bool = False) -> ScrollPosition | None:
    """Read the active Edge document's scroll position and optionally page-scroll it."""
    from comtypes import COMError
    from pywinauto.uia_defines import NoPatternInterfaceError, get_elem_interface

    with uia_walk.automation_thread():
        for doc in uia_walk._root(hwnd).descendants(control_type="Document")[:8]:
            if doc.element.CurrentIsOffscreen:
                continue
            if youtube:
                url = urlsplit(uia_walk._pattern_text(doc, "Value"))
                if url.netloc.casefold() not in {"youtube.com", "www.youtube.com", "m.youtube.com"}:
                    continue
            try:
                pattern = get_elem_interface(doc.element, "Scroll")
                if not pattern.CurrentVerticallyScrollable:
                    continue
                before = ScrollPosition(uia_walk.center(doc), pattern.CurrentVerticalScrollPercent)
                for _ in range(abs(pages)):
                    # UIA ScrollAmount: LargeDecrement=0, NoAmount=2, LargeIncrement=3.
                    pattern.Scroll(2, 3 if pages > 0 else 0)
                return before
            except (COMError, NoPatternInterfaceError):
                continue
    return None
