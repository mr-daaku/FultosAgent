"""Configure providers and pick a default model for each role."""

from __future__ import annotations

from contextlib import suppress
from threading import Thread

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QApplication, QComboBox, QInputDialog, QLineEdit, QPushButton, QWidget

from fultos.core import provider_checks, providers
from fultos.security.secrets import remember_secret
from fultos.ui import theme
from fultos.ui.form import form_for, hint, row, saved
from fultos.ui.model_editor import ROLES, ModelEditor


class ModelsPage(QWidget):
    tested = Signal(object)

    def __init__(self) -> None:
        super().__init__()
        self.document = providers.read_document()
        self.sharing = False
        form = form_for(self)
        self.provider = QComboBox()
        self.url, self.key = QLineEdit(), QLineEdit()
        self.key.setEchoMode(QLineEdit.EchoMode.Password)
        self.show_key = QPushButton("Show")
        copy = QPushButton("Copy")
        self.test = QPushButton("Test")
        self.test_all = QPushButton("Test all")
        self.feedback = hint()
        for code in dict.fromkeys((*providers.PRESETS, *self.document.get("providers", {}))):
            preset = providers.PRESETS.get(code)
            self.provider.addItem(preset.name if preset else code, code)
        add = QPushButton("Add provider")
        add.clicked.connect(self._add_provider)
        form.addRow("Provider", row(self.provider, add))
        form.addRow("API base URL", self.url)
        form.addRow("API key", row(self.key, self.show_key, copy))
        form.addRow(row(self.test, self.test_all), self.feedback)
        form.addRow(hint("Automatic picks the fastest verified model for each role."))
        self.routes = {}
        for role in ROLES:
            picker = self.routes[role] = QComboBox()
            picker.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
            picker.setMinimumContentsLength(10)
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
        self.test.clicked.connect(lambda: self._test(False))
        self.test_all.clicked.connect(lambda: self._test(True))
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

    def _add_provider(self) -> None:
        name, accepted = QInputDialog.getText(self, "Add provider", "Provider name")
        name = " ".join(name.split())[:48]
        if accepted and name:
            index = self.provider.findData(name)
            if index < 0:
                self.provider.addItem(name, name)
                index = self.provider.count() - 1
            self.provider.setCurrentIndex(index)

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
        profile = provider_checks.profile_for(name, self.document, self.url.text())
        return provider_checks.key_for(name, profile)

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
            providers.save_profile(providers.read_document(), self.provider.currentData(),
                                   self.url.text(), secret)
            self.key.setModified(False)
            self.url.setModified(False)
            self._reload()
            saved(self.feedback)
            return True
        except Exception:  # noqa: BLE001
            self.feedback.setText("Could not save. Check the URL and Windows keyring.")
            return False

    def _test(self, all_providers: bool) -> None:
        if not self._save_profile():
            return
        try:
            current = providers.read_document()
            names = (provider_checks.configured_names(current) if all_providers else
                     [self.provider.currentData()])
            jobs = [(name, provider_checks.profile_for(
                name, current, "" if all_providers else self.url.text(),
            )) for name in names]
        except (OSError, ValueError):
            self.feedback.setText("Check the provider URL.")
            return
        if not jobs:
            self.feedback.setText("Add a provider first.")
            return
        self.test.setEnabled(False)
        self.test_all.setEnabled(False)
        self.feedback.setText("Testing…")

        def check() -> None:
            results = [provider_checks.probe(name, profile) for name, profile in jobs]
            with suppress(RuntimeError):
                self.tested.emit(results)

        Thread(target=check, daemon=True).start()

    def _result(self, results: list[provider_checks.Check]) -> None:
        self.test.setEnabled(True)
        self.test_all.setEnabled(True)
        try:
            message, verified = provider_checks.apply_checks(results)
            self._reload()
        except (OSError, ValueError):
            self.feedback.setText("Could not save tested models. Run Test again.")
            return
        active = self.provider.currentData()
        for result in results:
            if result.name == active and result.catalog:
                self.editor.catalog(result.catalog.ids[:200])
        self.feedback.setStyleSheet(f"color: {theme.OK if verified else theme.ERROR};")
        self.feedback.setText(message)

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
            provider_checks.set_route(role, self.routes[role].currentData())
            saved(self.feedback)
        except (OSError, ValueError):
            self.feedback.setText("Could not save the default model.")
