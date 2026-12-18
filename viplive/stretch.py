"""Cambio de tempo y de tono de alta calidad (Signalsmith Stretch, vía python-stretch, MIT).

stretch(x, rate, semitones): `rate` > 1 acelera (la salida dura n/rate muestras exactas),
`semitones` sube o baja el tono sin cambiar la duración. Los golpes quedan en su sitio:
python-stretch ya compensa su latencia.
"""
from __future__ import annotations

import os
import threading

import numpy as np

from .audio import SR

try:
    import python_stretch as _ps
except ImportError:          # pragma: no cover - sin la librería no hay cambio de tempo
    _ps = None


def available() -> bool:
    return _ps is not None


# python-stretch no suelta el GIL mientras procesa: estirar una canción entera (1,5–5 s)
# dejaba la ventana congelada aunque se hiciera en un hilo. A partir de unos segundos
# de audio se hace en un proceso aparte (mismo resultado, bit a bit; pasar el audio
# cuesta ~30 ms). Si el proceso no arranca, se hace aquí como antes.
PROCESS_MIN = 10 * SR          # muestras: menos no merece el viaje
_pool = None
_pool_ok = os.environ.get("VIPLIVE_STRETCH_INPROC") != "1"
_pool_lock = threading.Lock()


def _get_pool():
    global _pool
    with _pool_lock:
        if _pool is None:
            import atexit
            import multiprocessing as mp
            from concurrent.futures import ProcessPoolExecutor
            _pool = ProcessPoolExecutor(2, mp_context=mp.get_context("spawn"))
            atexit.register(_close_pool)
        return _pool


def _close_pool():
    """Al salir: cerrar los procesos antes de que Python desmonte sus módulos."""
    global _pool
    with _pool_lock:
        if _pool is not None:
            _pool.shutdown(wait=True, cancel_futures=True)
            _pool = None


def stretch(x: np.ndarray, rate: float = 1.0, semitones: float = 0.0,
            sr: int = SR) -> np.ndarray:
    """x: (canales, muestras) float32. Devuelve (canales, round(n / rate))."""
    global _pool, _pool_ok
    x = np.ascontiguousarray(x, dtype=np.float32)
    if abs(rate - 1) < 1e-6 and abs(semitones) < 1e-6:
        return x.copy()
    if _ps is None:
        raise RuntimeError("Falta python-stretch para cambiar el tempo o el tono.")
    if _pool_ok and x.shape[1] >= PROCESS_MIN:
        try:
            return _get_pool().submit(_stretch, x, rate, semitones, sr).result()
        except Exception:                       # sin procesos (o se cayó): aquí mismo
            _pool_ok = False
            with _pool_lock:
                if _pool is not None:
                    _pool.shutdown(wait=False, cancel_futures=True)
                    _pool = None
    return _stretch(x, rate, semitones, sr)


def _stretch(x: np.ndarray, rate: float, semitones: float, sr: int) -> np.ndarray:
    n_out = int(round(x.shape[1] / rate))
    s = _ps.Signalsmith.Stretch()
    s.preset(x.shape[0], float(sr))
    s.setTimeFactor(float(rate))
    if semitones:
        s.setTransposeSemitones(float(semitones))
    y = np.asarray(s.process(x), dtype=np.float32)
    if y.shape[1] < n_out:
        y = np.pad(y, ((0, 0), (0, n_out - y.shape[1])))
    return np.ascontiguousarray(y[:, :n_out])


CUT = int(0.012 * SR)       # las juntas se funden 12 ms antes del golpe (como en arrange)…
FADE = 256                  # …en ~6 ms


def _extract(x: np.ndarray, a: int, b: int) -> np.ndarray:
    """x[:, a:b] rellenando con silencio fuera del archivo."""
    n = x.shape[1]
    out = np.zeros((x.shape[0], b - a), dtype=np.float32)
    lo, hi = max(a, 0), min(b, n)
    if hi > lo:
        out[:, lo - a:hi - a] = x[:, lo:hi]
    return out


def place(v: np.ndarray, anchors: list[tuple[float, float]], semitones: float,
          total: int, pre: float = 0.0, post: float = 0.0) -> np.ndarray:
    """Audio con el tempo y el tono cambiados para que cada (tA, tOut) de `anchors` (una
    línea de compás del original y dónde tiene que sonar) caiga en su sitio. Los tramos
    seguidos con la misma velocidad se estiran de una vez (tempo fijo: uno solo); si
    cambia (tempo variable, una rampa de tempo), cada tramo por su lado y se funden en
    la línea de compás. pre / post: segundos del original antes del primero y después
    del último (anacrusa y cola). Devuelve (2, total)."""
    C, F = CUT, FADE
    out = np.zeros((2, total), np.float32)
    if len(anchors) < 2:
        return out
    ta = np.array([x for x, _ in anchors])
    to = np.array([y for _, y in anchors])
    r = np.diff(ta) / np.maximum(np.diff(to), 1e-6)
    groups, g0 = [], 0
    for i in range(1, len(r)):
        if abs(r[i] / r[g0] - 1) > 2e-4:
            groups.append((g0, i))
            g0 = i
    groups.append((g0, len(r)))
    ctx = 0.25                                    # contexto para el estirado en las juntas
    for gi, (i0, i1) in enumerate(groups):
        rate = float((ta[i1] - ta[i0]) / (to[i1] - to[i0]))
        before = pre if gi == 0 else ctx
        after = post if gi == len(groups) - 1 else ctx
        s0 = int(round((ta[i0] - before) * SR))
        s1 = int(round((ta[i1] + after) * SR))
        seg = _extract(v, s0, s1)
        y = stretch(seg, rate, semitones)
        o0 = int(round(to[i0] * SR)) - int(round(before * SR / rate))
        env = np.ones(y.shape[1], np.float32)
        # juntas entre tramos: se funden 6 ms antes del golpe (12 ms antes de la línea)
        if gi > 0:
            j = int(round(to[i0] * SR)) - o0 - C
            env[:max(j - F, 0)] = 0
            env[max(j - F, 0):max(j, 0)] = np.linspace(0, 1, max(j, 0) - max(j - F, 0))
        if gi < len(groups) - 1:
            j = int(round(to[i1] * SR)) - o0 - C
            env[max(j, 0):] = 0
            env[max(j - F, 0):max(j, 0)] = np.linspace(1, 0, max(j, 0) - max(j - F, 0))
        lo, hi = max(o0, 0), min(o0 + y.shape[1], total)
        if hi > lo:
            out[:, lo:hi] += (y * env)[:, lo - o0:hi - o0]
    return out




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
