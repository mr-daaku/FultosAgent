"""Version and local documentation shortcuts."""

from PySide6.QtCore import QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QLabel, QPushButton, QWidget

from fultos import __version__
from fultos.ui.form import form_for
from fultos.utils import paths


class AboutPage(QWidget):
    def __init__(self) -> None:
        super().__init__()
        form = form_for(self)
        form.addRow("Version", QLabel(f"v{__version__}"))
        home = paths.MODELS_FILE.parent
        for caption, location in (("Open logs folder", home / "logs"),
                                  ("Open README", home / "README.md")):
            button = QPushButton(caption)
            button.clicked.connect(lambda _, p=location: QDesktopServices.openUrl(
                QUrl.fromLocalFile(str(p)),
            ))
            form.addRow(button)
