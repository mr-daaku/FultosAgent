"""Paint a level-M QR matrix with a four-module quiet zone."""

from __future__ import annotations

import segno
from PySide6.QtCore import QPoint, Qt
from PySide6.QtGui import QImage, QPainter, QPaintEvent
from PySide6.QtWidgets import QWidget

_QUIET_MODULES = 4


class QrCode(QWidget):
    def __init__(self) -> None:
        super().__init__()
        self.setFixedSize(300, 300)
        self.setAccessibleName("Phone pairing QR code")
        self._matrix: tuple[bytearray, ...] = ()

    def set_uri(self, uri: str) -> None:
        self._matrix = segno.make(uri, error="M", micro=False, boost_error=False).matrix
        self.update()

    def clear(self) -> None:
        self._matrix = ()
        self.update()

    def paintEvent(self, _: QPaintEvent) -> None:
        if not self._matrix:
            return
        ratio = self.devicePixelRatioF()
        pixels = round(self.width() * ratio)
        size = len(self._matrix) + 2 * _QUIET_MODULES
        module = pixels // size
        if not module:
            return
        offset = (pixels - module * size) // 2 + _QUIET_MODULES * module
        image = QImage(pixels, pixels, QImage.Format.Format_RGB32)
        image.fill(Qt.GlobalColor.white)
        painter = QPainter(image)
        for y, row in enumerate(self._matrix):
            for x, black in enumerate(row):
                if black:
                    painter.fillRect(offset + x * module, offset + y * module,
                                     module, module, Qt.GlobalColor.black)
        painter.end()
        image.setDevicePixelRatio(ratio)
        painter = QPainter(self)
        painter.drawImage(QPoint(0, 0), image)
        painter.end()
