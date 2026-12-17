"""Mashup de dos canciones: la voz de A sobre la base (batería, bajo y melodía) de B.

Medido en 10 mashups de DJ de ~/Downloads (Nicoguerra, Juanjo Garcia, Try It, Pablonez,
Borja Solla, Ivanmi y dos hechos a mano), separando voz e instrumental y, en los 5 cuyas
canciones originales estaban a mano, comparando compás a compás (croma por pulso) de
quién es la voz y de quién la base:

  1. Intro          8 compases de base con ritmo y sin voz (8 de 10; la voz entra en el
                    «1» de la frase siguiente)
  2. Voz + base     la voz de A sobre la base de B: su estrofa y su 1.er estribillo,
                    cuadrada a frase (16 y 32 compases en los dos hechos a mano)
  3. Entra B        en el «1» de un estribillo de B, B sigue con su propia voz hasta el
                    final. En los 5 comparados la segunda canción acaba sonando entera con
                    su voz; las dos voces se turnan, no se pisan
     Final          6 de 10 acaban con la canción (sin final instrumental); el resto, con
                    4–8 compases de base

Con ending="a" (solo la voz de A) toda la voz de A va sobre la base de B, que vuelve
atrás por frases si se acaba, y termina con 8 compases instrumentales.

Tempo y tono: por defecto B no se toca (es casi todo lo que suena: su base de principio a
fin y después su canción) y solo se estira la voz de A, que es lo que mejor lo aguanta
(la batería estirada pierde pegada). En las referencias con tempos distintos el mashup
va al tempo de la primera canción (la segunda se mueve hasta un 9 %): eso es tempo="a".
70 y 140 BPM cuentan como el mismo tempo; con más de un 12 % de diferencia se avisa.
La voz de A se transporta a la tonalidad compatible con B más cercana (la misma, la
relativa o ±1 en la rueda Camelot) moviéndola como mucho 3 semitonos (más cambia
demasiado el timbre). En 4 de los 5 comparados las canciones ya iban en la misma
tonalidad; en el otro la voz se transportó a la de la base.

Volumen: con la voz y la base sonando, la voz queda 2,4 LU por debajo de la base
(mediana de las 10 referencias, de −0,4 a −5,9 LU).

Solo numpy/scipy y stretch: se prueba sin Qt."""

from __future__ import annotations

import math
from dataclasses import dataclass, field, replace

import numpy as np

from . import arrange as R
from . import mixpreview as MP
from . import stretch as ST
from .analysis import level_db
from .audio import SR, lufs, normalize_lufs, true_peak_limit

MASH, MASH_B = "mashup", "mashup_b"           # voz de A sobre la base / canción B
BEAT_INTRO, BEAT_OUTRO = R.BEAT_INTRO, R.BEAT_OUTRO
INSTRUMENTAL = R.INSTRUMENTAL

INTRO_BARS = 8         # intro de la base (8 de 8 referencias)
A_BARS = 32            # compases de la voz de A antes de que entre B (estrofa + estribillo)
OUTRO_BARS = 8         # final instrumental si solo canta A
VOCAL_REL = -2.4       # LU de la voz respecto a la base mientras suenan juntas
MAX_STRETCH = 0.12     # más de un 12 % de cambio de tempo en la voz ya se nota
MAX_SHIFT = 3          # semitonos como mucho para cuadrar la tonalidad
C = int(0.012 * SR)    # los cortes se adelantan 12 ms al golpe (como en arrange)
F = 256                # y se funden en ~6 ms


@dataclass
class MashParams:
    intro_bars: int = INTRO_BARS
    vocal_start: str = "voice"     # "voice": desde que canta A; "hook": desde su estribillo
    a_bars: int = 0                # compases de A antes de que entre B (0 = automático)
    ending: str = "b"              # "b": entra B con su voz; "a": solo la voz de A
    tempo: str = "b"               # "b": el de B (solo se estira la voz de A); "a": el de A
    outro_bars: int = OUTRO_BARS   # con ending="a"
    shift: int | None = None       # semitonos para la voz de A (None = automático)
    vocal_db: float = 0.0          # retoque del volumen de la voz sobre lo automático
    clean_vocals: bool = True
    lufs: float | None = None
    trim_start: int | None = None  # Inicio y Fin, como en arrange.LiveParams
    trim_end: int | None = None


ENDINGS = {"b": "Entra B con su voz", "a": "Solo la voz de A"}
TEMPOS = {"b": "El de la base", "a": "El de la voz"}


# --------------------------------------------------------------------------- tempo y tono

@dataclass
class TempoPlan:
    rate: float            # velocidad de la voz de A (>1: más rápida)
    m: float               # compases de B por compás de A (1, 2 o 0,5)
    diff: float            # |rate − 1|
    far: bool


def tempo_plan(bpm_a: float, bpm_b: float) -> TempoPlan:
    """La voz de A al tempo de B, contando 70 y 140 BPM como el mismo tempo."""
    tm = MP.tempo_match(bpm_b, bpm_a)          # cómo poner A al tempo de B
    # tm.octave = k con bpm_b ≈ bpm_a · k: un pulso de A dura k de B, y un compás también
    return TempoPlan(tm.rate, float(tm.octave), tm.diff, tm.diff > MAX_STRETCH + 1e-9)


@dataclass
class KeyPlan:
    semitones: int         # lo que se mueve la voz de A
    target: str | None     # tonalidad de la voz después (Camelot)
    level: str             # "same" | "good" | "clash" | "" (sin tonalidad)


def _compatible(cam_b: str, letter: str) -> list[tuple[str, int]]:
    """Tonalidades con la letra de A (A no cambia de modo) que casan con B, con su
    prioridad: la misma o la relativa (0) antes que ±1 en la rueda (1)."""
    n = int(cam_b[:-1])
    if letter == cam_b[-1].upper():
        out = [(f"{n}{letter}", 0)]
        out += [(f"{(n + d - 1) % 12 + 1}{letter}", 1) for d in (-1, 1)]
    else:
        out = [(f"{n}{letter}", 0)]        # la relativa de B (8A ↔ 8B)
    return out


def key_plan(cam_a: str | None, cam_b: str | None, max_shift: int = MAX_SHIFT) -> KeyPlan:
    """Semitonos para llevar la voz de A a la tonalidad compatible con B más cercana.
    Si ninguna queda a ±max_shift semitonos, no se mueve y se avisa."""
    a, b = MP._camelot(cam_a), MP._camelot(cam_b)
    if not a or not b:
        return KeyPlan(0, cam_a, "")
    ka = f"{a[0]}{a[1]}"
    if MP.key_match(ka, f"{b[0]}{b[1]}") in ("same", "good"):
        return KeyPlan(0, ka, MP.key_match(ka, f"{b[0]}{b[1]}"))
    best = None
    for target, prio in _compatible(f"{b[0]}{b[1]}", a[1]):
        st = ST.semitones_between(ka, target)
        if st is None or abs(st) > max_shift:
            continue
        cand = (abs(st), prio, st, target)
        if best is None or cand < best:
            best = cand
    if best is None:
        return KeyPlan(0, ka, "clash")
    _, _, st, target = best
    return KeyPlan(st, target, MP.key_match(target, f"{b[0]}{b[1]}"))


def shift_camelot(cam: str | None, semitones: int) -> str | None:
    """Tonalidad Camelot tras mover `semitones` (cada semitono son 7 pasos en la rueda)."""
    c = MP._camelot(cam)
    if not c:
        return cam
    return f"{(c[0] - 1 + 7 * semitones) % 12 + 1}{c[1]}"


# --------------------------------------------------------------------------- estructura

@dataclass
class Plan:
    sections: list                 # partes (arrange.Section, compases de B)
    s_a: int                       # compás de A donde empieza su voz (inicio de frase)
    lead: int                      # compases que canta A antes de s_a (sobre la intro)
    a_bars: int                    # compases de A que suenan sobre la base
    vocal_bar: int                 # compás de la versión donde entra la voz (= intro)
    take: int | None               # compás de B donde entra B con su voz (ending="b")
    tempo: TempoPlan
    key: KeyPlan
    warnings: list[str] = field(default_factory=list)


def _drums_ok(t: R.Track) -> list[bool]:
    # con batería, aunque sea más suave que en el estribillo (estrofas con menos ritmo)
    lev, ref = R._drum_levels(t)
    return [v > ref - 15 for v in lev]


def beat_span(t: R.Track) -> tuple[int, int]:
    """Primer compás con la batería a su nivel (dos seguidos) y fin del último: la parte
    de la canción que sirve de base."""
    ok = _drums_ok(t)
    nb = len(ok)
    first = next((i for i in range(nb - 1) if ok[i] and ok[i + 1]), 0)
    last = next((i + 1 for i in range(nb - 1, 0, -1) if ok[i] and ok[i - 1]), nb)
    return first, max(last, first + 1)


def vocal_start(t: R.Track, p: MashParams) -> int:
    a = t.analysis
    if p.vocal_start == "hook":
        hb = [h for h in a.hook_bars() if a.first_vocal_bar <= h < a.last_vocal_bar - 4]
        if hb:
            return hb[0]
    return int(a.first_vocal_bar)


def phrase_start(t: R.Track, s: int) -> tuple[int, int]:
    """El inicio de frase para la voz: la rejilla de 4 compases de los estribillos de A.
    Si la voz empieza 1 compás antes de una frase (un grito, una entrada), la frase es la
    siguiente y ese compás suena antes, sobre el final de la intro (devuelve 1 compás de
    entrada); si empieza más tarde dentro de la frase, se cuadra desde su inicio."""
    hooks = t.analysis.hook_bars()
    ref = next((h for h in hooks if h >= s), hooks[0] if hooks else None)
    if ref is None:
        return s, 0
    off = (s - ref) % 4
    if off == 0:
        return s, 0
    if off == 3:
        return s + 1, 1
    return max(s - off, 0), 0


def auto_a_bars(t: R.Track, s_a: int) -> int:
    """La estrofa y el 1.er estribillo de A: hasta el final del primer estribillo que
    acaba al menos 12 compases después de la entrada, en frases de 4 (16–48). Sin
    estribillos, 32."""
    for r0, r1 in R.chorus_runs(t.analysis):
        if r1 >= s_a + 12:
            return int(np.clip(round((r1 - s_a) / 4) * 4, 16, 48))
    return A_BARS


def _loop_run(start: int, n: int, lo: int, hi: int, kind: str) -> list[R.Section]:
    """n compases de la base desde `start`; al llegar a `hi` vuelve 16 compases atrás (el
    último estribillo, que se repite como en un bucle de DJ) o 8, sin bajar de `lo`: en
    frases de 8, así lo de A sigue cayendo en su sitio."""
    secs, pos, done = [], start, 0
    hi = max(hi, start + 4)
    while done < n:
        k = min(n - done, hi - pos)
        if k <= 0:
            back = 16 if pos - 16 >= lo else 8 if pos - 8 >= lo else \
                4 * ((pos - lo) // 4) or min(4, pos)
            pos -= max(back, 1)
            continue
        secs.append(R.Section(kind, pos, pos + k, INSTRUMENTAL,
                              note="la base vuelve atrás" if secs else ""))
        pos += k
        done += k
    return secs


def _inst(secs: list[R.Section]) -> list[R.Section]:
    """Las partes de intro / final de arrange sin la voz de B."""
    return [replace(s, stems=INSTRUMENTAL) if s.stems == ("mix",) else s for s in secs]


def _split_kinds(secs: list[R.Section], n_first: int, first: str, second: str
                 ) -> list[R.Section]:
    """Las primeras n_first partes-compás pasan a `first` y el resto a `second`
    (partiendo la parte que cruce esa línea)."""
    out, done = [], 0
    for s in secs:
        nb = s.b1 - s.b0
        if done >= n_first:
            out.append(replace(s, kind=second))
        elif done + nb <= n_first:
            out.append(replace(s, kind=first))
        else:
            k = n_first - done
            out.append(replace(s, kind=first, b1=s.b0 + k))
            out.append(replace(s, kind=second, b0=s.b0 + k))
        done += nb
    return out


def _timeline(secs: list[R.Section], bars) -> list[R.Section]:
    tt = 0.0
    for s in secs:
        s.src_start, s.src_end = bars[s.b0], bars[s.b1]
        s.out_start = tt
        tt += s.length
    return secs


def plan(ta: R.Track, tb: R.Track, p: MashParams) -> Plan:
    """Decide qué suena en cada compás (compases de B) y dónde va la voz de A."""
    a, b = ta.analysis, tb.analysis
    warn: list[str] = []
    tp = tempo_plan(a.grid.bpm, b.grid.bpm)
    kp = key_plan(a.camelot, b.camelot)
    if p.shift is not None:
        kp = KeyPlan(int(p.shift), shift_camelot(a.camelot, int(p.shift)),
                     MP.key_match(shift_camelot(a.camelot, int(p.shift)), b.camelot))
    if tp.far:
        # con «el tempo de la voz» lo que se estira es la base, no la voz
        who = "la base" if p.tempo == "a" else "la voz"
        warn.append(f"Tempos muy distintos: {who} cambia un {tp.diff * 100:.0f} % de "
                    "velocidad y puede sonar rara")
    if kp.level == "clash":
        warn.append("Los tonos no casan ni moviendo la voz 3 semitonos: puede chocar")
    if not a.has_vocals:
        warn.append("No encuentro voz en la canción de la voz")

    nba, nbb = len(a.bar_times) - 1, len(b.bar_times) - 1
    m = tp.m
    s_a, lead = phrase_start(ta, int(np.clip(vocal_start(ta, p), 0, max(nba - 4, 0))))
    if p.intro_bars <= lead:
        lead = 0
    e_a = int(np.clip(a.last_vocal_bar + 1, s_a + 4, nba))
    first, last = beat_span(tb)
    intro = max(int(p.intro_bars), 0)
    hooks_b = [h for h in b.hook_bars() if h < nbb - 4]
    take = None

    if p.ending == "b":
        n_a = int(p.a_bars) if p.a_bars else auto_a_bars(ta, s_a)
        n_a = int(max(4, min(n_a, 4 * ((e_a - s_a) // 4) or 4)))
        n = int(round(n_a * m))                       # en compases de B
        # B entra en el «1» de un estribillo suyo (si no tiene, donde empieza a cantar);
        # el primero con al menos 16 compases de base de verdad antes
        cands = [h for h in hooks_b if h - first >= min(n, 16)] or \
            [h for h in hooks_b if h > first] or [max(b.first_vocal_bar, first)]
        take = int(cands[0])
        # la base bajo la voz de A: lo que suena justo antes en B (si no llega, su
        # arranque en bucle, como la intro de la versión extended)
        start = max(take - n, take - 4 * ((take - first) // 4))
        extra = start - (take - n)
        pre = _inst(R._beat_intro(tb, start, take, intro + extra)) if intro + extra else []
        body = [R.Section(MASH, start, take, INSTRUMENTAL)] if take > start else []
        secs = _split_kinds(pre + body, intro, BEAT_INTRO, MASH)
        secs.append(R.Section(MASH_B, take, nbb, ("mix",)))
    else:
        n_a = e_a - s_a
        n = int(math.ceil(n_a * m / 4) * 4)
        # el 1.er estribillo de A cae sobre un estribillo de B (o en su rejilla de 8)
        hooks_a = [h for h in a.hook_bars() if h >= s_a]
        if hooks_a and hooks_b:
            d = int(round((hooks_a[0] - s_a) * m))
            # el estribillo de A sobre un estribillo de B sin desperdiciar mucha base; si
            # no, en la rejilla de 8 de su primer estribillo
            ok = [h - d for h in hooks_b if first <= h - d <= first + 16]
            entry = ok[0] if ok else hooks_b[0] - d
            while entry < first:
                entry += 8
            if entry >= last - 8:
                entry = first
        else:
            entry = max(first, min(b.first_vocal_bar, last - 8))
        lo = hooks_b[0] if hooks_b and entry <= hooks_b[0] < last - 8 else entry
        body = _loop_run(entry, n, lo, last, MASH)
        pre = _inst(R._beat_intro(tb, entry, last, intro)) if intro else []
        secs = [replace(s, kind=BEAT_INTRO) for s in pre] + body
        if p.outro_bars:
            end_bar = body[-1].b1 if body else entry
            secs += _inst(R._beat_outro(tb, entry, min(end_bar, nbb), int(p.outro_bars)))
    secs = _timeline([s for s in secs if s.b1 > s.b0], b.bar_times)
    if tp.m != 1:
        warn.append("Una va a doble tempo que la otra: se cuadran contando el doble")
    return Plan(secs, s_a, lead, n_a, intro, take, tp, kp, warn)


# --------------------------------------------------------------------------- audio

def _out_bar_times(tb: R.Track, secs: list[R.Section]) -> np.ndarray:
    return R.output_bars(tb.analysis.bar_times, secs, end=True)


def _bar_pos(obars: np.ndarray, x: float) -> float:
    """Tiempo (s) del compás x de la versión (puede ser fraccionario o pasar del final)."""
    n = len(obars)
    if n < 2:
        return 0.0
    if x <= n - 1:
        return float(np.interp(x, np.arange(n), obars))
    return float(obars[-1] + (x - (n - 1)) * (obars[-1] - obars[-2]))


def render_base(tb: R.Track, secs: list[R.Section]) -> np.ndarray:
    """La base: las partes de B una tras otra, con los cortes como en arrange (12 ms
    antes del golpe, fundido de 6 ms)."""
    total = int(round(sum(s.length for s in secs) * SR))
    out = np.zeros((2, total + SR), np.float32)
    pos = 0
    for i, s in enumerate(secs):
        a0 = int(round(s.src_start * SR)) - (C if i > 0 else 0)
        a1 = int(round(s.src_end * SR)) - (C if i < len(secs) - 1 else 0)
        n = a1 - a0
        pre = F if i > 0 else 0
        seg = R._source(tb, s.stems, False, a0 - pre, a1)
        if pre:
            seg[:, :F] *= np.linspace(0, 1, F, dtype=np.float32)
        if i < len(secs) - 1:
            seg[:, -F:] *= np.linspace(1, 0, F, dtype=np.float32)
        o0 = pos - pre
        out[:, o0:o0 + seg.shape[1]] += seg
        pos += n
    return out[:, :max(pos, 1)]


def place_vocal(v: np.ndarray, anchors: list[tuple[float, float]], semitones: float,
                total: int, pre: float = 0.0, post: float = 0.0) -> np.ndarray:
    """La voz con el tempo y el tono cambiados para que cada (tA, tOut) de `anchors` (un
    compás de A y dónde tiene que sonar) caiga en su sitio. Los tramos seguidos con la
    misma velocidad se estiran de una vez (tempo fijo: uno solo); si cambia (tempo
    variable), cada tramo por su lado y se funden en la línea de compás.
    pre / post: segundos de A antes del primero y después del último (anacrusa y cola)."""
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
        seg = R._extract(v, s0, s1)
        y = ST.stretch(seg, rate, semitones)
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


@dataclass
class MashResult(R.Result):
    plan: Plan | None = None
    labels: dict = field(default_factory=dict)      # tipo -> (nombre, corto)
    vocal_gain_db: float = 0.0
    key: str | None = None                          # tonalidad de la base (la de B)
    bpm: float = 0.0                                # tempo del mashup
    scale: float = 1.0                              # duración en el mashup / en B

    def display_sections(self) -> list[dict]:
        """Las partes como las enseña la interfaz (seguidas del mismo tipo, juntas), con
        su inicio y duración en el mashup."""
        out, last = [], None
        for s in self.sections:
            if last and last["kind"] == s.kind:
                last["length"] += s.length * self.scale
                last["bars"] += s.b1 - s.b0
                continue
            name, short = self.labels.get(s.kind, (s.kind, s.kind))
            last = {"kind": s.kind, "label": name, "short": short,
                    "start": s.out_start * self.scale, "length": s.length * self.scale,
                    "bars": s.b1 - s.b0}
            out.append(last)
        return out


def _anchors(ta: R.Track, s_a: int, n_a: int, obars: np.ndarray, at_bar: int, m: float
             ) -> list[tuple[float, float]]:
    """(tiempo en A, tiempo en la versión) de cada línea de compás de la voz de A."""
    bt = ta.analysis.bar_times
    out = []
    for k in range(s_a, s_a + n_a + 1):
        if k >= len(bt):
            break
        out.append((float(bt[k]), _bar_pos(obars, at_bar + (k - s_a) * m)))
    return out


def render(ta: R.Track, tb: R.Track, p: MashParams, master: bool = True,
           names: tuple[str, str] | None = None) -> MashResult:
    """El mashup: la base (B) y la voz de A cuadrada encima. names: cómo se llaman las
    dos canciones en las partes («Voz de …», «Entra …»)."""
    ta, tb = ta.pinned(p.clean_vocals), tb.pinned()     # la rejilla de ahora (ver arrange)
    pl = plan(ta, tb, p)
    secs = pl.sections
    obars = _out_bar_times(tb, secs)
    beat_a = ta.analysis.grid.beat
    beat_b = tb.analysis.grid.beat

    # 1. la base, al tempo de B: sus partes, la anacrusa de B al entrar con su voz y la
    #    cola del final instrumental
    base = render_base(tb, secs)
    end = base.shape[1]
    base = np.concatenate([base, np.zeros((2, int(2 * beat_b * SR)), np.float32)], axis=1)
    sb = next((s for s in secs if s.kind == MASH_B), None)
    if sb is not None and sb.out_start > 0:
        pick = int(2 * beat_b * SR)
        a0 = int(round(sb.src_start * SR))
        pv = R._extract(tb.stems["vocals"], a0 - pick, a0)
        ref = level_db(tb.stems["vocals"], sb.src_start, sb.src_start + 4 * beat_b)
        if level_db(pv, 0, pv.shape[1] / SR) > ref - 18:
            env = np.linspace(0, 1, pick, dtype=np.float32) ** 2
            env[-F:] *= np.linspace(1, 0, F, dtype=np.float32)
            o = int(round(sb.out_start * SR)) - pick
            base[:, o:o + pick] += pv * env
    last = secs[-1] if secs else None
    if last is not None and last.kind == BEAT_OUTRO:
        # el ritmo sigue un pulso más y se apaga (como el extended)
        kk = int(round(beat_b * SR))
        s1 = int(round(last.src_end * SR))
        tail = R._source(tb, INSTRUMENTAL, False, s1, s1 + kk)
        base[:, end:end + kk] += tail * np.linspace(1, 0, kk, dtype=np.float32) ** 2
        end += kk

    # 2. con el tempo de A, la base entera se estira (la voz de A ya no cambia de tempo)
    scale = 1.0
    bpm = tb.analysis.grid.bpm
    if p.tempo == "a" and abs(pl.tempo.rate - 1) > 1e-4:
        scale = pl.tempo.rate                     # >1: B más lenta, dura más
        base = ST.stretch(base, 1 / scale)
        obars = obars * scale
        end = int(round(end * scale))
        bpm = bpm / scale
    out = base

    # 3. la voz de A, cuadrada compás a compás
    v = ta.clean_vocals() if p.clean_vocals else ta.stems["vocals"]
    anchors = _anchors(ta, pl.s_a, pl.a_bars, obars, pl.vocal_bar, pl.tempo.m)
    # anacrusa: lo que canta antes del «1» (2 pulsos, o el compás de entrada si lo hay);
    # al final, la última palabra sigue medio pulso (entra B) o uno (solo A) y se apaga
    pre = (pl.lead * ta.analysis.bar_len_at(pl.s_a - 1) + 2 * beat_a) if pl.vocal_bar > 0 else 0.0
    post = (0.5 if p.ending == "b" else 1.0) * beat_a
    voc = place_vocal(v, anchors, pl.key.semitones, out.shape[1], pre, post)
    gain_db = 0.0
    if len(anchors) >= 2:
        vrate = (anchors[-1][0] - anchors[0][0]) / max(anchors[-1][1] - anchors[0][1], 1e-6)
        t_in, t_end = anchors[0][1], anchors[-1][1]
        i_in = int(round(t_in * SR))
        if pre:
            k0 = max(i_in - int(round(pre / vrate * SR)), 0)
            k1 = min(k0 + int(round(beat_a / vrate * SR)), i_in)   # sube durante un pulso
            voc[:, :k0] = 0
            voc[:, k0:k1] *= np.linspace(0, 1, k1 - k0, dtype=np.float32) ** 2
        i_end = int(round(t_end * SR)) - C
        k = int(round(post / vrate * SR))
        voc[:, i_end + k:] = 0
        if k > 0:
            voc[:, i_end:i_end + k] *= np.linspace(1, 0, k, dtype=np.float32)[:voc.shape[1] - i_end] ** 2
        # volumen: la voz VOCAL_REL LU por debajo de la base donde suenan juntas
        g0, g1 = i_in, int(round(t_end * SR))
        if g1 - g0 > 2 * SR:
            lv, lb = lufs(voc[:, g0:g1]), lufs(out[:, g0:g1])
            if np.isfinite(lv) and np.isfinite(lb):
                gain_db = float(np.clip(lb + VOCAL_REL - lv, -12, 12))
        gain_db += float(p.vocal_db)
        out = out + voc * np.float32(10 ** (gain_db / 20))

    # 4. final: sin silencio detrás (B acaba donde acaba su archivo)
    out = out[:, :end]
    loud = np.flatnonzero(np.abs(out).max(0) > 10 ** (-60 / 20))
    if len(loud):
        stop = min(loud[-1] + int(0.05 * SR), out.shape[1])
        fo = min(int(0.05 * SR), stop)
        out = out[:, :stop]
        out[:, stop - fo:] *= np.linspace(1, 0, fo, dtype=np.float32)
    fi = min(R.FADE_IN, out.shape[1])          # corto: no se come el ataque del 1.er golpe
    out[:, :fi] *= np.linspace(0, 1, fi, dtype=np.float32)
    out = np.nan_to_num(out).astype(np.float32)
    if master:
        if p.lufs is not None:
            out = normalize_lufs(out, p.lufs)
        out = true_peak_limit(out, -1.0)

    name_a, name_b = names or ((ta.title or "A"), (tb.title or "B"))
    cues = [(k, n, t * scale) for k, n, t in make_cues(ta, tb, pl, obars / scale, name_b)]
    labels = {BEAT_INTRO: ("Intro", "Intro"),
              MASH: (f"Voz de {name_a}", "Voz"),
              MASH_B: (f"Entra {name_b}", "Entra B"),
              BEAT_OUTRO: ("Final instrumental", "Final")}
    r = MashResult(out, secs, cues, tb.analysis.grid.bar * scale, list(pl.warnings),
                   [float(x) for x in obars], tb.analysis.variable, plan=pl,
                   labels=labels, vocal_gain_db=gain_db, key=tb.analysis.key,
                   bpm=bpm, scale=scale)
    return R.trim_result(r, p, master)          # Inicio y Fin (como en arrange.render)


def make_cues(ta: R.Track, tb: R.Track, pl: Plan, obars: np.ndarray, name_b: str = "B"
              ) -> list[tuple[str, str, float]]:
    """Hot cues: intro, entra la voz, estribillos de A (donde caen), entra B y final."""
    cues = [(BEAT_INTRO, "Intro", 0.0)]
    t_v = _bar_pos(obars, pl.vocal_bar)
    cues.append(("acapella", "Voz", t_v))
    for h in ta.analysis.hook_bars():
        if pl.s_a + 4 <= h < pl.s_a + pl.a_bars - 2:
            cues.append(("full", "Estribillo",
                         _bar_pos(obars, pl.vocal_bar + (h - pl.s_a) * pl.tempo.m)))
    for s in pl.sections:
        if s.kind == MASH_B:
            cues.append(("last_hook", f"Entra {name_b}"[:40], s.out_start))
            for h in tb.analysis.hook_bars():
                if s.b0 + 4 <= h < s.b1 - 4:
                    cues.append(("full", "Estribillo",
                                 s.out_start + tb.analysis.bar_times[h] - s.src_start))
            break
    outro = next((s for s in pl.sections if s.kind == BEAT_OUTRO), None)
    if outro:
        cues.append((BEAT_OUTRO, "Final instrumental", outro.out_start))
    cues.sort(key=lambda c: c[2])
    return cues[:8]


def mash_bpm(a, b, p: MashParams) -> float:
    """Tempo del mashup (análisis de la voz y de la base): el de B, o el de A."""
    if p.tempo == "a":
        tp = tempo_plan(a.grid.bpm, b.grid.bpm)
        if abs(tp.rate - 1) > 1e-4:
            return b.grid.bpm / tp.rate
    return b.grid.bpm
