"""Edit model entries while retaining references and per-model options."""

from __future__ import annotations

from copy import deepcopy

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QCheckBox, QComboBox, QGroupBox, QLineEdit, QPushButton

from fultos.core import providers
from fultos.link.protocol import Json
from fultos.ui.form import form_for, hint, saved

ROLES = (*providers.CHAT_ROLES, "asr")


class ModelEditor(QGroupBox):
    saved = Signal()

    def __init__(self) -> None:
        super().__init__("Model entries")
        form = form_for(self)
        self.entry, self.provider, self.role = QComboBox(), QComboBox(), QComboBox()
        self.name, self.model = QLineEdit(), QComboBox()
        self.model.setEditable(True)
        self.tools = QCheckBox("Native tool calls")
        self.images = QCheckBox("Accepts images")
        self.feedback = hint()
        self.document: Json = {"models": []}
        for role in (*ROLES, "embedding", "tts"):
            self.role.addItem(role.upper() if role == "asr" else role.capitalize(), role)
        for label, widget in (("Entry", self.entry), ("Name", self.name), ("Model ID", self.model),
                              ("Provider", self.provider), ("Role", self.role)):
            form.addRow(label, widget)
        form.addRow(self.tools, self.images)
        self.commit = QPushButton("Add entry")
        form.addRow(self.commit, self.feedback)
        self.entry.currentIndexChanged.connect(self.load_entry)
        self.role.currentIndexChanged.connect(self._vision_default)
        self.commit.clicked.connect(self.save)

    def populate(self, document: Json, selected: str | None = None) -> None:
        self.document = document
        self.entry.blockSignals(True)
        self.entry.clear()
        self.entry.addItem("New entry", None)
        for item in document.get("models", []):
            self.entry.addItem(item["name"], item["name"])
        self.provider.clear()
        self.provider.addItem("Existing endpoint", None)
        for name in document.get("providers", {}):
            self.provider.addItem(name, name)
        self.entry.setCurrentIndex(max(0, self.entry.findData(selected)))
        self.entry.blockSignals(False)
        self.load_entry()

    def catalog(self, values: list[str]) -> None:
        text = self.model.currentText()
        self.model.clear()
        self.model.addItems(values)
        self.model.setEditText(text)

    def _vision_default(self) -> None:
        if self.role.currentData() == "vision":
            self.images.setChecked(True)

    def load_entry(self) -> None:
        selection = self.entry.currentData()
        row = next((e for e in self.document.get("models", []) if e["name"] == selection), {})
        self.name.setText(row.get("name", ""))
        self.model.setEditText(row.get("model_id", ""))
        self.role.setCurrentIndex(max(0, self.role.findData(row.get("task"))))
        index = self.provider.findData(row.get("provider"))
        if not row and self.provider.count() > 1:
            index = 1
        self.provider.setCurrentIndex(max(0, index))
        self.tools.setChecked(row.get("supports_tools", True))
        self.images.setChecked(row.get("supports_vision", False))
        self.commit.setText("Update entry" if selection else "Add entry")

    def save(self) -> None:
        selected, profile = self.entry.currentData(), self.provider.currentData()
        name, model = self.name.text().strip(), self.model.currentText().strip()
        if not name or not model or "<" in model:
            self.feedback.setText("Enter a name and the actual model ID.")
            return
        try:
            current = providers.read_document()
            updated = deepcopy(current)
            rows = updated["models"]
            existing = next((item for item in rows if item["name"] == selected), None)
            if not profile and (existing is None or existing.get("provider")):
                raise ValueError("Select a saved provider.")
            entry = existing if existing is not None else {}
            role = self.role.currentData()
            entry.update(name=name, model_id=model, task=role,
                         supports_tools=self.tools.isChecked(),
                         supports_vision=self.images.isChecked())
            if profile:
                entry["provider"] = profile
                for key in ("base_url", "api_key_env"):
                    entry.pop(key, None)
            if existing is None:
                rows.append(entry)
            routes = updated.get("routes", {})
            for key, value in list(routes.items()):
                if selected and value == selected:
                    if key == role:
                        routes[key] = name
                    else:
                        routes.pop(key)
            if selected and selected != name:
                for item in rows:
                    if "fallbacks" in item:
                        item["fallbacks"] = [name if m == selected else m
                                             for m in item["fallbacks"]]
            providers.save_document(updated, current)
        except (ValueError, OSError) as exc:
            self.feedback.setText(str(exc))
            return
        self.populate(updated, name)
        saved(self.feedback)
        self.saved.emit()
