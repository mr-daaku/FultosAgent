"""Sidebar settings window opened by the status pill."""

from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QButtonGroup,
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from fultos.link.protocol import Json
from fultos.ui import theme
from fultos.ui.about_page import AboutPage
from fultos.ui.appearance_page import AppearancePage
from fultos.ui.form import hint
from fultos.ui.link_page import LinkPage
from fultos.ui.models_page import ModelsPage
from fultos.ui.screen_page import ScreenPage
from fultos.ui.voice_page import VoicePage

if TYPE_CHECKING:
    from fultos.cursor.status_pill import StatusPill


class SettingsWindow(QDialog):
    action = Signal(str, dict)

    def __init__(self, parent: StatusPill) -> None:
        super().__init__(parent, Qt.WindowType.Dialog | Qt.WindowType.WindowStaysOnTopHint)
        self.setWindowTitle("Fultos Settings")
        self.setObjectName("fultos-settings")
        self.resize(780, 560)
        self.setMinimumSize(640, 448)
        self.setFont(theme.font())
        self.setStyleSheet(theme.SETTINGS)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(14, 14, 14, 14)
        layout.setSpacing(12)
        sidebar = QFrame()
        sidebar.setObjectName("sidebar")
        sidebar.setFixedWidth(144)
        nav = QVBoxLayout(sidebar)
        nav.setContentsMargins(9, 12, 9, 12)
        nav.setSpacing(4)
        self.stack = QStackedWidget()
        self.group = QButtonGroup(self)
        try:
            self.models = ModelsPage()
            models_widget: QWidget = self.models
        except (OSError, ValueError):
            self.models = None
            models_widget = hint("Could not read models.json.")
        self.link, self.voice, self.screen = LinkPage(), VoicePage(), ScreenPage()
        self.pages = (
            ("Models", "◈", models_widget), ("Link", "⌁", self.link), ("Voice", "◉", self.voice),
            ("Screen", "▣", self.screen), ("Appearance", "✦", AppearancePage(parent)),
            ("About", "ⓘ", AboutPage()),
        )
        for index, (title, icon, page) in enumerate(self.pages):
            button = QPushButton(f"{icon}   {title}")
            button.setCheckable(True)
            button.setProperty("nav", True)
            button.setAccessibleName(title)
            self.group.addButton(button, index)
            nav.addWidget(button)
            self.stack.addWidget(self._wrap(title, page))
        nav.addStretch()
        layout.addWidget(sidebar)
        layout.addWidget(self.stack, 1)
        self.group.idClicked.connect(self.stack.setCurrentIndex)
        self.group.button(0).setChecked(True)
        for page in (self.link, self.voice, self.screen):
            page.action.connect(self.action)

    @staticmethod
    def _wrap(title: str, page: QWidget) -> QFrame:
        container = QFrame()
        container.setObjectName("settings-card")
        layout = QVBoxLayout(container)
        layout.setContentsMargins(6, 9, 6, 4)
        header = QLabel(title)
        header.setStyleSheet("font-size: 22px; font-weight: 700; padding: 6px 15px;")
        layout.addWidget(header)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.viewport().setAutoFillBackground(False)
        page.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        page.setObjectName("settings-page")
        page.setStyleSheet("#settings-page {background-color: transparent;}")
        scroll.setWidget(page)
        layout.addWidget(scroll)
        return container

    def select(self, index: int) -> None:
        self.group.button(index).setChecked(True)
        self.stack.setCurrentIndex(index)

    def update_state(self, values: Json) -> None:
        link, voice = values.get("link"), values.get("voice")
        if isinstance(link, dict):
            if self.models:
                self.models.hide_secret(bool(link.get("viewing")))
            self.link.update_state(link)
            self.screen.update_state(link)
        if isinstance(voice, dict):
            self.voice.update_state(voice)
