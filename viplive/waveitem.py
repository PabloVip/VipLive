"""La onda por bandas (graves, medios, agudos) como elemento de QML. Se pinta una vez
en una imagen y solo se repinta si cambian la versión o el tamaño; el cursor, las
partes y los cues los dibuja QML encima."""

from __future__ import annotations

import numpy as np
from PySide6.QtCore import Property, QObject, Signal
from PySide6.QtGui import QColor, QImage, QPainter, QPen
from PySide6.QtQml import QmlElement
from PySide6.QtQuick import QQuickPaintedItem

QML_IMPORT_NAME = "VipLive"
QML_IMPORT_MAJOR_VERSION = 1

BANDS = {"data": None}      # lo rellena el controlador: np.ndarray (3, n)
COLORS = [QColor(70, 140, 255), QColor(255, 176, 64), QColor(255, 255, 255)]


@QmlElement
class WaveImage(QQuickPaintedItem):
    versionChanged = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._version = 0
        self._img: QImage | None = None
        self._key = None
        self.setAntialiasing(True)

    def getVersion(self) -> int:
        return self._version

    def setVersion(self, v: int):
        if v != self._version:
            self._version = v
            self.versionChanged.emit()
            self.update()

    version = Property(int, getVersion, setVersion, notify=versionChanged)

    def _render(self, w: int, h: int, dpr: float) -> QImage:
        img = QImage(int(w * dpr), int(h * dpr), QImage.Format_ARGB32_Premultiplied)
        img.setDevicePixelRatio(dpr)
        img.fill(0)
        bands = BANDS["data"]
        if bands is None or w <= 0:
            return img
        p = QPainter(img)
        p.setRenderHint(QPainter.Antialiasing, False)
        n = bands.shape[1]
        mid = h / 2
        amp = h / 2 - 1
        cols = np.clip((np.arange(int(w * dpr)) / (w * dpr) * n).astype(int), 0, n - 1)
        for b in range(3):
            c = QColor(COLORS[b])
            c.setAlpha(235 if b < 2 else 220)
            p.setPen(QPen(c, 1.0 / dpr))
            vals = bands[b, cols] * amp
            for i, v in enumerate(vals):
                if v > 0.3:
                    x = i / dpr
                    p.drawLine(x, mid - v, x, mid + v)
        p.end()
        return img

    def paint(self, painter: QPainter):
        w, h = int(self.width()), int(self.height())
        dpr = self.window().devicePixelRatio() if self.window() else 2.0
        key = (self._version, w, h, dpr)
        if key != self._key:
            self._img = self._render(w, h, dpr)
            self._key = key
        if self._img is not None:
            painter.drawImage(0, 0, self._img)
