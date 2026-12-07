"""Local editor for provider connections and role-specific models."""

from __future__ import annotations

from copy import deepcopy
from typing import Any

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QFormLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from fultos.core import providers
from fultos.security.secrets import redact

_STYLE = """
QDialog { background: #181d29; }
QWidget { color: #edf2ff; font-size: 13px; }
QTabWidget::pane { border: 1px solid #373f53; border-radius: 8px; }
QTabBar::tab {
    background: #202838; color: #b9c5e0; padding: 10px 18px; margin-right: 3px;
}
QTabBar::tab:selected { background: #334469; color: white; }
QLineEdit, QComboBox {
    background: #111827; border: 1px solid #414d66; border-radius: 6px; padding: 7px;
}
QComboBox QAbstractItemView { background: #202838; selection-background-color: #315ab6; }
QPushButton { background: #315ab6; border-radius: 7px; padding: 8px 16px; font-weight: 600; }
QPushButton:hover { background: #406cce; }
"""


class ProviderDialog(QDialog):
    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent, Qt.WindowType.Dialog | Qt.WindowType.WindowStaysOnTopHint)
        self.document = providers.read_document()
        self.setWindowTitle("Fultos • Model settings")
        self.setMinimumWidth(540)
        self.setStyleSheet(_STYLE)
        self.tabs = QTabWidget()
        self.feedback = QLabel()
        self.feedback.setTextFormat(Qt.TextFormat.PlainText)
        self.feedback.setWordWrap(True)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 18, 18, 18)
        layout.addWidget(self.tabs)
        layout.addWidget(self.feedback)

        provider_form = self._tab("Providers")
        self.profile = QComboBox()
        for key, preset in providers.PRESETS.items():
            self.profile.addItem(preset.name, key)
        for key in self.document.get("providers", {}):
            if self.profile.findData(key) < 0:
                self.profile.addItem(key, key)
        self.url = QLineEdit()
        self.url.setPlaceholderText("https://provider.example/v1")
        self.key = QLineEdit()
        self.key.setEchoMode(QLineEdit.EchoMode.Password)
        provider_form.addRow("Provider", self.profile)
        provider_form.addRow("API base URL", self.url)
        provider_form.addRow("API key", self.key)
        self._button(provider_form, "Save provider", self._save_profile)
        self.profile.currentIndexChanged.connect(self._show_profile)

        model_form = self._tab("Models")
        self.model = QComboBox()
        self.model_name = QLineEdit()
        self.model_id = QLineEdit()
        self.model_id.setPlaceholderText("Exact model ID from the provider")
        self.model_provider = QComboBox()
        self.role = QComboBox()
        for role in (*providers.CHAT_ROLES, "embedding", "asr", "tts"):
            self.role.addItem(role.capitalize(), role)
        self.native_tools = QCheckBox("Supports native tool calls")
        self.images = QCheckBox("Accepts images")
        for label, field in (
            ("Model entry", self.model), ("Name", self.model_name),
            ("Model ID", self.model_id), ("Provider", self.model_provider), ("Role", self.role),
        ):
            model_form.addRow(label, field)
        model_form.addRow(self.native_tools)
        model_form.addRow(self.images)
        self._button(model_form, "Save model", self._save_model)
        self.model.currentIndexChanged.connect(self._show_model)
        self.role.currentIndexChanged.connect(self._role_changed)

        route_form = self._tab("Default models")
        self.routes = {}
        for role in providers.CHAT_ROLES:
            picker = self.routes[role] = QComboBox()
            route_form.addRow(role.capitalize(), picker)
        self._button(route_form, "Save defaults", self._save_routes)
        self._show_profile()
        self._refresh_models()

    def _tab(self, label: str) -> QFormLayout:
        page = QWidget()
        form = QFormLayout(page)
        form.setContentsMargins(18, 18, 18, 18)
        form.setVerticalSpacing(10)
        self.tabs.addTab(page, label)
        return form

    @staticmethod
    def _button(form: QFormLayout, label: str, action: Any) -> None:
        button = QPushButton(label)
        button.clicked.connect(action)
        form.addRow("", button)

    def _show_profile(self) -> None:
        name = self.profile.currentData()
        preset = providers.PRESETS.get(name, providers.PRESETS["custom"])
        saved = self.document.get("providers", {}).get(name, {})
        self.url.setText(saved.get("base_url", preset.base_url))
        self.key.clear()
        if saved.get("credential_ref"):
            hint = "Stored in Windows. Enter a new key to replace it."
        elif saved.get("api_key_env") or preset.api_key_env:
            hint = "Enter API key, or use the provider's environment key."
        else:
            hint = "Enter the endpoint's API key."
        self.key.setPlaceholderText(hint)

    def _save_profile(self) -> None:
        try:
            self.document = providers.save_profile(
                self.document, self.profile.currentData(), self.url.text(), self.key.text().strip(),
            )
        except Exception as exc:  # noqa: BLE001 — keep the editor open and allow a correction
            message, secret = redact(str(exc)), self.key.text().strip()
            self._message(message.replace(secret, "***") if secret else message, error=True)
            return
        self._show_profile()
        self._refresh_models(self.model.currentData())
        self._message("Provider saved. Changes apply to the next task.")

    def _refresh_models(self, selected: str | None = None) -> None:
        self.model.blockSignals(True)
        self.model.clear()
        self.model.addItem("Add a model…", None)
        for row in self.document["models"]:
            self.model.addItem(f"{row['name']} · {row['task'].capitalize()}", row["name"])
        self.model.setCurrentIndex(max(0, self.model.findData(selected)))
        self.model.blockSignals(False)
        self.model_provider.clear()
        self.model_provider.addItem("Existing model endpoint", None)
        for name in self.document.get("providers", {}):
            preset = providers.PRESETS.get(name)
            self.model_provider.addItem(preset.name if preset else name, name)
        for role, picker in self.routes.items():
            picker.clear()
            picker.addItem("First model for this role", None)
            for row in self.document["models"]:
                if row["task"] == role:
                    picker.addItem(f"{row['name']} · {row['model_id']}", row["name"])
            selected_route = self.document.get("routes", {}).get(role)
            picker.setCurrentIndex(max(0, picker.findData(selected_route)))
        self._show_model()

    def _show_model(self) -> None:
        current = self.model.currentData()
        row = next((m for m in self.document["models"] if m["name"] == current), {})
        self.model_name.setText(row.get("name", ""))
        self.model_id.setText(row.get("model_id", ""))
        index = self.model_provider.findData(row.get("provider"))
        if not row and self.model_provider.count() > 1:
            index = 1
        self.model_provider.setCurrentIndex(max(0, index))
        self.role.setCurrentIndex(max(0, self.role.findData(row.get("task"))))
        self.native_tools.setChecked(row.get("supports_tools", True))
        self.images.setChecked(row.get("supports_vision", False))

    def _role_changed(self) -> None:
        if self.role.currentData() == "vision":
            self.images.setChecked(True)

    def _save_model(self) -> None:
        name, model_id = self.model_name.text().strip(), self.model_id.text().strip()
        selected, profile = self.model.currentData(), self.model_provider.currentData()
        if not name or not model_id or "<" in model_id:
            self._message("Enter a name and the actual model ID.", error=True)
            return
        if not selected and not profile:
            self._message("Save a provider first, then select it for this model.", error=True)
            return
        updated = deepcopy(self.document)
        rows = updated["models"]
        existing = next((row for row in rows if row["name"] == selected), None)
        if existing and existing.get("provider") and not profile:
            self._message("Select a saved provider for this model.", error=True)
            return
        entry = existing if existing is not None else {}
        entry.update(name=name, model_id=model_id, task=self.role.currentData(),
                     supports_tools=self.native_tools.isChecked(),
                     supports_vision=self.images.isChecked())
        if profile:
            entry["provider"] = profile
            entry.pop("base_url", None)
            entry.pop("api_key_env", None)
        if existing is None:
            rows.append(entry)
        for role, default in list(updated.get("routes", {}).items()):
            if default == selected:
                if entry["task"] == role:
                    updated["routes"][role] = name
                else:
                    del updated["routes"][role]
        if selected and selected != name:
            for row in rows:
                if "fallbacks" in row:
                    row["fallbacks"] = [
                        name if item == selected else item for item in row["fallbacks"]
                    ]
        if self._save(updated, "Model saved. Choose a default on the Default models tab."):
            self._refresh_models(name)

    def _save_routes(self) -> None:
        routes = dict(self.document.get("routes", {}))
        for role, picker in self.routes.items():
            if picker.currentData() is None:
                routes.pop(role, None)
            else:
                routes[role] = picker.currentData()
        self._save({**self.document, "routes": routes}, "Defaults saved for the next task.")

    def _save(self, updated: dict[str, Any], message: str) -> bool:
        try:
            providers.save_document(updated, self.document)
        except Exception as exc:  # noqa: BLE001 — validation and I/O errors belong in the UI
            self._message(redact(str(exc)), error=True)
            return False
        self.document = updated
        self._message(message)
        return True

    def _message(self, text: str, *, error: bool = False) -> None:
        self.feedback.setStyleSheet("color: #ffb2a7" if error else "color: #9cdbbc")
        self.feedback.setText(text)
