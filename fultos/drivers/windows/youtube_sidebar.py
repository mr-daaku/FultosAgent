"""Find a different watch link in the recommendation list of the current video."""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

from fultos.drivers.windows import uia_walk, youtube


def recommendation(hwnd: int, current: str) -> tuple[str, youtube.Point] | None:
    with uia_walk.automation_thread():
        return next(((video, point) for _, video, point in _links(hwnd, current)), None)


def invoke(hwnd: int, current: str, wanted: str) -> bool:
    with uia_walk.automation_thread():
        for link, video, _ in _links(hwnd, current):
            if video == wanted:
                return youtube._invoke(link)
    return False


def _links(hwnd: int, current: str) -> Iterator[tuple[Any, str, youtube.Point]]:
    for doc in youtube._documents(hwnd):
        if youtube.video_id(uia_walk._pattern_text(doc, "Value")) != current:
            continue
        viewport = doc.rectangle
        for link in doc.descendants(control_type="Hyperlink"):
            if (point := youtube._point(link, viewport)) is None:
                continue
            target = youtube.video_id(uia_walk._pattern_text(link, "Value"))
            if not target or target == current:
                continue
            right = point[0] > viewport.left + viewport.width() * 0.6
            if right or _in_related(link):
                yield link, target, point


def _in_related(link: Any) -> bool:
    for _ in range(7):
        if link is None:
            break
        marker = f"{link.automation_id} {link.class_name}".casefold()
        if "related" in marker or "watch-next" in marker or link.automation_id == "secondary":
            return True
        link = link.parent
    return False
