"""Short-lived local dialog that shows a pairing secret on demand."""

from __future__ import annotations

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QHideEvent
from PySide6.QtWidgets import QApplication, QDialog, QLabel, QPushButton, QVBoxLayout, QWidget

from fultos.core.logger import get_logger
from fultos.link.pairing import pairing_endpoint, pairing_uri
from fultos.link.protocol import Json
from fultos.ui import theme
from fultos.ui.form import hint, row
from fultos.ui.qr_code import QrCode

HIDE_AFTER_MS = 60_000
log = get_logger("link")


class PairingCard(QDialog):
    def __init__(self, parent: QWidget, *, pc_name: str | None = None) -> None:
        super().__init__(parent, Qt.WindowType.Dialog | Qt.WindowType.WindowStaysOnTopHint)
        self._pc_name = pc_name
        self._key = self._uri = ""
        self.setWindowTitle("Fultos Link")
        self.setObjectName("pairing-card")
        self.setFont(theme.font())
        self.setStyleSheet(theme.SETTINGS + f"#pairing-card {{ background: {theme.SURFACE}; }}")
        self.setFixedWidth(376)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 16, 24, 18)
        layout.setSpacing(10)
        center = Qt.AlignmentFlag.AlignCenter
        title = QLabel("Scan & Connect")
        title.setTextFormat(Qt.TextFormat.PlainText)
        title.setStyleSheet("font-size: 23px; font-weight: 700;")
        title.setAlignment(center)
        instructions = hint("On your phone, tap Home → Scan & Connect.")
        instructions.setWordWrap(False)
        instructions.setAlignment(center)
        notice = hint("Private pairing key. Closes in 60 seconds.")
        notice.setWordWrap(False)
        notice.setAlignment(center)
        self.code = QrCode()
        self.key = QLabel()
        self.key.setObjectName("pairing-key")
        self.key.setTextFormat(Qt.TextFormat.PlainText)
        self.key.setAlignment(center)
        self.copy = QPushButton("Copy link")
        close = QPushButton("Close")
        self.copy.clicked.connect(self._copy)
        close.clicked.connect(self.close)
        layout.addWidget(title)
        layout.addWidget(instructions)
        layout.addWidget(self.code, alignment=center)
        layout.addWidget(self.key)
        layout.addWidget(notice)
        layout.addWidget(row(self.copy, close))
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setTimerType(Qt.TimerType.PreciseTimer)
        self._timer.timeout.connect(self.close)

    def show_for(self, state: Json) -> None:
        self.update_state(state)
        if not self.isVisible():
            if not self._refresh(state):
                return
            self.adjustSize()
            self.show()
            self._timer.start(HIDE_AFTER_MS)
            log.info("Displayed a local pairing QR")
        self.raise_()
        self.activateWindow()

    def update_state(self, state: Json) -> None:
        if self.isVisible() and (state.get("key") != self._key or not self._refresh(state)):
            self.close()

    def _refresh(self, state: Json) -> bool:
        endpoint = pairing_endpoint(state.get("address") or "")
        key = state.get("key")
        if not state.get("enabled") or not endpoint or not key:
            return False
        try:
            uri = pairing_uri(*endpoint, key, self._pc_name,
                              alt=(item["ip"] for item in state.get("adapters", ())))
            if uri != self._uri:
                self.code.set_uri(uri)
                self.copy.setText("Copy link")
        except ValueError:
            return False
        self._uri, self._key = uri, key
        self.key.setText(key)
        return True

    def _copy(self) -> None:
        if self.isVisible() and self._uri:
            QApplication.clipboard().setText(self._uri)
            self.copy.setText("Copied")

    def hideEvent(self, event: QHideEvent) -> None:
        self._timer.stop()
        self._key = self._uri = ""
        self.code.clear()
        self.key.clear()
        super().hideEvent(event)
