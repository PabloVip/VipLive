"""Montaje de la versión «live mashup».

Estructura (sacada de los live mashups de referencia):
  1. Intro melódica     solo la melodía (la intro original o la de la estrofa en bucle)
  2. Voz + melodía      la voz a capela sobre la melodía; el bajo, opcional, en la 2.ª mitad
  3. Tema completo      entra todo en el «1» (con la mezcla original, sin artefactos)
  4. Final a capela     solo la voz, y se acaba con eco, reverb o fundido

Todas las partes empiezan y acaban en una línea de compás, así que la versión final
tiene una rejilla limpia: el compás 1 empieza en 0:00."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field, replace

import numpy as np

from . import fx
from .analysis import Analysis, level_db
from .audio import SR, lufs, normalize_lufs, true_peak_limit
from .separation import STEMS

INTRO, ACAPELLA, FULL, OUTRO, TAIL = "intro", "acapella", "full", "outro", "tail"
BEAT_INTRO, BEAT_OUTRO = "beat_intro", "beat_outro"          # de la versión extended
SECTION_NAMES = {INTRO: "Intro melódica", ACAPELLA: "Voz + melodía", FULL: "Tema completo",
                 OUTRO: "Final a capela", TAIL: "Cola", BEAT_INTRO: "Intro con ritmo",
                 BEAT_OUTRO: "Final instrumental"}
INSTRUMENTAL = ("drums", "bass", "other")

BUILDS = {"none": "Nada", "roll": "Redoble de caja", "riser": "Subida (ruido)",
          "filter": "Filtro que quita los graves", "stutter": "Repetición de la voz"}
ENDINGS = {"echo": "Eco que se apaga", "reverb": "Reverb", "stop": "Frenazo (como un vinilo)",
           "fade": "Fundido corto"}
VOCAL_START = {"voice": "Donde empieza a cantar", "hook": "En el estribillo"}
OUTRO_SOURCE = {"last": "Los últimos compases cantados", "hook": "El último estribillo"}
# En 10 de los 12 live mashups de referencia la intro lleva batería (desde el principio o
# desde la mitad): así el DJ puede cuadrar la mezcla. Se saca del arranque del tema.
INTRO_DRUMS = {"none": "No", "half": "2.ª mitad", "all": "Toda"}


@dataclass
class LiveParams:
    kind: str = "live"             # "live" (live mashup) o "extended" (intro y final con ritmo)
    start_bar: int = 0             # compás donde entra la voz (si vocal_start == "voice")
    end_bar: int = 0               # compás (exclusivo) donde acaba la voz
    vocal_start: str = "voice"
    intro_bars: int = 8
    intro_filter: bool = False     # la intro melódica entra filtrada y se abre
    intro_drums: str = "none"      # batería en la intro (INTRO_DRUMS)
    drums_out: int = 0             # compases que esa batería sigue bajo la voz, cerrándose
                                   # con un paso bajo (0 = se corta justo al entrar la voz)
    acapella_bars: int = 8
    bass_second_half: bool = True
    build: str = "none"            # preparación antes de que entre el tema (BUILDS)
    build_bars: int = 2            # compases que dura la preparación
    impact: bool = False           # golpe en el «1» donde entra el tema
    gap: bool = False              # silencio en el último pulso antes de entrar
    fx_level: float = 0.7          # volumen de los efectos generados (0..1)
    outro_bars: int = 8
    outro_source: str = "last"
    outro_melody: bool = False
    ending: str = "echo"
    clean_vocals: bool = True
    vocal_space: float = 0.0       # reverb y eco en el final a capela (0..1)
    balance: bool = True           # subir las partes sin batería al nivel de un live mashup
    lufs: float | None = None      # normalizar volumen (None = no)


PRESETS: dict[str, dict] = {
    # Hype Intro (5 de referencia: Ivanmi, Dirty Sou, Merino, Urban, DannySapy): la intro
    # suena entera (sin filtro) con batería y, al entrar la voz, la batería sigue y se
    # apaga cerrando un paso bajo en ~2 compases (los agudos se van en 1, el bombo el último).
    "Hype (con efectos)": dict(
        vocal_start="voice", intro_bars=8, intro_filter=False, intro_drums="all", drums_out=2,
        acapella_bars=8,
        bass_second_half=True, build="roll", build_bars=2, impact=True, outro_bars=8, outro_source="last",
        outro_melody=False, ending="echo", vocal_space=0.35),
    "Live Mashup (como tus ejemplos)": dict(
        vocal_start="voice", intro_bars=8, intro_filter=False, intro_drums="half", acapella_bars=8,
        bass_second_half=True, build="none", outro_bars=8, outro_source="last",
        outro_melody=False, ending="echo", vocal_space=0.0),
    "Live Mashup desde el estribillo": dict(
        vocal_start="hook", intro_bars=8, intro_filter=False, intro_drums="half", acapella_bars=8,
        bass_second_half=True, build="riser", build_bars=2, impact=True, outro_bars=8, outro_source="hook",
        outro_melody=False, ending="echo", vocal_space=0.2),
    # Extended (13 de referencia): 8 compases de intro (1 de batería sola y el resto con el
    # instrumental del tema), la canción desde que empieza a cantar y 8 de final instrumental.
    "Extended": dict(
        kind="extended", vocal_start="voice", intro_bars=8, intro_filter=False,
        intro_drums="none", acapella_bars=0, build="none", impact=False, gap=False,
        outro_bars=8, ending="fade", vocal_space=0.0),
    "Solo final a capela": dict(
        vocal_start="voice", intro_bars=0, acapella_bars=0, build="none", outro_bars=8,
        outro_source="last", outro_melody=False, ending="echo", vocal_space=0.0),
    "Solo entrada a capela": dict(
        vocal_start="voice", intro_bars=8, intro_drums="half", acapella_bars=8, bass_second_half=True,
        build="none", outro_bars=0, ending="fade", vocal_space=0.0),
}


@dataclass
class Section:
    kind: str
    b0: int                        # compases del original [b0, b1)
    b1: int
    stems: tuple[str, ...]         # o ("mix",) para la mezcla original
    note: str = ""
    filt: str | None = None        # "lp_open"
    src_start: float = 0.0
    src_end: float = 0.0
    out_start: float = 0.0

    @property
    def length(self) -> float:
        return self.src_end - self.src_start


@dataclass
class Track:
    """Una canción cargada: audio original, pistas y análisis."""
    path: str
    mix: np.ndarray
    stems: dict[str, np.ndarray]
    analysis: Analysis
    title: str = ""
    artist: str = ""
    _clean: np.ndarray | None = field(default=None, repr=False)
    _loud: dict = field(default_factory=dict, repr=False)

    def clean_vocals(self) -> np.ndarray:
        if self._clean is None:
            self._clean = fx.clean_vocal(self.stems["vocals"])
        return self._clean


@dataclass
class Result:
    audio: np.ndarray
    sections: list[Section]
    cues: list[tuple[str, str, float]]     # (tipo, nombre, segundos en la versión)
    bar_len: float
    warnings: list[str]


# --------------------------------------------------------------------------- estructura

def default_params(t: Track, preset: str | None = None) -> LiveParams:
    a = t.analysis
    p = LiveParams(start_bar=a.first_vocal_bar, end_bar=a.last_vocal_bar + 1)
    if preset:
        p = replace(p, **PRESETS[preset])
    if p.kind == "extended":
        return p
    # Si en el original la batería entra poco después de la voz, el tema completo
    # entra justo ahí.
    if p.acapella_bars:
        bars = a.bar_times
        lev = [level_db(t.stems["drums"], bars[i], bars[i + 1]) for i in range(len(bars) - 1)]
        ref = float(np.percentile(lev, 90))
        sb = _vocal_start_bar(a, p)

        def entry(margin: float, span: int) -> int | None:
            return next((i for i in range(sb, min(sb + span + 1, len(lev)))
                         if lev[i] > ref - margin and (i + 1 >= len(lev) or lev[i + 1] > ref - margin)),
                        None)
        # primero donde entra la batería de verdad (casi a su nivel normal); si no, donde
        # empieza a sonar algo de batería. Un compás de redoble suelto no cuenta.
        on = entry(6, 20)
        if on is None or not 4 <= on - sb <= 20:
            on = entry(15, 16)
        if on is not None and 4 <= on - sb <= 20 and p.vocal_start == "voice":
            p.acapella_bars = on - sb
    return p


def _vocal_start_bar(a: Analysis, p: LiveParams) -> int:
    if p.vocal_start == "hook":
        hb = [h for h in a.hook_bars() if h < p.end_bar - 4]
        if hb:
            return hb[0]
    return p.start_bar


def beat_bar(t: Track, sb: int, eb: int) -> int:
    """Primer compás desde sb con la batería a su nivel normal (dos seguidos): de ahí sale
    el ritmo para la intro de la versión extended."""
    a = t.analysis
    bars = a.bar_times
    lev = [level_db(t.stems["drums"], bars[i], bars[i + 1]) for i in range(len(bars) - 1)]
    ref = float(np.percentile(lev, 90))
    for i in range(sb, max(sb, eb - 1)):
        if lev[i] > ref - 6 and lev[i + 1] > ref - 6:
            return i
    hb = [h for h in a.hook_bars() if sb <= h < eb]
    return hb[0] if hb else sb


def _timeline(secs: list[Section], a: Analysis) -> list[Section]:
    tt = 0.0
    for s in secs:
        s.src_start, s.src_end = a.bar_times[s.b0], a.bar_times[s.b1]
        s.out_start = tt
        tt += s.length
    return secs


def make_extended(t: Track, p: LiveParams) -> tuple[list[Section], list[str]]:
    """Versión extended: intro con el ritmo del tema, la canción y final instrumental."""
    a = t.analysis
    nb = len(a.bar_times) - 1
    warn = []
    eb = int(np.clip(p.end_bar, 1, nb))
    sb = int(np.clip(p.start_bar, 0, eb - 1))
    m, n_out = max(p.intro_bars, 0), max(p.outro_bars, 0)
    secs: list[Section] = []
    song_start = sb if m else 0
    bars = a.bar_times
    lev = [level_db(t.stems["drums"], bars[i], bars[i + 1]) for i in range(nb)]
    ref = float(np.percentile(lev, 90))
    # Si el original ya tiene esos compases con ritmo antes de la voz (p. ej. ya es una
    # versión extended), se deja su intro tal cual: suena más natural que un bucle.
    if m and sb >= m and all(lev[i] > ref - 8 for i in range(sb - m, sb)):
        secs.append(Section(BEAT_INTRO, sb - m, sb, ("mix",), note="intro original"))
    elif m:
        bb = beat_bar(t, sb, eb)
        loop = max(1, min(4, nb - bb))
        # 1.er compás: la batería sola; después, el instrumental del tema en bucle
        secs.append(Section(BEAT_INTRO, bb, bb + 1, ("drums",), note="batería sola"))
        done, k = 1, 1
        while done < m:
            b0 = bb + (k % loop)
            n = min(loop - (k % loop), m - done)
            secs.append(Section(BEAT_INTRO, b0, b0 + n, INSTRUMENTAL, note="ritmo del tema"))
            done += n
            k += n
    song_end = eb if n_out else nb
    secs.append(Section(FULL, song_start, song_end, ("mix",)))
    if n_out:
        # si el original sigue con batería tras la voz, se usa tal cual (sin la voz);
        # si no, el instrumental de los últimos compases en bucle
        follow = 0
        while follow < n_out and eb + follow < nb and lev[eb + follow] > ref - 10:
            follow += 1
        if follow:
            secs.append(Section(BEAT_OUTRO, eb, eb + follow, INSTRUMENTAL, note="sigue el tema"))
        loop = max(1, min(4, eb - song_start))
        done = follow
        while done < n_out:
            n = min(loop, n_out - done)
            secs.append(Section(BEAT_OUTRO, eb - loop, eb - loop + n, INSTRUMENTAL,
                                note="ritmo en bucle"))
            done += n
    if not a.has_vocals:
        warn.append("No encuentro voz en esta canción: el extended empieza en el compás 1.")
    return _timeline(secs, a), warn


def make_sections(t: Track, p: LiveParams) -> tuple[list[Section], list[str]]:
    if p.kind == "extended":
        return make_extended(t, p)
    a = t.analysis
    nb = len(a.bar_times) - 1
    warn = []
    if not a.has_vocals and (p.acapella_bars or p.outro_bars):
        warn.append("No encuentro voz en esta canción: las partes a capela pueden quedar "
                    "vacías. Prueba con un estilo sin a capela o con otra versión.")
    eb = int(np.clip(p.end_bar, 1, nb))
    sb = int(np.clip(_vocal_start_bar(a, p), 0, eb - 1))
    if p.vocal_start == "hook" and not [h for h in a.hook_bars() if h < p.end_bar - 4]:
        warn.append("No encontré el estribillo: empiezo donde entra la voz.")
    if p.outro_bars == 0:
        eb = nb                     # sin final a capela: el tema llega a su final natural
    drop = min(sb + max(p.acapella_bars, 0), eb)

    # Final: últimos compases cantados o el último estribillo.
    out_b = max(eb - max(p.outro_bars, 0), drop)
    if p.outro_source == "hook" and p.outro_bars:
        hb = [h for h in a.hook_bars() if drop < h <= eb - 2]
        if hb:
            out_b = hb[-1]
            eb = min(out_b + p.outro_bars, nb)
        else:
            warn.append("No encontré un estribillo después de la entrada: el final a capela "
                        "usa los últimos compases cantados.")
    secs: list[Section] = []

    m = max(p.intro_bars, 0)
    if m:
        own = sb >= m and level_db(t.stems["other"], a.bar_times[sb - m], a.bar_times[sb]) > \
            level_db(t.stems["other"], a.bar_times[sb], a.bar_times[min(sb + m, eb)]) - 12
        if own:
            secs.append(Section(INTRO, sb - m, sb, ("other",), note="intro original"))
        else:
            loop = max(1, min(m, max(drop - sb, 4), 8, nb - sb))
            done = 0
            while done < m:
                n = min(loop, m - done)
                secs.append(Section(INTRO, sb, sb + n, ("other",), note="melodía en bucle"))
                done += n
        if p.intro_filter:
            for s in secs:
                s.filt = "lp_open"

    if drop > sb:
        half = sb + (drop - sb) // 2 if p.bass_second_half and drop - sb >= 2 else drop
        if half > sb:
            secs.append(Section(ACAPELLA, sb, half, ("vocals", "other")))
        if drop > half:
            secs.append(Section(ACAPELLA, half, drop, ("vocals", "other", "bass"),
                                note="entra el bajo"))
    full_start = 0 if (p.acapella_bars == 0 and m == 0) else drop
    if out_b > full_start:
        secs.append(Section(FULL, full_start, out_b, ("mix",)))
    if eb > out_b:
        secs.append(Section(OUTRO, out_b, eb,
                            ("vocals", "other") if p.outro_melody else ("vocals",)))

    tt = 0.0
    for s in secs:
        s.src_start, s.src_end = a.bar_times[s.b0], a.bar_times[s.b1]
        s.out_start = tt
        tt += s.length
    return secs, warn


# --------------------------------------------------------------------------- render

def _extract(x: np.ndarray, a: int, b: int) -> np.ndarray:
    """x[:, a:b] rellenando con silencio fuera del archivo."""
    n = x.shape[1]
    out = np.zeros((x.shape[0], b - a), dtype=np.float32)
    lo, hi = max(a, 0), min(b, n)
    if hi > lo:
        out[:, lo - a:hi - a] = x[:, lo:hi]
    return out


def _source(t: Track, stems: tuple[str, ...], clean: bool, a: int, b: int) -> np.ndarray:
    if stems == ("mix",):
        return _extract(t.mix, a, b)
    no_drums = "drums" not in stems
    out = None
    for s in stems:
        src = t.clean_vocals() if (s == "vocals" and clean and no_drums) else t.stems[s]
        seg = _extract(src, a, b)
        out = seg if out is None else out + seg
    return out


# Nivel de cada parte respecto al tema completo, medido en live mashups hechos a mano
# (12 de referencia): la intro va unos 5 dB por debajo, la voz con la melodía unos 2,5
# y el final a capela unos 4. Solo se sube (nunca se baja) y con un tope.
BALANCE = {INTRO: (-5.0, 9.0), ACAPELLA: (-2.5, 5.0), OUTRO: (-4.0, 5.0)}


def _loudness(t: Track, secs: list[Section], clean: bool) -> float:
    key = (clean,) + tuple((s.stems, s.b0, s.b1) for s in secs)
    if key not in t._loud:
        x = np.concatenate([_source(t, s.stems, clean, int(round(s.src_start * SR)),
                                    int(round(s.src_end * SR))) for s in secs], axis=1)
        v = lufs(x) if x.shape[1] > SR else float("-inf")
        t._loud[key] = v if np.isfinite(v) else None
    return t._loud[key]


def drums_out_bars(secs: list[Section], p: LiveParams) -> int:
    """Compases que la batería de la intro sigue bajo la voz (como mucho, la mitad de la
    parte a capela: el resto queda limpio para la preparación del tema)."""
    acap = sum(s.b1 - s.b0 for s in secs if s.kind == ACAPELLA)
    return int(min(max(p.drums_out, 0), acap // 2))


def intro_drum_layer(t: Track, secs: list[Section], p: LiveParams) -> np.ndarray | None:
    """Batería para la intro: los primeros compases del tema completo en bucle, cuadrados
    al compás de la intro. Acaba justo donde entra la voz (y la batería se va) o, con
    drums_out, sigue unos compases bajo la voz mientras se cierra un paso bajo."""
    intro = [s for s in secs if s.kind == INTRO]
    full = next((s for s in secs if s.kind == FULL), None)
    if p.intro_drums not in ("half", "all") or not intro or not full:
        return None
    a = t.analysis
    nbars = sum(s.b1 - s.b0 for s in intro)
    n_out = drums_out_bars(secs, p)
    first = nbars // 2 if p.intro_drums == "half" and nbars >= 4 else 0
    loop = max(1, min(4, full.b1 - full.b0, nbars - first))
    o_bar = [0.0]
    for s in secs:                       # dónde empieza cada compás (intro y, si sigue, voz)
        if s.kind not in (INTRO, ACAPELLA):
            break
        for b in range(s.b0, s.b1):
            o_bar.append(o_bar[-1] + a.bar_times[b + 1] - a.bar_times[b])
    n_all = nbars + n_out
    total = int(round(o_bar[n_all] * SR))
    lay = np.zeros((2, total), np.float32)
    c, f = int(0.012 * SR), 256
    drums = t.stems["drums"]
    for k in range(first, n_all, loop):
        n = min(loop, n_all - k)
        s0, s1 = a.bar_times[full.b0], a.bar_times[full.b0 + n]     # el arranque del tema
        o0 = int(round(o_bar[k] * SR))
        pre = min(f, o0 - c) if o0 - c > 0 else 0
        a0 = int(round(s0 * SR)) - (c if o0 > 0 else 0) - pre
        a1 = int(round(s1 * SR)) - c
        seg = _extract(drums, a0, a1)
        if pre:
            seg[:, :pre] *= np.linspace(0, 1, pre, dtype=np.float32)
        else:
            seg[:, :f] *= np.linspace(0, 1, f, dtype=np.float32)
        seg[:, -f:] *= np.linspace(1, 0, f, dtype=np.float32)
        p0 = o0 - (c if o0 > 0 else 0) - pre
        m = min(seg.shape[1], total - p0)
        lay[:, p0:p0 + m] += seg[:, :m]
    if n_out:
        # Se apaga como en las Hype Intro: un paso bajo que se cierra (a 1 compás de 2 ya
        # solo queda ~1 kHz) y el volumen que baja; lo último que se oye es el bombo.
        e0 = int(round(o_bar[nbars] * SR)) - c
        m = total - e0
        tt = np.linspace(0, 1, m)
        seg = lay[:, e0:].copy()
        filt = fx.sweep(seg, "lp", 19000, 120, curve=tt ** 0.7) * ((1 - tt) ** 1.5)[None, :]
        k = min(2048, m)
        mixc = np.ones(m, np.float32)
        mixc[:k] = np.linspace(0, 1, k)           # entra el filtro sin salto
        lay[:, e0:] = seg * (1 - mixc) + filt * mixc
    return lay


# Intro con batería (referencias): la parte con batería unos 3 dB por debajo del tema; la
# de solo melodía, unos 7.
INTRO_MELODY_REL, INTRO_DRUMS_REL = -7.0, -3.0


def _intro_gains(t: Track, secs: list[Section], intro: list[Section], p: LiveParams,
                 ref: float) -> tuple[float, float]:
    key = ("intro-gains", p.intro_drums, p.clean_vocals, ref) + \
        tuple((s.kind, s.stems, s.b0, s.b1) for s in secs)
    if key in t._loud:
        return t._loud[key]
    mel = np.concatenate([_source(t, s.stems, p.clean_vocals, int(round(s.src_start * SR)),
                                  int(round(s.src_end * SR))) for s in intro], axis=1)
    lay = intro_drum_layer(t, secs, p)
    gm, gd = 1.0, 1.0
    v = lufs(mel) if mel.shape[1] > SR else float("-inf")
    if np.isfinite(v):
        gm = float(10 ** (np.clip(ref + INTRO_MELODY_REL - v, 0, 9) / 20))
    if lay is not None:
        m = min(mel.shape[1], lay.shape[1])
        on = np.flatnonzero(np.abs(lay[:, :m]).max(0) > 0)
        if len(on) > SR:
            r0, r1 = on[0], on[-1] + 1
            for _ in range(3):                      # la mezcla de los dos, al nivel buscado
                v = lufs(mel[:, r0:r1] * gm + lay[:, r0:r1] * gd)
                if not np.isfinite(v):
                    break
                gd = float(np.clip(gd * 10 ** ((ref + INTRO_DRUMS_REL - v) / 20), 0.1, 2.0))
    t._loud[key] = (gm, gd)
    return gm, gd


def section_gains(t: Track, secs: list[Section], p: LiveParams) -> dict[str, float]:
    """Ganancia (lineal) de cada tipo de parte para que no quede demasiado baja."""
    gains = {k: 1.0 for k in (INTRO, ACAPELLA, FULL, OUTRO, BEAT_INTRO, BEAT_OUTRO,
                              "intro_drums")}
    full = next((s for s in secs if s.kind == FULL), None)
    if not p.balance or not full:
        return gains
    bars = t.analysis.bar_times
    ref_sec = replace(full, b1=min(full.b1, full.b0 + 48))      # basta con un buen trozo
    ref_sec.src_start, ref_sec.src_end = bars[ref_sec.b0], bars[ref_sec.b1]
    ref = _loudness(t, [ref_sec], p.clean_vocals)
    if ref is None:
        return gains
    for kind, (rel, cap) in BALANCE.items():
        ss = [s for s in secs if s.kind == kind]
        cur = _loudness(t, ss, p.clean_vocals) if ss else None
        if kind == INTRO and ss and p.intro_drums in ("half", "all"):
            gains[INTRO], gains["intro_drums"] = _intro_gains(t, secs, ss, p, ref)
            continue
        if cur is not None:
            gains[kind] = float(10 ** (np.clip(ref + rel - cur, 0, cap) / 20))
    return gains


def render(t: Track, p: LiveParams, master: bool = True) -> Result:
    a = t.analysis
    secs, warn = make_sections(t, p)
    beat = a.grid.beat
    bar_len = a.grid.bar
    if not secs:
        return Result(np.zeros((2, SR), np.float32), [], [], bar_len, ["No hay nada que montar."])

    total = int(round(sum(s.length for s in secs) * SR))
    tail_n = int((10 * beat + 0.5) * SR)
    out = np.zeros((2, total + tail_n), dtype=np.float32)
    f = 256                                 # fundido cruzado de ~6 ms
    pos = 0
    spans = []                              # (inicio en la salida, muestras, inicio en el original, parte)
    intro_len = sum(s.length for s in secs if s.filt == "lp_open") * SR
    gains = section_gains(t, secs, p)
    for i, s in enumerate(secs):
        # El fundido termina justo en la línea de compás: la parte que entra arranca
        # 6 ms antes y la que sale se apaga antes del golpe del compás siguiente
        # (si no, se cuela medio bombo o medio platillo: un clic).
        # El corte se adelanta 12 ms respecto a la línea de compás (el ataque de un
        # golpe empieza un poco antes de su pico). Como se adelanta igual al salir de
        # una parte que al entrar en la siguiente, la rejilla no se mueve.
        c = int(0.012 * SR)
        a0 = int(round(s.src_start * SR)) - (c if i > 0 else 0)
        a1 = int(round(s.src_end * SR)) - (c if i < len(secs) - 1 else 0)
        n = a1 - a0
        pre = f if i > 0 else 0
        seg = _source(t, s.stems, p.clean_vocals, a0 - pre, a1)
        if gains[s.kind] != 1.0:
            seg *= np.float32(gains[s.kind])
        if s.filt == "lp_open":
            # un solo barrido para toda la intro, aunque la melodía vaya en bucle
            prog = (pos - pre) + np.arange(seg.shape[1])
            curve = np.clip(prog / max(intro_len, 1), 0, 1) ** 0.7
            seg = fx.sweep(seg, "lp", 250, 20000, curve=curve)
        if pre:
            seg[:, :f] *= np.linspace(0, 1, f, dtype=np.float32)
        if i < len(secs) - 1:
            seg[:, -f:] *= np.linspace(1, 0, f, dtype=np.float32)
        o0 = pos - pre
        out[:, o0:o0 + seg.shape[1]] += seg
        spans.append((pos, n, a0, s))
        pos += n
    end = pos

    lay = intro_drum_layer(t, secs, p)
    if lay is not None:
        lay *= np.float32(gains["intro_drums"])
        if intro_len:
            curve = np.clip(np.arange(lay.shape[1]) / max(intro_len, 1), 0, 1) ** 0.7
            lay = fx.sweep(lay, "lp", 250, 20000, curve=curve)
        out[:, :lay.shape[1]] += lay

    def out_t(kind: str) -> float | None:
        s = next((s for s in secs if s.kind == kind), None)
        return s.out_start if s else None

    # Sílabas antes del «1» (anacrusa): la voz que empieza hasta 2 pulsos antes de la
    # parte cantada suena sobre el final de la intro, en vez de cortarse.
    first_voc = next((s for s in secs if "vocals" in s.stems or s.stems == ("mix",)), None)
    if first_voc and first_voc.out_start > 0:
        pick = int(2 * beat * SR)
        a0 = int(round(first_voc.src_start * SR))
        vsrc = t.clean_vocals() if p.clean_vocals else t.stems["vocals"]
        pre = _extract(vsrc, a0 - pick, a0)
        ref = level_db(vsrc, first_voc.src_start, first_voc.src_start + 4 * beat)
        if level_db(pre, 0, pre.shape[1] / SR) > ref - 18:
            o = int(round(first_voc.out_start * SR)) - pick
            if o >= 0:
                env = np.ones(pick, np.float32)
                env[:256] = np.linspace(0, 1, 256)
                env[-f:] *= np.linspace(1, 0, f)  # se funde con el arranque de la parte
                out[:, o:o + pick] += pre * env * np.float32(gains[first_voc.kind])

    # Ambiente en el final a capela: reverb + eco con cola que sigue sonando.
    # (La entrada de la voz va seca: así lo prefiere el usuario.)
    if p.vocal_space > 0:
        for s in secs:
            if s.kind == OUTRO:
                a0 = int(round(s.src_start * SR))
                v = _extract(t.clean_vocals() if p.clean_vocals else t.stems["vocals"],
                             a0, int(round(s.src_end * SR)))
                v = v * np.float32(gains[s.kind])
                rv = fx.reverb(v, p.vocal_space, tail_s=2.0)
                ec = fx.tempo_echo(v, beat, p.vocal_space, tail_s=2.0)
                wet = np.zeros((2, v.shape[1] + 2 * SR), np.float32)
                wet[:, :min(rv.shape[1], wet.shape[1])] += rv[:, :wet.shape[1]]
                wet[:, :min(ec.shape[1], wet.shape[1])] += 0.8 * ec[:, :wet.shape[1]]
                o = int(round(s.out_start * SR))
                m = min(wet.shape[1], out.shape[1] - o)
                if s.kind == ACAPELLA:   # que no ensucie el tema completo: cola corta
                    nxt = int(round((s.out_start + s.length) * SR)) - o
                    if m > nxt + int(beat * SR):
                        m2 = nxt + int(beat * SR)
                        wet[:, nxt:m2] *= np.linspace(1, 0, m2 - nxt)
                        m = m2
                out[:, o:o + m] += wet[:, :m]

    # Entrada del tema completo: preparación, silencio y golpe.
    drop_t = out_t(FULL)
    lvl = 0.3 + p.fx_level                  # 0,3–1,3; con 0,7 los efectos van a su nivel
    b = int(round(beat * SR))
    c = int(0.012 * SR)
    if drop_t and drop_t > 0:
        d = int(round(drop_t * SR))          # línea de compás donde entra el tema
        nb = min(int(round(max(p.build_bars, 1) * bar_len * SR)), d)
        full = next(s for s in secs if s.kind == FULL)
        if p.build == "roll":
            # la caja se busca en el primer tramo del tema con la batería a pleno
            fs = int(round(full.src_start * SR))
            bl_n = int(round(bar_len * SR))
            dr = t.stems["drums"]
            k0 = max(range(8), key=lambda k: np.sqrt(np.mean(
                _extract(dr, fs + k * bl_n, fs + (k + 1) * bl_n) ** 2)))
            src = _extract(dr, fs + k0 * bl_n, fs + (k0 + 2) * bl_n)
            roll = fx.drum_roll(src, beat, nb)
            # nivel: al final, algo por debajo de lo que suena antes de entrar el tema
            ref = np.sqrt(np.mean(out[:, d - nb:d] ** 2)) + 1e-6
            top = np.sqrt(np.mean(roll[:, -nb // 4:] ** 2)) + 1e-9
            out[:, d - nb:d] += roll * (ref / top) * 0.8 * lvl
        elif p.build == "riser":
            r = fx.riser(nb)
            ref = np.sqrt(np.mean(out[:, d - nb:d] ** 2)) + 1e-6
            top = np.sqrt(np.mean(r[:, -nb // 4:] ** 2)) + 1e-9
            out[:, d - nb:d] += r * (ref / top) * 0.6 * lvl
        elif p.build == "filter":
            e = d - c - f                              # sin tocar el arranque del tema
            m = e - (d - nb)
            if m > 4096:
                seg = out[:, d - nb:e].copy()
                tt = np.linspace(0, 1, m)
                filt = fx.sweep(seg, "hp", 30, 700, curve=tt ** 2)
                k = 2048
                mixc = np.ones(m, np.float32)
                mixc[:k] = np.linspace(0, 1, k)        # entra el filtro sin salto
                out[:, d - nb:e] = seg * (1 - mixc) + filt * mixc
        elif p.build == "stutter":
            probe = d - c - f - 1                      # justo antes del fundido con el tema
            sp = next((x for x in spans if x[0] <= probe < x[0] + x[1] and x[3].kind == ACAPELLA), None)
            if sp:
                spos, sn, sa0, ss = sp
                r0 = max(d - int(round(bar_len * SR)), spos)
                re = spos + sn - f                     # antes del fundido con el tema
                v = t.clean_vocals() if p.clean_vocals else t.stems["vocals"]
                gv = np.float32(gains[ACAPELLA])
                src_at = lambda o: sa0 + (o - spos)
                if re > r0:
                    out[:, r0:re] -= _extract(v, src_at(r0), src_at(re)) * gv   # quitar la voz normal
                    # el trozo que se repite: el pulso con más voz de la primera mitad
                    cands = [r0 + k * b for k in range(2) if r0 + k * b + b <= spos + sn]
                    best = max(cands or [r0], key=lambda o: np.sum(_extract(v, src_at(o), src_at(o) + b) ** 2))
                    chunk = _extract(v, src_at(best), src_at(best) + b) * gv
                    st = fx.stutter(chunk, beat, d - r0)
                    st[:, -64:] *= np.linspace(1, 0, 64)
                    out[:, r0:d] += st
        if p.gap:
            # silencio en el último pulso, sin tocar el arranque del tema (empieza 12 ms antes)
            g0, g1 = d - b, d - c - f
            if g1 > g0 + 256:
                out[:, g0:g0 + 256] *= np.linspace(1, 0, 256)
                out[:, g0 + 256:g1] = 0
        if p.impact:
            n = min(int(2.0 * SR), out.shape[1] - d)
            im = fx.impact(n)
            ref = np.sqrt(np.mean(out[:, d:d + int(bar_len * SR)] ** 2)) + 1e-6
            g = ref / (np.sqrt(np.mean(im[:, :b] ** 2)) + 1e-9) * 0.45 * lvl
            # que no dispare los picos: el golpe no puede subir el pico más de un 25 %
            base = out[:, d:d + min(b, n)]
            top = np.abs(base).max() + 1e-6
            for _ in range(12):
                if np.abs(base + im[:, :base.shape[1]] * g).max() <= top * 1.25:
                    break
                g *= 0.8
            out[:, d:d + n] += im * g

    # Final.
    last = secs[-1]
    if last.kind == OUTRO:
        k = fx.echo_source(out[:, max(end - 8 * b, 0):end], beat)
        if p.ending == "echo":
            # repite la última palabra cantada aunque la voz acabe antes del compás
            s0 = end - k * b
            tail = fx.echo_out(out[:, s0:s0 + b], beat)
            o = s0 + b
            m = min(tail.shape[1], out.shape[1] - o)
            out[:, o:o + m] += tail[:, :m]
            stop = o + min(m, int(8 * beat * SR))
        elif p.ending == "reverb":
            src = out[:, max(end - int(bar_len * SR), 0):end]
            wet = fx.reverb(src, 0.8, tail_s=4.0)
            o = end - src.shape[1]
            m = min(wet.shape[1], out.shape[1] - o)
            out[:, o:o + m] += wet[:, :m] * 1.6
            stop = min(end + int(4.0 * SR), out.shape[1])
        elif p.ending == "stop":
            dur = min(int(2 * beat * SR), out.shape[1] - end)
            used = fx.stop_consumed(dur)
            s0 = max(end - used, 0)                     # frena justo al acabar
            y = fx.tape_stop(out[:, s0:s0 + used], dur)
            out[:, s0:] = 0
            out[:, s0:s0 + dur] = y
            stop = s0 + dur
        else:
            # la voz sigue 2 pulsos tras el último compás y se funde
            kk = min(2 * b, out.shape[1] - end)
            src_end = int(round(last.src_end * SR))
            out[:, end:end + kk] += _source(t, ("vocals",), p.clean_vocals, src_end, src_end + kk) \
                * np.float32(gains[OUTRO])
            stop = end + kk
        stop = min(max(stop, end), out.shape[1])
        if p.ending == "fade":
            fade = stop - end
        elif p.ending == "stop":
            fade = min(256, stop - end)
        else:
            fade = min(int(0.5 * SR), stop - end)
        if fade > 0:
            out[:, stop - fade:stop] *= np.linspace(1, 0, fade, dtype=np.float32) ** 2
        out = out[:, :stop]
    elif last.kind == BEAT_OUTRO:
        # el ritmo sigue un pulso más y se apaga (no acaba en seco)
        kk = min(b, out.shape[1] - end)
        src_end = int(round(last.src_end * SR))
        tail = _source(t, INSTRUMENTAL, p.clean_vocals, src_end, src_end + kk)
        out[:, end:end + kk] += tail * np.linspace(1, 0, kk, dtype=np.float32) ** 2
        out = out[:, :end + kk]
    else:
        out = out[:, :end]

    fi = min(256, out.shape[1])
    out[:, :fi] *= np.linspace(0, 1, fi, dtype=np.float32)
    if master:
        if p.lufs is not None:
            out = normalize_lufs(out, p.lufs)
        out = true_peak_limit(out, -1.0)

    return Result(out, secs, make_cues(t, secs), bar_len, warn)


def make_cues(t: Track, secs: list[Section]) -> list[tuple[str, str, float]]:
    cues: list[tuple[str, str, float]] = []
    seen = set()
    for s in secs:
        if s.kind in seen:
            continue
        seen.add(s.kind)
        name = {INTRO: "Intro", ACAPELLA: "Voz", FULL: "Entra el tema",
                OUTRO: "Final a capela", BEAT_INTRO: "Intro",
                BEAT_OUTRO: "Final instrumental"}.get(s.kind)
        if name:
            cues.append((s.kind, name, s.out_start))
    full = next((s for s in secs if s.kind == FULL), None)
    extra = []
    if full:
        a = t.analysis
        for h in a.hook_bars():
            hs = a.bar_times[h]
            if full.src_start + 4 < hs < full.src_end - 4:
                extra.append(("full", "Estribillo", full.out_start + hs - full.src_start))
    # los cues de las partes van siempre; los estribillos, en los huecos que queden
    cues += extra[:max(0, 8 - len(cues))]
    cues.sort(key=lambda c: c[2])
    return cues


def params_to_dict(p: LiveParams) -> dict:
    return asdict(p)
