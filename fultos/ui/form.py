"""Shared layout for desktop settings pages."""

from __future__ import annotations

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QAbstractSpinBox, QFormLayout, QHBoxLayout, QLabel, QSpinBox, QWidget


def form_for(page: QWidget) -> QFormLayout:
    layout = QFormLayout(page)
    layout.setContentsMargins(18, 12, 18, 16)
    layout.setSpacing(7)
    layout.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
    return layout


def row(*widgets: QWidget) -> QWidget:
    group = QWidget()
    layout = QHBoxLayout(group)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.setSpacing(6)
    for widget in widgets:
        layout.addWidget(widget)
    return group


def hint(text: str = "") -> QLabel:
    label = QLabel(text)
    label.setProperty("muted", True)
    label.setTextFormat(Qt.TextFormat.PlainText)
    label.setWordWrap(True)
    return label


def number(low: int, high: int, value: int) -> QSpinBox:
    field = QSpinBox()
    field.setRange(low, high)
    field.setValue(value)
    field.setButtonSymbols(QAbstractSpinBox.ButtonSymbols.NoButtons)
    field.setToolTip(f"Enter a number from {low} to {high}.")
    return field


def saved(label: QLabel) -> None:
    label.setText("Saved.")
    QTimer.singleShot(1500, label, lambda: label.clear() if label.text() == "Saved." else None)
