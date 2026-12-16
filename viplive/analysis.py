"""Análisis musical: tempo, rejilla de compases, tonalidad, partes de la canción y
dónde canta la voz.

Combina tres fuentes: una rejilla propia de tempo fijo ajustada a los golpes de la
batería separada (la más precisa en BPM), beat_this (pulsos y «1» del compás con red
neuronal) y All-In-One (partes de la canción: intro, estrofa, estribillo…)."""

from __future__ import annotations

import json
import warnings
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path
from typing import Callable

import numpy as np

from .audio import SR
from .separation import STEMS, cache_dir

ANALYSIS_VERSION = 3
BPM_MIN, BPM_MAX = 76.0, 152.0   # rango al que se pliega el tempo (88 y no 176; 150 y no 75)
Progress = Callable[[str, float], None]


# --------------------------------------------------------------------------- datos

@dataclass
class Grid:
    bpm: float
    t0: float                    # tiempo de un «1» de compás (segundos, puede ser < 0)
    source: str = "auto"         # auto | rekordbox | manual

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
    # lo que dice el archivo (etiquetas o nombre); se recalcula al cargar, no se guarda
    key_source: str = ""         # «etiqueta» | «nombre» | «» (detectada)
    file_bpm: float | None = None
    file_bpm_source: str = ""
    bpm_fix: float = 1.0         # ×2 o ×0,5 aplicado a la rejilla según el archivo

    _DERIVED = ("bar_times", "vocal_frac")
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
        if d.get("tempo_range"):
            d["tempo_range"] = tuple(d["tempo_range"])
        names = {f.name for f in fields(cls)}
        a = cls(**{k: v for k, v in d.items() if k in names})
        a.rebuild_bars()
        return a

    # ---- compases
    def rebuild_bars(self) -> None:
        g = self.grid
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

    def shift_downbeat(self, beats: int) -> "Analysis":
        g = self.grid
        return self.with_grid(Grid(g.bpm, g.t0 + beats * g.beat, "manual"))

    def set_bpm(self, bpm: float) -> "Analysis":
        return self.with_grid(Grid(float(bpm), self.grid.t0, "manual"))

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


def downbeat_votes(stems: dict[str, np.ndarray], period: float, t0: float,
                   bt_downbeats: np.ndarray | None, extra_downbeats: np.ndarray | None
                   ) -> np.ndarray:
    """Probabilidad de cada una de las 4 fases de ser el «1». Combina:
    - heurística propia (bombo/bajo en el pulso, cambios de acorde, entradas de
      instrumentos y primer golpe fuerte),
    - los «1» que detecta beat_this,
    - los «1» que detecta All-In-One."""
    import librosa
    dur = stems["vocals"].shape[1] / SR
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


def tempo_drift(beats: np.ndarray, period: float, t0: float, drums: np.ndarray
                ) -> tuple[bool, tuple[float, float] | None]:
    """¿Cambia el tempo? Mira los pulsos de beat_this donde suena batería y cuánto se
    separan de la rejilla fija."""
    if beats is None or len(beats) < 64:
        return False, None
    act = np.array([level_db(drums, b - 0.05, b + 0.05) for b in beats])
    beats = beats[act > act.max() - 25]
    k = (beats - t0) / period
    near = np.abs(k - np.round(k)) < 0.25
    beats, k = beats[near], np.round(k[near])
    if len(beats) < 64:
        return False, None
    res = beats - (t0 + k * period)
    from scipy.ndimage import median_filter
    sm = median_filter(res, size=32, mode="nearest")
    drift = (np.percentile(sm, 97) - np.percentile(sm, 3)) * 1000
    local = []
    for s in range(0, len(beats) - 64, 16):
        kk, bb = k[s:s + 64], beats[s:s + 64]
        if kk[-1] - kk[0] >= 48:
            local.append(60 / np.polyfit(kk, bb, 1)[0])
    rng = (float(np.percentile(local, 5)), float(np.percentile(local, 95))) if local else None
    return bool(drift > 60), rng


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
    m = re.fullmatch(r"([A-Ga-g])([#b♯♭]?)\s*(m|min|minor|maj|major)?", s)
    if m:
        alias = {"Db": "C#", "D#": "Eb", "Gb": "F#", "G#": "Ab", "A#": "Bb"}
        name = m.group(1).upper() + m.group(2).replace("♯", "#").replace("♭", "b")
        name = alias.get(name, name)
        if name in _NOTES:
            minor = (m.group(3) or "").lower() in ("m", "min", "minor")
            pc = _NOTES.index(name)
            return name + ("m" if minor else ""), camelot(pc, minor)
    return None


def detect_key(audio: np.ndarray) -> tuple[str, str]:
    import librosa
    y = librosa.resample(audio.mean(0), orig_sr=SR, target_sr=22050)
    ch = librosa.feature.chroma_cqt(y=y, sr=22050, hop_length=2048).mean(1)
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
    period, t0, conf = comb_grid(stems)
    bt = run_beat_this(audio)
    beats, bdowns = (bt if bt else (None, None))
    period = snap_bpm(period)

    progress("Buscando las partes de la canción…", 0.35)
    segments, a1_downs = run_allin1(path, model)

    progress("Buscando el «1» de cada compás…", 0.6)
    t0 = fix_half_beat(stems, period, t0, beats)
    t0, hits = refine_to_kicks(stems["drums"], audio, period, t0, dur)
    probs = downbeat_votes(stems, period, t0, bdowns, a1_downs)
    phase = int(np.argmax(probs))
    auto = Grid(bpm=60 / period, t0=t0 + phase * period, source="auto")
    variable, trange = tempo_drift(beats, period, t0, stems["drums"])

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
                 refine_hits=hits)
    a.rebuild_bars()
    a.hooks = find_hooks(stems, np.array(a.bar_times), a.vocal_frac, segments)
    progress("Análisis terminado", 1.0)
    return a


# --------------------------------------------------------------------------- lo que dice el archivo

OCTAVE_TOL = 0.03      # el BPM del archivo tiene que cuadrar (×1, ×2 o ×½) con un 3 %


def octave_factor(measured: float, ref: float, tol: float = OCTAVE_TOL) -> float | None:
    """Por cuánto multiplicar el BPM medido para que coincida con el del archivo: 1, 2
    o 0,5. None si no cuadra con ninguno (el nombre puede hablar de otra versión)."""
    if not measured or not ref:
        return None
    for f in (1.0, 2.0, 0.5):
        if abs(measured * f / ref - 1) <= tol:
            return f
    return None


def _scaled(g: Grid, f: float) -> Grid:
    # igual que los botones ÷2 / ×2: mismo «1» de compás, otro tempo
    return Grid(g.bpm * f, g.t0, g.source)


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
        cfile.write_text(a.to_json())
    return apply_file_hints(a, hints)


def save_grid(path: str, model: str, a: Analysis) -> None:
    """Guarda la rejilla elegida (p. ej. corregida a mano) para la próxima vez."""
    cfile = cache_dir(path, model) / "analysis.json"
    cfile.write_text(a.to_json())
