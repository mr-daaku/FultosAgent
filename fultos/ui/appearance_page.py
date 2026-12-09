"""Local pill size, opacity and placement preferences."""

from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtWidgets import QComboBox, QPushButton, QWidget

from fultos.ui.form import form_for, hint, number, saved

if TYPE_CHECKING:
    from fultos.cursor.status_pill import StatusPill


class AppearancePage(QWidget):
    def __init__(self, pill: StatusPill) -> None:
        super().__init__()
        self.pill = pill
        self.settings = pill.grip.settings
        form = form_for(self)
        self.size = QComboBox()
        for label in ("Compact", "Normal", "Wide"):
            self.size.addItem(label, label.lower())
        self.size.setCurrentIndex(max(0, self.size.findData(
            self.settings.value("pill/size", "normal"),
        )))
        self.opacity = number(65, 100, self.settings.value("pill/opacity", 100, type=int))
        self.opacity.setSuffix("%")
        reset = QPushButton("Reset position")
        self.feedback = hint()
        form.addRow("Pill size", self.size)
        form.addRow("Opacity", self.opacity)
        form.addRow(reset)
        form.addRow(hint("Drag the grip to move it. Double-click the grip to collapse."))
        form.addRow(self.feedback)
        self.size.activated.connect(self._save)
        self.opacity.editingFinished.connect(self._save)
        reset.clicked.connect(self._reset)

    def _save(self) -> None:
        size, opacity = self.size.currentData(), self.opacity.value()
        self.settings.setValue("pill/size", size)
        self.settings.setValue("pill/opacity", opacity)
        self.settings.sync()
        self.pill.set_appearance(size, opacity)
        saved(self.feedback)

    def _reset(self) -> None:
        self.pill.grip.reset()
        self.feedback.setText("Position reset.")
