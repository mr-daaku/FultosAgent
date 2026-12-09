"""LAN address, pairing, and desktop firewall controls."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QWidget,
)

from fultos.link.pairing import pairing_endpoint
from fultos.link.protocol import Json
from fultos.ui.form import form_for, number


class LinkPage(QWidget):
    action = Signal(str, dict)
    qr_requested = Signal()

    def __init__(self) -> None:
        super().__init__()
        self.state: Json = {}
        self._profile: tuple = ()
        form = form_for(self)
        self.toggle = QPushButton()
        self.address, self.key, self.device, self.feedback = [QLabel() for _ in range(4)]
        for label in (self.address, self.key, self.device, self.feedback):
            label.setTextFormat(Qt.TextFormat.PlainText)
            label.setWordWrap(True)
        self.key.setObjectName("pairing-key")
        self.bind = QComboBox()
        self.port = number(1, 65535, 8766)
        self.mode = QComboBox()
        self.mode.addItem("New key each start", "per_start")
        self.mode.addItem("Keep key on this PC", "persistent")
        self.mirror = QCheckBox("Mirror replies to Telegram")
        self.copy = QPushButton("Copy")
        self.show_qr = QPushButton("Show QR to connect phone")
        self.show_qr.setProperty("pairing-action", True)
        self.show_qr.clicked.connect(self.qr_requested)
        self.regen = QPushButton("Regenerate")
        self.disconnect = QPushButton("Disconnect")
        self.toggle.clicked.connect(self._toggle)
        self.copy.clicked.connect(self._copy)
        self.regen.clicked.connect(lambda: self.action.emit("link.regen", {}))
        self.disconnect.clicked.connect(lambda: self.action.emit("link.disconnect", {}))
        apply = QPushButton("Apply")
        apply.clicked.connect(self._apply)
        test = QPushButton("Test")
        test.clicked.connect(lambda: self.action.emit("link.test", {}))
        firewall = QPushButton("Allow LAN access")
        firewall.clicked.connect(lambda: self.action.emit("link.firewall", {}))
        form.addRow(self.toggle, self.address)
        form.addRow(self.show_qr)
        form.addRow("Pairing key", self._row(self.key, self.copy, self.regen))
        form.addRow(self.device, self.disconnect)
        form.addRow("LAN address", self.bind)
        form.addRow("Port", self.port)
        form.addRow("Key mode", self.mode)
        form.addRow(self.mirror)
        form.addRow(self._row(apply, test, firewall))
        hint = QLabel("Test checks this PC. Windows may classify hotspots as Public.")
        hint.setProperty("muted", True)
        form.addRow(hint)
        form.addRow(self.feedback)
        self.update_state({})

    @staticmethod
    def _row(*widgets: QWidget) -> QWidget:
        row = QWidget()
        layout = QHBoxLayout(row)
        layout.setContentsMargins(0, 0, 0, 0)
        for widget in widgets:
            layout.addWidget(widget)
        return row

    def update_state(self, state: Json) -> None:
        self.state = state
        active = bool(state.get("enabled"))
        self.toggle.setText("Disable Link" if active else "Enable Link")
        self.address.setText(state.get("address") or "Link off")
        self.key.setText("Hidden while viewing" if state.get("viewing")
                         else state.get("key") or "—")
        device = state.get("device") or "Waiting for a phone"
        self.device.setText(device)
        self.feedback.setText(state.get("message", ""))
        self.copy.setEnabled(active)
        self.show_qr.setEnabled(bool(active and state.get("key")
                                     and pairing_endpoint(state.get("address") or "")))
        self.regen.setEnabled(active)
        self.disconnect.setEnabled(bool(state.get("device")))
        profile = tuple(state.get(k) for k in ("adapters", "bind", "port", "key_mode",
                                               "mirror_to_telegram"))
        if profile != self._profile:
            self._profile = profile
            self.bind.clear()
            self.bind.addItem("Automatic", "")
            for adapter in state.get("adapters", []):
                self.bind.addItem(f"{adapter['name']} · {adapter['ip']}", adapter["ip"])
            self.bind.setCurrentIndex(max(0, self.bind.findData(state.get("bind"))))
            self.port.setValue(state.get("port", 8766))
            self.mode.setCurrentIndex(max(0, self.mode.findData(state.get("key_mode"))))
            self.mirror.setChecked(bool(state.get("mirror_to_telegram")))
        if state.get("viewing") and self.isVisible():
            self.key.repaint()

    def _toggle(self) -> None:
        self.action.emit("link.disable" if self.state.get("enabled") else "link.enable", {})

    def _copy(self) -> None:
        if key := self.state.get("key"):
            QApplication.clipboard().setText(key)
            self.feedback.setText("Copied.")

    def _apply(self) -> None:
        self.action.emit("link.apply", {"values": {
            "bind": self.bind.currentData(), "port": self.port.value(),
            "key_mode": self.mode.currentData(), "mirror_to_telegram": self.mirror.isChecked(),
        }})
