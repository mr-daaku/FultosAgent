"""Local defaults for phone screen viewing."""

from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QComboBox, QSpinBox, QWidget

from fultos.link.protocol import Json
from fultos.ui.form import form_for, hint, number


class ScreenPage(QWidget):
    action = Signal(str, dict)

    def __init__(self) -> None:
        super().__init__()
        form = form_for(self)
        self.options: dict[str, QSpinBox] = {}
        self.monitor = QComboBox()
        self.feedback = hint()
        for name, title, low, high, default in (
            ("fps", "Frames per second", 1, 20, 8), ("quality", "JPEG quality", 20, 85, 55),
            ("max_w", "Maximum width", 320, 1920, 1280),
        ):
            field = self.options[name] = number(low, high, default)
            field.editingFinished.connect(self._save)
            form.addRow(title, field)
        form.addRow("Display", self.monitor)
        form.addRow(hint("Settings apply to the next viewing session."))
        form.addRow(self.feedback)
        self.monitor.activated.connect(self._save)
        self.snapshot: tuple = ()
        self.update_state({})

    def update_state(self, state: Json) -> None:
        current = (state.get("screen", {}), state.get("monitors", []))
        if current != self.snapshot:
            self.snapshot = current
            values, displays = current
            for key, field in self.options.items():
                if key in values:
                    field.setValue(values[key])
            self.monitor.clear()
            self.monitor.addItem("Whole desktop", 0)
            for screen in displays:
                self.monitor.addItem(
                    f"Display {screen['id']} · {screen['w']} × {screen['h']}", screen["id"],
                )
            self.monitor.setCurrentIndex(max(0, self.monitor.findData(values.get("monitor", 0))))
        if state.get("message"):
            self.feedback.setText(state["message"])

    def _save(self) -> None:
        self.action.emit("link.screen", {"values": {
            **{key: field.value() for key, field in self.options.items()},
            "monitor": self.monitor.currentData() or 0,
        }})
