"""Configure providers and pick a default model for each role."""

from __future__ import annotations

from contextlib import suppress
from threading import Thread

import httpx
from PySide6.QtCore import Signal
from PySide6.QtWidgets import QApplication, QComboBox, QLineEdit, QPushButton, QWidget

from fultos.core import providers
from fultos.core.config import load_models, require_env, require_model_key
from fultos.security.secrets import remember_secret
from fultos.ui import theme
from fultos.ui.form import form_for, hint, row, saved
from fultos.ui.model_editor import ROLES, ModelEditor


class ModelsPage(QWidget):
    tested = Signal(str, list)

    def __init__(self) -> None:
        super().__init__()
        self.document = providers.read_document()
        self.sharing = False
        form = form_for(self)
        self.provider = QComboBox()
        self.url = QLineEdit()
        self.key = QLineEdit()
        self.key.setEchoMode(QLineEdit.EchoMode.Password)
        self.show_key = QPushButton("Show")
        copy = QPushButton("Copy")
        self.test = QPushButton("Test")
        self.feedback = hint()
        for code, preset in providers.PRESETS.items():
            self.provider.addItem(preset.name, code)
        for name in self.document.get("providers", {}):
            if self.provider.findData(name) < 0:
                self.provider.addItem(name, name)
        form.addRow("Provider", self.provider)
        form.addRow("API base URL", self.url)
        form.addRow("API key", row(self.key, self.show_key, copy))
        form.addRow(self.test, self.feedback)
        form.addRow(hint("Test loads the provider’s available models. Defaults apply next task."))
        self.routes = {}
        for role in ROLES:
            picker = self.routes[role] = QComboBox()
            form.addRow("Speech (ASR)" if role == "asr" else role.capitalize(), picker)
            picker.activated.connect(lambda _, role=role: self._choose(role))
        editor_toggle = QPushButton("Edit model entries")
        self.editor = ModelEditor()
        self.editor.hide()
        form.addRow(editor_toggle)
        form.addRow(self.editor)
        editor_toggle.clicked.connect(lambda: self.editor.setVisible(self.editor.isHidden()))
        self.editor.saved.connect(self._reload)
        self.provider.currentIndexChanged.connect(self._profile)
        self.url.editingFinished.connect(self._save_profile)
        self.key.editingFinished.connect(self._save_profile)
        self.show_key.clicked.connect(self._toggle_key)
        copy.clicked.connect(self._copy)
        self.test.clicked.connect(self._test)
        self.tested.connect(self._result)
        self._profile()

    def _profile(self) -> None:
        code = self.provider.currentData()
        preset = providers.PRESETS.get(code, providers.PRESETS["custom"])
        saved = self.document.get("providers", {}).get(code, {})
        self.url.setText(saved.get("base_url", preset.base_url))
        self.key.clear()
        self.key.setEchoMode(QLineEdit.EchoMode.Password)
        self.show_key.setText("Show")
        self.hide_secret(self.sharing)
        self.key.setPlaceholderText("Saved in Windows" if saved.get("credential_ref")
                                    else "Paste a provider key")
        self._reload()

    def hide_secret(self, sharing: bool) -> None:
        self.sharing = sharing
        self.show_key.setEnabled(not sharing)
        if sharing:
            self.key.setEchoMode(QLineEdit.EchoMode.Password)
            self.show_key.setText("Show")
            if self.isVisible():
                self.key.repaint()

    def _saved_key(self) -> str:
        name = self.provider.currentData()
        preset = providers.PRESETS.get(name, providers.PRESETS["custom"])
        saved = self.document.get("providers", {}).get(name, {})
        if ref := saved.get("credential_ref"):
            if saved.get("base_url") == self.url.text().rstrip("/"):
                return providers.get_key(name, saved["base_url"], ref) or ""
        if self.url.text().rstrip("/") == preset.base_url:
            with suppress(Exception):
                return require_env(saved.get("api_key_env") or preset.api_key_env)
        for entry in load_models():
            if entry.base_url.rstrip("/") == self.url.text().rstrip("/"):
                with suppress(Exception):
                    return require_model_key(entry)
        return ""

    def _copy(self) -> None:
        try:
            QApplication.clipboard().setText(self.key.text() or self._saved_key())
            self.feedback.setText("Copied.")
        except Exception:  # noqa: BLE001 — local vault can be locked
            self.feedback.setText("Could not read the saved key.")

    def _toggle_key(self) -> None:
        visible = self.key.echoMode() == QLineEdit.EchoMode.Normal
        try:
            if not visible and not self.key.text():
                self.key.setText(self._saved_key())
            self.key.setEchoMode(QLineEdit.EchoMode.Password if visible
                                 else QLineEdit.EchoMode.Normal)
            self.show_key.setText("Show" if visible else "Hide")
        except Exception:  # noqa: BLE001
            self.feedback.setText("Could not read the saved key.")

    def _save_profile(self) -> bool:
        if not (self.key.isModified() or self.url.isModified()):
            return True
        try:
            secret = self.key.text().strip() if self.key.isModified() else ""
            remember_secret(secret)
            self.document = providers.save_profile(providers.read_document(),
                                                   self.provider.currentData(),
                                                   self.url.text().rstrip("/"), secret)
            self.key.setModified(False)
            self.url.setModified(False)
            self._reload()
            saved(self.feedback)
            return True
        except Exception:  # noqa: BLE001
            self.feedback.setText("Could not save. Check the URL and Windows keyring.")
            return False

    def _test(self) -> None:
        if not self._save_profile():
            return
        try:
            url = providers.Profile(base_url=self.url.text()).base_url
            key = self.key.text() or self._saved_key()
        except Exception:  # noqa: BLE001
            self.feedback.setText("Check the provider and saved key.")
            return
        self.test.setEnabled(False)
        self.feedback.setText("Testing…")

        def check() -> None:
            message, items = "Connection failed.", []
            try:
                response = httpx.get(f"{url}/models", headers={"Authorization": f"Bearer {key}"},
                                     timeout=10, follow_redirects=False)
                response.raise_for_status()
                items = [item["id"] for item in response.json()["data"] if "id" in item][:200]
                message = f"Connected · {len(items)} models"
            except (httpx.HTTPError, ValueError, KeyError, TypeError):
                pass
            with suppress(RuntimeError):
                self.tested.emit(message, items)

        Thread(target=check, daemon=True).start()

    def _result(self, message: str, items: list[str]) -> None:
        self.test.setEnabled(True)
        self.feedback.setStyleSheet(f"color: {theme.OK if items else theme.ERROR};")
        self.feedback.setText(message)
        self.editor.catalog(items)

    def _reload(self) -> None:
        self.document = providers.read_document()
        self.editor.populate(self.document, self.editor.entry.currentData())
        for role, picker in self.routes.items():
            picker.clear()
            picker.addItem("Automatic", None)
            for model in self.document["models"]:
                if model["task"] == role:
                    picker.addItem(f"{model['name']} · {model['model_id']}", model["name"])
            picker.setCurrentIndex(max(0, picker.findData(self.document["routes"].get(role)))
                                   if "routes" in self.document else 0)

    def _choose(self, role: str) -> None:
        try:
            current = providers.read_document()
            routes = dict(current.get("routes", {}))
            selected = self.routes[role].currentData()
            if selected:
                routes[role] = selected
            else:
                routes.pop(role, None)
            providers.save_document({**current, "routes": routes}, current)
            saved(self.feedback)
        except (OSError, ValueError):
            self.feedback.setText("Could not save the default model.")
