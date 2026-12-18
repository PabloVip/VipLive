"""«Escuchar la mezcla»: cómo pasa la versión de una canción (A) a la de la siguiente (B).

Como lo haría un DJ en rekordbox: el final de A y la intro de B suenan a la vez, cuadradas
a pulso y a frase (el compás 1 de la intro de B cae donde empiezan los últimos N compases
de A). En la primera mitad de esa frase B sube de volumen sin graves; en la mitad se
cambian los graves (los de A se van y entran los de B) y en la segunda mitad A se apaga.

El tempo se iguala como con «Master Tempo» (B se acelera o se frena sin cambiar de tono;
sin python-stretch, remuestreando como un plato). Eso vale si la diferencia es pequeña
(≤ 8 %, lo máximo que estiran los DJ). Con más, como en las transiciones del USB del DJ
(«Transition 97-126»): cada una va a su tempo y los últimos compases de A aceleran o
frenan hasta el de B en clip(|ΔBPM| / 3, 3, 8) compases con los graves −12 dB (10 de 16
transiciones medidas), y B entra en el «1» siguiente; con más de un 30 %, un parón de 2
compases sin graves y B en el «1». Solo numpy/scipy: se prueba sin Qt."""

from __future__ import annotations

import math
from dataclasses import dataclass
from fractions import Fraction

import numpy as np

from . import stretch as ST

from .audio import SR, true_peak_limit

# tipos de parte de arrange (se repiten aquí para no cargar arrange solo por esto)
OUTRO_KINDS = ("outro", "beat_outro")          # final a capela / final instrumental
INTRO_KINDS = ("intro", "beat_intro", "open_intro")   # intro melódica / con ritmo / Open Show

MAX_STRETCH = 0.08     # más de un 8 % de diferencia de tempo ya no suena bien
BREAK_DIFF = 0.30      # más de un 30 %: parón en vez de rampa
BREAK_BARS = 2
RAMP_BPM = 3.0         # la rampa cambia ~3 BPM por compás, en 3–8 compases
RAMP_MIN, RAMP_MAX = 3, 8
RAMP_BASS_DB = -12.0   # graves de A durante la rampa
BREAK_BASS_DB = -30.0  # y durante el parón (sin stems: bombo y bajo casi fuera)
RAMP_HZ = 150.0
LEAD_BARS = 4          # compases de A antes de que entre B
AFTER_BARS = 4         # compases de B después de que A se haya ido
DEFAULT_BARS = 8       # frase de mezcla si una de las dos no trae intro/final
SPLIT_HZ = 180.0       # graves / resto, como la rueda «LOW» de un mezclador
SWAP_RAMP = 0.040      # el cambio de graves dura 40 ms
ANTICIPATE = 0.012     # y acaba 12 ms antes del «1» (como los cortes de arrange)


# --------------------------------------------------------------------------- partes

def _span(sections, kinds, from_end: bool) -> tuple[float, float] | None:
    """Inicio y fin (s, en la versión) del bloque de partes seguidas de esos tipos al
    principio o al final de la versión."""
    secs = list(reversed(sections)) if from_end else list(sections)
    block = []
    for s in secs:
        if s.kind not in kinds:
            break
        block.append(s)
    if not block:
        return None
    t0 = min(s.out_start for s in block)
    t1 = max(s.out_start + s.length for s in block)
    return t0, t1


def version_end(sections) -> float:
    """Última línea de compás de la versión (lo que viene después es la cola: eco…)."""
    return max((s.out_start + s.length for s in sections), default=0.0)


def outro_bars(sections, bar_len: float) -> int | None:
    """Compases del final de la versión (a capela o instrumental), o None si no tiene."""
    sp = _span(sections, OUTRO_KINDS, from_end=True)
    return max(1, round((sp[1] - sp[0]) / bar_len)) if sp else None


def intro_bars(sections, bar_len: float) -> int | None:
    """Compases de la intro de la versión, o None si empieza directamente con el tema."""
    sp = _span(sections, INTRO_KINDS, from_end=False)
    return max(1, round((sp[1] - sp[0]) / bar_len)) if sp else None


# --------------------------------------------------------------------------- tempo y tono

@dataclass
class TempoMatch:
    rate: float          # velocidad a la que suena B (>1: más rápida y más aguda)
    octave: float        # 1, 2 o 0,5: B cuenta a doble o a medio tiempo que A
    diff: float          # |rate − 1|
    far: bool            # demasiado lejos para que la prueba suene bien

    @property
    def semitones(self) -> float:
        return 12 * math.log2(self.rate)


def tempo_match(bpm_a: float, bpm_b: float) -> TempoMatch:
    """Cómo poner B al tempo de A. 70 y 140 BPM se consideran el mismo tempo (medio /
    doble tiempo): se elige el ×2 / ÷2 de B que quede más cerca de A."""
    best = min((0.5, 1.0, 2.0), key=lambda k: abs(math.log(bpm_a / (bpm_b * k))))
    rate = bpm_a / (bpm_b * best)
    diff = abs(rate - 1)
    return TempoMatch(rate, best, diff, diff > MAX_STRETCH + 1e-9)


def far_plan(bpm_a: float, bpm_b: float) -> tuple[str, int]:
    """Con tempos lejanos: ("ramp", compases) o ("break", 2); ("", 0) si se igualan."""
    m = tempo_match(bpm_a, bpm_b)
    if not m.far:
        return "", 0
    if max(m.rate, 1 / m.rate) - 1 > BREAK_DIFF + 1e-9:     # 90 → 120 es un 33 %
        return "break", BREAK_BARS
    d = abs(bpm_b - bpm_a / m.octave)         # A contada en el tempo de B
    return "ramp", int(np.clip(round(d / RAMP_BPM), RAMP_MIN, RAMP_MAX))


def tempo_note(bpm_a: float, bpm_b: float) -> str:
    """Aviso corto si los tempos están lejos («» si no hace falta)."""
    mode, n = far_plan(bpm_a, bpm_b)
    if mode == "ramp":
        return f"Tempos lejanos: cambio de tempo en {n} compases"
    if mode == "break":
        return "Tempos muy lejanos: parón y entra la 2.ª"
    return ""


def _camelot(s: str | None) -> tuple[int, str] | None:
    if not s:
        return None
    s = s.strip().upper()
    if len(s) < 2 or s[-1] not in "AB" or not s[:-1].isdigit():
        return None
    n = int(s[:-1])
    return (n, s[-1]) if 1 <= n <= 12 else None


def key_match(cam_a: str | None, cam_b: str | None) -> str:
    """«same», «good» (vecinas en la rueda Camelot: ±1 o la relativa), «clash» o «» si
    falta alguna tonalidad."""
    a, b = _camelot(cam_a), _camelot(cam_b)
    if not a or not b:
        return ""
    if a == b:
        return "same"
    step = (b[0] - a[0]) % 12
    if a[1] == b[1] and step in (1, 11):
        return "good"
    if a[0] == b[0]:                 # 8A ↔ 8B: relativa mayor / menor
        return "good"
    return "clash"


KEY_LABELS = {"same": "Mismo tono", "good": "Tonos compatibles", "clash": "Tonos que chocan"}


# --------------------------------------------------------------------------- audio

def resample(x: np.ndarray, rate: float, max_den: int = 1000) -> tuple[np.ndarray, float]:
    """B a velocidad `rate` (como un plato: cambia también el tono). Devuelve el audio y
    la velocidad exacta usada (la fracción más cercana con denominador ≤ max_den).
    La muestra 0 sigue siendo la 0: el compás 1 no se mueve."""
    from scipy.signal import resample_poly
    f = Fraction(1 / rate).limit_denominator(max_den)          # muestras de salida/entrada
    up, down = f.numerator, f.denominator
    if up == down:
        return x.astype(np.float32, copy=False), 1.0
    y = resample_poly(x, up, down, axis=-1).astype(np.float32)
    return y, down / up


def _split(x: np.ndarray, hz: float = SPLIT_HZ) -> tuple[np.ndarray, np.ndarray]:
    """Graves y resto, complementarios (graves + resto = x exacto) y sin desfase."""
    from scipy.signal import butter, sosfiltfilt
    if x.shape[-1] < 64:
        return np.zeros_like(x), x.copy()
    low = sosfiltfilt(butter(2, hz, "lowpass", fs=SR, output="sos"), x, axis=-1)
    low = low.astype(np.float32)
    return low, (x - low).astype(np.float32)


def loudness_db(x: np.ndarray) -> float:
    """Volumen percibido aproximado: RMS de bloques de 400 ms, sin los silencios
    (bloques 10 dB por debajo de la media, como el umbral relativo de los LUFS)."""
    m = x.mean(0) if x.ndim == 2 else x
    hop = int(0.4 * SR)
    n = len(m) // hop
    if n == 0:
        return -120.0
    ms = (m[:n * hop].reshape(n, hop).astype(np.float64) ** 2).mean(1) + 1e-12
    gate = ms.mean() * 0.1
    keep = ms[ms >= gate]
    return float(10 * np.log10(keep.mean() if len(keep) else ms.mean()))


def _ramp(n: int, a: int, b: int) -> np.ndarray:
    """0 antes de la muestra a, 1 desde b y una recta entre medias."""
    g = np.zeros(n, np.float32)
    a, b = int(np.clip(a, 0, n)), int(np.clip(b, 0, n))
    g[b:] = 1.0
    if b > a:
        g[a:b] = np.linspace(0, 1, b - a, endpoint=False, dtype=np.float32)
    return g


@dataclass
class MixPreview:
    audio: np.ndarray        # (2, n) float32: la mezcla
    a_start: float           # dónde empieza la prueba en la versión de A (s)
    overlap_start: float     # en la prueba (s): compás 1 de la intro de B
    swap: float              # cambio de graves
    overlap_end: float       # A ya no suena
    bars: int                # compases de A que dura la mezcla (o la rampa / el parón)
    bar_len: float           # duración de un compás (el de A)
    tempo: TempoMatch
    b_gain_db: float         # ganancia aplicada a B para igualar el volumen
    mode: str = "mix"        # "mix" (B sobre A), "ramp" (rampa de tempo) o "break" (parón)
    change_start: float = 0.0    # rampa / parón: dónde empieza (s, en la prueba)

    @property
    def duration(self) -> float:
        return self.audio.shape[1] / SR


def build(a_audio: np.ndarray, a_sections, a_bar: float,
          b_audio: np.ndarray, b_sections, b_bar: float,
          lead_bars: int = LEAD_BARS, after_bars: int = AFTER_BARS,
          match_level: bool = True) -> MixPreview:
    """La prueba de mezcla de A → B a partir de las dos versiones ya montadas.

    a_sections / b_sections: partes de cada versión (objetos con kind, out_start y
    length, como arrange.Section); a_bar / b_bar: lo que dura un compás en cada una
    (Result.bar_len). Las versiones empiezan en el compás 1 (0:00) y tienen tempo fijo."""
    tm = tempo_match(240.0 / a_bar, 240.0 / b_bar)
    if tm.far:
        return _build_far(a_audio, a_sections, a_bar, b_audio, b_bar, tm, lead_bars,
                          after_bars, match_level)

    # frase de mezcla, en compases de A (un compás de B dura `octave` compases de A)
    na = outro_bars(a_sections, a_bar) or DEFAULT_BARS
    nb = intro_bars(b_sections, b_bar) or DEFAULT_BARS
    a_end = version_end(a_sections) or a_audio.shape[1] / SR
    n = min(na, math.floor(nb * tm.octave + 1e-9))
    n = int(np.clip(n, 2, max(2, math.floor(a_end / a_bar + 1e-6))))
    overlap = n * a_bar

    # A: unos compases antes de que entre B y hasta su última línea de compás
    t_in = max(a_end - overlap, 0.0)                         # en la versión de A
    lead = math.floor(min(lead_bars * a_bar, t_in) / a_bar + 1e-6) * a_bar
    a0 = int(round((t_in - lead) * SR))
    o0 = int(round(lead * SR))                               # compás 1 de B en la prueba
    o1 = o0 + int(round(overlap * SR))
    total = o1 + int(round(after_bars * a_bar * SR))

    a = np.zeros((2, total), np.float32)
    seg = a_audio[:, a0:a0 + o1]
    a[:, :seg.shape[1]] = seg

    # B: el principio de su versión, al tempo de A
    need = int(math.ceil((total - o0) * tm.rate)) + SR // 2
    if ST.available():          # como Master Tempo en rekordbox: cambia el tempo, no el tono
        b_res, rate = ST.stretch(b_audio[:, :need], tm.rate), tm.rate
    else:
        b_res, rate = resample(b_audio[:, :need], tm.rate)
    b = np.zeros((2, total), np.float32)
    m = min(b_res.shape[1], total - o0)
    b[:, o0:o0 + m] = b_res[:, :m]

    gain_db = 0.0
    if match_level:
        gain_db = float(np.clip(loudness_db(a_audio) - loudness_db(b_audio), -6.0, 6.0))
        b *= np.float32(10 ** (gain_db / 20))

    # B sube en la 1.ª mitad (sin graves), en la mitad se cambian los graves y A baja en
    # la 2.ª mitad. Las subidas y bajadas, de potencia constante (seno / coseno).
    sw = o0 + int(round((n // 2) * a_bar * SR))
    c, r = int(ANTICIPATE * SR), int(SWAP_RAMP * SR)
    g_b_hi = np.sin(np.pi / 2 * _ramp(total, o0, sw))
    g_a_hi = np.cos(np.pi / 2 * _ramp(total, sw, o1))
    g_swap = _ramp(total, sw - c - r, sw - c)               # graves de A → graves de B
    a_lo, a_hi = _split(a)
    b_lo, b_hi = _split(b)
    out = a_lo * (1 - g_swap) + a_hi * g_a_hi + b_lo * g_swap + b_hi * g_b_hi

    # entrada y salida de la prueba sin golpe
    fi = min(int(0.02 * SR), total)
    out[:, :fi] *= np.linspace(0, 1, fi, dtype=np.float32)
    fo = min(int(a_bar / 4 * SR), total)
    out[:, total - fo:] *= np.linspace(1, 0, fo, dtype=np.float32) ** 2
    out = np.nan_to_num(out).astype(np.float32)
    if np.abs(out).max() > 10 ** (-1 / 20):
        out = true_peak_limit(out, -1.0)

    tm = TempoMatch(rate, tm.octave, abs(rate - 1), tm.far)
    return MixPreview(out, t_in - lead, o0 / SR, sw / SR, o1 / SR, n, a_bar, tm, gain_db)


def _build_far(a_audio: np.ndarray, a_sections, a_bar: float, b_audio: np.ndarray,
               b_bar: float, tm: TempoMatch, lead_bars: int, after_bars: int,
               match_level: bool) -> MixPreview:
    """Tempos lejanos: A a su tempo; sus últimos compases aceleran o frenan compás a
    compás hasta el tempo de B (lineal en BPM, el último ya al de B) con los graves −12 dB,
    o con más de un 30 % se quedan sin graves (parón); B entra en el «1» siguiente a su
    tempo, sin estirar."""
    bpm_a, bpm_b = 240.0 / a_bar, 240.0 / b_bar
    mode, n = far_plan(bpm_a, bpm_b)
    a_end = version_end(a_sections) or a_audio.shape[1] / SR
    n_all = max(int(math.floor(a_end / a_bar + 1e-6)), 1)
    n = int(np.clip(n, 1, n_all))
    t_ch = a_end - n * a_bar                                 # empieza el cambio (en A)
    lead = math.floor(min(lead_bars * a_bar, t_ch) / a_bar + 1e-6) * a_bar
    t0 = t_ch - lead

    # A: lo de antes tal cual y los compases del cambio, cada uno a su velocidad
    target = bpm_b * tm.octave                               # B contada en el tempo de A
    anchors, t = [(t0, 0.0), (t_ch, lead)], lead
    for j in range(n):
        if mode == "ramp":
            bpm_j = bpm_a + (target - bpm_a) * (j + 1) / n
            t += 240.0 / bpm_j
        else:
            t += a_bar
        anchors.append((t_ch + (j + 1) * a_bar, t))
    o0 = int(round(t * SR))                                  # compás 1 de B en la prueba
    after = max(int(after_bars), 1) * b_bar * max(tm.octave, 1.0)
    total = o0 + int(round(after * SR))
    a = ST.place(a_audio, anchors, 0.0, total, 0.0, 0.05) if ST.available() else \
        np.zeros((2, total), np.float32)
    if not ST.available():                                   # sin stretch: sin rampa
        seg = a_audio[:, int(round(t0 * SR)):int(round(t0 * SR)) + total]
        a[:, :seg.shape[1]] = seg
    # los graves de A bajan durante el cambio (en un pulso) y A se va en el «1» de B
    c0 = int(round(lead * SR))
    low, _ = _split(a[:, c0:o0], RAMP_HZ)
    g_end = 10 ** ((RAMP_BASS_DB if mode == "ramp" else BREAK_BASS_DB) / 20)
    g = np.full(o0 - c0, g_end, np.float32)
    k = min(int(a_bar / 4 * SR), o0 - c0)
    g[:k] = np.linspace(1, g_end, k, dtype=np.float32)
    a[:, c0:o0] -= low * (1 - g)
    f = min(int(0.006 * SR), o0)
    a[:, o0:] = 0
    a[:, o0 - f:o0] *= np.linspace(1, 0, f, dtype=np.float32)

    # B: desde su compás 1, a su tempo
    b = np.zeros((2, total), np.float32)
    seg = b_audio[:, :total - o0]
    b[:, o0:o0 + seg.shape[1]] = seg
    gain_db = 0.0
    if match_level:
        gain_db = float(np.clip(loudness_db(a_audio) - loudness_db(b_audio), -6.0, 6.0))
        b *= np.float32(10 ** (gain_db / 20))
    out = a + b
    fi = min(int(0.02 * SR), total)
    out[:, :fi] *= np.linspace(0, 1, fi, dtype=np.float32)
    fo = min(int(b_bar / 4 * SR), total)
    out[:, total - fo:] *= np.linspace(1, 0, fo, dtype=np.float32) ** 2
    out = np.nan_to_num(out).astype(np.float32)
    if np.abs(out).max() > 10 ** (-1 / 20):
        out = true_peak_limit(out, -1.0)
    t_in = o0 / SR
    tm = TempoMatch(1.0, tm.octave, tm.diff, True)
    return MixPreview(out, t0, t_in, t_in, t_in, n, a_bar, tm, gain_db, mode, lead)
