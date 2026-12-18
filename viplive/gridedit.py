"""Editar la rejilla a mano (como el modo de edición de rejilla de rekordbox o Serato).

Cuentas puras, sin Qt: el controlador las usa con la rejilla de la canción abierta y la
interfaz repite las mismas para enseñar la rejilla mientras se arrastra.

- Mover: toda la rejilla se corre dt segundos (arrastrar una línea, ← → de 1 o 10 ms).
- El «1» aquí: un pulso pasa a ser el «1» del compás; el tempo no cambia.
- Tempo: con un pulso fijo (el ancla: el último que se ha colocado), cambia el BPM
  (escrito, ± 0,01 / ± 1, Tap) o se estira cogiendo otro pulso con ⌥.
- Tempo variable (la rejilla sigue los pulsos reales): se puede mover y cambiar el «1»;
  cambiar el BPM o estirarla la deja de tempo fijo (como «Tempo fijo», que ajusta una
  recta a sus pulsos).

Todas dejan la rejilla como «manual» (source), que no se pisa al reanalizar, al leer el
BPM del archivo ni con «Aplicar a todas»."""

from __future__ import annotations

from dataclasses import replace

import numpy as np

from .analysis import Analysis, Grid

BPM_LO, BPM_HI = 40.0, 250.0
TAP_GAP = 2.0          # s sin pulsar: se empieza a contar otra vez
TAP_KEEP = 8           # los últimos golpes que cuentan
TAP_MIN = 3            # golpes para dar un tempo


def beat_times(a: Analysis) -> tuple[np.ndarray, np.ndarray]:
    """Los pulsos de la rejilla elegida que caen en la canción (y uno más por cada lado)
    y, de cada uno, su número de compás (desde 1, como bar_times) si es un «1» o 0."""
    g = a.grid
    lo, hi = -g.bar, a.duration + g.bar
    vb = a._var_beat_times()
    if vb is not None:
        j = int(np.argmin(np.abs(vb - g.t0)))
        pre, post = vb[1] - vb[0], vb[-1] - vb[-2]
        n0 = int(np.ceil(max(vb[0] - lo, 0) / pre))
        n1 = int(np.ceil(max(hi - vb[-1], 0) / post))
        beats = np.concatenate([vb[0] - pre * np.arange(n0, 0, -1), vb,
                                vb[-1] + post * np.arange(1, n1 + 1)])
        idx = np.arange(len(beats)) - n0 - j
    else:
        k0 = int(np.ceil((lo - g.t0) / g.beat))
        k1 = int(np.floor((hi - g.t0) / g.beat))
        idx = np.arange(k0, k1 + 1)
        beats = g.t0 + idx * g.beat
    keep = (beats >= lo) & (beats <= hi)
    beats, idx = beats[keep], idx[keep]
    bt = np.asarray(a.bar_times, float)
    nums = np.zeros(len(beats), np.int64)
    down = np.flatnonzero(idx % 4 == 0)
    if len(bt) and len(down):
        nums[down] = np.abs(beats[down][:, None] - bt[None, :]).argmin(1) + 1
    return beats, nums


def nearest(beats: np.ndarray, t: float) -> int:
    """Índice del pulso más cercano a t."""
    return int(np.argmin(np.abs(np.asarray(beats) - t)))


def phase_at(nums: np.ndarray, i: int) -> int:
    """En qué pulso del compás cae el pulso i (0 = el «1»)."""
    downs = np.flatnonzero(np.asarray(nums) > 0)
    if not len(downs):
        return 0
    before = downs[downs <= i]
    ref = int(before[-1]) if len(before) else int(downs[0])
    return (i - ref) % 4


def shifted(g: Grid, dt: float) -> Grid:
    """Toda la rejilla dt segundos más tarde (antes si dt < 0)."""
    return replace(g, t0=g.t0 + dt, shift=g.shift + (dt if g.var else 0.0), source="manual")


def with_downbeat(g: Grid, t_beat: float) -> Grid:
    """El pulso de t_beat (una línea de la rejilla) pasa a ser el «1»: mismo tempo, mismas
    líneas, otro «1»."""
    return replace(g, t0=float(t_beat), source="manual")


def rebpm(bpm: float, anchor: float, phase: int) -> Grid | None:
    """Rejilla de tempo fijo a bpm con un pulso en anchor (que es el pulso phase de su
    compás): cambiar el tempo sin mover el pulso que ya está en su sitio."""
    if not BPM_LO <= bpm <= BPM_HI:
        return None
    beat = 60.0 / bpm
    return Grid(float(bpm), float(anchor - (phase % 4) * beat), "manual")


def stretched(anchor: float, phase: int, n: int, t_to: float) -> Grid | None:
    """Estirar la rejilla: el ancla se queda y el pulso que está n pulsos después (antes
    si n < 0) se lleva a t_to. None si no se puede (el ancla misma, o un tempo absurdo)."""
    if n == 0 or (t_to - anchor) * n <= 0:
        return None
    return rebpm(60.0 * n / (t_to - anchor), anchor, phase)


def to_fixed(beats: np.ndarray, nums: np.ndarray, anchor: float | None = None) -> Grid:
    """Tempo fijo a partir de una rejilla (p. ej. la variable): el tempo medio de sus
    pulsos (la pendiente de la recta que mejor pasa por ellos), con el «1» justo en el
    suyo más cercano al ancla (si se da; si no, en medio de la canción): ahí queda
    clavada y se aleja poco a poco donde el tempo real se mueve."""
    beats = np.asarray(beats, float)
    slope = float(np.polyfit(np.arange(len(beats)), beats, 1)[0])
    downs = np.flatnonzero(np.asarray(nums) > 0)
    ref = float(anchor) if anchor is not None else float(beats[len(beats) // 2])
    d = int(downs[np.argmin(np.abs(beats[downs] - ref))]) if len(downs) else 0
    return Grid(float(60.0 / slope), float(beats[d]), "manual")


def tap_bpm(taps: list[float]) -> float | None:
    """Tempo de los golpes de «Tap» (segundos, en orden): los últimos seguidos (sin una
    pausa de más de TAP_GAP), como mucho TAP_KEEP, con una recta (un golpe torcido pesa
    poco). None si aún no hay bastantes."""
    run: list[float] = []
    for t in taps:
        if run and t - run[-1] > TAP_GAP:
            run = []
        run.append(t)
    run = run[-TAP_KEEP:]
    if len(run) < TAP_MIN:
        return None
    slope = float(np.polyfit(np.arange(len(run)), np.asarray(run, float), 1)[0])
    if slope <= 0:
        return None
    bpm = 60.0 / slope
    return round(bpm, 2) if BPM_LO <= bpm <= BPM_HI else None


def click_track(n: int, sr: int, beats, nums) -> np.ndarray:
    """Clic de metrónomo de n muestras: uno en cada pulso, justo en la muestra del pulso
    (más agudo y fuerte en el «1»), para oír si la rejilla va con la canción."""
    out = np.zeros(n, np.float32)
    L = int(0.03 * sr)
    t = np.arange(L) / sr
    env = np.exp(-t / 0.006)
    tick = {True: (0.5 * np.sin(2 * np.pi * 2000 * t) * env).astype(np.float32),
            False: (0.32 * np.sin(2 * np.pi * 1200 * t) * env).astype(np.float32)}
    for b, k in zip(np.asarray(beats, float), np.asarray(nums)):
        s = int(round(b * sr))
        if s >= n or s + L <= 0:
            continue
        c = tick[bool(k > 0)]
        a, e = max(s, 0), min(s + L, n)
        out[a:e] += c[a - s:e - s]
    return out


def with_click(mix: np.ndarray, beats, nums, sr: int) -> np.ndarray:
    """La canción (canales, muestras) con el clic encima, sin pasarse de 0 dBFS."""
    c = click_track(mix.shape[1], sr, beats, nums)
    return np.clip(mix * 0.8 + c[None, :], -1.0, 1.0).astype(np.float32)
