"""Capture stable accessibility landmarks when the Edge Scroll pattern is absent."""

from __future__ import annotations

from dataclasses import dataclass
from statistics import median

from fultos.drivers.windows import edge_tabs, uia_walk


@dataclass(frozen=True)
class Viewport:
    point: tuple[int, int]
    url: str
    rows: dict[str, int]

    def movement(self, after: Viewport, amount: int) -> float | None:
        if self.url != after.url:
            return None
        deltas = [y - after.rows[key] for key, y in self.rows.items() if key in after.rows]
        if len(deltas) >= 2:
            distance = float(median(deltas))
            if distance * amount > 6:
                return distance
        return None


def viewport(hwnd: int, *, youtube: bool = False) -> Viewport | None:
    with uia_walk.automation_thread():
        root = uia_walk._root(hwnd)
        for doc in root.descendants(control_type="Document")[:8]:
            url = uia_walk._pattern_text(doc, "Value")
            if doc.element.CurrentIsOffscreen or (youtube and not edge_tabs.is_youtube(url)):
                continue
            bounds = doc.rectangle
            rows: dict[str, int] = {}
            duplicates: set[str] = set()
            for link in doc.descendants(control_type="Hyperlink"):
                rect = link.rectangle
                if not bounds.top + 30 < rect.top < bounds.bottom - 15:
                    continue
                if not rect.width() or not link.name.strip():
                    continue
                key = link.name + " " + uia_walk._pattern_text(link, "Value")
                if key in rows:
                    duplicates.add(key)
                rows[key] = rect.top
                if len(rows) >= 40:
                    break
            return Viewport(uia_walk.center(doc), url,
                            {key: y for key, y in rows.items() if key not in duplicates})
    return None
