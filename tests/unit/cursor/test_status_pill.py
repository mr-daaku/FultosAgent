from pathlib import Path

from PySide6.QtCore import QPoint, QRect, QSettings, QSize, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from fultos.cursor.pill_position import clamp_position
from fultos.cursor.status_pill import StatusPill


def test_clamp_uses_monitor_coordinates_and_work_area() -> None:
    bounds = QRect(-1280, 32, 1280, 992)
    pill = QSize(568, 54)
    assert clamp_position(QPoint(-1480, -40), pill, bounds) == QPoint(-1280, 32)
    assert clamp_position(QPoint(200, 1500), pill, bounds) == QPoint(-568, 970)
    assert clamp_position(QPoint(-900, 350), pill, bounds) == QPoint(-900, 350)


def test_pill_restores_position_and_emits_stop_once(tmp_path: Path) -> None:
    app = QApplication.instance() or QApplication([])
    settings = QSettings(str(tmp_path / "pill.ini"), QSettings.Format.IniFormat)
    area = app.primaryScreen().availableGeometry()
    saved = area.topLeft() + QPoint(16, 37)
    settings.setValue("pill/position", saved)
    pill = StatusPill(settings)
    assert pill.pos() == saved
    events: list[str] = []
    pill.stop_requested.connect(lambda: events.append("stop"))
    try:
        QTest.mouseClick(pill.stop_button, Qt.MouseButton.LeftButton)
        QTest.mouseClick(pill.stop_button, Qt.MouseButton.LeftButton)
        assert events == ["stop"]
        assert "Stopping" in pill.mode.text()
        assert not pill.stop_button.isEnabled()
    finally:
        pill.close()
