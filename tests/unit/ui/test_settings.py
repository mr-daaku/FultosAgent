from pathlib import Path

from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QApplication, QLineEdit

from fultos.cursor.status_pill import StatusPill
from fultos.ui.settings_window import SettingsWindow


def test_pages_and_capture_privacy(tmp_path: Path) -> None:
    app = QApplication.instance() or QApplication([])
    store = QSettings(str(tmp_path / "panel.ini"), QSettings.Format.IniFormat)
    pill = StatusPill(store)
    window = SettingsWindow(pill)
    try:
        window.show()
        app.processEvents()
        assert tuple(title for title, _, _ in window.pages) == (
            "Models", "Link", "Voice", "Screen", "Appearance", "About",
        )
        assert "asr" in window.models.routes
        assert window.group.button(0).height() >= 36
        assert window.models.test.height() >= 36
        assert pill.stop_button.height() >= 36
        window.models.key.setText("private-value")
        window.models.key.setEchoMode(QLineEdit.EchoMode.Normal)
        window.update_state({"link": {"enabled": True, "key": "sample", "viewing": True},
                             "voice": {"state": "no mic"}})
        assert window.link.key.text() == "Hidden while viewing"
        assert window.models.key.echoMode() == QLineEdit.EchoMode.Password
        assert not window.models.show_key.isEnabled()
        assert "No microphone found" in window.voice.status.text()
        issue = "No working speech-to-text provider. Choose Local Whisper in Voice."
        pill.set_status({"mic": "no mic", "voice": {"state": "no mic", "issue": issue}})
        window.update_state({"voice": {"state": "no mic", "issue": issue}})
        assert pill.mic.text() == "No STT"
        assert issue in pill.mic.toolTip() and issue in window.voice.status.text()
        window.update_state({"voice": {"tts": {"language": "hi", "gender": "female"},
                                       "output_status": "Hindi voice unavailable"}})
        assert window.voice.output_language.currentData() == "hi"
        assert window.voice.output_gender.currentData() == "female"
        assert window.voice.output_status.text() == "Hindi voice unavailable"
    finally:
        window.close()
        pill.close()
