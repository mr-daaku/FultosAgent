"""Open desktop settings and forward pill runtime state to its pages."""

from __future__ import annotations

from PySide6.QtCore import QObject, Signal
from PySide6.QtWidgets import QWidget

from fultos.cursor.provider_dialog import ProviderDialog
from fultos.link.protocol import Json
from fultos.ui.pairing_card import PairingCard


class PillHost(QObject):
    action = Signal(str, dict)

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.pill = parent
        self.dialog: ProviderDialog | None = None
        self.pairing: PairingCard | None = None
        self.state: Json = {}

    def apply(self, values: Json) -> None:
        self.state.update(values)
        if self.dialog:
            self.dialog.update_state(values)
        if self.pairing and isinstance(values.get("link"), dict):
            self.pairing.update_state(values["link"])

    def open(self) -> None:
        if self.dialog is None:
            self.dialog = ProviderDialog(self.pill)
            self.dialog.action.connect(self.forward)
            self.dialog.link.qr_requested.connect(self.open_pairing)
            self.dialog.update_state(self.state)
            self.dialog.finished.connect(self.close)
        self.dialog.show()
        self.dialog.raise_()
        self.dialog.activateWindow()

    def open_pairing(self) -> None:
        if self.pairing is None:
            self.pairing = PairingCard(self.pill)
        self.pairing.show_for(self.state.get("link", {}))

    def forward(self, action: str, data: Json) -> None:
        if self.pairing and action in {"link.regen", "link.disable"}:
            self.pairing.close()
        self.action.emit(action, data)

    def close(self) -> None:
        if self.dialog:
            self.dialog.deleteLater()
            self.dialog = None
