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


def test_minimize_keeps_only_title_settings_and_restore(tmp_path: Path) -> None:
    app = QApplication.instance() or QApplication([])
    store = QSettings(str(tmp_path / "mini.ini"), QSettings.Format.IniFormat)
    pill = StatusPill(store)
    pill.show()
    try:
        pill.set_status({"task": "Writing in Notepad",
                         "network": {"quality": "Fast", "latency_ms": 171}})
        app.processEvents()
        full_width = pill.width()
        assert "171 ms" in pill.network.toolTip()
        QTest.mouseClick(pill.resize_button, Qt.MouseButton.LeftButton)
        app.processEvents()
        visible = [
            pill.layout().itemAt(index).widget()
            for index in range(pill.layout().count())
            if pill.layout().itemAt(index).widget().isVisible()
        ]
        assert visible == [pill.task, pill.setup, pill.resize_button]
        assert pill.task.text() == "Writing in Notepad"
        assert pill.minimized and pill.width() < full_width
        QTest.mouseClick(pill.resize_button, Qt.MouseButton.LeftButton)
        assert not pill.minimized and pill.width() == full_width
        assert pill.stop_button.isVisible() and pill.network.isVisible()
    finally:
        pill.close()
