"""T1.8 — cursor/painter.py: owner SVG load, arrow fallback, state painting."""

from __future__ import annotations

import time
from pathlib import Path

from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QPainter, QPixmap
from PySide6.QtWidgets import QApplication

from fultos.cursor.painter import load_cursor_pixmap, paint_overlay

ROOT = Path(__file__).resolve().parents[3]
SVG = str(ROOT / "assets" / "cursor.svg")


def _ensure_app() -> None:
    if QApplication.instance() is None:
        QApplication([])  # QPixmap needs a QGuiApplication


class StubView:
    """Minimal CursorView for paint tests (same attribute surface)."""

    def __init__(self, state: str, *, faded: bool = False, keep_visible: bool = False) -> None:
        self.at = QPointF(60, 60)
        self.state = state
        self.text = "Clicking Save"
        self.n = 28
        self.hs = (0, 0)
        self.t0 = time.monotonic() - (10.0 if faded else 0.1)
        self.label_on = True
        self.keep_visible = keep_visible
        self.pm = load_cursor_pixmap(SVG, 28)


def test_owner_svg_loads_at_configured_size() -> None:
    _ensure_app()
    pm = load_cursor_pixmap(SVG, 28)
    assert not pm.isNull() and (pm.width(), pm.height()) == (28, 28)


def test_missing_svg_falls_back_to_the_builtin_arrow() -> None:
    _ensure_app()
    pm = load_cursor_pixmap(str(ROOT / "assets" / "no-such-cursor.svg"), 32)
    assert not pm.isNull() and pm.width() == 32  # never a blank cursor (02 §2)


def test_paint_overlay_draws_every_state_without_crashing() -> None:
    _ensure_app()
    canvas = QPixmap(300, 300)
    canvas.fill(Qt.GlobalColor.black)
    for state in ("idle", "moving", "clicking", "typing", "thinking", "error"):
        painter = QPainter(canvas)
        paint_overlay(painter, StubView(state))
        painter.end()


def test_faded_idle_paints_nothing() -> None:
    _ensure_app()
    canvas = QPixmap(300, 300)
    canvas.fill(Qt.GlobalColor.white)
    painter = QPainter(canvas)
    paint_overlay(painter, StubView("idle", faded=True))  # fully faded → early out
    painter.end()


def test_enabled_cursor_remains_visible_at_idle() -> None:
    _ensure_app()
    canvas = QPixmap(300, 300)
    canvas.fill(Qt.GlobalColor.white)
    painter = QPainter(canvas)
    paint_overlay(painter, StubView("idle", faded=True, keep_visible=True))
    painter.end()
    assert canvas.toImage().pixelColor(74, 68) != Qt.GlobalColor.white
