"""Cambio de tempo y de tono de alta calidad (Signalsmith Stretch, vía python-stretch, MIT).

stretch(x, rate, semitones): `rate` > 1 acelera (la salida dura n/rate muestras exactas),
`semitones` sube o baja el tono sin cambiar la duración. Los golpes quedan en su sitio:
python-stretch ya compensa su latencia.
"""
from __future__ import annotations

import numpy as np

from .audio import SR

try:
    import python_stretch as _ps
except ImportError:          # pragma: no cover - sin la librería no hay cambio de tempo
    _ps = None


def available() -> bool:
    return _ps is not None


def stretch(x: np.ndarray, rate: float = 1.0, semitones: float = 0.0,
            sr: int = SR) -> np.ndarray:
    """x: (canales, muestras) float32. Devuelve (canales, round(n / rate))."""
    x = np.ascontiguousarray(x, dtype=np.float32)
    n_out = int(round(x.shape[1] / rate))
    if abs(rate - 1) < 1e-6 and abs(semitones) < 1e-6:
        return x.copy()
    if _ps is None:
        raise RuntimeError("Falta python-stretch para cambiar el tempo o el tono.")
    s = _ps.Signalsmith.Stretch()
    s.preset(x.shape[0], float(sr))
    s.setTimeFactor(float(rate))
    if semitones:
        s.setTransposeSemitones(float(semitones))
    y = np.asarray(s.process(x), dtype=np.float32)
    if y.shape[1] < n_out:
        y = np.pad(y, ((0, 0), (0, n_out - y.shape[1])))
    return np.ascontiguousarray(y[:, :n_out])


def semitones_between(key_from: str | None, key_to: str | None) -> int | None:
    """Semitonos (−5…+6) para llevar una tonalidad Camelot («8A», «11B») a otra del mismo
    modo, o a su relativa (8A ↔ 8B suenan juntas sin mover nada)."""
    def parse(k):
        try:
            return int(k[:-1]), k[-1].upper()
        except (TypeError, ValueError, IndexError):
            return None
    a, b = parse(key_from), parse(key_to)
    if not a or not b:
        return None
    # cada paso en la rueda de Camelot es una quinta: 7 semitonos
    steps = (b[0] - a[0]) % 12
    st = (steps * 7) % 12
    return st - 12 if st > 6 else st
