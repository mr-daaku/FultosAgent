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
from fultos.ui.form import form_for, hint, row


class VoicePage(QWidget):
    action = Signal(str, dict)

    def __init__(self) -> None:
        super().__init__()
        form = form_for(self)
        self.enabled = QCheckBox("Enable PC push-to-talk")
        self.provider = QComboBox()
        self.language = QComboBox()
        self.device = QComboBox()
        self.playback = QCheckBox("Speak on this PC")
        self.progress = QCheckBox("Announce actions")
        self.output_language = QComboBox()
        self.output_gender = QComboBox()
        self.output_status = hint()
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
        for text, key in (("Follow task language", "auto"), ("Hindi", "hi"),
                          ("English", "en"), ("Hinglish", "hinglish")):
            self.output_language.addItem(text, key)
        for text, key in (("Automatic", "auto"), ("Female", "female"), ("Male", "male")):
            self.output_gender.addItem(text, key)
        form.addRow(row(self.playback, self.progress))
        form.addRow("Spoken language", self.output_language)
        form.addRow("Voice", self.output_gender)
        form.addRow(self.output_status)
        self.enabled.setToolTip("Hold the mic button on the status pill to speak.")
        form.addRow(self.enabled)
        for label, widget in (("Speech to text", self.provider), ("Input language", self.language),
                              ("Microphone", self.device)):
            form.addRow(label, widget)
        form.addRow("Input level", row(self.meter, test))
        form.addRow(self.status)
        test.clicked.connect(lambda: self.action.emit("voice.test", {}))
        self.enabled.toggled.connect(self._save)
        self.progress.toggled.connect(self._save)
        self.playback.toggled.connect(
            lambda enabled: self.action.emit("voice.playback", {"enabled": enabled}),
        )
        for field in (self.provider, self.language, self.device, self.output_language,
                      self.output_gender):
            field.currentIndexChanged.connect(self._save)
        self._options: Json = {}

    def update_state(self, data: Json) -> None:
        options = {k: v for k, v in data.items() if k not in {"level", "state"}}
        if options and options != self._options:
            self._options = options
            fields = (self.enabled, self.provider, self.language, self.device, self.playback,
                      self.progress, self.output_language, self.output_gender)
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
            tts = data.get("tts", {})
            self.playback.setChecked(data.get("play_on_pc", True))
            self.progress.setChecked(tts.get("progress", True))
            self.output_language.setCurrentIndex(
                max(0, self.output_language.findData(tts.get("language"))),
            )
            self.output_gender.setCurrentIndex(
                max(0, self.output_gender.findData(tts.get("gender"))),
            )
            self.output_status.setText(str(data.get("output_status", "")))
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
            "tts": {"progress": self.progress.isChecked(),
                    "language": self.output_language.currentData(),
                    "gender": self.output_gender.currentData()},
        }})
