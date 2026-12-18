"""La onda por bandas (graves, medios, agudos) como elemento de QML. Cada WaveImage pinta
un tramo de la canción [t0, t1] (segundos) en todo su ancho; con zoom, QML le da un
tramo algo más ancho que lo que se ve y lo desplaza, así moverse no repinta nada: solo
se repinta al salir del tramo, al cambiar el zoom, la versión o el tamaño. El cursor,
las partes y los cues los dibuja QML encima.

La imagen se compone con numpy (sin un bucle por columna), así repintar un tramo de
dos pantallas a resolución Retina cuesta unos milisegundos."""

from __future__ import annotations

from collections import OrderedDict

import numpy as np
from PySide6.QtCore import Property, Signal
from PySide6.QtGui import QColor, QImage, QPainter
from PySide6.QtQml import QmlElement
from PySide6.QtQuick import QQuickPaintedItem

QML_IMPORT_NAME = "VipLive"
QML_IMPORT_MAJOR_VERSION = 1

# lo rellena el controlador con set_wave: bandas (3, n+1) con una columna de ceros al
# final, columnas por segundo y los inicios de compás (segundos)
BANDS = {"data": None, "rate": 1.0, "bars": None}
# graves, medios, agudos (RGB) y su opacidad
COLORS = [(70, 140, 255), (255, 176, 64), (255, 255, 255)]
ALPHAS = [235, 235, 220]
# a partir de cuántos puntos por compás / por pulso se dibuja la rejilla
BAR_MIN_PX = 28
BEAT_MIN_PX = 14


def set_wave(bands: np.ndarray | None, rate: float, bars=None) -> None:
    if bands is not None:
        bands = np.concatenate([bands.astype(np.float32, copy=False),
                                np.zeros((3, 1), np.float32)], axis=1)
    BANDS["data"] = bands
    BANDS["rate"] = float(rate)
    BANDS["bars"] = None if bars is None else np.asarray(bars, float)
    _CACHE.clear()
    _CLIP_CACHE.clear()


def _lut() -> np.ndarray:
    """Color (RGBA premultiplicado) por nivel: 0 = vacío, 1..3 = banda."""
    lut = np.zeros((4, 4), np.uint8)
    for i, ((r, g, b), a) in enumerate(zip(COLORS, ALPHAS)):
        lut[i + 1] = [r * a // 255, g * a // 255, b * a // 255, a]
    return lut


LUT32 = _lut().view(np.uint32).ravel()


def column_peaks(bands: np.ndarray, rate: float, t0: float, t1: float, w: int) -> np.ndarray:
    """Máximo de cada banda en las w columnas que cubren [t0, t1]. bands lleva una
    columna de ceros al final (la usa reduceat como tope). (3, w)"""
    n = bands.shape[1] - 1
    edges = t0 + (t1 - t0) * np.arange(w + 1) / w
    ci = edges * rate
    idx = np.clip(np.floor(ci), 0, n).astype(np.int64)
    # el tope del último tramo; donde dos bordes caen en la misma columna, reduceat
    # devuelve esa columna (al hacer mucho zoom se repite, no se pierde)
    vals = np.maximum.reduceat(bands, idx, axis=1)[:, :w]
    out = (ci[:-1] >= n) | (ci[1:] <= 0)
    vals[:, out] = 0
    return vals


def render_rgba(t0: float, t1: float, w: int, h: int, dpr: float = 1.0) -> np.ndarray | None:
    """La onda de [t0, t1] en una imagen de w×h píxeles reales: uint32 (h, w) con el
    color RGBA premultiplicado de cada píxel (en memoria, byte a byte: R G B A)."""
    bands, rate = BANDS["data"], BANDS["rate"]
    if bands is None or w <= 0 or h <= 1 or t1 <= t0:
        return None
    vals = column_peaks(bands, rate, t0, t1, w)
    hh = h // 2
    amp = h / 2 - dpr
    dist = (np.arange(hh, dtype=np.float32) + 0.5)[:, None]
    lvl = np.zeros((hh, w), np.uint8)
    for b in range(3):
        v = vals[b] * amp
        v[v < 0.3 * dpr] = -1                   # nada de rayas sueltas de ruido
        lvl[dist <= v[None, :]] = b + 1         # la banda de encima tapa a la de debajo
    half = LUT32[lvl]
    parts = [half[::-1], half] if h % 2 == 0 else [half[::-1], half[:1], half]
    img = np.ascontiguousarray(np.concatenate(parts, axis=0))

    # rejilla de compases (y pulsos) cuando hay sitio: encima de la onda, para ver si
    # el golpe del bombo cae en el «1»
    bars = BANDS["bars"]
    if bars is not None and len(bars) > 1:
        px_s = w / dpr / (t1 - t0)                       # puntos por segundo
        bar = float(np.median(np.diff(bars)))
        rgba = img.view(np.uint8).reshape(h, w, 4)
        lw = max(int(round(dpr)), 1)

        def cols(ts):
            x = np.round((ts - t0) / (t1 - t0) * w).astype(np.int64)
            x = x[(x >= 0) & (x < w - lw + 1)]
            return np.unique((x[:, None] + np.arange(lw)[None, :]).ravel())

        def blend(rows, x, alpha):          # blanco con opacidad alpha por encima
            region = rgba[rows, x].astype(np.uint16)
            rgba[rows, x] = (region * (255 - alpha) // 255 + alpha).astype(np.uint8)

        if bar * px_s >= BAR_MIN_PX:
            idx = np.flatnonzero((bars >= t0 - bar) & (bars <= t1 + bar))
            sel = bars[idx]
            if bar / 4 * px_s >= BEAT_MIN_PX:
                # cada compás con su duración (con tempo variable no todos duran igual)
                lens = bars[np.minimum(idx + 1, len(bars) - 1)] - sel
                lens = np.where((lens > 0.5 * bar) & (lens < 1.5 * bar), lens, bar)
                beats = (sel[:, None] + lens[:, None] / 4 * np.arange(1, 4)[None, :]).ravel()
                x = cols(beats)
                tick = int(round(6 * dpr))
                blend(slice(0, tick), x, 70)
                blend(slice(h - tick, h), x, 70)
            x = cols(sel)
            if len(x):
                blend(slice(None), x, 95)
    return img


_CACHE: "OrderedDict[tuple, QImage]" = OrderedDict()   # las dos copias (escuchado y no) comparten


MAX_TEX = 8192          # muchas GPU no admiten texturas más anchas


def _image(t0: float, t1: float, w: int, h: int, dpr: float, version: int) -> QImage | None:
    if w * dpr > MAX_TEX:                       # pantallas muy anchas: algo menos de detalle
        dpr = MAX_TEX / w
    W, H = int(round(w * dpr)), int(round(h * dpr))
    key = (version, round(t0, 6), round(t1, 6), W, H, dpr)
    img = _CACHE.get(key)
    if img is not None:
        _CACHE.move_to_end(key)
        return img
    arr = render_rgba(t0, t1, W, H, dpr)
    if arr is None:
        return None
    img = QImage(arr.data, W, H, W * 4, QImage.Format_RGBA8888_Premultiplied).copy()
    img.setDevicePixelRatio(dpr)
    _CACHE[key] = img
    while len(_CACHE) > 3:
        _CACHE.popitem(last=False)
    return img


class _HiddenSkip:
    """Qt Quick pinta (paint) los elementos que han cambiado aunque estén ocultos: la onda
    tapada por la vista de pistas se repintaba en cada fotograma del zoom (~15 ms cada
    vez, para nada). Oculto no se pinta; al volver a verse, sí (con la caché de imágenes,
    si no ha cambiado nada, solo se copia)."""

    def _skip_hidden(self) -> bool:
        if self.isVisible():
            return False
        if not getattr(self, "_watch", False):
            self._watch = True
            self.visibleChanged.connect(lambda: self.isVisible() and self.update())
        return True


@QmlElement
class WaveImage(_HiddenSkip, QQuickPaintedItem):
    versionChanged = Signal()
    rangeChanged = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._version = 0
        self._t0 = 0.0
        self._t1 = 0.0          # 0: toda la canción

    def getVersion(self) -> int:
        return self._version

    def setVersion(self, v: int):
        if v != self._version:
            self._version = v
            self.versionChanged.emit()
            self.update()

    version = Property(int, getVersion, setVersion, notify=versionChanged)

    def _set(self, name: str, v: float):
        if getattr(self, name) != v:
            setattr(self, name, v)
            self.rangeChanged.emit()
            self.update()

    t0 = Property(float, lambda s: s._t0, lambda s, v: s._set("_t0", v), notify=rangeChanged)
    t1 = Property(float, lambda s: s._t1, lambda s, v: s._set("_t1", v), notify=rangeChanged)

    def paint(self, painter: QPainter):
        bands = BANDS["data"]
        if bands is None or self._skip_hidden():
            return
        w, h = self.width(), self.height()
        dpr = self.window().devicePixelRatio() if self.window() else 2.0
        t1 = self._t1 if self._t1 > self._t0 else (bands.shape[1] - 1) / BANDS["rate"]
        img = _image(self._t0, t1, w, h, dpr, self._version)
        if img is not None:
            painter.drawImage(0, 0, img)


# ---------------------------------------------------------------- onda de un clip
# La vista de pistas pone en cada clip su trozo de la onda, de un solo color (como en la
# Playlist de FL Studio): el máximo de las tres bandas, centrado y sin rejilla.

def render_mono(t0: float, t1: float, w: int, h: int, rgba: tuple[int, int, int, int]
                ) -> np.ndarray | None:
    """La onda de [t0, t1] en w×h píxeles de un color (RGBA, sin premultiplicar):
    uint32 (h, w), premultiplicado."""
    bands, rate = BANDS["data"], BANDS["rate"]
    if bands is None or w <= 0 or h <= 1 or t1 <= t0:
        return None
    v = column_peaks(bands, rate, t0, t1, w).max(axis=0) * (h / 2)
    r, g, b, a = rgba
    px = np.array([r * a // 255, g * a // 255, b * a // 255, a], np.uint8).view(np.uint32)[0]
    dist = np.abs(np.arange(h, dtype=np.float32) + 0.5 - h / 2)[:, None]
    img = np.where(dist <= np.maximum(v, 0.5)[None, :], px, np.uint32(0))
    return np.ascontiguousarray(img.astype(np.uint32))


_CLIP_CACHE: "OrderedDict[tuple, QImage]" = OrderedDict()


def _clip_image(t0: float, t1: float, w: float, h: float, dpr: float, version: int,
                rgba: tuple) -> QImage | None:
    if w * dpr > MAX_TEX:                       # muy ancho: algo menos de detalle
        dpr = MAX_TEX / w
    W, H = int(round(w * dpr)), int(round(h * dpr))
    key = (version, round(t0, 6), round(t1, 6), W, H, rgba)
    img = _CLIP_CACHE.get(key)
    if img is not None:
        _CLIP_CACHE.move_to_end(key)
        return img
    arr = render_mono(t0, t1, W, H, rgba)
    if arr is None:
        return None
    img = QImage(arr.data, W, H, W * 4, QImage.Format_RGBA8888_Premultiplied).copy()
    img.setDevicePixelRatio(dpr)
    _CLIP_CACHE[key] = img
    while len(_CLIP_CACHE) > 48:
        _CLIP_CACHE.popitem(last=False)
    return img


@QmlElement
class ClipWave(_HiddenSkip, QQuickPaintedItem):
    """La onda de [t0, t1] (segundos de lo que se ve) en todo su ancho, de un color."""
    changed = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._version = 0
        self._t0 = 0.0
        self._t1 = 0.0
        self._color = QColor(255, 255, 255, 150)

    def _set(self, name: str, v):
        if getattr(self, name) != v:
            setattr(self, name, v)
            self.changed.emit()
            self.update()

    version = Property(int, lambda s: s._version, lambda s, v: s._set("_version", v), notify=changed)
    t0 = Property(float, lambda s: s._t0, lambda s, v: s._set("_t0", v), notify=changed)
    t1 = Property(float, lambda s: s._t1, lambda s, v: s._set("_t1", v), notify=changed)
    color = Property(QColor, lambda s: s._color, lambda s, v: s._set("_color", QColor(v)),
                     notify=changed)

    def paint(self, painter: QPainter):
        w, h = self.width(), self.height()
        if BANDS["data"] is None or w < 1 or h < 2 or self._t1 <= self._t0 or self._skip_hidden():
            return
        dpr = self.window().devicePixelRatio() if self.window() else 2.0
        c = self._color
        img = _clip_image(self._t0, self._t1, w, h, dpr, self._version,
                          (c.red(), c.green(), c.blue(), c.alpha()))
        if img is not None:
            painter.drawImage(0, 0, img)
