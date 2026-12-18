"""Análisis musical: tempo, rejilla de compases, tonalidad, partes de la canción y
dónde canta la voz.

Combina tres fuentes: una rejilla propia de tempo fijo ajustada a los golpes de la
batería separada (la más precisa en BPM), beat_this (pulsos y «1» del compás con red
neuronal) y All-In-One (partes de la canción: intro, estrofa, estribillo…). Si la
canción se tocó sin claqueta y el tempo se mueve, la rejilla sigue los pulsos reales
(variable_grid)."""

from __future__ import annotations

import json
import warnings
from dataclasses import asdict, dataclass, field, fields, replace
from pathlib import Path
from typing import Callable

import numpy as np

from .audio import SR
from .separation import STEMS, cache_dir

ANALYSIS_VERSION = 3
# Revisión de la rejilla fija: un análisis guardado con una anterior se vuelve a ajustar al
# cargarlo (solo la rejilla; el resto se conserva). 1: la línea cae donde empieza el golpe
# del bombo, no donde sube su grave, y se corrige la rejilla en los charles (fixed_grid).
GRID_REV = 1
RB_REV = 1      # 1: el retardo del decodificador de MP3 de rekordbox, medido bien
# Revisión del nivel de la voz por ventana (vocal_db): un análisis guardado sin él lo
# calcula al cargarlo con las pistas (solo eso; la rejilla, también la puesta a mano, se
# conserva). 1: dónde empieza a cantar cuenta solo la voz a su nivel (ver rebuild_bars).
VOCAL_REV = 1
# Un compás tiene voz si la voz suena en más del 15 % y su nivel no queda a más de
# VOCAL_DB_DROP dB del percentil 90 de los compases (los extended de referencia: un
# susurro o la sangría de otra pista a −20/−37 dB no es «empezar a cantar»).
VOCAL_DB_DROP = 12.0
BPM_MIN, BPM_MAX = 76.0, 152.0   # rango al que se pliega el tempo (88 y no 176; 150 y no 75)
Progress = Callable[[str, float], None]


# --------------------------------------------------------------------------- datos

@dataclass
class Grid:
    bpm: float
    t0: float                    # tiempo de un «1» de compás (segundos, puede ser < 0)
    source: str = "auto"         # auto | rekordbox | manual
    var: bool = False            # sigue los pulsos reales (Analysis.var_beats): tempo variable;
                                 # bpm es entonces el tempo medio
    shift: float = 0.0           # rejilla variable movida a mano: segundos que se corren
                                 # todos los pulsos reales (Editar rejilla); 0 en las demás

    @property
    def beat(self) -> float:
        return 60.0 / self.bpm

    @property
    def bar(self) -> float:
        return 4 * self.beat


@dataclass
class Analysis:
    version: int
    duration: float
    grid: Grid
    auto_grid: Grid
    rb_grid: Grid | None
    rb_dynamic: bool
    key: str | None              # p. ej. «Am»
    camelot: str | None          # p. ej. «8A»
    key_from_tags: bool
    tempo_variable: bool
    tempo_range: tuple[float, float] | None
    segments: list[tuple[str, float, float]]      # (etiqueta, inicio s, fin s)
    hooks: list[float]           # inicios de estribillo con voz (segundos)
    vocal_env: list[float]       # actividad vocal por ventana de ENV_STEP s (0..1)
    refine_hits: int = 0
    bar_times: list[float] = field(default_factory=list)
    vocal_frac: list[float] = field(default_factory=list)
    first_vocal_bar: int = 0
    last_vocal_bar: int = 0
    # tempo variable: pulsos reales (s) al tempo de la rejilla automática (ver variable_grid);
    # vacío si la canción va a tempo fijo. var_checked: ya se ha comprobado.
    var_beats: list[float] = field(default_factory=list)
    var_checked: bool = False
    grid_rev: int = GRID_REV     # con qué revisión se calculó la rejilla automática
    kick_lead: float = 0.0       # adelanto del ataque del bombo sobre su grave (attack_lead)
    rb_rev: int = RB_REV         # con qué revisión se leyó la rejilla de rekordbox
    # lo que dice el archivo (etiquetas o nombre); se recalcula al cargar, no se guarda
    key_source: str = ""         # «etiqueta» | «nombre» | «» (detectada)
    file_bpm: float | None = None
    file_bpm_source: str = ""
    bpm_fix: float = 1.0         # ×2 o ×0,5 aplicado a la rejilla según el archivo
    # nivel de la voz (dB) por ventana de ENV_STEP s, como vocal_env (vacío: análisis de
    # antes de VOCAL_REV; entonces la voz se cuenta solo por vocal_env, como antes)
    vocal_db: list[float] = field(default_factory=list)
    vocal_rev: int = VOCAL_REV
    vocal_on: list[bool] = field(default_factory=list)   # compases con voz a su nivel

    _DERIVED = ("bar_times", "vocal_frac", "vocal_on")
    _TRANSIENT = ("key_source", "file_bpm", "file_bpm_source", "bpm_fix")

    # ---- serialización
    def to_json(self) -> str:
        d = asdict(self)
        for k in self._DERIVED + self._TRANSIENT:
            d.pop(k)
        return json.dumps(d)

    @classmethod
    def from_json(cls, s: str) -> "Analysis":
        d = json.loads(s)
        if d.get("version") != ANALYSIS_VERSION:
            raise ValueError("versión antigua")
        for k in ("grid", "auto_grid", "rb_grid"):
            if d.get(k):
                d[k] = Grid(**d[k])
        d["segments"] = [tuple(x) for x in d["segments"]]
        d.setdefault("grid_rev", 0)              # guardado antes de que existiera
        d.setdefault("rb_rev", 0)
        d.setdefault("vocal_rev", 0)
        if d.get("tempo_range"):
            d["tempo_range"] = tuple(d["tempo_range"])
        names = {f.name for f in fields(cls)}
        a = cls(**{k: v for k, v in d.items() if k in names})
        a.rebuild_bars()
        return a

    # ---- compases
    @property
    def variable(self) -> bool:
        """¿La rejilla sigue el tempo real (compases de distinta duración)?"""
        return self._var_beat_times() is not None

    def _var_beat_times(self) -> np.ndarray | None:
        """Los pulsos de la rejilla variable al tempo de la rejilla elegida (que puede
        ir a ×2 o ×½ del detectado)."""
        g = self.grid
        if not g.var or len(self.var_beats) < 16:
            return None
        vb = np.asarray(self.var_beats, float) + g.shift
        f = g.bpm * float(np.median(np.diff(vb))) / 60
        if abs(f - 1) < 0.15:
            return vb
        if abs(f - 2) < 0.3:
            return np.sort(np.concatenate([vb, (vb[1:] + vb[:-1]) / 2]))
        if abs(f - 0.5) < 0.08:
            j = int(np.argmin(np.abs(vb - g.t0)))
            return vb[j % 2::2]
        return None

    def rebuild_bars(self) -> None:
        g = self.grid
        vb = self._var_beat_times()
        if vb is not None:
            # el «1» más cercano a g.t0 y de 4 en 4 pulsos; por los lados, compases
            # de la misma duración que el primero o el último
            j = int(np.argmin(np.abs(vb - g.t0)))
            bl = list(vb[j % 4::4])
            while len(bl) < 2:
                bl.append(bl[-1] + g.bar)
            while bl[0] > 0:
                bl.insert(0, bl[0] - (bl[1] - bl[0]))
            while len(bl) > 2 and bl[1] <= 0:
                bl.pop(0)
            while bl[-1] < self.duration:
                bl.append(bl[-1] + (bl[-1] - bl[-2]))
            while len(bl) > 2 and bl[-2] >= self.duration:
                bl.pop()
            bars = np.array(bl)
        else:
            first = g.t0 - np.ceil(g.t0 / g.bar) * g.bar if g.t0 > 0 else g.t0
            while first + g.bar <= 0:
                first += g.bar
            bars = np.arange(first, self.duration + g.bar, g.bar)
        self.bar_times = [float(t) for t in bars]
        env = np.array(self.vocal_env)
        frac = []
        for i in range(len(bars) - 1):
            a, b = max(bars[i], 0) / ENV_STEP, min(bars[i + 1], self.duration) / ENV_STEP
            seg = env[int(a):max(int(b), int(a) + 1)]
            frac.append(float(seg.mean()) if len(seg) else 0.0)
        self.vocal_frac = frac
        has = [i for i, f in enumerate(frac) if f > 0.15]
        self.first_vocal_bar = has[0] if has else 0
        self.last_vocal_bar = has[-1] if has else len(frac) - 1
        on = vocal_bars(frac, bar_levels(self.vocal_db, bars, self.duration)) \
            if self.vocal_db else [f > 0.15 for f in frac]
        self.vocal_on = on
        if self.vocal_db:
            # empieza a cantar en el primero de dos compases seguidos con voz a su nivel
            # (como entra la voz en los extended de referencia); si no hay dos seguidos,
            # en el primero. El final (last_vocal_bar) se queda como estaba.
            two = [i for i in range(len(on) - 1) if on[i] and on[i + 1]]
            one = [i for i, x in enumerate(on) if x]
            self.first_vocal_bar = two[0] if two else (one[0] if one else self.first_vocal_bar)

    @property
    def last_vocal_strong(self) -> int:
        """El último compás de dos seguidos con la voz a su nivel (sin colas sueltas ni
        restos de la separación); last_vocal_bar si no hay."""
        on = self.vocal_on
        two = [i + 1 for i in range(len(on) - 1) if on[i] and on[i + 1]]
        return two[-1] if two else self.last_vocal_bar

    @property
    def has_vocals(self) -> bool:
        """Hay voz en al menos 4 compases (si no, es un instrumental)."""
        return sum(f > 0.15 for f in self.vocal_frac) >= 4

    def bar_at(self, t: float) -> int:
        """Índice del compás más cercano a un tiempo."""
        return int(np.argmin(np.abs(np.array(self.bar_times) - t)))

    def with_grid(self, grid: Grid) -> "Analysis":
        b = Analysis.from_json(self.to_json())
        for k in self._TRANSIENT:
            setattr(b, k, getattr(self, k))
        b.grid = grid
        b.rebuild_bars()
        return b

    def bar_len_at(self, b: int) -> float:
        """Duración del compás b (con tempo variable no todos duran lo mismo)."""
        bt = self.bar_times
        b = int(np.clip(b, 0, len(bt) - 2))
        return float(bt[b + 1] - bt[b]) if len(bt) > 1 else self.grid.bar

    def shift_downbeat(self, beats: int) -> "Analysis":
        g = self.grid
        t0 = g.t0 + beats * g.beat
        vb = self._var_beat_times()
        if vb is not None:              # con tempo variable, el pulso real que toque
            j = int(np.argmin(np.abs(vb - g.t0))) + beats
            t0 = float(vb[int(np.clip(j, 0, len(vb) - 1))])
        return self.with_grid(replace(g, t0=t0, source="manual"))

    def set_bpm(self, bpm: float) -> "Analysis":
        """BPM puesto a mano: rejilla fija, salvo que sea doblar o partir por la mitad
        una rejilla variable (sigue siendo variable)."""
        g = self.grid
        f = float(bpm) / g.bpm
        keep = g.var and (abs(f - 2) < 0.01 or abs(f - 0.5) < 0.005)
        return self.with_grid(Grid(float(bpm), g.t0, "manual", keep, g.shift if keep else 0.0))

    def hook_bars(self) -> list[int]:
        return sorted({self.bar_at(t) for t in self.hooks})


# --------------------------------------------------------------------------- utilidades

def level_db(x: np.ndarray, t0: float, t1: float) -> float:
    a, b = max(int(t0 * SR), 0), min(int(t1 * SR), x.shape[-1])
    if b <= a:
        return -60.0
    return max(20 * np.log10(np.sqrt((x[..., a:b] ** 2).mean()) + 1e-9), -60.0)


def onset_env(x: np.ndarray, lowpass_hz: float | None) -> tuple[np.ndarray, float]:
    import librosa
    y = librosa.resample(x, orig_sr=SR, target_sr=11025)
    S = np.abs(librosa.stft(y, n_fft=1024, hop_length=128))
    if lowpass_hz:
        freqs = librosa.fft_frequencies(sr=11025, n_fft=1024)
        S = S[freqs <= lowpass_hz]
    env = np.maximum(0, np.diff(np.log1p(S * 10), axis=1)).sum(0)
    return np.concatenate([[0], env]), 128 / 11025


def _comb_scores(env: np.ndarray, hop: float, periods: np.ndarray, n_phase: int = 48):
    n = len(env)
    dur = n * hop
    scores = np.empty(len(periods))
    phases = np.empty(len(periods))
    for i, p in enumerate(periods):
        ph = np.linspace(0, p, n_phase, endpoint=False)
        k = np.arange(int(dur / p))
        idx = np.clip(((ph[:, None] + k[None, :] * p) / hop).astype(int), 0, n - 1)
        vals = env[idx].mean(1)
        j = int(np.argmax(vals))
        scores[i], phases[i] = vals[j], ph[j]
    return scores, phases


# --------------------------------------------------------------------------- tempo

def comb_grid(stems: dict[str, np.ndarray]) -> tuple[float, float, float]:
    """Rejilla de tempo fijo que mejor encaja con los golpes de batería y bajo.
    Devuelve (segundos por pulso, tiempo de un pulso, confianza)."""
    from scipy.ndimage import gaussian_filter1d
    drums, hop = onset_env(stems["drums"].mean(0), None)
    bass, _ = onset_env(stems["bass"].mean(0), 300)
    env = drums / (drums.std() + 1e-9) + 0.5 * bass / (bass.std() + 1e-9)
    if not np.isfinite(env).all() or env.std() < 1e-6:
        env, hop = onset_env(sum(stems[s] for s in STEMS).mean(0), None)
    env = gaussian_filter1d(env - env.mean(), 1.5)
    bpms = np.arange(BPM_MIN / 2, BPM_MAX * 2, 0.5)
    sc, _ = _comb_scores(env, hop, 60 / bpms, n_phase=24)
    folded: dict[float, float] = {}
    for b, s in zip(bpms, sc):
        f = b
        while f < BPM_MIN:
            f *= 2
        while f >= BPM_MAX:
            f /= 2
        key = round(f * 2) / 2
        folded[key] = folded.get(key, 0) + max(s, 0)
    best = max(folded, key=folded.get)
    fine = np.arange(best - 1.0, best + 1.0, 0.01)
    sc2, ph2 = _comb_scores(env, hop, 60 / fine, n_phase=96)
    j = int(np.argmax(sc2))
    conf = float(np.clip(sc2[j] / (np.abs(env).mean() * 4 + 1e-9), 0, 1))
    return float(60 / fine[j]), float(ph2[j]), conf


# Medio tempo de los temas a 152–162 BPM (dembow rápido, hard techno, «Duro de verdad»):
# comb_grid pliega el tempo a [76, 152) y esos salían a 76–81. Si el plegado queda en
# ≤ OCTAVE_UP_MAX y los pulsos de beat_this van al doble (±BEATS_OCTAVE_TOL), se dobla.
# Medido en 298 pistas del USB del DJ con BPM fiable (el del nombre igual al de
# rekordbox, 68–162 BPM): errores de octava del 8,1 % (24: 22 temas de 152–162 a la
# mitad y 2 de 72–73 al doble) al 1,0 % (3: un 80 que beat_this oye a 160 y los 2 de
# 72–73). Hacia abajo (140–152 → 70–76) no se toca: beat_this oye a medio tempo 9 de 41
# temas legítimos de 140–152, y saldrían peor; para esos está el BPM del archivo.
OCTAVE_UP_MAX = 81.0
BEATS_OCTAVE_TOL = 0.06


def beats_bpm(beats) -> float | None:
    """Tempo de los pulsos de beat_this (mediana de tramos de 8 pulsos: sus pulsos van en
    tramas de 20 ms y uno a uno saldría 150 o 157,9 en vez de 155)."""
    if beats is None:
        return None
    b = np.sort(np.asarray(beats, float))
    if len(b) < 24:
        return None
    d = float(np.median((b[8:] - b[:-8]) / 8))
    return 60.0 / d if d > 0 else None


def octave_check(period: float, beats) -> float:
    """El periodo de pulso de comb_grid, a doble tempo si es uno de 152–162 BPM plegado
    a la mitad (ver OCTAVE_UP_MAX)."""
    bpm = 60.0 / period
    bt = beats_bpm(beats)
    if bpm <= OCTAVE_UP_MAX + 1e-9 and bt and abs(bt / (2 * bpm) - 1) <= BEATS_OCTAVE_TOL:
        return period / 2
    return period


def snap_bpm(period: float) -> float:
    """Si el BPM está a menos de 0,03 de un entero o medio, lo redondea (casi toda la
    música actual se produce a BPM exacto)."""
    bpm = 60 / period
    for step in (1.0, 0.5):
        r = round(bpm / step) * step
        if abs(r - bpm) < 0.03:
            return 60 / r
    return period


_beat_model = None


def _debug_exc() -> None:
    """Con VIPLIVE_DEBUG=1 se ve por qué falla un modelo opcional (si no, se sigue sin él)."""
    import os
    if os.environ.get("VIPLIVE_DEBUG"):
        import traceback
        traceback.print_exc()


def run_beat_this(audio: np.ndarray) -> tuple[np.ndarray, np.ndarray] | None:
    global _beat_model
    try:
        import torch
        from beat_this.inference import Audio2Beats

        from .models import beat_this_checkpoint
        if _beat_model is None:
            dev = "mps" if torch.backends.mps.is_available() else "cpu"
            _beat_model = Audio2Beats(checkpoint_path=beat_this_checkpoint("final0"), device=dev,
                                      dbn=False)
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            beats, downs = _beat_model(audio.mean(0), SR)
        return np.asarray(beats), np.asarray(downs)
    except Exception:
        _debug_exc()
        return None


def fix_half_beat(stems: dict[str, np.ndarray], period: float, t0: float,
                  beats: np.ndarray | None) -> float:
    """La rejilla de golpes puede engancharse a contratiempo (charles o caja en la
    corchea). Comprueba la rejilla desplazada medio pulso: decide beat_this si está
    claro; si no, dónde pega más el bombo."""
    alt = t0 + period / 2
    if beats is not None and len(beats) > 16:
        def on(t):
            k = ((beats - t) / period) % 1
            return float(np.mean(np.minimum(k, 1 - k) < 0.15))
        a, b = on(t0), on(alt)
        if abs(a - b) > 0.3:
            return t0 if a > b else alt
    kick, hop = onset_env(stems["drums"].mean(0), 150)
    dur = len(kick) * hop

    def energy(t):
        tt = t + np.arange(int(np.ceil(-t / period)), int((dur - t) / period)) * period
        fr = np.clip(np.round(tt / hop).astype(int), 0, len(kick) - 1)
        return float(np.mean([kick[max(0, f - 1):f + 2].max() for f in fr]))
    ea, eb = energy(t0), energy(alt)
    return alt if eb > ea * 1.1 else t0


def refine_to_kicks(drums: np.ndarray, mix: np.ndarray, period: float, t0: float,
                    duration: float) -> tuple[float, int]:
    """Ajusta la rejilla al ataque real del bombo: en hasta 200 pulsos busca el
    arranque más brusco del bombo (paso bajo a 200 Hz) cerca de la línea y desplaza
    la rejilla la mediana de las diferencias. Se repite hasta que converge."""
    from scipy.signal import butter, sosfiltfilt
    src = drums if np.abs(drums).max() > 1e-3 else mix
    sos = butter(4, 200, "lowpass", fs=SR, output="sos")
    x = np.abs(sosfiltfilt(sos, src.mean(0)))
    xmax = x.max() + 1e-12
    hop = 16
    total_hits = 0
    for win_ms in (45, 25, 15):
        win = int(win_ms / 1000 * SR)
        ks = np.arange(int(np.ceil((0.5 - t0) / period)), int((duration - 0.5 - t0) / period))
        if len(ks) == 0:
            return t0, 0
        ks = np.unique(np.linspace(ks[0], ks[-1], min(200, len(ks))).astype(int))
        offsets = []
        for k in ks:
            t = t0 + k * period
            c = int(t * SR)
            a, b = c - win, c + win
            if a < 0 or b > len(x):
                continue
            seg = x[a:b]
            if seg.max() < 0.1 * xmax:
                continue  # pulso sin bombo
            n = len(seg) // hop
            env = np.convolve(seg[:n * hop].reshape(n, hop).max(1), np.ones(3) / 3, mode="same")
            i = int(np.argmax(np.diff(env)))
            offsets.append((a + (i + 1) * hop) / SR - t)
        if len(offsets) < 24:
            break
        shift = float(np.median(offsets))
        t0 += shift
        total_hits = len(offsets)
        if abs(shift) < 0.001:
            break
    return t0, total_hits


def _band_abs(x: np.ndarray, lo: float | None, hi: float) -> np.ndarray:
    """|x| filtrado (paso bajo a hi Hz, o paso banda lo–hi), en mono."""
    from scipy.signal import butter, sosfiltfilt
    m = x.mean(0) if x.ndim == 2 else x
    sos = butter(4, [lo, hi] if lo else hi, "bandpass" if lo else "lowpass", fs=SR,
                 output="sos")
    return np.abs(sosfiltfilt(sos, m))


def attack_onset(x: np.ndarray, s: int, look: float, gap: float = 0.005) -> int | None:
    """Dónde empieza el golpe (muestra) que tiene su subida grave en la muestra s.
    x: |señal| de banda ancha. Vuelve atrás (hasta `look` s) mientras la señal siga por
    encima del 25 % entre el reposo de antes y el pico del golpe, sin huecos de más de
    `gap` s. None si no hay un reposo claro antes (el golpe se monta sobre otro)."""
    from numpy.lib.stride_tricks import sliding_window_view
    G, L = max(int(gap * SR), 1), int(look * SR)
    a, e = s - L - G, s + int(0.02 * SR)
    if a < 0 or e > len(x):
        return None
    seg = x[a:s + G]
    m = sliding_window_view(seg, G).max(1)          # m[i] = máximo de seg[i:i+G]
    pre = m[:L + 1]
    floor, peak = float(pre.min()), float(x[s:e].max())
    if peak <= 1.5 * floor + 1e-9:
        return None
    thr = floor + 0.25 * (peak - floor)
    quiet = np.flatnonzero(pre <= thr)
    if not len(quiet):
        return None
    j = int(quiet[-1])
    up = np.flatnonzero(seg[j:j + G + 1] > thr)
    return a + j + (int(up[0]) if len(up) else G)


def attack_lead(drums: np.ndarray, mix: np.ndarray, period: float, t0: float,
                duration: float) -> float:
    """Cuánto antes (s) de la línea ajustada por refine_to_kicks empieza de verdad el
    golpe del bombo. refine_to_kicks busca la subida más brusca del grave (< 200 Hz),
    pero en los bombos con barrido de tono (808, techno, reguetón) el golpe empieza
    agudo y el grave llega 10–40 ms después: la línea quedaba tarde y un corte en ella
    se comía el ataque. Solo cuentan los pulsos con bombo (subgrave fuerte), no las
    cajas ni los toms. Mediana de hasta 200 pulsos; 0 si hay pocos."""
    src = drums if np.abs(drums).max() > 1e-3 else mix
    lp, sub, bb = _band_abs(src, None, 200), _band_abs(src, 30, 120), np.abs(src.mean(0))
    lpmax, smax = lp.max() + 1e-12, float(np.percentile(sub, 99.9)) + 1e-12
    look = min(0.05, 0.15 * period)
    hop, win, after = 16, int(0.02 * SR), int(0.06 * SR)
    ks = np.arange(int(np.ceil((0.5 - t0) / period)), int((duration - 0.5 - t0) / period))
    if len(ks) == 0:
        return 0.0
    ks = np.unique(np.linspace(ks[0], ks[-1], min(200, len(ks))).astype(int))
    leads = []
    for k in ks:
        c = int(round((t0 + k * period) * SR))
        a, b = c - win, c + win
        if a < 0 or c + after > len(lp):
            continue
        seg = lp[a:b]
        if seg.max() < 0.1 * lpmax or sub[a:c + after].max() < 0.4 * smax:
            continue                                # sin bombo
        n = len(seg) // hop
        env = np.convolve(seg[:n * hop].reshape(n, hop).max(1), np.ones(3) / 3, mode="same")
        o = attack_onset(bb, a + (int(np.argmax(np.diff(env))) + 1) * hop, look)
        if o is not None:
            leads.append((c - o) / SR)
    if len(leads) < 16:
        return 0.0
    return float(np.clip(np.median(leads), 0.0, look))


def snap_to_kick(drums: np.ndarray, t: float, window: float) -> float:
    """Donde empieza el golpe de bombo más cercano a t (±window s), para marcar el «1»
    con precisión: la subida más brusca del grave y, desde ahí, hacia atrás hasta el
    inicio del golpe (como la rejilla automática, ver attack_lead)."""
    from scipy.signal import butter, sosfiltfilt
    c = int(t * SR)
    w = int(window * SR)
    a, b = max(c - w, 0), min(c + w, drums.shape[1])
    if b - a < 64:
        return t
    pad = 4096
    a0 = max(a - pad, 0)
    mono = drums[:, a0:b + pad].mean(0)
    x = np.abs(sosfiltfilt(butter(4, 200, "lowpass", fs=SR, output="sos"), mono))
    off = a - a0
    seg = x[off:off + (b - a)]
    if seg.max() < 1e-4:
        return t
    hop = 16
    n = len(seg) // hop
    env = np.convolve(seg[:n * hop].reshape(n, hop).max(1), np.ones(3) / 3, mode="same")
    i = int(np.argmax(np.diff(env)))
    s = off + (i + 1) * hop
    o = attack_onset(np.abs(mono), s, 0.05)
    return (a0 + (o if o is not None else s)) / SR


def _circ_mode(ph: np.ndarray, w: np.ndarray) -> tuple[float, float]:
    """Fase (fracción de pulso, −½…½) donde más se juntan `ph` (pesos w) y qué parte
    del peso cae a ±0,04 pulsos de ella."""
    grid = np.linspace(-0.5, 0.5, 400, endpoint=False)
    d = (grid[:, None] - ph[None, :] + 0.5) % 1 - 0.5
    m = float(grid[int(np.argmax((w * np.exp(-0.5 * (d / 0.015) ** 2)).sum(1)))])
    near = np.abs((ph - m + 0.5) % 1 - 0.5) < 0.04
    return m, float(w[near].sum() / (w.sum() + 1e-12))


def kick_phase(drums: np.ndarray, mix: np.ndarray, period: float, t0: float,
               beats: np.ndarray | None) -> float:
    """La rejilla de golpes puede quedar a destiempo una fracción de pulso que no es
    medio (p. ej. en los charles, una semicorchea antes del bombo) y refine_to_kicks
    solo corrige hasta ±45 ms. Si casi todos los bombos caen juntos en otra fase y los
    pulsos de beat_this dicen lo mismo, la rejilla se lleva ahí. Sin beat_this, o si no
    coinciden (bombos sincopados: dembow, breaks), no se toca."""
    if beats is None or len(beats) < 16:
        return t0
    b = np.sort(np.asarray(beats, float))
    r = float(np.median(np.diff(b))) / period
    if not (0.85 < r < 1.15 or 1.7 < r < 2.3):
        return t0
    src = drums if np.abs(drums).max() > 1e-3 else mix
    from scipy.signal import find_peaks
    lp = _band_abs(src, None, 200)
    h = SR // 1000                                  # 1 ms
    e = lp[:len(lp) // h * h].reshape(-1, h).max(1)
    d = np.convolve(np.diff(e, prepend=e[0]), np.ones(5), mode="same")
    ref = float(np.percentile(e, 99.9)) + 1e-12
    pk, _ = find_peaks(d, distance=60, height=0.05 * ref)
    amp = np.array([e[p:p + 40].max() for p in pk])
    keep = amp >= 0.3 * ref
    if keep.sum() < 16:
        return t0
    tk = pk[keep] * h / SR
    mk, sk = _circ_mode(((tk - t0) / period) % 1, amp[keep])
    mb, sb = _circ_mode(((b - t0) / period) % 1, np.ones(len(b)))
    agree = abs((mk - mb + 0.5) % 1 - 0.5) <= 0.1
    if sk >= 0.5 and sb >= 0.5 and agree and abs(mk) * period > 0.035:
        return t0 + mk * period
    return t0


def fixed_grid(stems: dict[str, np.ndarray], mix: np.ndarray, beats: np.ndarray | None,
               duration: float) -> tuple[float, float, int, float]:
    """Rejilla de tempo fijo: (segundos por pulso, t0, golpes usados, adelanto).
    t0 es un pulso pegado a la subida del grave del bombo (el criterio de
    refine_to_kicks, kick_attacks y variable_grid); la línea que se usa es
    t0 − adelanto: donde empieza el golpe (attack_lead)."""
    period, t0, _ = comb_grid(stems)
    period = snap_bpm(octave_check(snap_bpm(period), beats))
    t0 = fix_half_beat(stems, period, t0, beats)
    t0 = kick_phase(stems["drums"], mix, period, t0, beats)
    t0, hits = refine_to_kicks(stems["drums"], mix, period, t0, duration)
    return period, t0, hits, attack_lead(stems["drums"], mix, period, t0, duration)


def downbeat_votes(stems: dict[str, np.ndarray], period: float, t0: float,
                   bt_downbeats: np.ndarray | None, extra_downbeats: np.ndarray | None,
                   beats: np.ndarray | None = None) -> np.ndarray:
    """Probabilidad de cada una de las 4 fases de ser el «1». Combina:
    - heurística propia (bombo/bajo en el pulso, cambios de acorde, entradas de
      instrumentos y primer golpe fuerte),
    - los «1» que detecta beat_this,
    - los «1» que detecta All-In-One.
    Con `beats` (rejilla variable) los pulsos son esos y la fase es la de su índice;
    si no, t0 + k·period."""
    import librosa
    dur = stems["vocals"].shape[1] / SR
    if beats is not None:
        bi = np.flatnonzero((beats >= 0) & (beats < dur - period))
        bt = beats[bi]
    else:
        bi = np.arange(int(np.ceil(-t0 / period)), int((dur - t0) / period))
        bt = t0 + bi * period

    def z(v):
        return (v - v.mean()) / (v.std() + 1e-9)

    kick, hop = onset_env(stems["drums"].mean(0), 150)
    bass, _ = onset_env(stems["bass"].mean(0), 300)
    fr = np.clip(np.round(bt / hop).astype(int), 0, len(kick) - 1)
    pick = lambda e: np.array([e[max(0, f - 2):f + 3].max() for f in fr])
    hit = z(pick(kick)) + z(pick(bass))
    harm = (stems["other"] + stems["bass"]).mean(0)
    y = librosa.resample(harm, orig_sr=SR, target_sr=11025)
    chroma = librosa.feature.chroma_cqt(y=y, sr=11025, hop_length=512)
    cfr = np.clip(librosa.time_to_frames(np.append(bt, bt[-1] + period), sr=11025,
                                         hop_length=512), 0, chroma.shape[1])
    cb = np.stack([chroma[:, a:max(b, a + 1)].mean(1) for a, b in zip(cfr[:-1], cfr[1:])], 1)
    cb = cb / (np.linalg.norm(cb, axis=0, keepdims=True) + 1e-9)
    nov = np.concatenate([[0], 1 - (cb[:, 1:] * cb[:, :-1]).sum(0)])
    total = hit + 1.5 * z(nov)
    own = np.array([total[(bi % 4) == ph].mean() for ph in range(4)])
    steps = np.zeros(4)
    for s in ("drums", "bass", "other"):
        e = np.array([level_db(stems[s], t, t + period) for t in bt])
        d = np.array([e[i:i + 4].mean() - e[i - 4:i].mean() if 4 <= i <= len(e) - 4 else 0
                      for i in range(len(e))])
        for i in range(1, len(d) - 1):
            if abs(d[i]) > 9 and abs(d[i]) >= abs(d[i - 1]) and abs(d[i]) >= abs(d[i + 1]):
                steps[bi[i] % 4] += 1
    if steps.sum():
        own += 3 * (steps / steps.sum() - 0.25) * min(steps.sum(), 8) / 8 * 4
    mixlev = np.array([level_db(sum(stems[s] for s in STEMS), t, t + period) for t in bt])
    loud = np.flatnonzero(mixlev > mixlev.max() - 30)
    if len(loud):
        own[bi[loud[0]] % 4] += 0.5
    p = np.exp(own - own.max())
    p /= p.sum()

    def votes(db):
        if db is None or len(db) < 4:
            return None
        if beats is not None:
            j = np.clip(np.searchsorted(beats, db), 1, len(beats) - 1)
            j = np.where(np.abs(beats[j] - db) < np.abs(beats[j - 1] - db), j, j - 1)
            near = np.abs(beats[j] - db) < 0.25 * period
            k = j.astype(float)
        else:
            k = (db - t0) / period
            near = np.abs(k - np.round(k)) < 0.25
        if near.sum() < 4:
            return None
        h = np.bincount(np.round(k[near]).astype(int) % 4, minlength=4).astype(float)
        return h / h.sum()

    total_p = p.copy()
    for v, w in ((votes(bt_downbeats), 1.5), (votes(extra_downbeats), 1.0)):
        if v is not None:
            total_p += w * v
    return total_p / total_p.sum()


# --------------------------------------------------------------------------- tempo variable
#
# Las canciones tocadas sin claqueta (batería en directo, pop/rock antiguo) no van a un
# tempo fijo: una rejilla fija se separa del golpe real decenas de ms (o más) y los
# cortes y bucles se descuadran. Para ellas la rejilla sigue los pulsos reales: los de
# beat_this, ordenados y ajustados al ataque del bombo, con una curva suave.

def regular_beats(beats: np.ndarray, period: float, t0: float, duration: float
                  ) -> np.ndarray | None:
    """Los pulsos de beat_this (o de otro detector) como una serie seguida al nivel de
    `period`: sin pulsos de más (contratiempos), con los que faltan rellenados a partes
    iguales y alargada hasta cubrir la canción. None si no van al tempo de la rejilla."""
    if beats is None or len(beats) < 16:
        return None
    b = np.sort(np.asarray(beats, float))
    ratio = float(np.median(np.diff(b))) / period
    if abs(ratio - 0.5) < 0.08:                 # a doble tempo: uno de cada dos
        k = ((b - t0) / period) % 1
        on = np.minimum(k, 1 - k) < 0.25
        b = b[on] if on.sum() >= 16 else b[::2]
    elif abs(ratio - 2) < 0.3:                   # a medio tempo: se añade el de en medio
        b = np.sort(np.concatenate([b, (b[1:] + b[:-1]) / 2]))
    elif abs(ratio - 1) > 0.15:
        return None
    out = [float(b[0])]
    ivs: list[float] = []
    pend: list[float] = []                       # pulsos a destiempo seguidos
    for x in b[1:]:
        p = float(np.clip(np.median(ivs[-8:]), 0.85 * period, 1.2 * period)) if ivs else period
        q = (x - out[-1]) / p
        n = int(round(q))
        if n >= 1 and abs(q - n) < 0.25:
            step = (x - out[-1]) / n
            out += [out[-1] + step * i for i in range(1, n + 1)]
            ivs += [step] * min(n, 2)
            pend = []
            continue
        # a destiempo: no cuenta, salvo que siga así varios pulsos (ha cambiado la fase:
        # p. ej. tras un parón); entonces se rellena el hueco y se sigue desde ahí
        if pend and abs((x - pend[-1]) / p - round((x - pend[-1]) / p)) >= 0.25:
            pend = []
        pend.append(float(x))
        if len(pend) >= 4:
            n = max(int(round((pend[0] - out[-1]) / p)), 1)
            step = (pend[0] - out[-1]) / n
            out += [out[-1] + step * i for i in range(1, n + 1)]
            for y in pend[1:]:
                m = max(int(round((y - out[-1]) / p)), 1)
                st = (y - out[-1]) / m
                out += [out[-1] + st * i for i in range(1, m + 1)]
            pend = []
    v = np.array(out)
    if len(v) < 16:
        return None
    p0, p1 = np.median(np.diff(v[:9])), np.median(np.diff(v[-9:]))
    pre = v[0] - p0 * np.arange(int(np.ceil(max(v[0], 0) / p0)) + 1, 0, -1)
    post = v[-1] + p1 * np.arange(1, int(np.ceil(max(duration - v[-1], 0) / p1)) + 2)
    return np.concatenate([pre, v, post])


def _lowpass_abs(x: np.ndarray) -> np.ndarray:
    from scipy.signal import butter, sosfiltfilt
    return np.abs(sosfiltfilt(butter(4, 200, "lowpass", fs=SR, output="sos"), x.mean(0)))


def kick_attacks(x: np.ndarray, times: np.ndarray, win: float, xmax: float | None = None
                 ) -> np.ndarray:
    """Ataque del golpe grave (x: envolvente del paso bajo a 200 Hz) más cercano a cada
    tiempo, en ±win s: donde la envolvente empieza a subir de golpe. nan si no hay un
    golpe claro (nada fuerte, o ya sonaba algo igual de fuerte antes)."""
    xmax = xmax if xmax is not None else float(np.percentile(x, 99.9)) + 1e-12
    hop = 16
    w = int(win * SR)
    out = np.full(len(times), np.nan)
    for j, t in enumerate(times):
        c = int(round(t * SR))
        a, b = c - w, c + w
        if a < 0 or b > len(x):
            continue
        seg = x[a:b]
        if seg.max() < 0.15 * xmax:
            continue
        n = len(seg) // hop
        e = np.convolve(seg[:n * hop].reshape(n, hop).max(1), np.ones(3) / 3, mode="same")
        de = np.diff(e)
        i = int(np.flatnonzero(de >= 0.5 * de.max())[0])
        if i < 3 or e[:i - 2].max() > 0.35 * e.max():
            continue
        out[j] = (a + (i + 1) * hop) / SR
    return out


def smooth_beats(v: np.ndarray, att: np.ndarray, sigma: float = 4.0) -> np.ndarray:
    """Curva de pulsos suave que pasa por los golpes del bombo: regresión lineal local
    (gaussiana de `sigma` pulsos) y robusta (los golpes a destiempo no cuentan). Donde
    no hay bombo manda la serie de pulsos v, con poco peso."""
    has = np.isfinite(att)
    bias = float(np.median(att[has] - v[has])) if has.sum() >= 8 else 0.0
    y = np.where(has, att, v + bias)
    w0 = np.where(has, 1.0, 0.1)
    n = len(v)
    half = int(3 * sigma)
    kk = np.arange(-half, half + 1, dtype=float)
    g = np.exp(-0.5 * (kk / sigma) ** 2)
    rob = np.ones(n)
    s = y.copy()
    for _ in range(4):
        for j in range(n):
            lo, hi = max(0, j - half), min(n, j + half + 1)
            k = kk[lo - j + half:hi - j + half]
            w = w0[lo:hi] * rob[lo:hi] * g[lo - j + half:hi - j + half]
            if w.sum() < 1e-3:
                w = g[lo - j + half:hi - j + half] * w0[lo:hi]
            yy = y[lo:hi]
            sw, swk, swkk = w.sum(), (w * k).sum(), (w * k * k).sum()
            swy, swky = (w * yy).sum(), (w * k * yy).sum()
            den = sw * swkk - swk ** 2
            s[j] = (swy * swkk - swk * swky) / den if abs(den) > 1e-12 else swy / sw
        r = np.abs(y - s)
        c = 0.03                                    # más de 30 ms: no es ese pulso
        rob = np.where(r < c, (1 - (r / c) ** 2) ** 2, 0.0)
    return s


def grid_errors(x: np.ndarray, xmax: float, fixed: np.ndarray, var: np.ndarray,
                period: float) -> tuple[float, float]:
    """Error medio (ms) de la rejilla fija y de la variable frente al ataque del bombo.
    En cada línea se busca el golpe a ±70 ms; si una rejilla lo encuentra y la otra no
    (porque se ha ido más lejos), la que no cuenta como 70 ms. Se promedia la mediana
    de cada 16 pulsos: lo que se separa de forma sistemática, no el golpe suelto."""
    w = min(0.07, 0.3 * period)
    of = kick_attacks(x, fixed, w, xmax) - fixed
    ov = kick_attacks(x, var, w, xmax) - var
    def nearest(a, b):                          # la línea de b más cercana a cada una de a
        i = np.clip(np.searchsorted(b, a), 1, len(b) - 1)
        return np.where(np.abs(b[i] - a) < np.abs(b[i - 1] - a), i, i - 1)
    jf, jv = nearest(fixed, var), nearest(var, fixed)
    of = np.where(np.isnan(of) & np.isfinite(ov[jf]), w, of)
    ov = np.where(np.isnan(ov) & np.isfinite(of[jv]), w, ov)

    def err(o):
        loc = [np.median(np.abs(seg[np.isfinite(seg)])) for j in range(0, len(o), 8)
               if np.isfinite(seg := o[j:j + 16]).sum() >= 6]
        return float(np.mean(loc) * 1000) if len(loc) >= 4 else float("nan")
    return err(of), err(ov)


# Cuándo seguir el tempo real. Medido con 45 canciones de ~/Downloads (deriva = p95 de
# lo que se separan la rejilla fija y los pulsos reales, sin contar un desfase fijo;
# mejora = cuánto más cerca del bombo cae la variable, de media):
# - tempo fijo (producidas en un ordenador o grabadas con claqueta, como La Suerte de Mi
#   Vida o Tormenta de arena): deriva ≤ 11,5 ms y mejora entre −3 y +3 ms;
# - tocadas sin claqueta (Wonderwall, Viva la Vida, Bublé, Parchís, marcha mora) y
#   mashups con cambio de tempo: deriva 15,7–380 ms y mejora 3–50 ms.
# El umbral queda entre los dos grupos; la mejora mínima evita usarla cuando los pulsos
# reales no son fiables (sin bombo claro, o beat_this perdido en un tramo).
VAR_MIN_MS = 13.0      # la rejilla fija se separa del pulso real al menos esto (p95)
VAR_GAIN_MS = 2.0      # y la variable encaja mejor con el bombo al menos esto (media)


def variable_grid(stems: dict[str, np.ndarray], mix: np.ndarray, beats: np.ndarray | None,
                  period: float, t0: float, duration: float,
                  downbeats: tuple = (None, None), lead: float = 0.0) -> dict:
    """Rejilla que sigue el tempo real. Devuelve {} si no hay pulsos fiables y, si no:
    - beats: pulsos (s) a lo largo de toda la canción, pegados al bombo;
    - t0: un «1» de compás (el más cercano al t0 de la rejilla fija). Si se usa, el «1»
      se vuelve a buscar sobre los pulsos reales (downbeat_votes, con `downbeats`: los de
      beat_this y All-In-One): con la deriva, la rejilla fija puede haber elegido mal;
    - drift_ms: cuánto se separa la rejilla fija de esos pulsos (percentil 95);
    - err_fixed / err_var: error medio de cada rejilla frente al bombo (ms);
    - range: tempo local (p5–p95);
    - use: si hay que usarla. Solo cuando la deriva es de verdad (≥ VAR_MIN_MS) y la
      rejilla variable encaja claramente mejor con el bombo: en las canciones a tempo
      fijo (casi todo lo electrónico y urbano) la fija es más precisa.
    `lead`: adelanto del ataque del bombo sobre la subida de su grave (attack_lead). t0
    llega ya adelantado; dentro se trabaja con la subida del grave, como kick_attacks, y
    los pulsos y el t0 que se devuelven vuelven a ir adelantados."""
    t0 = t0 + lead
    v = regular_beats(beats, period, t0, duration) if beats is not None else None
    if v is None:
        return {}
    src = stems["drums"] if np.abs(stems["drums"]).max() > 1e-3 else mix
    x = _lowpass_abs(src)
    xmax = float(np.percentile(x, 99.9)) + 1e-12
    att = kick_attacks(x, v, min(0.05, 0.2 * period), xmax)
    s = smooth_beats(v, att)
    att = kick_attacks(x, s, min(0.035, 0.15 * period), xmax)     # otra vez, más cerca
    s = smooth_beats(s, att)
    inside = (s > 0) & (s < duration)
    k = (s - t0) / period
    d = (k - np.round(k)) * period              # rejilla variable − rejilla fija
    has = np.isfinite(att) & inside
    # mismo criterio de «golpe» que la rejilla fija (refine_to_kicks): donde coinciden,
    # las dos tienen que caer en el mismo sitio
    agree = has & (np.abs(d) < 0.02)
    if agree.sum() >= 8:
        s = s - float(np.median(d[agree]))
        d = d - float(np.median(d[agree]))
    # deriva: lo que se separan sin contar un desfase fijo (eso no es cambiar de tempo)
    sel = has if has.sum() >= 16 else inside
    drift = float(np.percentile(np.abs(d[sel] - np.median(d[sel])), 95) * 1000) \
        if sel.any() else 0.0
    # el «1»: la fase que coincide con la de la rejilla fija donde van juntas
    near = inside & (np.abs(d) < period / 4)
    if not near.any():
        return {}
    idx = np.arange(len(s))
    m = (idx[near] - np.round(k[near]).astype(int)) % 4
    phase = int(np.bincount(m, minlength=4).argmax())
    downs = idx[(idx - phase) % 4 == 0]
    jd = int(downs[np.argmin(np.abs(s[downs] - t0))])
    # ¿cuál encaja mejor con el bombo?
    fixed = t0 + period * np.arange(np.ceil(-t0 / period), (duration - t0) / period)
    err_f, err_v = grid_errors(x, xmax, fixed, s[inside], period)
    better = bool(np.isfinite(err_f) and np.isfinite(err_v) and err_f - err_v >= VAR_GAIN_MS)
    use = bool(drift >= VAR_MIN_MS and better)
    if use:
        probs = downbeat_votes(stems, period, t0, downbeats[0], downbeats[1], beats=s)
        downs = idx[(idx - int(np.argmax(probs))) % 4 == 0]
        jd = int(downs[np.argmin(np.abs(s[downs] - t0))])
    iv = np.diff(s[inside])
    loc = 60 / np.convolve(iv, np.ones(16) / 16, mode="valid") if len(iv) >= 16 else 60 / iv
    return dict(beats=s - lead, t0=float(s[jd] - lead), drift_ms=drift, err_fixed=err_f,
                err_var=err_v,
                use=use,
                range=(float(np.percentile(loc, 5)), float(np.percentile(loc, 95))))


def _apply_variable(auto: Grid, vg: dict) -> tuple[Grid, list[float], bool, tuple | None]:
    """Con el resultado de variable_grid: (rejilla automática, var_beats, ¿el tempo
    cambia?, rango de tempo)."""
    if not vg:
        return auto, [], False, None
    beats: list[float] = []
    if vg["use"]:
        auto = replace(auto, t0=vg["t0"], var=True)
        beats = [round(float(x), 5) for x in vg["beats"]]
    return auto, beats, bool(vg["drift_ms"] >= VAR_MIN_MS), vg["range"]


def update_grid(a: "Analysis", audio: np.ndarray, stems: dict[str, np.ndarray]) -> bool:
    """Pone al día un análisis guardado antes, sin volver a analizar todo: si su rejilla
    automática es de una revisión anterior (grid_rev < GRID_REV) la vuelve a calcular
    con fixed_grid, conservando el «1» de compás, y comprueba el tempo variable. Una
    rejilla elegida a mano o la de rekordbox no se tocan. Devuelve si ha podido (hace
    falta beat_this)."""
    bt = run_beat_this(audio)
    if bt is None:
        return False
    g, lead = a.auto_grid, a.kick_lead
    if a.grid_rev < GRID_REV:
        period, t0, hits, new_lead = fixed_grid(stems, audio, bt[0], a.duration)
        f = (60 / period) / g.bpm
        if min(abs(f - 1), abs(f - 2), abs(f - 0.5)) < 0.01:   # si no, mejor como estaba
            t1 = t0 - new_lead
            t1 += round((g.t0 - t1) / period) * period          # el mismo «1» que antes
            g, lead = Grid(60 / period, t1, "auto"), new_lead
            a.refine_hits, a.kick_lead = hits, new_lead
        a.grid_rev = GRID_REV
    vg = variable_grid(stems, audio, bt[0], g.beat, g.t0, a.duration, (bt[1], None), lead)
    auto, a.var_beats, a.tempo_variable, rng = _apply_variable(replace(g, var=False), vg)
    a.tempo_range = rng or a.tempo_range
    a.var_checked = True
    if a.grid == a.auto_grid:
        a.grid = auto
    a.auto_grid = auto
    a.rebuild_bars()
    return True


# --------------------------------------------------------------------------- tonalidad

_NOTES = ["C", "C#", "D", "Eb", "E", "F", "F#", "G", "Ab", "A", "Bb", "B"]
_TEMPERLEY = ([5, 2, 3.5, 2, 4.5, 4, 2, 4.5, 2, 3.5, 1.5, 4],
              [5, 2, 3.5, 4.5, 2, 4, 2, 4.5, 3.5, 2, 1.5, 4])


def camelot(pc: int, minor: bool) -> str:
    rel = (pc + 3) % 12 if minor else pc
    return f"{((rel * 7) % 12 + 7) % 12 + 1}{'A' if minor else 'B'}"


def parse_key_tag(s: str) -> tuple[str, str] | None:
    """Convierte una etiqueta de tonalidad («Am», «8A», «F#m», «Ebm»…) a (nombre, camelot)."""
    import re
    s = s.strip()
    m = re.fullmatch(r"(\d{1,2})([dm])", s)        # Open Key (Traktor): 1d = C = 8B
    if m and 1 <= int(m.group(1)) <= 12:
        s = f"{(int(m.group(1)) + 6) % 12 + 1}{'A' if m.group(2) == 'm' else 'B'}"
    m = re.fullmatch(r"(\d{1,2})([ABab])", s)
    if m:
        num, letter = int(m.group(1)), m.group(2).upper()
        for pc in range(12):
            for minor in (False, True):
                if camelot(pc, minor) == f"{num}{letter}":
                    return _NOTES[pc] + ("m" if minor else ""), f"{num}{letter}"
    # «Am», «A min», «A Minor», «C MAJOR»… (una «M» sola no: no se sabe qué es)
    m = re.fullmatch(r"([A-Ga-g])([#b♯♭]?)\s*(m|[A-Za-z]{3,5})?", s)
    if m and (m.group(3) or "m").lower() in ("m", "min", "minor", "maj", "major"):
        alias = {"Db": "C#", "D#": "Eb", "Gb": "F#", "G#": "Ab", "A#": "Bb",
                 "Cb": "B", "Fb": "E", "E#": "F", "B#": "C"}
        name = m.group(1).upper() + m.group(2).replace("♯", "#").replace("♭", "b")
        name = alias.get(name, name)
        if name in _NOTES:
            minor = (m.group(3) or "").lower() in ("m", "min", "minor")
            pc = _NOTES.index(name)
            return name + ("m" if minor else ""), camelot(pc, minor)
    return None


def transpose_key(key: str | None, semitones: int) -> tuple[str | None, str | None]:
    """La tonalidad («Am», «8A»…) subida o bajada unos semitonos: (nombre, camelot)."""
    k = parse_key_tag(key) if key else None
    if not k:
        return None, None
    name = k[0]
    minor = name.endswith("m")
    pc = (_NOTES.index(name[:-1] if minor else name) + int(semitones)) % 12
    return _NOTES[pc] + ("m" if minor else ""), camelot(pc, minor)


def detect_key(audio: np.ndarray) -> tuple[str | None, str | None]:
    """Tonalidad (nombre, camelot); (None, None) si no hay nada armónico (silencio, o
    solo el resto que deja la separación en una pista de batería sola)."""
    import librosa
    if level_db(audio, 0, audio.shape[-1] / SR) <= -60:          # (level_db no baja de -60)
        return None, None
    y = librosa.resample(audio.mean(0), orig_sr=SR, target_sr=22050)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        ch = librosa.feature.chroma_cqt(y=y, sr=22050, hop_length=2048).mean(1)
    if not np.isfinite(ch).all() or np.ptp(ch) < 1e-6:
        return None, None
    best = (-9.0, 0, False)
    for minor, prof in ((False, _TEMPERLEY[0]), (True, _TEMPERLEY[1])):
        for k in range(12):
            r = np.corrcoef(ch, np.roll(prof, k))[0, 1]
            if r > best[0]:
                best = (r, k, minor)
    _, pc, minor = best
    return _NOTES[pc] + ("m" if minor else ""), camelot(pc, minor)


# --------------------------------------------------------------------------- partes

def run_allin1(path: str, model: str) -> tuple[list[tuple[str, float, float]], np.ndarray | None]:
    """Partes de la canción con All-In-One, reutilizando las pistas ya separadas."""
    try:
        import allin1_mlx
        cdir = cache_dir(path, model)
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            r = allin1_mlx.analyze(path, stems_dir=str(cdir), out_dir=None, multiprocess=False,
                                   demix_dir=str(cdir / "allin1_demix"),
                                   spec_dir=str(cdir / "allin1_spec"))
        segs = [(s.label, float(s.start), float(s.end)) for s in r.segments
                if s.label not in ("start", "end")]
        return segs, np.asarray(r.downbeats, dtype=float)
    except Exception:
        _debug_exc()
        return [], None


def find_hooks(stems: dict[str, np.ndarray], bars: np.ndarray, vocal_frac: list[float],
               segments: list[tuple[str, float, float]]) -> list[float]:
    """Inicios de estribillo con voz. Usa las etiquetas «chorus» de All-In-One; si no
    hay, busca el bloque de 8 compases que más se repite y en el que más se canta."""
    hooks = [s for lab, s, e in segments if lab == "chorus"]
    hooks = [h for h in hooks if _vocal_at(h, bars, vocal_frac) > 0.3]
    if hooks:
        return sorted(hooks)
    import librosa
    harm = (stems["other"] + stems["bass"] + 0.5 * stems["vocals"]).mean(0)
    y = librosa.resample(harm, orig_sr=SR, target_sr=11025)
    ch = librosa.feature.chroma_cqt(y=y, sr=11025, hop_length=512)
    fr = np.clip(librosa.time_to_frames(np.clip(bars, 0, None), sr=11025, hop_length=512), 0,
                 ch.shape[1])
    bc = np.stack([ch[:, a:max(b, a + 1)].mean(1) for a, b in zip(fr[:-1], fr[1:])])
    bc /= np.linalg.norm(bc, axis=1, keepdims=True) + 1e-9
    L = 8
    nb = len(bc)
    if nb < 2 * L:
        return []
    W = np.stack([bc[i:i + L].ravel() for i in range(nb - L + 1)])
    W /= np.linalg.norm(W, axis=1, keepdims=True) + 1e-9
    S = W @ W.T
    mixlev = np.array([level_db(sum(stems[s] for s in STEMS), bars[i], bars[i + 1])
                       for i in range(nb)])
    mixn = np.clip((mixlev - np.percentile(mixlev, 95) + 30) / 30, 0, 1)
    best, score = None, -9
    for i in range(1, nb - L + 1, 4):
        far = [S[i, j] for j in range(len(S)) if abs(j - i) >= L]
        rep = max(far) if far else 0
        sc = np.mean(vocal_frac[i:i + L]) + 0.5 * mixn[i:i + L].mean() + 1.2 * rep
        if sc > score:
            best, score = i, sc
    if best is None:
        return []
    # todas las repeticiones de ese bloque
    reps = [j for j in range(len(S)) if S[best, j] > 0.9 and np.mean(vocal_frac[j:j + L]) > 0.3]
    out, last = [], -99
    for j in sorted(reps):
        if j - last >= L:
            out.append(float(max(bars[j], 0)))
            last = j
    return out


def _vocal_at(t: float, bars: np.ndarray, vf: list[float], n: int = 4) -> float:
    i = int(np.argmin(np.abs(bars - t)))
    seg = vf[i:i + n]
    return float(np.mean(seg)) if seg else 0.0


ENV_HOP, ENV_PER = 1024, 10
ENV_STEP = ENV_HOP * ENV_PER / SR      # 0,232 s: duración real de cada ventana de vocal_env


def vocal_levels(vocals: np.ndarray) -> list[float]:
    """Nivel (dB RMS, suelo −90) de la voz en cada ventana de ENV_STEP s, alineado con
    vocal_envelope."""
    hop, per = ENV_HOP, ENV_PER
    v = vocals.mean(0) if vocals.ndim == 2 else vocals
    n = len(v) // (hop * per)
    ms = (v[:n * hop * per].astype(np.float64).reshape(n, hop * per) ** 2).mean(1)
    return [round(float(x), 1) for x in np.maximum(10 * np.log10(ms + 1e-12), -90.0)]


def bar_levels(vocal_db: list[float], bars, duration: float) -> list[float]:
    """Nivel de la voz (dB) en cada compás, sumando la potencia de sus ventanas."""
    db = np.asarray(vocal_db, float)
    pw = 10 ** (db / 10)
    out = []
    for i in range(len(bars) - 1):
        a, b = max(bars[i], 0) / ENV_STEP, min(bars[i + 1], duration) / ENV_STEP
        # solo las ventanas enteras dentro del compás: una a medias con la voz del compás
        # de al lado lo subiría (un compás cantado «contagia» al siguiente)
        i0, i1 = int(np.ceil(a)), int(np.floor(b))
        seg = pw[i0:i1] if i1 > i0 else pw[int(a):max(int(b), int(a) + 1)]
        out.append(float(10 * np.log10(seg.mean() + 1e-12)) if len(seg) else -90.0)
    return out


def vocal_bars(frac: list[float], levels: list[float], drop: float = VOCAL_DB_DROP
               ) -> list[bool]:
    """Compases con voz: suena en más del 15 % del compás y a menos de `drop` dB del
    percentil 90 del nivel de la voz por compás."""
    if not levels:
        return [f > 0.15 for f in frac]
    ref = float(np.percentile(levels, 90))
    return [bool(f > 0.15 and lv > ref - drop) for f, lv in zip(frac, levels)]


def vocal_envelope(vocals: np.ndarray) -> list[float]:
    """Fracción de tiempo con voz en cada ventana de ENV_STEP s (unos 0,23 s)."""
    hop = ENV_HOP
    v = vocals.mean(0)
    nfr = len(v) // hop
    rms = np.sqrt((v[:nfr * hop].reshape(nfr, hop) ** 2).mean(1) + 1e-12)
    db = 20 * np.log10(rms)
    ref = np.percentile(db, 95)
    active = (db > max(ref - 24, -55)).astype(float)
    per = ENV_PER
    n = len(active) // per
    return [round(float(x), 3) for x in active[:n * per].reshape(n, per).mean(1)]


# --------------------------------------------------------------------------- todo junto

def analyze(path: str, audio: np.ndarray, stems: dict[str, np.ndarray], model: str,
            tag_key: str | None = None, progress: Progress | None = None) -> Analysis:
    from . import rekordbox as rb
    progress = progress or (lambda m, p: None)
    dur = audio.shape[1] / SR

    progress("Detectando el tempo…", 0.05)
    bt = run_beat_this(audio)
    beats, bdowns = (bt if bt else (None, None))
    period, t0, hits, lead = fixed_grid(stems, audio, beats, dur)

    progress("Buscando las partes de la canción…", 0.35)
    segments, a1_downs = run_allin1(path, model)

    progress("Buscando el «1» de cada compás…", 0.6)
    probs = downbeat_votes(stems, period, t0, bdowns, a1_downs)
    phase = int(np.argmax(probs))
    # la línea, donde empieza el golpe del bombo (lead antes de la subida de su grave)
    auto = Grid(bpm=60 / period, t0=t0 + phase * period - lead, source="auto")
    vg = variable_grid(stems, audio, beats, period, auto.t0, dur, (bdowns, a1_downs), lead)
    auto, var_beats, variable, trange = _apply_variable(auto, vg)

    rb_grid, rb_dyn = None, False
    try:
        g = rb.find_grid(path, dur)
        if g:
            rb_grid, rb_dyn = Grid(bpm=g.bpm, t0=g.first_downbeat, source="rekordbox"), g.dynamic
    except Exception:
        pass

    progress("Detectando la tonalidad…", 0.8)
    key, cam, from_tags = None, None, False
    if tag_key and parse_key_tag(tag_key):
        (key, cam), from_tags = parse_key_tag(tag_key), True
    else:
        try:
            key, cam = detect_key((stems["other"] + stems["bass"] + 0.5 * stems["vocals"]))
        except Exception:
            pass

    a = Analysis(version=ANALYSIS_VERSION, duration=dur, grid=auto, auto_grid=auto,
                 rb_grid=rb_grid, rb_dynamic=rb_dyn, key=key, camelot=cam,
                 key_from_tags=from_tags, tempo_variable=variable, tempo_range=trange,
                 segments=segments, hooks=[], vocal_env=vocal_envelope(stems["vocals"]),
                 refine_hits=hits, var_beats=var_beats, var_checked=beats is not None,
                 grid_rev=GRID_REV, kick_lead=lead, rb_rev=RB_REV,
                 vocal_db=vocal_levels(stems["vocals"]), vocal_rev=VOCAL_REV)
    a.rebuild_bars()
    a.hooks = find_hooks(stems, np.array(a.bar_times), a.vocal_frac, segments)
    progress("Análisis terminado", 1.0)
    return a


# --------------------------------------------------------------------------- lo que dice el archivo

OCTAVE_TOL = 0.03      # el BPM del archivo tiene que cuadrar (×1, ×2 o ×½) con un 3 %


def octave_factor(measured: float, ref: float, tol: float = OCTAVE_TOL,
                  fold: bool = True) -> float | None:
    """Por cuánto multiplicar el BPM medido para que coincida con el del archivo: 1, 2
    o 0,5. None si no cuadra con ninguno (el nombre puede hablar de otra versión).
    Con fold, doblar o partir solo vale si el tempo que sale queda en [BPM_MIN, BPM_MAX]:
    muchas etiquetas (y rekordbox) cuentan el reguetón a doble tempo («176» en una de 88,
    «190» en una de 95; 2 de 12 originales del USB salían así a doble tempo) y un tema de
    trap a 140 etiquetado «70» sigue a 140."""
    if not measured or not ref:
        return None
    for f in (1.0, 2.0, 0.5):
        if abs(measured * f / ref - 1) <= tol:
            if fold and f != 1.0 and not BPM_MIN - 0.5 <= measured * f <= BPM_MAX + 0.5:
                return None
            return f
    return None


def _scaled(g: Grid, f: float) -> Grid:
    # igual que los botones ÷2 / ×2: mismo «1» de compás, otro tempo
    return replace(g, bpm=g.bpm * f)


def apply_file_hints(a: Analysis, hints) -> Analysis:
    """Usa la tonalidad y el BPM que trae el archivo (ver filehints). Es barato e
    idempotente, así que se aplica cada vez que se carga un análisis, también los ya
    guardados en caché.
    - Tonalidad: la del archivo sustituye a la detectada (la nuestra es aproximada).
    - BPM: la rejilla medida (pegada al bombo) no se toca; solo se corrige si está a
      medio o doble tempo respecto al del archivo. Una rejilla puesta a mano tampoco."""
    if hints is None:
        return a
    if hints.camelot:
        a.key, a.camelot, a.key_from_tags = hints.key, hints.camelot, True
        a.key_source = hints.key_source or "etiqueta"
    for bpm, src in hints.bpms:
        f = octave_factor(a.auto_grid.bpm, bpm)
        if f is None:
            continue
        a.file_bpm, a.file_bpm_source = bpm, src
        if f != 1:
            a.bpm_fix = f
            a.auto_grid = _scaled(a.auto_grid, f)
            if a.tempo_range:
                a.tempo_range = (a.tempo_range[0] * f, a.tempo_range[1] * f)
        if a.grid.source == "auto":
            fg = octave_factor(a.grid.bpm, bpm)
            if fg and fg != 1:
                a.grid = _scaled(a.grid, fg)
                a.rebuild_bars()
        break
    else:
        if hints.bpms:              # lo dice el archivo pero no cuadra: solo se informa
            a.file_bpm, a.file_bpm_source = hints.bpms[0]
    return a


def load_or_analyze(path: str, audio: np.ndarray, stems: dict[str, np.ndarray], model: str,
                    hints=None, progress: Progress | None = None) -> Analysis:
    """`hints`: lo que dice el archivo (filehints.FileHints); si es None se lee aquí."""
    if hints is None:
        from . import filehints
        hints = filehints.from_file(path)
    cfile = cache_dir(path, model) / "analysis.json"
    a = None
    if cfile.exists():
        try:
            a = Analysis.from_json(cfile.read_text())
        except Exception:
            pass
    if a is None:
        a = analyze(path, audio, stems, model, None, progress)
        cfile.parent.mkdir(parents=True, exist_ok=True)
        _write_json(cfile, a)
    elif (not a.var_checked or a.grid_rev < GRID_REV) and audio is not None \
            and stems is not None:
        if progress:
            progress("Ajustando la rejilla al bombo…", 0.5)
        before = a.to_json()
        try:
            if update_grid(a, audio, stems):
                _write_json(cfile, a)
        except Exception:
            _debug_exc()
            a = Analysis.from_json(before)       # como estaba, no a medias
    if a.vocal_rev < VOCAL_REV and stems is not None and refresh_vocal_levels(a, stems):
        try:
            _write_json(cfile, a)
        except OSError:
            pass
    if a.rb_rev < RB_REV and refresh_rb_grid(a, path):
        try:
            _write_json(cfile, a)
        except OSError:
            pass
    return apply_file_hints(a, hints)


def refresh_vocal_levels(a: "Analysis", stems: dict[str, np.ndarray]) -> bool:
    """Añade el nivel de la voz por ventana (vocal_db) a un análisis guardado antes de
    VOCAL_REV, con la voz ya separada. No toca nada más (la rejilla elegida, también
    la puesta a mano, se queda). Devuelve si ha cambiado algo."""
    v = stems.get("vocals") if stems else None
    if v is None:
        return False
    a.vocal_db = vocal_levels(v)
    a.vocal_rev = VOCAL_REV
    a.rebuild_bars()
    return True


def refresh_rb_grid(a: "Analysis", path: str) -> bool:
    """Vuelve a leer la rejilla de rekordbox de un análisis guardado con una revisión
    anterior (se leía con un retardo del MP3 mal calculado, unos 26 ms antes). Si era la
    rejilla elegida, la elegida pasa a ser la nueva. Devuelve si ha cambiado algo."""
    from . import rekordbox as rb
    old = a.rb_grid
    try:
        g = rb.find_grid(path, a.duration)
    except Exception:
        g = None
    new = Grid(bpm=g.bpm, t0=g.first_downbeat, source="rekordbox") if g else None
    a.rb_rev = RB_REV
    if new is None and old is None:
        return True
    a.rb_grid, a.rb_dynamic = new, (g.dynamic if g else False)
    if old is not None and a.grid == old:
        a.grid = new or a.auto_grid
        a.rebuild_bars()
    return True


def _write_json(cfile: Path, a: Analysis) -> None:
    """Escribe el análisis de una vez: primero a un temporal y luego lo cambia por el de
    antes. Si se corta a medias (disco lleno, la app se cierra), queda el anterior entero
    y no un JSON cortado (que obligaría a reanalizar y perdería la rejilla a mano)."""
    import os
    import threading
    tmp = cfile.with_name(f".{cfile.name}.{os.getpid()}.{threading.get_ident()}.tmp")
    cfile.parent.mkdir(parents=True, exist_ok=True)    # clean_cache puede haberla borrado
    try:
        tmp.write_text(a.to_json())
        os.replace(tmp, cfile)
    finally:
        tmp.unlink(missing_ok=True)


def save_grid(path: str, model: str, a: Analysis) -> None:
    """Guarda la rejilla elegida (p. ej. corregida a mano) para la próxima vez."""
    _write_json(cache_dir(path, model) / "analysis.json", a)
