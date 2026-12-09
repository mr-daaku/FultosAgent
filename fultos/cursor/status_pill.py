"""Glass status pill for Link, microphone, Telegram and agent tasks."""

from __future__ import annotations

from html import escape

from PySide6.QtCore import QRectF, QSettings, Qt, QTimer, Signal
from PySide6.QtGui import QLinearGradient, QMoveEvent, QPainter, QPen, QResizeEvent
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QSizePolicy, QToolButton

from fultos.cursor.pill_host import PillHost
from fultos.cursor.pill_link import PillLink
from fultos.cursor.pill_position import DragGrip
from fultos.link.protocol import Json
from fultos.ui import theme
from fultos.ui.pill_widgets import MicIndicator, TranscriptBubble, chip

_SIZES = {"compact": 700, "normal": 820, "wide": 920}


class StatusPill(QFrame):
    stop_requested = Signal()
    ui_action = Signal(str, dict)

    def __init__(self, settings: QSettings | None = None) -> None:
        flags = (Qt.WindowType.FramelessWindowHint | Qt.WindowType.Tool
                 | Qt.WindowType.WindowStaysOnTopHint | Qt.WindowType.WindowDoesNotAcceptFocus)
        super().__init__(None, flags)
        self.setObjectName("fultos-status")
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setWindowTitle("Fultos status")
        self.setFont(theme.font())
        self.values: Json = {"agent": "starting", "telegram": "offline", "mic": "off"}
        self.collapsed = False
        self.preferred_width = _SIZES["normal"]
        self._heard_seq: object = None
        self.host = PillHost(self)
        self.host.action.connect(self.ui_action)
        self.bubble = TranscriptBubble(self)

        bar = QHBoxLayout(self)
        bar.setContentsMargins(10, 7, 10, 7)
        bar.setSpacing(7)
        self.grip = DragGrip(self, settings)
        self.grip.collapsed.connect(self.toggle_collapsed)
        self.link = PillLink()
        self.link.setStyleSheet(theme.button())
        self.link.action.connect(lambda name: self.host.forward(name, {}))
        self.link.qr_requested.connect(self.host.open_pairing)
        self.link.protected.connect(lambda ticket: self.ui_action.emit(
            "link.protected", {"ticket": ticket},
        ))
        self.bot = QLabel()
        self.bot.setFixedSize(63, 36)
        self.bot.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.mic = MicIndicator()
        self.mic.pressed.connect(lambda: self.ui_action.emit("voice.press", {}))
        self.mic.released.connect(lambda: self.ui_action.emit("voice.release", {}))
        self.task = QLabel()
        self.task.setTextFormat(Qt.TextFormat.PlainText)
        self.task.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.task.setStyleSheet(f"color:{theme.TEXT}; font-weight:600; padding:0 3px;")
        self.step = QLabel()
        self.step.setStyleSheet(f"color:{theme.TEXT_MUTED}; font-weight:600;")
        self.mode = QLabel()
        self.mode.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.mode.setFixedSize(98, 36)
        self.stop_button = self._button("■  Stop", "Stop FultosAgent", 72, stop=True)
        self.stop_button.clicked.connect(self._stop)
        self.setup = self._button("+", "Open Settings", 38)
        self.setup.clicked.connect(self.host.open)
        for widget in (self.grip, self.link, self.bot, self.mic, self.task, self.step,
                       self.mode, self.stop_button, self.setup):
            bar.addWidget(widget, 1 if widget is self.task else 0)
        self.set_appearance(
            self.grip.settings.value("pill/size", "normal"),
            self.grip.settings.value("pill/opacity", 100, type=int),
        )
        self.set_status({})

    @staticmethod
    def _button(text: str, title: str, width: int, *, stop: bool = False) -> QToolButton:
        button = QToolButton()
        button.setFixedSize(width, 36)
        button.setText(text)
        button.setAccessibleName(title)
        button.setToolTip(title)
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        button.setStyleSheet(theme.button(stop=stop))
        return button

    def set_appearance(self, size: str, opacity: int) -> None:
        self.preferred_width = _SIZES.get(size, _SIZES["normal"])
        self.setWindowOpacity(max(65, min(100, opacity)) / 100)
        self.grip.restore()

    def toggle_collapsed(self) -> None:
        self.collapsed = not self.collapsed
        for widget in (self.link, self.bot, self.mic, self.task, self.step, self.setup):
            widget.setVisible(not self.collapsed)
        self.mode.setFixedWidth(36 if self.collapsed else 98)
        self.grip.restore()
        self.set_status({})

    def _stop(self) -> None:
        self.stop_button.setEnabled(False)
        self.set_status({"agent": "stopping", "task": ""})
        self.stop_requested.emit()

    def set_status(self, values: Json) -> None:
        self.values.update(values)
        self.host.apply(values)
        if isinstance(values.get("link"), dict):
            self.link.set_state(values["link"])
        telegram = str(self.values.get("telegram", "offline"))
        chip(self.bot, "Bot", {"connected": theme.OK, "connecting": theme.WARN}
             .get(telegram, theme.ERROR))
        self.bot.setToolTip(f"Telegram {telegram}")
        issue = self.values.get("voice", {}).get("issue", "")
        self.mic.update_state(str(self.values.get("mic")), int(self.values.get("level", 0)), issue)
        self.step.setText(str(self.values.get("step", "")).removeprefix("step "))
        state = str(self.values.get("agent"))
        label, dot = {
            "starting": ("Starting", theme.WARN), "ready": ("Ready", theme.OK),
            "running": ("Running", theme.OK), "paused": ("Paused", theme.WARN),
            "stopping": ("Stopping", theme.WARN), "stopped": ("Stopped", theme.WARN),
        }.get(state, ("Offline", theme.ERROR))
        chip(self.mode, "" if self.collapsed else label, dot)
        self.mode.setToolTip(label)
        self._title()
        if (seq := values.get("transcript_seq")) is not None and seq != self._heard_seq:
            self._heard_seq = seq
            text = str(self.values.get("transcript", ""))
            if text and not self.collapsed:
                self.bubble.heard(text)

    def _title(self) -> None:
        title = str(self.values.get("task") or "Waiting for a task")
        self.task.setText(self.task.fontMetrics().elidedText(
            title, Qt.TextElideMode.ElideRight, max(0, self.task.width() - 16),
        ))
        self.task.setToolTip(escape(title))

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        if hasattr(self, "task"):
            QTimer.singleShot(0, self._title)

    def moveEvent(self, event: QMoveEvent) -> None:
        super().moveEvent(event)
        if hasattr(self, "bubble") and self.bubble.isVisible():
            self.bubble.reposition()

    def paintEvent(self, _: object) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(self.rect()).adjusted(2, 2, -2, -3)
        radius = rect.height() / 2
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(theme.tint(theme.DANGER_GLOW, 38), 3))
        p.drawRoundedRect(rect.translated(0, 1), radius, radius)
        glow = QLinearGradient(0, 0, 0, self.height())
        glow.setColorAt(0.0, theme.tint(theme.SURFACE, 249))
        glow.setColorAt(1.0, theme.tint(theme.BG_DEEP, 251))
        p.setBrush(glow)
        p.setPen(QPen(theme.tint(theme.ACCENT_LIGHT, 124), 1))
        p.drawRoundedRect(rect, radius, radius)
