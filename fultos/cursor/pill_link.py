"""Desktop-only pairing chip and capture privacy acknowledgement."""

from __future__ import annotations

import ctypes

from PySide6.QtCore import QPoint, Qt, Signal
from PySide6.QtWidgets import QApplication, QMenu, QToolButton

from fultos.link.pairing import pairing_endpoint
from fultos.link.protocol import Json


class PillLink(QToolButton):
    action = Signal(str)
    qr_requested = Signal()
    protected = Signal(str)

    def __init__(self) -> None:
        super().__init__()
        self.state: Json = {}
        self.setFixedSize(144, 36)
        self.setAccessibleName("Link pairing")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.clicked.connect(self._click)
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.customContextMenuRequested.connect(self._menu)
        self.set_state({})

    def set_state(self, state: Json) -> None:
        self.state = state
        key = state.get("key", "")
        label = "◉ Viewing" if state.get("viewing") else key or "Link off"
        self.setText(label)
        details = "\n".join(filter(None, (state.get("address"), state.get("device"),
                                          state.get("message"),
                                          "Right-click for pairing QR" if self._has_qr() else "")))
        self.setToolTip(details or "Enable Link on this PC")
        if state.get("viewing") and (ticket := state.get("ticket")):
            self.repaint()
            ctypes.windll.dwmapi.DwmFlush()
            self.protected.emit(ticket)

    def copy(self) -> None:
        if key := self.state.get("key"):
            QApplication.clipboard().setText(key)

    def _click(self) -> None:
        if self.state.get("enabled"):
            self.copy()
        else:
            self.action.emit("link.enable")

    def _menu(self, point: QPoint) -> None:
        menu = QMenu(self)
        if self.state.get("enabled"):
            if self._has_qr():
                menu.addAction("Show pairing QR", self.qr_requested.emit)
            menu.addAction("Copy pairing key", self.copy)
            menu.addAction("Regenerate", lambda: self.action.emit("link.regen"))
            menu.addAction("Disable Link", lambda: self.action.emit("link.disable"))
        else:
            menu.addAction("Enable Link", lambda: self.action.emit("link.enable"))
        menu.exec(self.mapToGlobal(point))

    def _has_qr(self) -> bool:
        return bool(self.state.get("enabled") and self.state.get("key")
                    and pairing_endpoint(self.state.get("address") or ""))
