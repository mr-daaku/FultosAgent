"""Turn visible control labels in a target-window capture into numbered points."""

from __future__ import annotations

import base64
import io
from dataclasses import dataclass
from functools import lru_cache
from typing import Any

from PIL import ImageDraw

from fultos.drivers.screen.capture import grab
from fultos.drivers.ui.index import Rect, Snapshot
from fultos.drivers.ui.matching import normalize, sensitive
from fultos.drivers.windows import win_api
from fultos.security.secrets import redact


@dataclass(frozen=True)
class Marks:
    bounds: Rect
    points: tuple[tuple[int, int], ...]
    labels: tuple[str, ...]
    image: str


@lru_cache(maxsize=1)
def _ocr() -> Any:
    from rapidocr import RapidOCR

    return RapidOCR()


def capture(view: Snapshot, phrase: str) -> Marks | None:
    if sensitive(phrase) or win_api.foreground_window() != view.hwnd:
        return None
    bounds = win_api.rect(view.hwnd)
    if not bounds or any(row.password and not row.offscreen for row in view.elements):
        return None
    left, top, right, bottom = bounds
    width, height = right - left, bottom - top
    if width <= 0 or height <= 0:
        return None
    raw = grab((left, top, width, height))
    raw.thumbnail((1280, 1280))
    w, h = raw.size
    output = _ocr()(raw)
    if output.boxes is None or output.txts is None:
        return None
    draw = ImageDraw.Draw(raw)
    likely: list[tuple[Rect, str]] = []
    phrase = normalize(phrase)
    for vertices, text in zip(output.boxes, output.txts, strict=True):
        xs, ys = vertices[:, 0], vertices[:, 1]
        box = int(min(xs)), int(min(ys)), int(max(xs)), int(max(ys))
        if redact(text) != text or sensitive(text):
            draw.rectangle(box, fill="black")
        elif normalize(text) == phrase:
            likely.append((box, text))
    points, labels = [], []
    for number, (box, text) in enumerate(likely[:5], 1):
        x, y, x2, y2 = box
        if x < 1 or y < 1 or x2 >= w or y2 >= h:
            return None
        draw.rectangle(box, outline="#ffcc00", width=3)
        draw.text((x, max(0, y - 12)), str(number), fill="#ffcc00", stroke_width=2,
                  stroke_fill="black")
        points.append((left + (x + x2) * width // (2 * w), top + (y + y2) * height // (2 * h)))
        labels.append(text)
    if not points:
        return None
    buffer = io.BytesIO()
    raw.save(buffer, format="JPEG", quality=80)
    return Marks(bounds, tuple(points), tuple(labels),
                 "data:image/jpeg;base64," + base64.b64encode(buffer.getvalue()).decode("ascii"))
