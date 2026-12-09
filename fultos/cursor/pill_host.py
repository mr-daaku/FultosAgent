"""Open desktop settings and forward pill runtime state to its pages."""

from __future__ import annotations

from PySide6.QtCore import QObject, Signal
from PySide6.QtWidgets import QWidget

from fultos.cursor.provider_dialog import ProviderDialog
from fultos.link.protocol import Json


class PillHost(QObject):
    action = Signal(str, dict)

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.pill = parent
        self.dialog: ProviderDialog | None = None
        self.state: Json = {}

    def apply(self, values: Json) -> None:
        self.state.update(values)
        if self.dialog:
            self.dialog.update_state(values)

    def open(self) -> None:
        if self.dialog is None:
            self.dialog = ProviderDialog(self.pill)
            self.dialog.action.connect(self.action)
            self.dialog.update_state(self.state)
            self.dialog.finished.connect(self.close)
        self.dialog.show()
        self.dialog.raise_()
        self.dialog.activateWindow()

    def close(self) -> None:
        if self.dialog:
            self.dialog.deleteLater()
            self.dialog = None
