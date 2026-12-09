from pathlib import Path

from PySide6.QtCore import QSettings, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from fultos.cursor.status_pill import StatusPill


def test_collapse_keeps_stop_and_restores_link(tmp_path: Path) -> None:
    app = QApplication.instance() or QApplication([])
    settings = QSettings(str(tmp_path / "ui.ini"), QSettings.Format.IniFormat)
    pill = StatusPill(settings)
    pill.show()
    try:
        app.processEvents()
        width = pill.width()
        QTest.mouseDClick(pill.grip, Qt.MouseButton.LeftButton)
        assert pill.collapsed and pill.width() < width
        assert pill.stop_button.isVisible() and not pill.link.isVisible()
        pill.toggle_collapsed()
        assert not pill.collapsed and pill.link.isVisible()
        assert pill.width() == width
    finally:
        pill.close()
