from pathlib import Path

import cv2
import numpy as np
from PySide6.QtCore import QSettings
from PySide6.QtGui import QImage
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QWidget

from fultos.cursor.status_pill import StatusPill
from fultos.link.pairing import pairing_uri
from fultos.ui import pairing_card

KEY = "K7QM-92XD-4T8Z"  # Public contract example.
HOST = "192.168.1.20"
ALT = "10.23.38.230"
NAME = "My PC & lab"
LINK = {"enabled": True, "key": KEY, "address": f"{HOST}:8766",
        "adapters": [{"name": "Wi-Fi", "ip": HOST}, {"name": "Ethernet", "ip": ALT}]}


def decode(card: pairing_card.PairingCard) -> str:
    image = card.code.grab().toImage().convertToFormat(QImage.Format.Format_Grayscale8)
    rows = np.frombuffer(image.constBits(), dtype=np.uint8).reshape(
        image.height(), image.bytesPerLine(),
    )[:, :image.width()]
    assert np.all(rows[0] == 255) and np.all(rows[:, 0] == 255)
    return cv2.QRCodeDetector().detectAndDecode(rows)[0]


def test_qr_round_trip_address_refresh_and_key_rotation() -> None:
    app = QApplication.instance() or QApplication([])
    parent = QWidget()
    card = pairing_card.PairingCard(parent, pc_name=NAME)
    try:
        assert not card.isVisible() and not card.key.text()
        card.show_for(LINK)
        app.processEvents()
        assert card.key.text() == KEY
        assert decode(card) == pairing_uri(HOST, 8766, KEY, NAME, alt=[ALT])
        card.update_state({**LINK, "address": f"{ALT}:8766"})
        assert card.isVisible()
        assert decode(card) == pairing_uri(ALT, 8766, KEY, NAME, alt=[HOST])
        rotated = {**LINK, "key": "12AB-34CD-56EF"}
        card.update_state(rotated)
        assert not card.isVisible() and not card.key.text()
        card.show_for(rotated)
        assert decode(card) == pairing_uri(HOST, 8766, rotated["key"], NAME, alt=[ALT])
        card.update_state({**rotated, "enabled": False})
        assert not card.isVisible() and not card.key.text()
    finally:
        card.close()


def test_card_expires_even_if_raised_or_refreshed(monkeypatch) -> None:
    app = QApplication.instance() or QApplication([])
    monkeypatch.setattr(pairing_card, "HIDE_AFTER_MS", 400)
    parent = QWidget()
    card = pairing_card.PairingCard(parent, pc_name=NAME)
    try:
        card.show_for(LINK)
        app.processEvents()
        assert card.isVisible()
        QTest.qWait(70)
        remaining = card._timer.remainingTime()
        card.show_for(LINK)
        assert card._timer.remainingTime() <= remaining
        QTest.qWait(430)
        assert not card.isVisible() and not card.key.text() and not card._uri
    finally:
        card.close()


def test_link_page_and_pill_open_one_card(tmp_path: Path) -> None:
    app = QApplication.instance() or QApplication([])
    store = QSettings(str(tmp_path / "qr.ini"), QSettings.Format.IniFormat)
    pill = StatusPill(store)
    pill.show()
    try:
        pill.host.open()
        page = pill.host.dialog.link
        assert not page.show_qr.isEnabled() and pill.host.pairing is None
        pill.set_status({"link": LINK})
        pill.host.dialog.select(1)
        app.processEvents()
        assert page.show_qr.isEnabled() and page.show_qr.height() >= 44
        page.show_qr.click()
        card = pill.host.pairing
        assert card and card.isVisible()
        card.close()
        pill.link.qr_requested.emit()
        assert pill.host.pairing is card and card.isVisible()
        page.regen.click()
        assert not card.isVisible()
    finally:
        if pill.host.pairing:
            pill.host.pairing.close()
        pill.host.dialog.close()
        pill.close()
