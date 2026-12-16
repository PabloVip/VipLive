"""Efectos para las transiciones: filtros con barrido, eco y reverb con cola,
riser, impacto, redoble y limpieza de la voz a capela. Todo en numpy/scipy."""

from __future__ import annotations

import numpy as np
from scipy.ndimage import uniform_filter1d
from scipy.signal import butter, fftconvolve, lfilter, sosfilt

from .audio import SR


# --------------------------------------------------------------------------- filtros

def _biquad(kind: str, f: float, q: float) -> tuple[np.ndarray, np.ndarray]:
    """Coeficientes de un filtro de 2.º orden (fórmulas RBJ)."""
    f = float(np.clip(f, 10, 0.45 * SR))
    w = 2 * np.pi * f / SR
    cw, sw = np.cos(w), np.sin(w)
    alpha = sw / (2 * q)
    if kind == "lp":
        b = np.array([(1 - cw) / 2, 1 - cw, (1 - cw) / 2])
    else:
        b = np.array([(1 + cw) / 2, -(1 + cw), (1 + cw) / 2])
    a = np.array([1 + alpha, -2 * cw, 1 - alpha])
    return b / a[0], a / a[0]


def sweep(x: np.ndarray, kind: str, f0: float, f1: float, q: float = 0.707,
          curve: np.ndarray | None = None) -> np.ndarray:
    """Filtro paso bajo/alto cuyo corte va de f0 a f1 (en escala logarítmica).
    curve: progreso 0..1 por muestra (por defecto lineal)."""
    n = x.shape[-1]
    if n == 0:
        return x
    if curve is None:
        curve = np.linspace(0, 1, n)
    out = np.empty_like(x)
    blk = 256
    zi = np.zeros((x.shape[0], 2))
    for s in range(0, n, blk):
        e = min(s + blk, n)
        c = curve[(s + e) // 2 if (s + e) // 2 < n else n - 1]
        f = f0 * (f1 / f0) ** c
        b, a = _biquad(kind, f, q)
        for ch in range(x.shape[0]):
            out[ch, s:e], zi[ch] = lfilter(b, a, x[ch, s:e], zi=zi[ch])
    return out


def bar_curve(n: int, bars: float, bar_len: int, at_end: bool) -> np.ndarray:
    """Progreso 0..1 que solo se mueve en los últimos (o primeros) `bars` compases."""
    m = int(min(n, bars * bar_len)) if bars else n
    c = np.zeros(n) if at_end else np.ones(n)
    if at_end:
        c[n - m:] = np.linspace(0, 1, m)
    else:
        c[:m] = np.linspace(0, 1, m)
    return c


def highpass(x: np.ndarray, f: float, order: int = 2) -> np.ndarray:
    sos = butter(order, f, "highpass", fs=SR, output="sos")
    return sosfilt(sos, x, axis=-1).astype(np.float32)


def lowpass(x: np.ndarray, f: float, order: int = 2) -> np.ndarray:
    sos = butter(order, f, "lowpass", fs=SR, output="sos")
    return sosfilt(sos, x, axis=-1).astype(np.float32)


def _onepole_lp(x: np.ndarray, f: float) -> np.ndarray:
    a = np.exp(-2 * np.pi * f / SR)
    return lfilter([1 - a], [1, -a], x, axis=-1).astype(np.float32)


# --------------------------------------------------------------------------- voz a capela

def clean_vocal(v: np.ndarray, hp_hz: float = 110.0, floor_db: float = -45.0,
                range_db: float = 18.0) -> np.ndarray:
    """Quita restos de instrumentos de la pista de voz cuando suena sola: paso alto
    (el bombo y el bajo que se cuelan) y una puerta suave que baja lo que queda entre
    frases. El umbral se fija respecto al nivel de la propia voz."""
    y = highpass(v, hp_hz, order=2)
    mono = np.abs(y).max(0)
    win = int(0.010 * SR)
    env = np.sqrt(uniform_filter1d(mono ** 2, win) + 1e-12)
    db = 20 * np.log10(env)
    ref = np.percentile(db[db > -80], 90) if np.any(db > -80) else -20
    thr = max(ref - 30, floor_db)
    # 0 dB por encima del umbral, hasta -range_db por debajo (con rodilla de 6 dB)
    att = np.clip((thr - db) / 6.0, 0, 1) * range_db
    # ataque rápido (abre en ~2 ms), cierre lento (~120 ms): media móvil asimétrica
    g = 10 ** (-att / 20)
    rel = np.exp(-1 / (0.12 * SR))
    out_g = _minfollow(g, rel)
    sm = int(0.002 * SR)
    out_g = uniform_filter1d(out_g, sm)
    return (y * out_g).astype(np.float32)


def _minfollow(g: np.ndarray, rel: float) -> np.ndarray:
    """Sigue subidas al instante y bajadas con constante `rel` (por bloques, rápido)."""
    blk = 32
    n = len(g)
    nb = int(np.ceil(n / blk))
    gp = np.ones(nb * blk)
    gp[:n] = g
    gb = gp.reshape(nb, blk).max(1)
    r = rel ** blk
    out = np.empty(nb)
    cur = 1.0
    for i in range(nb):
        cur = gb[i] if gb[i] > cur else gb[i] + (cur - gb[i]) * r
        out[i] = cur
    return np.interp(np.arange(n), (np.arange(nb) + 0.5) * blk, out)


# --------------------------------------------------------------------------- cola: eco y reverb

def echo_out(src: np.ndarray, beat: float, repeats: int = 8, feedback: float = 0.55,
             tail_beats: int = 10) -> np.ndarray:
    """Eco a negras del último pulso, cada repetición más oscura. Devuelve solo la cola
    (empieza justo donde acaba `src`)."""
    b = int(round(beat * SR))
    last = src[:, -b:] if src.shape[1] >= b else src
    tail = np.zeros((2, tail_beats * b + last.shape[1]), dtype=np.float32)
    cur = last.astype(np.float32)
    g = 1.0
    for i in range(1, repeats + 1):
        g *= feedback
        cur = _onepole_lp(cur, max(800, 9000 / i))
        o = (i - 1) * b
        if o + cur.shape[1] > tail.shape[1]:
            break
        # ping-pong suave
        pan = np.array([[1.0], [0.6]]) if i % 2 else np.array([[0.6], [1.0]])
        tail[:, o:o + cur.shape[1]] += cur * g * pan
    return tail


def _ir(rt60: float, seed: int = 7) -> np.ndarray:
    rng = np.random.default_rng(seed)
    n = int(rt60 * SR)
    t = np.arange(n) / SR
    ir = rng.standard_normal((2, n)) * np.exp(-6.9 * t / rt60)
    ir = _onepole_lp(ir, 5500)
    pre = int(0.02 * SR)
    ir = np.concatenate([np.zeros((2, pre)), ir], axis=1)
    return (ir / np.sqrt((ir ** 2).sum(1, keepdims=True))).astype(np.float32)


def reverb(x: np.ndarray, amount: float = 0.5, tail_s: float | None = None) -> np.ndarray:
    """Reverb de sala (respuesta al impulso sintética). Devuelve solo la señal húmeda,
    más larga que la entrada (incluye la cola)."""
    rt = 1.2 + 2.0 * amount
    ir = _ir(rt)
    wet = np.stack([fftconvolve(highpass(x[c], 180), ir[c]) for c in range(2)])
    if tail_s is not None:
        wet = wet[:, :x.shape[1] + int(tail_s * SR)]
    return (wet * (0.18 + 0.32 * amount)).astype(np.float32)


def tempo_echo(x: np.ndarray, beat: float, amount: float = 0.5, tail_s: float = 4.0
               ) -> np.ndarray:
    """Eco a corchea con puntillo en ping-pong. Solo señal húmeda, con cola."""
    d = int(round(0.75 * beat * SR))
    fb = 0.38 + 0.3 * amount
    lvl = 0.32 + 0.25 * amount
    src = highpass(x, 250)
    out = np.zeros((2, x.shape[1] + int(tail_s * SR)), dtype=np.float32)
    cur, g, i = src, 1.0, 1
    while g * fb > 0.012 and i * d < out.shape[1]:
        g *= fb
        cur = _onepole_lp(cur, max(1500, 8000 / i))
        pan = np.array([[1.0], [0.55]]) if i % 2 else np.array([[0.55], [1.0]])
        o = i * d
        m = min(cur.shape[1], out.shape[1] - o)
        out[:, o:o + m] += cur[:, :m] * g * pan * lvl
        i += 1
    return out


# --------------------------------------------------------------------------- generados

def riser(n: int, seed: int = 3) -> np.ndarray:
    """Subida de ruido filtrado + barrido senoidal; termina en el último sample."""
    rng = np.random.default_rng(seed)
    t = np.linspace(0, 1, n)
    noise = rng.standard_normal((2, n)).astype(np.float32) * 0.25
    a = sweep(noise, "hp", 300, 9000, curve=t)
    b = sweep(noise, "lp", 400, 16000, curve=t) * 0.6
    phase = 2 * np.pi * np.cumsum(200 + 1800 * t ** 2) / SR
    chirp = np.sin(phase)[None, :] * 0.15
    return ((a + b + chirp) * (t ** 2 * 1.2)).astype(np.float32)


def impact(n: int, seed: int = 5) -> np.ndarray:
    """Golpe grave con chasquido de ruido, para el «1» donde entra el tema."""
    rng = np.random.default_rng(seed)
    t = np.arange(n) / SR
    f = np.maximum(35, 120 * np.exp(-8 * t))
    boom = np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-2.5 * t) * 0.9
    noise = rng.standard_normal((2, n)).astype(np.float32) * np.exp(-6 * t)
    noise = sweep(noise, "lp", 8000, 800, curve=np.linspace(0, 1, n)) * 0.6
    return (boom[None, :] + noise).astype(np.float32)


def downlifter(n: int, seed: int = 9) -> np.ndarray:
    rng = np.random.default_rng(seed)
    t = np.linspace(0, 1, n)
    noise = rng.standard_normal((2, n)).astype(np.float32) * 0.25
    return (sweep(noise, "lp", 12000, 300, curve=t) * ((1 - t) ** 2 * 1.4)).astype(np.float32)


def drum_roll(drums: np.ndarray, beat: float) -> np.ndarray:
    """Redoble que se acelera: repite el principio del tramo a negras, corcheas,
    semicorcheas y fusas, subiendo de volumen y abriendo un paso alto."""
    n = drums.shape[1]
    b = beat * SR
    out = np.zeros_like(drums)
    plan = [(0.0, 0.5, 1.0), (0.5, 0.75, 0.5), (0.75, 0.875, 0.25), (0.875, 1.0, 0.125)]
    # golpe fuente: el pulso con más pegada del tramo
    nb = max(1, int(n // b))
    energies = [np.abs(drums[:, int(i * b):int(i * b + b / 8)]).max() for i in range(nb)]
    k = int(np.argmax(energies))
    for f0, f1, div in plan:
        s0, s1 = int(f0 * n), int(f1 * n)
        step = max(int(b * div), 64)
        hit = drums[:, int(k * b):int(k * b) + step].copy()
        f = min(64, hit.shape[1] // 2)
        if f:
            hit[:, :f] *= np.linspace(0, 1, f)
            hit[:, -f:] *= np.linspace(1, 0, f)
        for s in range(s0, s1, step):
            m = min(hit.shape[1], s1 - s)
            out[:, s:s + m] += hit[:, :m]
    gain = np.linspace(0.6, 1.0, n)[None, :]
    return sweep(out * gain, "hp", 20, 600).astype(np.float32)
