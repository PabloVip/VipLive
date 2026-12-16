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
from .audio import SR, normalize_lufs, true_peak_limit
from .separation import STEMS

INTRO, ACAPELLA, FULL, OUTRO, TAIL = "intro", "acapella", "full", "outro", "tail"
SECTION_NAMES = {INTRO: "Intro melódica", ACAPELLA: "Voz + melodía", FULL: "Tema completo",
                 OUTRO: "Final a capela", TAIL: "Cola"}

DROP_FX = {"none": "Nada", "riser": "Subida (riser)", "riser_impact": "Subida + impacto",
           "roll": "Redoble", "roll_impact": "Redoble + impacto",
           "gap": "Silencio de un pulso"}
ENDINGS = {"echo": "Eco que se apaga", "reverb": "Reverb", "fade": "Fundido corto"}
VOCAL_START = {"voice": "Donde empieza a cantar", "hook": "En el estribillo"}
OUTRO_SOURCE = {"last": "Los últimos compases cantados", "hook": "El último estribillo"}


@dataclass
class LiveParams:
    start_bar: int = 0             # compás donde entra la voz (si vocal_start == "voice")
    end_bar: int = 0               # compás (exclusivo) donde acaba la voz
    vocal_start: str = "voice"
    intro_bars: int = 8
    intro_filter: bool = False     # la intro melódica entra filtrada y se abre
    acapella_bars: int = 8
    bass_second_half: bool = True
    drop_fx: str = "none"
    outro_bars: int = 8
    outro_source: str = "last"
    outro_melody: bool = False
    ending: str = "echo"
    clean_vocals: bool = True
    vocal_space: float = 0.0       # reverb y eco en el final a capela (0..1)
    lufs: float | None = None      # normalizar volumen (None = no)


PRESETS: dict[str, dict] = {
    "Hype (con efectos)": dict(
        vocal_start="voice", intro_bars=8, intro_filter=True, acapella_bars=8,
        bass_second_half=True, drop_fx="roll_impact", outro_bars=8, outro_source="last",
        outro_melody=False, ending="echo", vocal_space=0.35),
    "Live Mashup (como tus ejemplos)": dict(
        vocal_start="voice", intro_bars=8, intro_filter=False, acapella_bars=8,
        bass_second_half=True, drop_fx="none", outro_bars=8, outro_source="last",
        outro_melody=False, ending="echo", vocal_space=0.0),
    "Live Mashup desde el estribillo": dict(
        vocal_start="hook", intro_bars=8, intro_filter=False, acapella_bars=8,
        bass_second_half=True, drop_fx="riser_impact", outro_bars=8, outro_source="hook",
        outro_melody=False, ending="echo", vocal_space=0.2),
    "Solo final a capela": dict(
        vocal_start="voice", intro_bars=0, acapella_bars=0, drop_fx="none", outro_bars=8,
        outro_source="last", outro_melody=False, ending="echo", vocal_space=0.0),
    "Solo entrada a capela": dict(
        vocal_start="voice", intro_bars=8, acapella_bars=8, bass_second_half=True,
        drop_fx="none", outro_bars=0, ending="fade", vocal_space=0.0),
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
    # Si en el original la batería entra poco después de la voz, el tema completo
    # entra justo ahí.
    if p.acapella_bars:
        bars = a.bar_times
        lev = [level_db(t.stems["drums"], bars[i], bars[i + 1]) for i in range(len(bars) - 1)]
        ref = float(np.percentile(lev, 90))
        sb = _vocal_start_bar(a, p)
        on = next((i for i in range(sb, min(sb + 17, len(lev)))
                   if lev[i] > ref - 15 and (i + 1 >= len(lev) or lev[i + 1] > ref - 15)), None)
        if on is not None and 4 <= on - sb <= 16 and p.vocal_start == "voice":
            p.acapella_bars = on - sb
    return p


def _vocal_start_bar(a: Analysis, p: LiveParams) -> int:
    if p.vocal_start == "hook":
        hb = [h for h in a.hook_bars() if h < p.end_bar - 4]
        if hb:
            return hb[0]
    return p.start_bar


def make_sections(t: Track, p: LiveParams) -> tuple[list[Section], list[str]]:
    a = t.analysis
    nb = len(a.bar_times) - 1
    warn = []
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
            loop = max(1, min(m, max(drop - sb, 4), 8))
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
        if s.filt == "lp_open":
            curve = np.linspace(0, 1, seg.shape[1]) ** 0.7
            seg = fx.sweep(seg, "lp", 250, 20000, curve=curve)
        if pre:
            seg[:, :f] *= np.linspace(0, 1, f, dtype=np.float32)
        if i < len(secs) - 1:
            seg[:, -f:] *= np.linspace(1, 0, f, dtype=np.float32)
        o0 = pos - pre
        out[:, o0:o0 + seg.shape[1]] += seg
        pos += n
    end = pos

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
                out[:, o:o + pick] += pre * env

    # Ambiente en el final a capela: reverb + eco con cola que sigue sonando.
    # (La entrada de la voz va seca: así lo prefiere el usuario.)
    if p.vocal_space > 0:
        for s in secs:
            if s.kind == OUTRO:
                a0 = int(round(s.src_start * SR))
                v = _extract(t.clean_vocals() if p.clean_vocals else t.stems["vocals"],
                             a0, int(round(s.src_end * SR)))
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

    # Efecto en la entrada del tema completo.
    drop_t = out_t(FULL)
    if drop_t and p.drop_fx != "none":
        d = int(round(drop_t * SR))
        rms = np.sqrt(np.mean(t.mix ** 2)) + 1e-6
        if p.drop_fx in ("riser", "riser_impact"):
            n = min(int(2 * bar_len * SR), d)
            r = fx.riser(n)
            out[:, d - n:d] += r * (rms / (np.sqrt(np.mean(r ** 2)) + 1e-9)) * 0.5
        if p.drop_fx in ("roll", "roll_impact"):
            n = min(int(bar_len * SR), d)
            full = next(s for s in secs if s.kind == FULL)
            src = _extract(t.stems["drums"], int(full.src_start * SR),
                           int(full.src_start * SR) + int(bar_len * SR))
            out[:, d - n:d] += fx.drum_roll(src, beat)[:, :n]
        if p.drop_fx in ("riser_impact", "roll_impact"):
            n = min(int(bar_len * SR), out.shape[1] - d)
            im = fx.impact(n)
            out[:, d:d + n] += im * (rms / (np.sqrt(np.mean(im[:, :SR // 2] ** 2)) + 1e-9)) * 0.6
        if p.drop_fx == "gap":
            g0 = d - int(beat * SR)
            out[:, g0 + 256:d] = 0
            out[:, g0:g0 + 256] *= np.linspace(1, 0, 256)

    # Final.
    last = secs[-1]
    if last.kind == OUTRO:
        b = int(beat * SR)
        if p.ending == "echo":
            tail = fx.echo_out(out[:, max(end - b, 0):end], beat)
            m = min(tail.shape[1], out.shape[1] - end)
            out[:, end:end + m] += tail[:, :m]
            stop = end + min(m, int(8 * beat * SR))
        elif p.ending == "reverb":
            src = out[:, max(end - int(bar_len * SR), 0):end]
            wet = fx.reverb(src, 0.8, tail_s=4.0)
            o = end - src.shape[1]
            m = min(wet.shape[1], out.shape[1] - o)
            out[:, o:o + m] += wet[:, :m] * 1.6
            stop = min(end + int(4.0 * SR), out.shape[1])
        else:
            # la voz sigue 2 pulsos tras el último compás y se funde
            k = min(2 * b, out.shape[1] - end)
            src_end = int(round(last.src_end * SR))
            stems_tail = ("vocals",) if last.kind == OUTRO else ("mix",)
            out[:, end:end + k] += _source(t, stems_tail, p.clean_vocals, src_end, src_end + k)
            stop = end + k
        stop = min(stop, out.shape[1])
        fade = min(int(0.5 * SR), stop - end) if p.ending != "fade" else stop - end
        if fade > 0:
            out[:, stop - fade:stop] *= np.linspace(1, 0, fade, dtype=np.float32) ** 2
        out = out[:, :stop]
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
                OUTRO: "Final a capela"}.get(s.kind)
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
