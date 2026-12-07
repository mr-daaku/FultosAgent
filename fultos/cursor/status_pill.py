"""A compact Windows desktop status pill with access to model settings."""

from __future__ import annotations

from html import escape

from PySide6.QtCore import QLineF, QRectF, Qt
from PySide6.QtGui import QColor, QFontDatabase, QIcon, QLinearGradient, QPainter, QPen, QPixmap
from PySide6.QtWidgets import QApplication, QFrame, QHBoxLayout, QLabel, QMessageBox, QToolButton

from fultos.cursor.provider_dialog import ProviderDialog

_GREEN = "#4ee09d"
_MUTED = "#818ba2"
_AMBER = "#f5c774"


def _icon(kind: str, dot: str = "") -> QIcon:
    pixmap = QPixmap(32, 32)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    pen = QPen(QColor("#e7efff"), 1.8, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
    painter.setPen(pen)
    if kind == "setup":
        painter.drawLine(QLineF(9, 16, 23, 16))
        painter.drawLine(QLineF(16, 9, 16, 23))
    elif kind == "bot":
        painter.drawRoundedRect(QRectF(6, 10, 19, 15), 5, 5)
        painter.drawLine(QLineF(16, 6, 16, 10))
        painter.drawPoint(16, 5)
        painter.drawLine(QLineF(3, 16, 5, 16))
        painter.drawLine(QLineF(26, 16, 28, 16))
        painter.setBrush(QColor("#e7efff"))
        for x in (11, 18):
            painter.drawEllipse(QRectF(x, 15, 2, 2))
    elif kind == "mic":
        painter.drawRoundedRect(QRectF(12, 4, 8, 14), 4, 4)
        painter.drawArc(QRectF(8, 5, 16, 17), 180 * 16, 180 * 16)
        painter.drawLine(QLineF(16, 22, 16, 27))
        painter.drawLine(QLineF(12, 27, 20, 27))
    if dot:
        painter.setPen(QPen(QColor("#222a3a"), 1.7))
        painter.setBrush(QColor(dot))
        painter.drawEllipse(QRectF(22, 22, 9, 9))
    painter.end()
    return QIcon(pixmap)


class StatusPill(QFrame):
    def __init__(self) -> None:
        flags = (Qt.WindowType.FramelessWindowHint | Qt.WindowType.Tool
                 | Qt.WindowType.WindowStaysOnTopHint | Qt.WindowType.WindowDoesNotAcceptFocus)
        super().__init__(None, flags)
        self.setObjectName("fultos-status")
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setWindowTitle("Fultos status")
        font = QFontDatabase.systemFont(QFontDatabase.SystemFont.GeneralFont)
        if "Inter" in QFontDatabase.families():
            font.setFamily("Inter")
        font.setPixelSize(13)
        self.setFont(font)
        self._values = {"agent": "starting", "telegram": "offline", "mic": "off", "task": ""}
        self._dialog: ProviderDialog | None = None

        bar = QHBoxLayout(self)
        bar.setContentsMargins(10, 7, 13, 7)
        bar.setSpacing(9)
        setup = QToolButton()
        setup.setIcon(_icon("setup"))
        setup.setFixedSize(38, 38)
        setup.setToolTip("Provider and model settings")
        setup.setAccessibleName("Provider and model settings")
        setup.setCursor(Qt.CursorShape.PointingHandCursor)
        setup.setStyleSheet(
            "QToolButton { background: #29477c; border: 1px solid #5478ae; border-radius: 19px; }"
            "QToolButton:hover { background: #375ea2; }"
        )
        setup.clicked.connect(self._open_settings)
        self.bot = self._indicator()
        self.mic = self._indicator()
        self.task = QLabel()
        self.task.setTextFormat(Qt.TextFormat.PlainText)
        self.task.setMinimumWidth(0)
        self.task.setStyleSheet("color: #edf3ff; background: transparent; font-weight: 600;")
        self.mode = QLabel()
        self.mode.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.mode.setMinimumWidth(86)
        bar.addWidget(setup)
        bar.addWidget(self._separator())
        bar.addWidget(self.bot)
        bar.addWidget(self.mic)
        bar.addWidget(self._separator())
        bar.addWidget(self.task, 1)
        bar.addWidget(self.mode)
        self._place()
        QApplication.instance().primaryScreenChanged.connect(self._place)
        self.set_status({})

    @staticmethod
    def _indicator() -> QToolButton:
        button = QToolButton()
        button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        button.setFixedSize(36, 36)
        button.setIconSize(button.size() * 0.82)
        button.setStyleSheet("QToolButton { background: transparent; border: none; }")
        return button

    @staticmethod
    def _separator() -> QFrame:
        line = QFrame()
        line.setFixedSize(1, 25)
        line.setStyleSheet("background: rgba(195, 215, 255, 40);")
        return line

    def _place(self, _screen: object = None) -> None:
        screen = QApplication.primaryScreen()
        if screen is None:
            return
        bounds = screen.availableGeometry()
        self.setFixedSize(min(540, bounds.width() - 30), 54)
        self.move(bounds.x() + (bounds.width() - self.width()) // 2, bounds.top() + 12)

    def set_status(self, values: dict) -> None:
        self._values.update({key: str(values[key]) for key in self._values if key in values})
        telegram = self._values["telegram"]
        mic = self._values["mic"]
        bot_color = {"connected": _GREEN, "connecting": _AMBER}.get(telegram, _MUTED)
        self.bot.setIcon(_icon("bot", bot_color))
        self.mic.setIcon(_icon("mic", _GREEN if mic == "listening" else _MUTED))
        indicators = ((self.bot, f"Telegram bot {telegram}"), (self.mic, f"Mic input {mic}"))
        for button, title in indicators:
            button.setToolTip(title)
            button.setAccessibleName(title)
        state = self._values["agent"]
        title = self._values["task"] or "Waiting for a task"
        metrics = self.task.fontMetrics()
        title_width = max(72, self.width() - 252)
        display = metrics.elidedText(title, Qt.TextElideMode.ElideRight, title_width)
        self.task.setText(display)
        self.task.setToolTip(escape(title))
        caption, color = {
            "starting": ("Starting", _AMBER), "ready": ("Ready", _GREEN),
            "running": ("Running", _GREEN), "stopped": ("Stopped", _MUTED),
            "error": ("Offline", "#ff9f9f"),
        }.get(state, ("Offline", _MUTED))
        self.mode.setText("●  " + caption)
        self.mode.setStyleSheet(
            f"color: {color}; background: #1a2736; padding: 6px 8px;"
            " border: 1px solid #3b4a60; border-radius: 12px; font-weight: 600;"
        )

    def _open_settings(self) -> None:
        if self._dialog is None:
            try:
                self._dialog = ProviderDialog(self)
            except (OSError, ValueError):
                QMessageBox.warning(self, "Model settings", "Could not open models.json.")
                return
            self._dialog.finished.connect(self._settings_closed)
        self._dialog.show()
        self._dialog.raise_()
        self._dialog.activateWindow()

    def _settings_closed(self) -> None:
        if self._dialog is not None:
            self._dialog.deleteLater()
            self._dialog = None

    def paintEvent(self, event: object) -> None:
        del event
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        panel = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        gradient = QLinearGradient(0, 0, 0, self.height())
        gradient.setColorAt(0.0, QColor(49, 64, 89, 238))
        gradient.setColorAt(0.37, QColor(30, 39, 58, 238))
        gradient.setColorAt(1.0, QColor(18, 23, 36, 246))
        painter.setBrush(gradient)
        painter.setPen(QPen(QColor(153, 184, 227, 135), 1.1))
        painter.drawRoundedRect(panel, 25, 25)
