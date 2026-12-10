"""Move the status pill within the work area of the monitor under the pointer."""

from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtCore import QPoint, QPropertyAnimation, QRect, QSettings, QSize, Qt, Signal
from PySide6.QtGui import QMouseEvent, QScreen
from PySide6.QtWidgets import QApplication, QLabel

from fultos.ui import theme

if TYPE_CHECKING:
    from fultos.cursor.status_pill import StatusPill


def clamp_position(point: QPoint, size: QSize, work_area: QRect) -> QPoint:
    right = max(work_area.left(), work_area.right() + 1 - size.width())
    bottom = max(work_area.top(), work_area.bottom() + 1 - size.height())
    return QPoint(
        min(right, max(work_area.left(), point.x())),
        min(bottom, max(work_area.top(), point.y())),
    )


class DragGrip(QLabel):
    collapsed = Signal()

    def __init__(self, pill: StatusPill, settings: QSettings | None = None) -> None:
        super().__init__("⋮⋮", pill)
        self.pill = pill
        self.settings = settings if settings is not None else QSettings("FultosAgent", "Desktop")
        self.offset: QPoint | None = None
        self.setFixedSize(36, 36)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setToolTip("Drag to move Fultos status")
        self.setAccessibleName("Move Fultos status")
        self.setCursor(Qt.CursorShape.OpenHandCursor)
        self.setStyleSheet(f"color:{theme.ACCENT_LIGHT}; border:none; font-weight:700;")
        self.animation = QPropertyAnimation(pill, b"pos", self)
        self.animation.setDuration(125)
        app = QApplication.instance()
        app.screenAdded.connect(self._watch)
        app.screenRemoved.connect(self.restore)
        for screen in app.screens():
            self._watch(screen)

    def _watch(self, screen: QScreen) -> None:
        screen.availableGeometryChanged.connect(self.restore)

    def reset(self) -> None:
        self.settings.remove("pill/position")
        self.settings.sync()
        if screen := QApplication.primaryScreen():
            self._place(screen)

    def _place(self, screen: QScreen, point: QPoint | None = None) -> None:
        area = screen.availableGeometry()
        width = self.pill.pill_width
        self.pill.setFixedSize(min(width, max(1, area.width() - 32)), 52)
        if point is None:
            point = QPoint(area.center().x() - self.pill.width() // 2, area.top() + 12)
        self.pill.move(clamp_position(point, self.pill.size(), area))

    def restore(self, *_: object) -> None:
        saved = self.pill.pos() if self.pill.isVisible() else self.settings.value("pill/position")
        if isinstance(saved, QPoint) and (screen := QApplication.screenAt(saved)):
            self._place(screen, saved)
        elif screen := QApplication.primaryScreen():
            self._place(screen)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self.animation.stop()
            self.offset = event.globalPosition().toPoint() - self.pill.pos()
            self.setCursor(Qt.CursorShape.ClosedHandCursor)
            event.accept()
        else:
            super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if self.offset is not None:
            point = event.globalPosition().toPoint()
            if screen := QApplication.screenAt(point):
                self._place(screen, point - self.offset)
            event.accept()
        else:
            super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if self.offset is not None and event.button() == Qt.MouseButton.LeftButton:
            self.offset = None
            self.setCursor(Qt.CursorShape.OpenHandCursor)
            position = self._snap()
            self.settings.setValue("pill/position", position)
            self.settings.sync()
            event.accept()
        else:
            super().mouseReleaseEvent(event)

    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self.offset = None
            self.setCursor(Qt.CursorShape.OpenHandCursor)
            self.collapsed.emit()
            event.accept()

    def _snap(self) -> QPoint:
        position = self.pill.pos()
        screen = QApplication.screenAt(position)
        if screen is None:
            return position
        area = screen.availableGeometry()
        x, y = position.x(), position.y()
        right = area.right() + 1 - self.pill.width()
        bottom = area.bottom() + 1 - self.pill.height()
        for edge in (area.left(), right):
            if abs(x - edge) <= 18:
                x = edge
        for edge in (area.top(), bottom):
            if abs(y - edge) <= 18:
                y = edge
        target = clamp_position(QPoint(x, y), self.pill.size(), area)
        if target != position:
            self.animation.setStartValue(position)
            self.animation.setEndValue(target)
            self.animation.start()
        return target
