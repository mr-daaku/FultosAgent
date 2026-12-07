"""cursor/painter.py — SVG cursor loading + state painting (02 §2).

Split out of `overlay_process.py` to keep both files under the 200-line cap:
`load_cursor_pixmap` renders the owner's `assets/cursor.svg` (built-in arrow
fallback when the file is missing/invalid, 02 §2) and `paint_overlay` draws
every state from the 02 §2 table — idle fade, glide, click ripple, typing
caret, thinking glow, error flash, label pill — using only animator math.
"""

from __future__ import annotations

import time
from typing import Protocol

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtSvg import QSvgRenderer

from fultos.cursor import animator


class CursorView(Protocol):
    """What painting needs from the overlay window (02 §2)."""

    at: QPointF
    state: str
    text: str
    n: int
    hs: tuple
    t0: float
    label_on: bool
    keep_visible: bool
    pm: QPixmap


def load_cursor_pixmap(svg_path: str, size: int) -> QPixmap:
    """The owner's SVG at `size` px; a built-in arrow when missing/invalid."""
    pm = QPixmap(size, size)
    pm.fill(Qt.GlobalColor.transparent)
    renderer = QSvgRenderer(svg_path)
    if renderer.isValid():
        painter = QPainter(pm)
        renderer.render(painter, QRectF(0, 0, size, size))
        painter.end()
        return pm
    painter = QPainter(pm)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    shape = [(0, 0), (0, .86), (.26, .64), (.46, 1),
             (.62, .92), (.42, .56), (.9, .56)]
    path = QPainterPath()
    for i, (fx, fy) in enumerate(shape):
        (path.moveTo if i == 0 else path.lineTo)(size * fx, size * fy)
    path.closeSubpath()
    painter.fillPath(path, QColor("#ffffff"))
    painter.setPen(QPen(QColor("#222222"), 1.4))
    painter.drawPath(path)
    painter.end()
    return pm


def paint_overlay(painter: QPainter, view: CursorView) -> None:
    """Draw cursor + badges for `view.state` (state table, 02 §2)."""
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    el = time.monotonic() - view.t0
    alpha, scale = 1.0, 1.0
    if view.state == "idle":
        alpha = 0.9 if view.keep_visible else animator.idle_opacity(el)
        if alpha <= 0.02:
            return
    elif view.state == "clicking":
        scale = 0.85
    if view.state == "thinking":  # pulsing glow behind the arrow
        painter.setOpacity(animator.glow_alpha(el))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(120, 170, 255, 90))
        painter.drawEllipse(view.at, view.n * 1.5, view.n * 1.5)
    if view.state == "clicking":  # expanding ring ripple
        r, a = animator.ripple(el * 1000 / animator.RIPPLE_MS)
        painter.setOpacity(a)
        painter.setPen(QPen(QColor("#4f8cff"), 3))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        rad = view.n * (0.6 + 1.6 * r)
        painter.drawEllipse(view.at, rad, rad)
    if view.label_on and view.text:  # label pill (02 §2)
        painter.setOpacity(max(alpha, 0.7))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(20, 20, 24, 210))
        width = painter.fontMetrics().horizontalAdvance(view.text) + 16
        pill = QRectF(view.at.x() + view.n + 6, view.at.y() - 12, width, 22)
        painter.drawRoundedRect(pill, 11, 11)
        painter.setPen(QColor("#ffffff"))
        painter.drawText(pill.adjusted(8, 0, 0, 0),
                         Qt.AlignmentFlag.AlignVCenter, view.text)
    painter.setOpacity(alpha)
    painter.save()
    painter.translate(view.at)
    painter.scale(scale, scale)
    painter.drawPixmap(int(-view.hs[0]), int(-view.hs[1]), view.pm)
    painter.restore()
    if view.state == "typing" and animator.caret_on(el):  # blink badge
        painter.setOpacity(1.0)
        painter.setPen(QPen(QColor("#ffffff"), 2))
        c = QPointF(view.at.x() + view.n + 4, view.at.y())
        painter.drawLine(c + QPointF(0, -7), c + QPointF(0, 7))
    if view.state == "error" and (flash := animator.error_flash(el)) > 0:
        painter.setOpacity(flash * 0.55)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(230, 60, 60))
        painter.drawEllipse(view.at, view.n, view.n)
