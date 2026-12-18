"""Carátulas: la imagen incrustada en el archivo (MP3, M4A, FLAC…) o, si no hay, una
generada con los colores de VipLive. También saca sus colores principales para teñir
el fondo de la ventana."""

from __future__ import annotations

import colorsys
import hashlib
from collections import OrderedDict
from pathlib import Path

from PySide6.QtCore import QRectF, QSize, Qt
from PySide6.QtGui import QColor, QFont, QImage, QLinearGradient, QPainter
from PySide6.QtQuick import QQuickImageProvider

_cache: dict[str, QImage] = {}
_paths: dict[str, str] = {}


def cover_id(path: str) -> str:
    key = hashlib.sha1(path.encode()).hexdigest()[:16]
    _paths[key] = path
    return key


def _embedded(path: str) -> bytes | None:
    try:
        import mutagen
        m = mutagen.File(path)
        if m is None:
            return None
        tags = m.tags
        if tags is not None:
            for k in tags.keys():            # MP3 (ID3): APIC
                if str(k).startswith("APIC"):
                    return tags[k].data
            if "covr" in tags:               # M4A
                return bytes(tags["covr"][0])
        pics = getattr(m, "pictures", None)  # FLAC
        if pics:
            return pics[0].data
    except Exception:
        return None
    return None


def _generated(path: str, size: int = 600) -> QImage:
    h = int(hashlib.sha1(path.encode()).hexdigest()[:6], 16)
    hue = (h % 360) / 360
    c1 = QColor.fromHsvF(hue, 0.65, 0.95)
    c2 = QColor.fromHsvF((hue + 0.12) % 1, 0.8, 0.45)
    img = QImage(size, size, QImage.Format_ARGB32_Premultiplied)
    p = QPainter(img)
    p.setRenderHint(QPainter.Antialiasing)
    g = QLinearGradient(0, 0, size, size)
    g.setColorAt(0, c1)
    g.setColorAt(1, c2)
    p.fillRect(img.rect(), g)
    f = QFont()
    f.setPixelSize(int(size * 0.42))
    f.setBold(True)
    p.setFont(f)
    p.setPen(QColor(255, 255, 255, 215))
    letter = (Path(path).stem.split(" - ")[-1].strip() or "?")[0].upper()
    p.drawText(QRectF(0, 0, size, size), Qt.AlignCenter, letter)
    p.end()
    return img


def load(path: str) -> QImage:
    if path in _cache:
        return _cache[path]
    img = QImage()
    data = _embedded(path)
    if data:
        img.loadFromData(data)
    if img.isNull():
        img = _generated(path)
    elif max(img.width(), img.height()) > 800:
        img = img.scaled(800, 800, Qt.KeepAspectRatio, Qt.SmoothTransformation)
    _cache[path] = img
    return img


_palettes: dict[str, list[str]] = {}
_veils: dict[str, float] = {}

# Los textos van en blanco (los secundarios al 60–75 %) sobre el fondo, que sale de la
# carátula. Con carátulas muy claras (blanco, amarillo, verde claro) el fondo se aclaraba
# tanto que no llegaban a 4,5:1 (WCAG AA; medido: 2,3–4,1:1). Por eso los colores de las
# manchas no pasan de LUM_MAX de luminancia (el amarillo pasa a mostaza; los morados,
# azules y rosas no cambian) y, si la carátula es clara, un velo oscuro la apaga (veil).
LUM_MAX = 0.24


def rel_lum(c: QColor) -> float:
    """Luminancia relativa (WCAG) de un color."""
    def ch(x: float) -> float:
        return x / 12.92 if x <= 0.03928 else ((x + 0.055) / 1.055) ** 2.4
    return 0.2126 * ch(c.redF()) + 0.7152 * ch(c.greenF()) + 0.0722 * ch(c.blueF())


def _capped(h: float, s: float, v: float, top: float = LUM_MAX) -> QColor:
    """El color con ese tono y saturación, oscurecido lo justo para no pasar de `top`."""
    c = QColor.fromHsvF(h, s, v)
    if rel_lum(c) <= top:
        return c
    lo, hi = 0.0, v
    top -= 0.004                     # (al pasar a #rrggbb se redondea hacia arriba)
    for _ in range(20):
        mid = (lo + hi) / 2
        if rel_lum(QColor.fromHsvF(h, s, mid)) > top:
            hi = mid
        else:
            lo = mid
    return QColor.fromHsvF(h, s, lo)


def veil(path: str) -> float:
    """Opacidad del velo oscuro del fondo (0 con carátulas oscuras o normales, hasta 0,6
    con una blanca): lo claro de la carátula desenfocada no apaga los textos."""
    if path not in _veils:
        small = load(path).scaled(16, 16, Qt.IgnoreAspectRatio, Qt.SmoothTransformation)
        ls = [rel_lum(QColor(small.pixel(x, y))) for y in range(small.height())
              for x in range(small.width())]
        mean = sum(ls) / max(len(ls), 1)
        _veils[path] = round(min(0.6, max(0.0, (mean - 0.15) * 0.85)), 3)
    return _veils[path]


def palette(path: str, n: int = 3) -> list[str]:
    """Colores principales y vivos de la carátula (para las manchas del fondo)."""
    if path not in _palettes:
        _palettes[path] = _palette(path, n)
    return _palettes[path]


def _palette(path: str, n: int) -> list[str]:
    small = load(path).scaled(32, 32, Qt.IgnoreAspectRatio, Qt.SmoothTransformation)
    bins: dict[int, list[float]] = {}
    for y in range(small.height()):
        for x in range(small.width()):
            c = QColor(small.pixel(x, y))
            hh, s, v = colorsys.rgb_to_hsv(c.redF(), c.greenF(), c.blueF())
            w = s * v + 0.05
            b = int(hh * 12) % 12
            acc = bins.setdefault(b, [0, 0, 0, 0, 0])
            acc[0] += w
            acc[1] += hh * w
            acc[2] += s * w
            acc[3] += v * w
            acc[4] += 1
    ranked = sorted(bins.values(), key=lambda a: -a[0])
    out = []
    for w, hs, ss, vs, _ in ranked[:n]:
        hh, s, v = hs / w, ss / w, vs / w
        s = min(1.0, max(0.45, s * 1.25))      # más vivo, como el fondo de Apple Music
        v = min(1.0, max(0.55, v * 1.1))
        out.append(_capped(hh, s, v).name())
    defaults = ["#8b5cf6", "#3b82f6", "#ec4899"]
    while len(out) < n:
        out.append(_capped(*QColor(defaults[len(out)]).getHsvF()[:3]).name())
    return out


# las carátulas ya reducidas a cada tamaño que pide la interfaz (lista, cabecera, fondo):
# al cambiar de canción se piden otra vez y reducir con suavizado cuesta 20–40 ms cada una
_scaled: "OrderedDict[tuple, QImage]" = OrderedDict()
SCALED_MAX = 96


class CoverProvider(QQuickImageProvider):
    def __init__(self):
        super().__init__(QQuickImageProvider.Image)

    def requestImage(self, id_: str, size: QSize, requested: QSize) -> QImage:
        path = _paths.get(id_.split("?")[0])
        if requested.isValid() and requested.width() > 0:
            key = (path, requested.width(), requested.height())
            img = _scaled.get(key)
            if img is None:
                img = load(path) if path else _generated("?")
                img = img.scaled(requested, Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation)
                _scaled[key] = img
                while len(_scaled) > SCALED_MAX:
                    _scaled.popitem(last=False)
            else:
                _scaled.move_to_end(key)
        else:
            img = load(path) if path else _generated("?")
        if size is not None:
            try:
                size.setWidth(img.width())
                size.setHeight(img.height())
            except Exception:
                pass
        return img
