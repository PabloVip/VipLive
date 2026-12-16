"""Motor de VipLive: separa una canción en pistas y monta la versión «live»
(entra a capela + melodía, luego el tema completo, y termina a capela)."""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
from dataclasses import dataclass, field, asdict
from pathlib import Path
from typing import Callable

import numpy as np

SR = 44100
STEMS = ("vocals", "drums", "bass", "other")
CACHE_DIR = Path.home() / "Library" / "Caches" / "VipLive"

Progress = Callable[[str, float], None]  # (mensaje, 0..1)


# --------------------------------------------------------------------------- audio I/O

def decode(path: str | os.PathLike) -> np.ndarray:
    """Decodifica cualquier formato que entienda ffmpeg a float32 (2, N) a 44.1 kHz."""
    cmd = ["ffmpeg", "-v", "error", "-i", str(path), "-vn", "-f", "f32le",
           "-acodec", "pcm_f32le", "-ac", "2", "-ar", str(SR), "-"]
    raw = subprocess.run(cmd, check=True, capture_output=True).stdout
    audio = np.frombuffer(raw, dtype=np.float32).reshape(-1, 2).T
    if audio.shape[1] == 0:
        raise ValueError("El archivo no tiene audio")
    return np.ascontiguousarray(audio)


def encode(audio: np.ndarray, out_path: str | os.PathLike, source: str | None = None,
           title_suffix: str = "", bpm: float | None = None) -> None:
    """Escribe el audio (2, N) con ffmpeg. El formato sale de la extensión."""
    out_path = str(out_path)
    ext = Path(out_path).suffix.lower()
    codec = {".mp3": ["-c:a", "libmp3lame", "-b:a", "320k"],
             ".wav": ["-c:a", "pcm_s24le"],
             ".aiff": ["-c:a", "pcm_s24be"], ".aif": ["-c:a", "pcm_s24be"],
             ".flac": ["-c:a", "flac"]}.get(ext)
    if codec is None:
        raise ValueError(f"Formato no soportado: {ext}")
    cmd = ["ffmpeg", "-v", "error", "-y", "-f", "f32le", "-ar", str(SR), "-ac", "2", "-i", "-"]
    meta: list[str] = []
    if source:
        cmd += ["-i", str(source)]
        meta += ["-map", "0:a", "-map_metadata", "1"]
        title = _probe_title(source) or Path(source).stem
        meta += ["-metadata", f"title={title}{title_suffix}"]
    if bpm:
        meta += ["-metadata", f"TBPM={round(bpm)}"]
    if ext == ".mp3":
        meta += ["-id3v2_version", "3"]
    cmd += meta + codec + [out_path]
    data = np.ascontiguousarray(audio.T, dtype=np.float32).tobytes()
    subprocess.run(cmd, input=data, check=True, capture_output=True)


def _probe_title(path: str) -> str | None:
    try:
        out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format_tags=title",
                              "-of", "json", str(path)], capture_output=True, check=True).stdout
        tags = json.loads(out).get("format", {}).get("tags", {})
        return next((v for k, v in tags.items() if k.lower() == "title"), None)
    except Exception:
        return None


# --------------------------------------------------------------------------- separación

def _file_key(path: str, model: str) -> str:
    h = hashlib.sha1()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    h.update(model.encode())
    return h.hexdigest()[:20]


def _device() -> str:
    import torch
    if torch.backends.mps.is_available():
        return "mps"
    if torch.cuda.is_available():
        return "cuda"
    return "cpu"


def separate(path: str, audio: np.ndarray, model_name: str = "htdemucs",
             progress: Progress | None = None) -> dict[str, np.ndarray]:
    """Separa en voz / batería / bajo / melodía con Demucs. Usa caché en disco."""
    import soundfile as sf

    progress = progress or (lambda m, p: None)
    key = _file_key(path, model_name)
    cdir = CACHE_DIR / key
    if all((cdir / f"{s}.flac").exists() for s in STEMS):
        progress("Pistas en caché", 1.0)
        stems = {}
        for s in STEMS:
            data, _ = sf.read(cdir / f"{s}.flac", dtype="float32", always_2d=True)
            stems[s] = np.ascontiguousarray(data.T)
        return stems

    os.environ.setdefault("PYTORCH_ENABLE_MPS_FALLBACK", "1")
    import torch
    from demucs.pretrained import get_model
    from demucs import apply as dapply

    progress("Cargando modelo de separación…", 0.0)
    model = get_model(model_name)
    model.eval()

    wav = torch.from_numpy(audio)
    ref = wav.mean(0)
    mean, std = ref.mean(), ref.std() + 1e-8
    wav = (wav - mean) / std

    # Demucs informa del avance con tqdm: lo interceptamos para la barra de progreso.
    class _Tqdm:
        def __init__(self, iterable, **kw):
            self.items = list(iterable)

        def __iter__(self):
            n = len(self.items)
            for i, it in enumerate(self.items):
                progress("Separando voz e instrumentos…", i / max(n, 1))
                yield it

    real_tqdm = dapply.tqdm
    dapply.tqdm = type("M", (), {"tqdm": _Tqdm})
    try:
        out = None
        for dev in dict.fromkeys([_device(), "cpu"]):
            try:
                with torch.no_grad():
                    out = dapply.apply_model(model, wav[None], device=dev, shifts=1, split=True,
                                             overlap=0.25, progress=True)[0]
                break
            except Exception:
                if dev == "cpu":
                    raise
                progress("Reintentando en CPU…", 0.0)
    finally:
        dapply.tqdm = real_tqdm

    out = out * std + mean
    stems = {name: np.ascontiguousarray(out[i].cpu().numpy(), dtype=np.float32)
             for i, name in enumerate(model.sources)}

    cdir.mkdir(parents=True, exist_ok=True)
    for s in STEMS:
        sf.write(cdir / f"{s}.flac", stems[s].T, SR, subtype="PCM_24")
    progress("Separación terminada", 1.0)
    return stems


# --------------------------------------------------------------------------- análisis

@dataclass
class Analysis:
    duration: float
    bpm: float
    beat_period: float          # segundos por pulso
    grid_t0: float              # tiempo de un pulso de referencia
    downbeat_phase: int         # qué pulso (0..3) es el 1 del compás
    vocal_frac: list[float]     # fracción de cada compás con voz
    first_vocal_bar: int
    last_vocal_bar: int
    bar_offset: int = 0         # índice del primer compás (puede empezar antes de t=0)
    bar_times: list[float] = field(default_factory=list)

    def to_json(self) -> str:
        return json.dumps(asdict(self))

    @classmethod
    def from_json(cls, s: str) -> "Analysis":
        return cls(**json.loads(s))


BPM_MIN, BPM_MAX = 75.0, 150.0   # rango al que se pliega el tempo (81 en vez de 162, etc.)


def _comb_scores(env: np.ndarray, hop: float, periods: np.ndarray, n_phase: int = 48):
    """Para cada periodo, el mejor encaje de una rejilla fija sobre la envolvente de golpes.
    Devuelve (puntuación, fase en segundos) por periodo."""
    n = len(env)
    dur = n * hop
    scores = np.empty(len(periods))
    phases = np.empty(len(periods))
    for i, p in enumerate(periods):
        ph = np.linspace(0, p, n_phase, endpoint=False)
        k = np.arange(int(dur / p))
        pos = (ph[:, None] + k[None, :] * p) / hop
        idx = np.clip(pos.astype(int), 0, n - 1)
        vals = env[idx].mean(1)
        j = int(np.argmax(vals))
        scores[i], phases[i] = vals[j], ph[j]
    return scores, phases


def beat_grid(stems: dict[str, np.ndarray]) -> tuple[float, float, float]:
    """Ajusta una rejilla de tempo fijo a los golpes de batería y bajo.
    Devuelve (segundos por pulso, tiempo de un pulso, confianza 0..1)."""
    from scipy.ndimage import gaussian_filter1d
    drums, hop = _onset_env(stems["drums"].mean(0), None)
    bass, _ = _onset_env(stems["bass"].mean(0), 300)
    env = drums / (drums.std() + 1e-9) + 0.5 * bass / (bass.std() + 1e-9)
    if env.std() < 1e-6:  # sin batería: usa toda la mezcla
        env, hop = _onset_env(sum(stems[s] for s in STEMS).mean(0), None)
    env = gaussian_filter1d(env - env.mean(), 1.5)

    # 1) búsqueda gruesa del tempo, 2) fina alrededor del mejor.
    bpms = np.arange(BPM_MIN / 2, BPM_MAX * 2, 0.5)
    sc, _ = _comb_scores(env, hop, 60 / bpms, n_phase=24)
    # pliega al rango [BPM_MIN, BPM_MAX) sumando la evidencia de múltiplos y mitades
    folded = {}
    for b, s in zip(bpms, sc):
        f = b
        while f < BPM_MIN:
            f *= 2
        while f >= BPM_MAX:
            f /= 2
        key = round(f * 2) / 2
        folded[key] = folded.get(key, 0) + max(s, 0)
    best = max(folded, key=folded.get)
    fine = np.arange(best - 1.0, best + 1.0, 0.02)
    sc2, ph2 = _comb_scores(env, hop, 60 / fine, n_phase=96)
    j = int(np.argmax(sc2))
    period, t0 = 60 / fine[j], float(ph2[j])
    conf = float(np.clip(sc2[j] / (np.abs(env).mean() * 4 + 1e-9), 0, 1))
    return float(period), t0, conf


def _onset_env(x: np.ndarray, lowpass_hz: float | None) -> tuple[np.ndarray, float]:
    import librosa
    y = librosa.resample(x, orig_sr=SR, target_sr=11025)
    S = np.abs(librosa.stft(y, n_fft=1024, hop_length=128))
    if lowpass_hz:
        freqs = librosa.fft_frequencies(sr=11025, n_fft=1024)
        S = S[freqs <= lowpass_hz]
    env = np.maximum(0, np.diff(np.log1p(S * 10), axis=1)).sum(0)
    return np.concatenate([[0], env]), 128 / 11025


def downbeat_scores(stems: dict[str, np.ndarray], period: float, t0: float) -> np.ndarray:
    """Puntuación de cada una de las 4 fases posibles para ser el «1» del compás.
    Combina bombo/bajo en el pulso con cambios de acorde (croma) al empezar el pulso."""
    import librosa
    dur = stems["vocals"].shape[1] / SR
    beat_idx = np.arange(int(np.ceil(-t0 / period)), int((dur - t0) / period))
    beat_t = t0 + beat_idx * period

    def z(x):
        return (x - x.mean()) / (x.std() + 1e-9)

    kick, hop = _onset_env(stems["drums"].mean(0), 150)
    bass, _ = _onset_env(stems["bass"].mean(0), 300)
    fr = np.clip(np.round(beat_t / hop).astype(int), 0, len(kick) - 1)
    pick = lambda e: np.array([e[max(0, f - 2):f + 3].max() for f in fr])
    hit = z(pick(kick)) + z(pick(bass))

    harm = (stems["other"] + stems["bass"]).mean(0)
    y = librosa.resample(harm, orig_sr=SR, target_sr=11025)
    chroma = librosa.feature.chroma_cqt(y=y, sr=11025, hop_length=512)
    cfr = librosa.time_to_frames(np.append(beat_t, beat_t[-1] + period), sr=11025, hop_length=512)
    cfr = np.clip(cfr, 0, chroma.shape[1])
    cb = np.stack([chroma[:, a:max(b, a + 1)].mean(1) for a, b in zip(cfr[:-1], cfr[1:])], 1)
    cb = cb / (np.linalg.norm(cb, axis=0, keepdims=True) + 1e-9)
    nov = np.concatenate([[0], 1 - (cb[:, 1:] * cb[:, :-1]).sum(0)])
    total = hit + 1.5 * z(nov)
    scores = np.array([total[(beat_idx % 4) == ph].mean() for ph in range(4)])

    # Entradas y salidas de instrumentos: casi siempre en el «1».
    steps = np.zeros(4)
    for s in ("drums", "bass", "other"):
        e = np.array([_level_db(stems[s], t, t + period) for t in beat_t])
        d = np.array([e[i:i + 4].mean() - e[i - 4:i].mean() if 4 <= i <= len(e) - 4 else 0
                      for i in range(len(e))])
        for i in range(1, len(d) - 1):
            if abs(d[i]) > 9 and abs(d[i]) >= abs(d[i - 1]) and abs(d[i]) >= abs(d[i + 1]):
                steps[beat_idx[i] % 4] += 1
    if steps.sum():
        scores += 3 * (steps / steps.sum() - 0.25) * min(steps.sum(), 8) / 8 * 4

    # El primer golpe fuerte del tema suele ser un «1».
    mixlev = np.array([_level_db(sum(stems[s] for s in STEMS), t, t + period) for t in beat_t])
    loud = np.flatnonzero(mixlev > mixlev.max() - 30)
    if len(loud):
        scores[beat_idx[loud[0]] % 4] += 0.5
    return scores


def _level_db(x: np.ndarray, t0: float, t1: float) -> float:
    a, b = max(int(t0 * SR), 0), min(int(t1 * SR), x.shape[-1])
    if b <= a:
        return -60.0
    return max(20 * np.log10(np.sqrt((x[..., a:b] ** 2).mean()) + 1e-9), -60.0)


def analyze(stems: dict[str, np.ndarray], progress: Progress | None = None) -> Analysis:
    progress = progress or (lambda m, p: None)
    progress("Detectando BPM y compases…", 0.1)
    n = stems["vocals"].shape[1]
    dur = n / SR
    period, t0, _ = beat_grid(stems)

    progress("Buscando el primer tiempo del compás…", 0.4)
    phase = int(np.argmax(downbeat_scores(stems, period, t0)))

    a = Analysis(duration=dur, bpm=60 / period, beat_period=period, grid_t0=t0,
                 downbeat_phase=phase, vocal_frac=[], first_vocal_bar=0, last_vocal_bar=0)
    _compute_bars(a, stems["vocals"])
    progress("Análisis terminado", 1.0)
    return a


def _compute_bars(a: Analysis, vocals: np.ndarray) -> None:
    """Rellena bar_times y la actividad vocal por compás según la fase actual."""
    bar_len = 4 * a.beat_period
    # primer «1» en o antes de t=0
    k = a.downbeat_phase + 4 * np.floor((-a.grid_t0 / a.beat_period - a.downbeat_phase) / 4)
    first = a.grid_t0 + k * a.beat_period
    bars = np.arange(first, a.duration + bar_len, bar_len)
    a.bar_times = [float(t) for t in bars]

    # Actividad vocal: RMS en ventanas de ~23 ms, umbral relativo al nivel de la voz.
    hop = 1024
    v = vocals.mean(0)
    nfr = len(v) // hop
    rms = np.sqrt((v[:nfr * hop].reshape(nfr, hop) ** 2).mean(1) + 1e-12)
    db = 20 * np.log10(rms)
    ref = np.percentile(db, 95)
    active = db > max(ref - 24, -55)
    frac = []
    for i in range(len(bars) - 1):
        f0 = int(max(bars[i], 0) * SR / hop)
        f1 = int(min(bars[i + 1], a.duration) * SR / hop)
        frac.append(float(active[f0:f1].mean()) if f1 > f0 else 0.0)
    a.vocal_frac = frac
    has = [i for i, f in enumerate(frac) if f > 0.15]
    a.first_vocal_bar = has[0] if has else 0
    a.last_vocal_bar = has[-1] if has else len(frac) - 1


def shift_downbeat(a: Analysis, vocals: np.ndarray, beats: int) -> Analysis:
    """Corrige a mano dónde cae el «1» del compás."""
    b = Analysis.from_json(a.to_json())
    b.downbeat_phase = (a.downbeat_phase + beats) % 4
    _compute_bars(b, vocals)
    return b


def set_bpm(a: Analysis, vocals: np.ndarray, bpm: float) -> Analysis:
    """Cambia el BPM a mano (p. ej. ×2 o ÷2) manteniendo un pulso de referencia."""
    b = Analysis.from_json(a.to_json())
    b.bpm = float(bpm)
    b.beat_period = 60.0 / b.bpm
    b.grid_t0 = a.grid_t0 % b.beat_period
    _compute_bars(b, vocals)
    return b


def load_or_analyze(path: str, stems: dict[str, np.ndarray], model_name: str,
                    progress: Progress | None = None) -> Analysis:
    cfile = CACHE_DIR / _file_key(path, model_name) / "analysis.json"
    if cfile.exists():
        try:
            return Analysis.from_json(cfile.read_text())
        except Exception:
            pass
    a = analyze(stems, progress)
    cfile.parent.mkdir(parents=True, exist_ok=True)
    cfile.write_text(a.to_json())
    return a


# --------------------------------------------------------------------------- montaje
#
# Estructura de un «live mashup» (sacada de los ejemplos de referencia):
#   1. Intro melódica      solo la melodía, sin voz ni batería
#   2. Voz + melodía       entra la voz a capela sobre la melodía (el bajo, opcional,
#                          en la segunda mitad)
#   3. Tema completo       entra todo en el «1» de un compás
#   4. Final a capela      solo la voz, y se acaba

INTRO, ACAPELLA, FULL, OUTRO, TAIL = "intro", "acapella", "full", "outro", "tail"
SECTION_NAMES = {INTRO: "Intro melódica", ACAPELLA: "Voz + melodía", FULL: "Tema completo",
                 OUTRO: "Final a capela", TAIL: "Cola"}


@dataclass
class LiveParams:
    start_bar: int              # compás donde entra la voz (0 = primero)
    end_bar: int                # compás (exclusivo) donde acaba la voz
    intro_bars: int = 8         # intro solo melodía
    acapella_bars: int = 8      # voz + melodía antes de que entre todo
    bass_second_half: bool = True
    outro_bars: int = 8         # final solo voz
    outro_melody: bool = False
    tail_beats: int = 2         # cola de la voz con fundido tras el último compás


@dataclass
class Section:
    kind: str
    src_start: float            # segundos en el original
    src_end: float
    stems: tuple[str, ...]
    out_start: float = 0.0      # segundos en la versión final
    note: str = ""

    @property
    def length(self) -> float:
        return self.src_end - self.src_start


def make_sections(stems: dict[str, np.ndarray], a: Analysis, p: LiveParams) -> list[Section]:
    bars = a.bar_times
    nb = len(bars) - 1
    T = lambda b: float(np.clip(bars[int(np.clip(b, 0, nb))], 0, a.duration))
    sb = int(np.clip(p.start_bar, 0, nb - 1))
    eb = int(np.clip(p.end_bar, sb + 1, nb))
    drop = min(sb + max(p.acapella_bars, 0), eb)
    outro = max(eb - max(p.outro_bars, 0), drop)
    secs: list[Section] = []

    # 1. Intro melódica: la intro original si tiene melodía; si no, la melodía de la
    #    primera parte cantada en bucle (son los mismos acordes que vienen después).
    m = max(p.intro_bars, 0)
    if m:
        own = sb >= m and _level_db(stems["other"], T(sb - m), T(sb)) > \
            _level_db(stems["other"], T(sb), T(min(sb + m, eb))) - 12
        if own:
            secs.append(Section(INTRO, T(sb - m), T(sb), ("other",), note="intro original"))
        else:
            loop = max(1, min(m, drop - sb if drop > sb else m, 8))
            b = 0
            while b < m:
                n = min(loop, m - b)
                secs.append(Section(INTRO, T(sb), T(sb + n), ("other",), note="melodía en bucle"))
                b += n

    # 2. Voz + melodía (con el bajo en la segunda mitad si se pide).
    if drop > sb:
        half = sb + (drop - sb) // 2 if p.bass_second_half and drop - sb >= 2 else drop
        if half > sb:
            secs.append(Section(ACAPELLA, T(sb), T(half), ("vocals", "other")))
        if drop > half:
            secs.append(Section(ACAPELLA, T(half), T(drop), ("vocals", "other", "bass"),
                                note="entra el bajo"))

    # 3. Tema completo.
    if outro > drop:
        secs.append(Section(FULL, T(drop), T(outro), STEMS))

    # 4. Final a capela + cola.
    if eb > outro:
        secs.append(Section(OUTRO, T(outro), T(eb),
                            ("vocals", "other") if p.outro_melody else ("vocals",)))
    tail_end = min(T(eb) + p.tail_beats * a.beat_period, a.duration)
    if tail_end > T(eb):
        secs.append(Section(TAIL, T(eb), tail_end, ("vocals",)))

    t = 0.0
    for s in secs:
        s.out_start = t
        t += s.length
    return secs


def render(stems: dict[str, np.ndarray], a: Analysis, p: LiveParams
           ) -> tuple[np.ndarray, list[Section]]:
    secs = make_sections(stems, a, p)
    n_src = stems["vocals"].shape[1]
    total = int(round(sum(s.length for s in secs) * SR)) + 2
    out = np.zeros((2, total), dtype=np.float32)
    xf = int(0.012 * SR)  # 12 ms de fundido cruzado en cada empalme: sin clics
    h = xf // 2
    pos = 0
    for i, s in enumerate(secs):
        a0 = int(round(s.src_start * SR))
        n = int(round(s.src_end * SR)) - a0
        lo, hi = max(a0 - h, 0), min(a0 + n + h, n_src)
        seg = sum(stems[k][:, lo:hi] for k in s.stems).astype(np.float32)
        L = seg.shape[1]
        if i > 0:
            f = min(xf, L)
            seg[:, :f] *= np.linspace(0, 1, f, dtype=np.float32)
        if i < len(secs) - 1:
            f = min(xf, L)
            seg[:, L - f:] *= np.linspace(1, 0, f, dtype=np.float32)
        o0 = pos - (a0 - lo)
        a_, b_ = max(o0, 0), min(o0 + L, total)
        out[:, a_:b_] += seg[:, a_ - o0:b_ - o0]
        pos += n
    out = out[:, :pos]

    fi = min(int(0.01 * SR), out.shape[1])
    out[:, :fi] *= np.linspace(0, 1, fi, dtype=np.float32)
    if secs and secs[-1].kind == TAIL:
        tl = min(int(round(secs[-1].length * SR)), out.shape[1])
        out[:, -tl:] *= np.linspace(1, 0, tl, dtype=np.float32) ** 2

    peak = float(np.abs(out).max()) if out.size else 0.0
    if peak > 0.99:
        out *= 0.99 / peak
    return out, secs


def default_params(a: Analysis, stems: dict[str, np.ndarray] | None = None) -> LiveParams:
    p = LiveParams(start_bar=a.first_vocal_bar, end_bar=a.last_vocal_bar + 1)
    if stems is not None:
        # Si en el original la batería entra poco después de la voz, que el tema
        # completo entre justo ahí.
        bars = a.bar_times
        lev = [_level_db(stems["drums"], bars[i], bars[i + 1]) for i in range(len(bars) - 1)]
        ref = float(np.percentile(lev, 90))
        sb = p.start_bar
        on = next((i for i in range(sb, min(sb + 17, len(lev)))
                   if lev[i] > ref - 15 and (i + 1 >= len(lev) or lev[i + 1] > ref - 15)), None)
        if on is not None and 4 <= on - sb <= 16:
            p.acapella_bars = on - sb
    return p
