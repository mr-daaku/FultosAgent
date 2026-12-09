"""STT and PC microphone controls."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QLabel,
    QProgressBar,
    QPushButton,
    QWidget,
)

from fultos.link.protocol import Json
from fultos.ui.form import form_for, hint


class VoicePage(QWidget):
    action = Signal(str, dict)

    def __init__(self) -> None:
        super().__init__()
        form = form_for(self)
        self.enabled = QCheckBox("Enable PC push-to-talk")
        self.provider = QComboBox()
        self.language = QComboBox()
        self.device = QComboBox()
        self.meter = QProgressBar()
        self.meter.setRange(0, 100)
        self.meter.setTextVisible(False)
        self.status = QLabel()
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        self.status.setWordWrap(True)
        test = QPushButton("Test microphone")
        for text, key in (("Automatic", "auto"), ("Local Whisper", "local"), ("Cloud", "cloud")):
            self.provider.addItem(text, key)
        for text, key in (("Detect automatically", "auto"), ("Hindi", "hi"), ("English", "en")):
            self.language.addItem(text, key)
        form.addRow(self.enabled)
        for label, widget in (("Speech to text", self.provider), ("Language", self.language),
                              ("Microphone", self.device), ("Input level", self.meter)):
            form.addRow(label, widget)
        form.addRow(self.status)
        form.addRow(test)
        form.addRow(hint("Hold the mic button on the pill to speak. The test shows input level."))
        test.clicked.connect(lambda: self.action.emit("voice.test", {}))
        self.enabled.toggled.connect(self._save)
        for field in (self.provider, self.language, self.device):
            field.currentIndexChanged.connect(self._save)
        self._options: Json = {}

    def update_state(self, data: Json) -> None:
        options = {k: v for k, v in data.items() if k not in {"level", "state"}}
        if options and options != self._options:
            self._options = options
            fields = (self.enabled, self.provider, self.language, self.device)
            for field in fields:
                field.blockSignals(True)
            self.enabled.setChecked(data.get("mic_enabled", True))
            stt = data.get("stt", {})
            self.provider.setCurrentIndex(max(0, self.provider.findData(stt.get("provider"))))
            self.language.setCurrentIndex(max(0, self.language.findData(stt.get("language"))))
            self.device.clear()
            self.device.addItem("System default", "")
            for item in data.get("devices", []):
                self.device.addItem(item["name"], item["id"])
            self.device.setCurrentIndex(max(0, self.device.findData(data.get("mic_device"))))
            for field in fields:
                field.blockSignals(False)
        self.meter.setValue(data.get("level", 0))
        state = str(data.get("state", "off"))
        mic = "No microphone found." if state == "no mic" else f"Microphone {state}."
        speech = data.get("issue") or f"STT: {data.get('available', 'none')}."
        self.status.setText(f"{mic}\n{speech}")

    def _save(self) -> None:
        self.action.emit("voice.configure", {"values": {
            "mic_enabled": self.enabled.isChecked(), "mic_device": self.device.currentData() or "",
            "stt": {"provider": self.provider.currentData(),
                    "language": self.language.currentData()},
        }})
