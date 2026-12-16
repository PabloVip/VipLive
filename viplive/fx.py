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
    cur = _fade_edges(last.astype(np.float32), int(0.006 * SR))   # sin clics en cada repetición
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
    """Golpe para el «1» donde entra el tema: un platillo de ruido brillante que se va
    oscureciendo. Sin graves, para no chocar con el bombo del tema (si no, solo suben
    los picos y el limitador aplasta la entrada)."""
    rng = np.random.default_rng(seed)
    t = np.arange(n) / SR
    crash = rng.standard_normal((2, n)).astype(np.float32) * np.exp(-1.8 * t)
    crash = sweep(highpass(crash, 1200, order=4), "lp", 14000, 3000,
                  curve=np.minimum(1, t / 1.8))
    # ruido con picos limados (tanh): suena igual de fuerte pero sube menos los picos
    env = np.exp(-1.8 * t)[None, :]
    k = np.sqrt(np.mean((crash[:, :SR // 4] / env[:, :SR // 4]) ** 2)) + 1e-9
    crash = np.tanh(crash / env / k * 0.8) * env
    # entra en 25 ms: así no coincide con el ataque del bombo, que es donde están los picos
    att = np.minimum(1, np.arange(n) / (0.025 * SR)) ** 2
    return (crash * att).astype(np.float32)


def downlifter(n: int, seed: int = 9) -> np.ndarray:
    rng = np.random.default_rng(seed)
    t = np.linspace(0, 1, n)
    noise = rng.standard_normal((2, n)).astype(np.float32) * 0.25
    return (sweep(noise, "lp", 12000, 300, curve=t) * ((1 - t) ** 2 * 1.4)).astype(np.float32)


def speed(x: np.ndarray, ratio: float) -> np.ndarray:
    """Reproduce más rápido (ratio > 1, sube el tono) o más lento."""
    n = max(1, int(x.shape[1] / ratio))
    pos = np.arange(n) * ratio
    idx = np.arange(x.shape[1])
    return np.stack([np.interp(pos, idx, c) for c in x]).astype(np.float32)


def _fade_edges(x: np.ndarray, f: int = 64) -> np.ndarray:
    x = x.copy()
    f = min(f, x.shape[1] // 2)
    if f:
        x[:, :f] *= np.linspace(0, 1, f)
        x[:, -f:] *= np.linspace(1, 0, f)
    return x


def snare_hit(drums: np.ndarray, beat: float) -> np.ndarray:
    """Un golpe de caja sacado de la propia canción: de los pulsos 2 y 4 (y si no hay,
    de cualquiera), el de más energía en 1,5–6 kHz respecto a sus graves. Empieza unos
    milisegundos antes del ataque para no perder la pegada."""
    b = int(round(beat * SR))
    nb = drums.shape[1] // b
    if nb == 0 or np.abs(drums).max() < 1e-3:
        return synth_snare(b)
    band = sosfilt(butter(2, [1500, 6000], "bandpass", fs=SR, output="sos"),
                   drums.mean(0))
    low = sosfilt(butter(2, 150, "lowpass", fs=SR, output="sos"), drums.mean(0))
    best, score = 0, -1e9
    for k in range(nb):
        w0, w1 = k * b, k * b + b // 4
        sc = np.sqrt(np.mean(band[w0:w1] ** 2)) - 0.3 * np.sqrt(np.mean(low[w0:w1] ** 2))
        if k % 2 == 1:
            sc *= 1.5                                # pulsos 2 y 4: donde suele ir la caja
        if sc > score:
            best, score = k, sc
    pre = int(0.004 * SR)
    a = max(best * b - pre, 0)
    hit = drums[:, a:a + b].copy()
    q = hit[:, :b // 8]
    if np.sqrt(np.mean(q ** 2)) < 0.01:            # no hay caja clara: una sintética
        return synth_snare(b)
    return hit


def synth_snare(n: int, seed: int = 11) -> np.ndarray:
    """Caja sintética (tono corto + ruido brillante) por si la canción no tiene una clara."""
    rng = np.random.default_rng(seed)
    t = np.arange(n) / SR
    body = np.sin(2 * np.pi * 190 * t) * np.exp(-28 * t) * 0.5
    noise = highpass(rng.standard_normal(n).astype(np.float32), 1800) * np.exp(-18 * t) * 0.5
    x = (body + noise).astype(np.float32)
    return np.stack([x, x]) * 0.5


def drum_roll(drums: np.ndarray, beat: float, n: int) -> np.ndarray:
    """Redoble de caja que se acelera hasta el «1»: negras, corcheas, semicorcheas y
    fusas, en crescendo, subiendo de tono (hasta +3 semitonos) y abriendo un paso alto.
    `drums`: los primeros compases de batería del tema; `n`: muestras que dura."""
    hit = snare_hit(drums, beat)
    b = beat * SR
    out = np.zeros((2, n), np.float32)
    stages = [(0.0, 0.5, 1.0), (0.5, 0.75, 0.5), (0.75, 0.875, 0.25), (0.875, 1.0, 0.125)]
    for j, (f0, f1, div) in enumerate(stages):
        # cada tramo empieza en un pulso para que el redoble vaya a tempo
        s0 = int(round(round(f0 * n / b) * b)) if j else 0
        s1 = n if j == len(stages) - 1 else int(round(round(f1 * n / b * 4) * b / 4))
        step = max(int(round(b * div)), 64)
        h = speed(hit, 2 ** (j / 12))[:, :step]         # un semitono más en cada tramo
        h = _fade_edges(h, min(96, step // 4))
        for pos in range(s0, s1, step):
            m = min(h.shape[1], s1 - pos, n - pos)
            if m > 0:
                out[:, pos:pos + m] += h[:, :m]
    t = np.linspace(0, 1, n)
    # Crescendo como en las referencias con redoble (Papa Dios de DannySapy, Te Como la
    # Cara): casi no se oye al principio y crece al final (por medio compás en uno de 2:
    # -37, -22, -10 y -2 dB respecto al final).
    gain = (10 ** (-45 * (1 - t) ** 1.5 / 20))[None, :]
    return sweep(out * gain, "hp", 80, 500, curve=t ** 2).astype(np.float32)


def stutter(chunk: np.ndarray, beat: float, n: int) -> np.ndarray:
    """Repetición de la voz (como un «loop roll»): el trozo se repite a negras, luego a
    corcheas, semicorcheas y fusas durante `n` muestras."""
    b = beat * SR
    out = np.zeros((2, n), np.float32)
    stages = [(0.0, 0.5, 1.0), (0.5, 0.75, 0.5), (0.75, 0.875, 0.25), (0.875, 1.0, 0.125)]
    for j, (f0, f1, div) in enumerate(stages):
        s0, s1 = int(f0 * n), (n if j == len(stages) - 1 else int(f1 * n))
        step = max(int(round(b * div)), 64)
        h = _fade_edges(chunk[:, :step], min(128, step // 4))
        for pos in range(s0, s1, step):
            m = min(h.shape[1], s1 - pos)
            out[:, pos:pos + m] += h[:, :m]
    return out


def tape_stop(x: np.ndarray, dur: int) -> np.ndarray:
    """Frenazo de vinilo: el audio se ralentiza hasta pararse en `dur` muestras.
    Consume menos audio del que dura (más o menos 0,4 × dur)."""
    t = np.arange(dur) / dur
    v = (1 - t) ** 1.6                              # velocidad: de 1 a 0
    pos = np.cumsum(v)
    pos = np.minimum(pos, x.shape[1] - 1)
    idx = np.arange(x.shape[1])
    y = np.stack([np.interp(pos, idx, c) for c in x])
    y = _onepole_lp(y, 9000) * np.minimum(1, (1 - t) * 8)[None, :]   # sin clic al final
    return y.astype(np.float32)


def stop_consumed(dur: int) -> int:
    """Muestras de audio original que se «comen» en un frenazo de `dur` muestras."""
    t = np.arange(dur) / dur
    return int(np.sum((1 - t) ** 1.6))


def echo_source(x: np.ndarray, beat: float, max_beats: int = 8) -> int:
    """Cuántos pulsos hacia atrás desde el final está el último pulso con voz: así el
    eco repite la última palabra aunque la voz acabe antes de que termine el compás."""
    b = int(round(beat * SR))
    if x.shape[1] < b:
        return 1
    ref = np.sqrt(np.mean(x ** 2)) + 1e-9          # nivel medio de la voz en ese tramo
    for k in range(1, max_beats + 1):
        w = x[:, max(x.shape[1] - k * b, 0):x.shape[1] - (k - 1) * b]
        if w.size and np.sqrt(np.mean(w ** 2)) > ref * 0.3:
            return k
    return 1
