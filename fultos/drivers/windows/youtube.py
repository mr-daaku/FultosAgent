"""Read YouTube results and the player through Edge's accessibility tree."""

from __future__ import annotations

import re
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any, Literal
from urllib.parse import parse_qs, urlsplit

from fultos.drivers.windows import uia_walk

_HOSTS = {"youtube.com", "www.youtube.com", "m.youtube.com"}
_VIDEO_ID = re.compile(r"[\w-]{11}", re.ASCII)
Point = tuple[int, int]


@dataclass(frozen=True)
class SearchPage:
    scroll_point: Point
    result: tuple[str, Point] | None


@dataclass(frozen=True)
class Player:
    position: float | None
    playing: bool
    ad: bool
    play_button: Point | None
    skip_button: Point | None
    paused: bool = False


def video_id(url: str) -> str | None:
    """Accept only YouTube watch and short-link URLs with a valid video ID."""
    try:
        parts = urlsplit(url if "://" in url else f"https://{url}")
    except ValueError:
        return None
    if parts.scheme not in {"http", "https"}:
        return None
    host = parts.netloc.casefold()
    if host in _HOSTS and parts.path == "/watch":
        value = parse_qs(parts.query).get("v", [""])[0]
    elif host == "youtu.be":
        value = parts.path.removeprefix("/")
    else:
        return None
    return value if _VIDEO_ID.fullmatch(value) else None


def search_page(hwnd: int, query: str) -> SearchPage | None:
    with uia_walk.automation_thread():
        for doc in _documents(hwnd):
            if not _matches_search(uia_walk._pattern_text(doc, "Value"), query):
                continue
            viewport = doc.rectangle
            point = _point(doc, viewport)
            if point is None:
                continue
            for _, found, target in _video_links(doc):
                return SearchPage(point, (found, target))
            return SearchPage(point, None)
    return None


def click_result(hwnd: int, query: str, expected_id: str) -> bool:
    with uia_walk.automation_thread():
        for doc in _documents(hwnd):
            if _matches_search(uia_walk._pattern_text(doc, "Value"), query):
                for link, found, _ in _video_links(doc):
                    if found == expected_id:
                        return _invoke(link)
    return False


def click_player(hwnd: int, expected_id: str, action: Literal["play", "pause", "skip"]) -> bool:
    with uia_walk.automation_thread():
        for doc in _documents(hwnd):
            if video_id(uia_walk._pattern_text(doc, "Value")) != expected_id:
                continue
            root = _movie_player(doc)
            if root is None:
                continue
            state = _read_player(root, doc.rectangle)
            if action == "skip":
                target = state.skip_button
            elif action == "pause":
                target = state.play_button if state.playing else None
            else:
                target = state.play_button if not state.playing and not state.ad else None
            if target:
                for button in root.descendants(control_type="Button"):
                    classes = button.class_name.split()
                    matches = ("ytp-play-button" in classes if action != "skip" else
                               any(name.startswith("ytp-skip-ad-button") for name in classes))
                    if matches and _point(button, doc.rectangle) == target:
                        return _invoke(button)
    return False


def player(hwnd: int, expected_id: str) -> Player | None:
    with uia_walk.automation_thread():
        for doc in _documents(hwnd):
            if video_id(uia_walk._pattern_text(doc, "Value")) != expected_id:
                continue
            root = _movie_player(doc)
            if root is not None:
                return _read_player(root, doc.rectangle)
    return None


def _video_links(doc: Any) -> Iterator[tuple[Any, str, Point]]:
    for link in doc.descendants(control_type="Hyperlink"):
        if link.automation_id not in {"video-title", "video-title-link"}:
            continue
        if target := _point(link, doc.rectangle):
            if found := video_id(uia_walk._pattern_text(link, "Value")):
                yield link, found, target


def _invoke(info: Any) -> bool:
    from comtypes import COMError
    from pywinauto.controls.uiawrapper import UIAWrapper
    from pywinauto.uia_defines import NoPatternInterfaceError

    try:
        UIAWrapper(info).invoke()
    except (COMError, NoPatternInterfaceError):
        return False
    return True


def _documents(hwnd: int) -> list[Any]:
    return uia_walk._root(hwnd).descendants(control_type="Document")[:8]


def _matches_search(url: str, query: str) -> bool:
    parts = urlsplit(url)
    values = parse_qs(parts.query).get("search_query", [])
    return (parts.scheme in {"http", "https"} and parts.netloc.casefold() in _HOSTS
            and parts.path == "/results" and values == [query])


def _point(info: Any, viewport: Any) -> Point | None:
    if not info.enabled or info.element.CurrentIsOffscreen:
        return None
    rect = info.rectangle
    left, right = max(rect.left, viewport.left), min(rect.right, viewport.right)
    top, bottom = max(rect.top, viewport.top), min(rect.bottom, viewport.bottom)
    if right - left > 4 and bottom - top > 4:
        return ((left + right) // 2, (top + bottom) // 2)
    return None


def _movie_player(doc: Any) -> Any | None:
    from pywinauto.uia_defines import IUIA
    from pywinauto.uia_element_info import UIAElementInfo

    client = IUIA()
    condition = client.iuia.CreatePropertyCondition(
        client.UIA_dll.UIA_AutomationIdPropertyId, "movie_player",
    )
    element = doc.element.FindFirst(client.tree_scope["descendants"], condition)
    return UIAElementInfo(element) if element else None


def _read_player(root: Any, viewport: Any) -> Player:
    classes = set(root.class_name.split())
    ad = bool(classes & {"ad-showing", "ad-interrupting"})
    play_button = skip_button = None
    for button in root.descendants(control_type="Button"):
        classes_ = button.class_name.split()
        if "ytp-play-button" in classes_:
            play_button = _point(button, viewport)
        if ad and any(name.startswith("ytp-skip-ad-button") for name in classes_):
            skip_button = _point(button, viewport)
    position = None
    if not ad:
        for slider in root.descendants(control_type="Slider"):
            if "ytp-progress-bar" in slider.class_name.split():
                position = _slider_position(slider)
                break
    return Player(position, "playing-mode" in classes, ad, play_button, skip_button,
                  bool(classes & {"paused-mode", "ended-mode"}))


def _slider_position(slider: Any) -> float | None:
    from comtypes import COMError
    from pywinauto.uia_defines import NoPatternInterfaceError, get_elem_interface

    try:
        return float(get_elem_interface(slider.element, "RangeValue").CurrentValue)
    except (COMError, NoPatternInterfaceError):
        return None
