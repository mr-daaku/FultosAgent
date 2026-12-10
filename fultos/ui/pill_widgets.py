"""The level indicator, status chip, and briefly visible transcript."""

from __future__ import annotations

from html import escape

from PySide6.QtCore import QRectF, Qt, QTimer
from PySide6.QtGui import QLinearGradient, QPainter, QPen
from PySide6.QtWidgets import QApplication, QLabel, QToolButton, QWidget

from fultos.ui import theme


class MicIndicator(QToolButton):
    def __init__(self) -> None:
        super().__init__()
        self.setFixedSize(104, 36)
        self.setStyleSheet(theme.button())
        self.setAccessibleName("PC microphone push-to-talk")
        self._phase = 0
        self._timer = QTimer(self)
        self._timer.setInterval(140)
        self._timer.timeout.connect(self._spin)

    def update_state(self, state: str, level: int, issue: str = "") -> None:
        label = {
            "no mic": "No mic", "off": "Mic off", "pc": "PC mic", "phone": "Phone mic",
            "listening": "Mic", "transcribing": "Transcribing", "mic unavailable": "Mic error",
        }.get(state, "Mic off")
        if state == "listening":
            heights = "▂▄▆"
            bars = "".join(char if level >= threshold else "·"
                           for char, threshold in zip(heights, (6, 28, 57), strict=True))
            label = f"{label} {bars}"
        tip = "No microphone found." if state == "no mic" else f"{label} · Hold to talk"
        self.setToolTip(f"{tip}\n{issue}" if issue else tip)
        if issue and state not in ("phone", "listening", "transcribing"):
            label = "No STT"
        if state == "transcribing":
            if not self._timer.isActive():
                self._timer.start()
                self._spin()
        else:
            self._timer.stop()
            self.setText(label)

    def _spin(self) -> None:
        self._phase = (self._phase + 1) % 4
        self.setText("◐◓◑◒"[self._phase] + "  Transcribing")


def chip(label: QLabel, status: str, dot: str) -> None:
    label.setText(f'<span style="color:{dot}">●</span> &nbsp;{escape(status)}')
    label.setStyleSheet(
        f"color:{theme.TEXT}; background:{theme.BG_DEEP}; border:1px solid {theme.BORDER};"
        "border-radius:17px; padding:0 9px; font-weight:600;"
    )


def network_chip(label: QLabel, state: dict) -> None:
    quality = str(state.get("quality", "—"))
    color = {
        "Poor": theme.ERROR, "Medium": theme.WARN, "Good": theme.OK,
        "Fast": theme.OK, "Ultrafast": theme.OK,
    }.get(quality, theme.TEXT_MUTED)
    chip(label, quality, color)
    latency = state.get("latency_ms")
    detail = f"{latency} ms" if isinstance(latency, int) else "Unavailable"
    label.setToolTip(f"Model API response latency · {detail}")
    label.setAccessibleName(f"Model API network quality: {quality}")


class TranscriptBubble(QLabel):
    def __init__(self, pill: QWidget) -> None:
        super().__init__(pill, Qt.WindowType.Tool | Qt.WindowType.FramelessWindowHint
                         | Qt.WindowType.WindowStaysOnTopHint
                         | Qt.WindowType.WindowDoesNotAcceptFocus)
        self.pill = pill
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setTextFormat(Qt.TextFormat.PlainText)
        self.setStyleSheet(
            f"color:{theme.TEXT}; background:{theme.SURFACE}; border:1px solid {theme.BORDER};"
            "border-radius:14px; padding:8px 12px;"
        )
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self.hide)

    def heard(self, text: str) -> None:
        self.setText(self.fontMetrics().elidedText(text, Qt.TextElideMode.ElideRight, 500))
        self.adjustSize()
        self.reposition()
        self.show()
        self.timer.start(4000)

    def reposition(self) -> None:
        screen = QApplication.screenAt(self.pill.pos()) or QApplication.primaryScreen()
        if screen is None:
            return
        area = screen.availableGeometry()
        top = self.pill.y() - self.height() - 7
        if top < area.top():
            top = self.pill.y() + self.pill.height() + 7
        left = self.pill.x() + (self.pill.width() - self.width()) // 2
        self.move(max(area.left(), min(left, area.right() - self.width() + 1)), top)


def paint_status_frame(widget: QWidget, attention: bool) -> None:
    p = QPainter(widget)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    rect = QRectF(widget.rect()).adjusted(2, 2, -2, -3)
    radius = rect.height() / 2
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.setPen(QPen(theme.tint(theme.DANGER_GLOW, 38), 3))
    p.drawRoundedRect(rect.translated(0, 1), radius, radius)
    glow = QLinearGradient(0, 0, 0, widget.height())
    glow.setColorAt(0.0, theme.tint(theme.SURFACE, 249))
    glow.setColorAt(1.0, theme.tint(theme.BG_DEEP, 251))
    p.setBrush(glow)
    rim = 240 if attention else 124
    p.setPen(QPen(theme.tint(theme.ACCENT_LIGHT, rim), 1))
    p.drawRoundedRect(rect, radius, radius)
