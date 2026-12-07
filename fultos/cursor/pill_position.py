"""Move the status pill within the work area of the monitor under the pointer."""

from __future__ import annotations

from PySide6.QtCore import QPoint, QRect, QSettings, QSize, Qt
from PySide6.QtGui import QMouseEvent, QScreen
from PySide6.QtWidgets import QApplication, QLabel, QWidget


def clamp_position(point: QPoint, size: QSize, work_area: QRect) -> QPoint:
    right = max(work_area.left(), work_area.right() + 1 - size.width())
    bottom = max(work_area.top(), work_area.bottom() + 1 - size.height())
    return QPoint(
        min(right, max(work_area.left(), point.x())),
        min(bottom, max(work_area.top(), point.y())),
    )


class DragGrip(QLabel):
    def __init__(self, pill: QWidget, settings: QSettings | None = None) -> None:
        super().__init__("⋮⋮", pill)
        self.pill = pill
        self.settings = settings if settings is not None else QSettings("FultosAgent", "Desktop")
        self.offset: QPoint | None = None
        self.setFixedSize(20, 38)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setToolTip("Drag to move Fultos status")
        self.setAccessibleName("Move Fultos status")
        self.setCursor(Qt.CursorShape.OpenHandCursor)
        self.setStyleSheet("color: #b6c6df; border: none; font-weight: 700;")
        app = QApplication.instance()
        app.screenAdded.connect(self._watch)
        app.screenRemoved.connect(self.restore)
        for screen in app.screens():
            self._watch(screen)

    def _watch(self, screen: QScreen) -> None:
        screen.availableGeometryChanged.connect(self.restore)

    def _place(self, screen: QScreen, point: QPoint | None = None) -> None:
        area = screen.availableGeometry()
        self.pill.setFixedSize(min(568, area.width()), 54)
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
            self.settings.setValue("pill/position", self.pill.pos())
            self.settings.sync()
            event.accept()
        else:
            super().mouseReleaseEvent(event)
