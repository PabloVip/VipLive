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
(la batería estirada pierde pegada). 70 y 140 BPM cuentan como el mismo tempo. Más de un
8 % de cambio ya no se estira: es lo máximo que usan los DJ (estiramiento mediano 2,5 %
en 47 tramos de 31 mashups del USB del DJ; ninguno fiable por encima de 8,1 %).
La voz no se transporta sola: en 25 parejas de referencia nadie transporta (aunque 8 de
15 «chocan» en Camelot); se puede mover a mano (shift).

Segunda estructura, «Primero A, luego B» (structure="seq"; la de arriba es "over"), la
más habitual en el USB del DJ (13 de 26 referencias frente a 7 de 26 de «voz sobre
base»; 8 de 12 de sus propios mashups):

  1. A tal cual     su mezcla, desde su intro (intro_bars antes de su voz) hasta el final
                    de su 1.er estribillo (a_bars, 16–32)
  2. Puente         la voz de A sigue sobre la base de B (bridge_bars, 8 por defecto;
                    medido 0–27, mediana ~10); sin voz limpia de A, corte en la frase
  3. Entra B        en el «1» de su estribillo, tal cual hasta el final

Con tempos a más de un 8 % (se elige sola: todas las referencias así son «seq») cada
canción va a su tempo: los últimos compases de A aceleran o frenan hasta el de B en
clip(|ΔBPM| / 3, 3, 8) compases con los graves −12 dB (10 de 16 transiciones del USB:
rampa de 3–9 compases, ~3 BPM por compás, graves −10…−30 dB) y B entra en el «1». Con
más de un 30 %, un parón de 2 compases sin bombo ni bajo (la voz de A sola) y B en el «1».
La versión tiene entonces tempo variable (Result.variable y una marca de tempo por compás
en el XML de rekordbox) y se llama «A x B (Mashup 97-126)», como en las pools.

En las dos, antes de que entre B quedan drop_bars compases (2) sin bombo ni bajo (10 de
19 referencias, mediana 3) y, si pasaría de 5 minutos, B acaba tras un estribillo con su
final instrumental (los del DJ: mediana 275 s).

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
from .audio import SR, lufs
from .audio import master as AU_master

MASH, MASH_B = "mashup", "mashup_b"           # voz de A sobre la base / canción B
MASH_A, MASH_X = "mashup_a", "mashup_x"       # A tal cual / cambio de tempo (rampa, parón)
A_KINDS = (MASH_A, MASH_X)                    # las partes que salen de A
BEAT_INTRO, BEAT_OUTRO = R.BEAT_INTRO, R.BEAT_OUTRO
INSTRUMENTAL = R.INSTRUMENTAL

INTRO_BARS = 8         # intro de la base (8 de 8 referencias)
A_BARS = 32            # compases de la voz de A antes de que entre B (estrofa + estribillo)
A_BARS_MAX = 32        # automático: 16–32 (referencias de voz sobre base: 16–27)
OUTRO_BARS = 8         # final instrumental si solo canta A (o si se acorta B)
VOCAL_REL = -2.4       # LU de la voz respecto a la base mientras suenan juntas
MAX_STRETCH = 0.08     # más de un 8 % de cambio de tempo no se estira (los DJ tampoco)
MAX_SHIFT = 0          # la voz no se transporta sola (nadie lo hace en las referencias)
BRIDGE_BARS = 8        # «seq»: compases de la voz de A sobre la base de B
DROP_BARS = 2          # compases sin bombo ni bajo antes de que entre B
BREAK_DIFF = 0.30      # más de un 30 %: parón en vez de rampa
BREAK_BARS = 2
RAMP_BPM = 3.0         # la rampa cambia ~3 BPM por compás…
RAMP_MIN, RAMP_MAX = 3, 8      # …en 3–8 compases
RAMP_BASS_DB = -12.0   # graves durante la rampa
RAMP_HZ = 150.0
MATCH_DB = 6.0         # «seq»: A se iguala al volumen de B (como mucho ±6 dB)
MAX_LEN = 300.0        # s: más largo, B se acorta (p90 del catálogo 354 s; mediana 263–276)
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
    structure: str = "auto"        # "over": voz de A sobre B; "seq": primero A, luego B;
                                   # "auto": «seq» si los tempos están a más de un 8 %
    bridge_bars: int = BRIDGE_BARS  # «seq»: voz de A sobre la base de B (0 = corte seco)
    drop_bars: int = DROP_BARS     # compases sin bombo ni bajo antes de B (0/1/2/4)
    max_len: float = MAX_LEN       # s; si pasa, B se acorta (0 = nunca)
    # tres canciones y «Transición» (mashup3.py; con dos canciones no se usan)
    kind: str = "mashup"           # "mashup" | "transition"
    b_bars: int = 0                # compases de B tal cual (la del medio de tres o la B
                                   # de la transición; 0 = automático)
    bridge2_bars: int = -1         # tres canciones: puente de B a C (−1 = como bridge_bars)
    # tres canciones «Una base, dos voces» (structure="base", mashup3base.py)
    base_song: int = -1            # qué canción pone la base (0, 1, 2; −1 = automático)
    v1_bars: int = 0               # compases (de la base) de la 1.ª voz (0 = automático)
    v2_bars: int = 0               # …y de la 2.ª
    back_bars: int = 0             # vuelve el estribillo de la 1.ª voz (0 = no)
    shift2: int | None = None      # semitonos de la 2.ª voz (shift: los de la 1.ª)
    drop1_bars: int = 0            # compases sin bombo ni bajo antes de la 1.ª voz


ENDINGS = {"b": "Entra B con su voz", "a": "Solo la voz de A"}
TEMPOS = {"b": "El de la base", "a": "El de la voz"}
STRUCTURES = {"over": "Voz de A sobre B", "seq": "Primero A, luego B"}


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


def structure_for(p: MashParams, tp: TempoPlan) -> str:
    """«over» o «seq»: la elegida, o con «auto», «seq» si los tempos están a más de un 8 %
    (todas las referencias así cambian de canción en vez de estirar). Con «Solo la voz
    de A» no hay canción B: siempre «over»."""
    if p.ending != "b":
        return "over"
    if p.structure in STRUCTURES:
        return p.structure
    return "seq" if tp.far else "over"


def seq_mode(tp: TempoPlan) -> str:
    """Cómo pasa «seq» de A a B: "same" (un tempo para las dos, ≤ 8 %), "ramp" (cada una a
    su tempo y una rampa entre medias) o "break" (parón, más de un 30 %)."""
    if not tp.far:
        return "same"
    big = max(tp.rate, 1 / tp.rate) - 1                 # 90 → 120 y 120 → 90: un 33 %
    return "ramp" if big <= BREAK_DIFF + 1e-9 else "break"


def ramp_bars(bpm_a: float, bpm_b: float) -> int:
    """Compases de la rampa: ~3 BPM por compás, entre 3 y 8 (contando A en el tempo de
    B: 64 → 120 son 128 → 120)."""
    tp = tempo_plan(bpm_a, bpm_b)
    d = abs(bpm_b - bpm_b / tp.rate)
    return int(np.clip(round(d / RAMP_BPM), RAMP_MIN, RAMP_MAX))


def tempo_change(bpm_a: float, bpm_b: float, p: MashParams) -> tuple[float, float] | None:
    """(BPM de A, BPM de B) si el mashup cambia de tempo al pasar de A a B (el de cada
    canción, como en el nombre de los de las pools: «97-126»); None si va a uno solo."""
    tp = tempo_plan(bpm_a, bpm_b)
    if structure_for(p, tp) != "seq" or seq_mode(tp) == "same":
        return None
    return float(bpm_a), float(bpm_b)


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
    structure: str = "over"
    # «seq»: cómo se pasa de A a B, compases de cada cosa (de la versión) y dónde suena
    # cada línea de compás de A [(s en A, s en la versión)]
    mode: str = ""
    a0: int = 0                    # compás de A donde empieza (su intro)
    bridge: int = 0
    ramp: int = 0
    brk: int = 0
    drop: int = 0
    a_map: list = field(default_factory=list)
    a_anchors: list = field(default_factory=list)   # las mismas, por compás de la versión
    obars: np.ndarray | None = None    # compases de la versión (con el final)
    rate_b: float = 1.0            # velocidad de B en la versión (con el tempo de A)
    trimmed: bool = False          # B acortada (pasaba de max_len)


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
    acaba al menos 12 compases después de la entrada, en frases de 4 (16–32: en las
    referencias de voz sobre base, 16–27; más de 32 compases de una voz que apenas se
    oye sobre otra base sobra). Sin estribillos, 32."""
    for r0, r1 in R.chorus_runs(t.analysis):
        if r1 >= s_a + 12:
            return int(np.clip(round((r1 - s_a) / 4) * 4, 16, A_BARS_MAX))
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
    if not a.has_vocals:
        warn.append("No encuentro voz en la canción de la voz")
    if structure_for(p, tp) == "seq":
        return _plan_seq(ta, tb, p, tp, kp, warn)
    if tp.far:
        # con «el tempo de la voz» lo que se estira es la base, no la voz
        who = "la base" if p.tempo == "a" else "la voz"
        warn.append(f"Tempos muy distintos: {who} cambia un {tp.diff * 100:.0f} % de "
                    "velocidad y puede sonar rara (prueba «Primero A, luego B»)")
    if kp.level == "clash":
        warn.append("Los tonos chocan: si la voz desafina, muévela unos semitonos")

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
        # el primero con al menos 16 compases de base de verdad antes (o los de la voz de
        # A de serie, si son menos). Con los de serie, no con los elegidos: así, al
        # arrastrar el borde de A, B entra en el mismo sitio y lo de después solo se
        # desplaza (la base que falte bajo la voz va en bucle, como siempre)
        n_auto = int(max(4, min(auto_a_bars(ta, s_a), 4 * ((e_a - s_a) // 4) or 4)))
        cands = [h for h in hooks_b if h - first >= min(int(round(n_auto * m)), 16)] or \
            [h for h in hooks_b if h > first] or [max(b.first_vocal_bar, first)]
        take = int(cands[0])
        # la base bajo la voz de A: lo que suena justo antes en B (si no llega, su
        # arranque en bucle, como la intro de la versión extended)
        start = max(take - n, take - 4 * ((take - first) // 4))
        extra = start - (take - n)
        pre = _inst(R._beat_intro(tb, start, take, intro + extra)) if intro + extra else []
        body = [R.Section(MASH, start, take, INSTRUMENTAL)] if take > start else []
        secs = _split_kinds(pre + body, intro, BEAT_INTRO, MASH)
        drop = min(max(int(p.drop_bars), 0), sum(s.b1 - s.b0 for s in secs))
        secs = _drop_last(secs, drop)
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
    trimmed = False
    if take is not None and secs and secs[-1].kind == MASH_B:
        # con el tempo de la voz la base se estira entera después (scale)
        sc = tp.rate if p.tempo == "a" and abs(tp.rate - 1) > 1e-4 else 1.0
        t_b = secs[-1].out_start
        q = _budget_params(p, "over")
        if q is not None:                         # dónde entraría B con las partes de serie
            t_b = next(s for s in plan(ta, tb, q).sections if s.kind == MASH_B).out_start
        e = _tail_end(tb, take, t_b * sc, 1 / sc, p)
        if e is not None:
            secs[-1] = R.Section(MASH_B, take, e, ("mix",))
            outro = _inst(R._beat_outro(tb, take, e, int(p.outro_bars))) if p.outro_bars else []
            secs = _timeline(secs + outro, b.bar_times)
            trimmed = True
    if tp.m != 1:
        warn.append("Una va a doble tempo que la otra: se cuadran contando el doble")
    pl = Plan(secs, s_a, lead, n_a, intro, take, tp, kp, warn)
    pl.drop = drop if take is not None else 0
    pl.trimmed = trimmed
    return pl


def _no_bass(stems: tuple[str, ...]) -> tuple[str, ...]:
    """Los stems de una parte sin bombo ni bajo (la mezcla: voz y melodía)."""
    if tuple(stems) == ("mix",):
        return ("vocals", "other")
    return tuple(s for s in stems if s not in ("drums", "bass")) or ("other",)


def _drop_last(secs: list[R.Section], k: int, fn=_no_bass) -> list[R.Section]:
    """Los últimos k compases de unas partes seguidas, sin bombo ni bajo (partiendo la
    parte que cruce esa línea). Antes de _timeline: solo compases."""
    if k <= 0:
        return list(secs)
    out, left = [], k
    for s in reversed(secs):
        nb = s.b1 - s.b0
        if left <= 0 or nb <= 0:
            out.append(s)
        elif nb <= left:
            out.append(replace(s, stems=fn(s.stems), note="sin graves"))
            left -= nb
        else:
            cut = s.b1 - left
            out.append(replace(s, b0=cut, stems=fn(s.stems), note="sin graves"))
            out.append(replace(s, b1=cut))
            left = 0
    return out[::-1]


# Lo que se ajusta arrastrando bordes en la vista de pistas (partdrag) en cada
# estructura, con su valor de serie. Para decidir dónde acaba B (max_len) cuentan los de
# serie, no los elegidos: si no, al alargar A o el puente cabría un estribillo menos de B
# (o uno más al acortarlos) y la versión cambiaría más de lo arrastrado. Así arrastrar es
# siempre un «ripple» exacto; la versión puede pasar de max_len lo que se haya alargado.
DRAGGED = {"over": {"intro_bars": INTRO_BARS, "a_bars": 0},
           "seq": {"a_bars": 0, "bridge_bars": BRIDGE_BARS}}


def _budget_params(p: MashParams, structure: str, dragged: dict | None = None
                   ) -> MashParams | None:
    """Los ajustes con las partes que se arrastran de serie (y sin max_len, para no
    volver a acortar), o None si ya son esos o no hay max_len."""
    if not p.max_len:
        return None
    d = DRAGGED[structure] if dragged is None else dragged
    if all(getattr(p, k) == v for k, v in d.items()):
        return None
    return replace(p, max_len=0, **d)


def _tail_end(tb: R.Track, take: int, t_before: float, rate: float, p: MashParams
              ) -> int | None:
    """Compás de B donde acabar si la versión pasaría de p.max_len (None: hasta el final).
    Después de un estribillo (o 8 compases después), lo más tarde que quepa con su final
    instrumental; si no cabe ninguno, el primero (B suena al menos 16 compases).
    t_before: dónde entra B en la versión (s); rate: velocidad de B en la versión."""
    if not p.max_len:
        return None
    b = tb.analysis
    bt = b.bar_times
    nbb = len(bt) - 1
    # (con el final de serie, no el que haya: si no, al arrastrar el borde del final
    # cabría otro estribillo de B, o uno menos, y todo saltaría)
    outro = OUTRO_BARS * b.grid.bar / rate

    def total(e: int) -> float:
        return t_before + (bt[e] - bt[take]) / rate + outro
    if t_before + (b.duration - bt[take]) / rate <= p.max_len:
        return None
    hi = nbb - 4
    ends = sorted({e for _, r1 in R.chorus_runs(b) for e in (r1, r1 + 8)
                   if take + 16 <= e <= hi})
    grid = list(range(take + 16, hi + 1, 8))
    fit = [e for e in ends if total(e) <= p.max_len] or \
        [e for e in grid if total(e) <= p.max_len]
    if fit:
        return int(max(fit))
    cand = ends or grid
    return int(min(cand)) if cand else None


def _plan_seq(ta: R.Track, tb: R.Track, p: MashParams, tp: TempoPlan, kp: KeyPlan,
              warn: list[str]) -> Plan:
    """«Primero A, luego B»: A tal cual (desde su intro hasta el final de su 1.er
    estribillo), el paso (puente con la voz de A sobre la base de B, rampa de tempo o
    parón) y B desde su estribillo. Las partes de A llevan compases y tiempos de A y las
    de B, de B (cada una con su velocidad, Section.rate); los compases de la versión
    salen en Plan.obars."""
    a, b = ta.analysis, tb.analysis
    bta, btb = np.asarray(a.bar_times, float), np.asarray(b.bar_times, float)
    nba, nbb = len(bta) - 1, len(btb) - 1
    m = tp.m
    mode = seq_mode(tp)
    s_a, lead = phrase_start(ta, int(np.clip(vocal_start(ta, p), 0, max(nba - 4, 0))))
    e_a = int(np.clip(a.last_vocal_bar + 1, s_a + 4, nba))
    n_a = int(p.a_bars) if p.a_bars else auto_a_bars(ta, s_a)
    n_a = int(max(4, min(n_a, 4 * ((e_a - s_a) // 4) or 4)))
    a0 = max(s_a - max(int(p.intro_bars), 0), 0)
    a1 = min(s_a + n_a, nba)
    if m == 0.5 and (a1 - a0) % 2:            # dos compases de A por compás de la versión
        a0 = a0 - 1 if a0 > 0 else a0 + 1

    def in_a(n: int) -> int:                  # compases de la versión -> de A
        return max(1, int(round(n / m))) if n else 0

    bridge = ramp = brk = 0
    if mode == "same":
        bridge = max(int(p.bridge_bars), 0)
        nv = in_a(bridge)
        vf = a.vocal_frac[a1:a1 + nv]
        # el puente es la voz de A: sin voz (limpia) en esos compases, corte en la frase
        if bridge and (not a.has_vocals or a1 + nv > nba or not vf or float(np.mean(vf)) < 0.25):
            bridge = 0
    elif mode == "ramp":
        ramp = ramp_bars(a.grid.bpm, b.grid.bpm)
    else:
        brk = BREAK_BARS
    x_a = in_a(ramp or brk)                   # compases de A después de a1 (rampa / parón)
    if a1 + x_a > nba:
        a1 = max(nba - x_a, a0 + 1)

    # B entra en el «1» de su estribillo (el primero con base para el puente antes). Con
    # el puente de serie, no con el elegido: al arrastrar su borde, B entra en el mismo
    # sitio y lo de después solo se desplaza (si falta base, el puente la repite)
    first, last = beat_span(tb)
    hooks_b = [h for h in b.hook_bars() if h < nbb - 4]
    need = min(BRIDGE_BARS, 16) if mode == "same" else 0
    cands = [h for h in hooks_b if h - first >= need] or \
        [h for h in hooks_b if h > first] or [max(b.first_vocal_bar, first)]
    take = int(cands[0])
    bsecs: list[R.Section] = []
    if bridge:
        start = max(take - bridge, take - 4 * (max(take - first, 0) // 4))
        extra = start - (take - bridge)
        pre = _inst(R._beat_intro(tb, start, take, extra)) if extra else []
        body = [R.Section(MASH, start, take, INSTRUMENTAL)] if take > start else []
        bsecs = [replace(s, kind=MASH) for s in pre] + body

    # A compás a compás: (parte, stems, nota)
    rows = [(MASH_A, ("mix",), "") for _ in range(a0, a1)]
    if ramp:
        rows += [(MASH_X, ("mix",), "rampa") for _ in range(x_a)]
    elif brk:
        vf = a.vocal_frac[a1:a1 + x_a]
        st = ("vocals",) if vf and float(np.mean(vf)) > 0.3 else ("vocals", "other")
        rows += [(MASH_X, st, "parón") for _ in range(x_a)]
    drop = max(int(p.drop_bars), 0)
    if bridge:
        drop = min(drop, bridge)
        bsecs = _drop_last(bsecs, drop)
    elif brk:
        drop = 0                              # el parón ya va sin bombo ni bajo
    elif drop:
        kd = min(in_a(drop), x_a if ramp else max(a1 - a0 - 4, 0))
        for i in range(len(rows) - kd, len(rows)):
            rows[i] = (rows[i][0], _no_bass(rows[i][1]), "sin graves")
        drop = int(round(kd * m))

    # dónde suena cada compás de A: a su tempo, o al de B si las dos van a uno
    native = mode != "same" or p.tempo == "a"
    rate_b = 1 / tp.rate if mode == "same" and p.tempo == "a" else 1.0
    lb = float(np.mean(np.diff(btb))) if len(btb) > 1 else b.grid.bar
    bpm_b = 240.0 / float(btb[min(take + 1, nbb)] - btb[take]) if take < nbb else b.grid.bpm
    bpm0 = m * 240.0 / a.bar_len_at(a1 - 1)
    # (s en A, s en la versión) de cada línea de compás de la versión: con A a medio
    # tempo (m = 2) cada compás de A son dos y la rampa va compás a compás de la versión
    sub = 2 if m == 2 else 1
    anchors, t = [(float(bta[a0]), 0.0)], 0.0
    for k in range(a0, a1 + x_a):
        src = float(bta[k + 1] - bta[k])
        for h in range(sub):
            if k >= a1 and ramp:              # lineal en BPM; el último ya al de B
                j, nj = (k - a1) * sub + h, x_a * sub
                d = m / sub * 240.0 / (bpm0 + (bpm_b - bpm0) * (j + 1) / nj)
            else:
                d = (src if native else m * lb) / sub
            t += d
            anchors.append((float(bta[k] + src * (h + 1) / sub), t))
    amap = anchors[::sub]                     # las líneas de compás de A
    asecs: list[R.Section] = []
    i = 0
    while i < len(rows):
        j = i + 1
        while j < len(rows) and rows[j] == rows[i] and rows[i][2] != "rampa":
            j += 1
        kind, st, note = rows[i]
        sec = R.Section(kind, a0 + i, a0 + j, st, note=note)
        sec.src_start, sec.src_end = float(bta[a0 + i]), float(bta[a0 + j])
        sec.out_start = amap[i][1]
        sec.rate = (sec.src_end - sec.src_start) / max(amap[j][1] - amap[i][1], 1e-9)
        asecs.append(sec)
        i = j

    def place(secs_b: list[R.Section], t0: float) -> float:
        for s in secs_b:
            s.src_start, s.src_end = float(btb[s.b0]), float(btb[s.b1])
            s.rate, s.out_start = rate_b, t0
            t0 += s.length
        return t0
    t_take = place(bsecs, t)
    trimmed = False
    t_b = t_take
    q = _budget_params(p, "seq")
    if q is not None:                         # dónde entraría B con A y el puente de serie
        t_b = next(s for s in _plan_seq(ta, tb, q, tp, kp, []).sections
                   if s.kind == MASH_B).out_start
    e = _tail_end(tb, take, t_b, rate_b, p)
    tail = [R.Section(MASH_B, take, e if e is not None else nbb, ("mix",))]
    if e is not None:
        trimmed = True
        tail += _inst(R._beat_outro(tb, take, e, int(p.outro_bars))) if p.outro_bars else []
    place(tail, t_take)
    bsecs = [s for s in bsecs + tail if s.b1 > s.b0]

    # compases de la versión: los de A (partidos o juntados si va a doble / medio
    # tempo, para que cuenten como los de B) y los de B
    ob = [y for _, y in anchors[:-1]]
    if m == 0.5:
        ob = ob[::2]
    obars = np.concatenate([np.asarray(ob, float), R.output_bars(btb, bsecs, end=True)])

    if bridge and kp.level == "clash":
        warn.append("Los tonos chocan: si la voz desafina en el puente, muévela unos semitonos")
    if mode == "same" and m != 1:
        warn.append("Una va a doble tempo que la otra: se cuadran contando el doble")
    vocal_bar = int(round((s_a - a0) * m))
    pl = Plan(asecs + bsecs, s_a, lead, n_a, vocal_bar, take, tp, kp, warn)
    pl.structure, pl.mode, pl.a0 = "seq", mode, a0
    pl.bridge, pl.ramp, pl.brk, pl.drop = bridge, int(round(x_a * m)) if ramp else 0, \
        int(round(x_a * m)) if brk else 0, drop
    pl.a_map, pl.obars, pl.rate_b, pl.trimmed = amap, obars, rate_b, trimmed
    pl.a_anchors = anchors
    return pl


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


def render_base(tb: R.Track, secs: list[R.Section], lead: int = 0) -> np.ndarray:
    """La base: las partes de B una tras otra, con los cortes como en arrange (12 ms
    antes del golpe, fundido de 6 ms). lead: muestras antes de la primera parte (para
    entrar después de otra cosa: empieza lead antes y sube en F); la muestra 0 de lo
    que devuelve es src_start − lead."""
    total = int(round(sum(s.length * s.rate for s in secs) * SR))
    out = np.zeros((2, total + SR + lead), np.float32)
    pos = 0
    for i, s in enumerate(secs):
        a0 = int(round(s.src_start * SR)) - (C if i > 0 else lead)
        a1 = int(round(s.src_end * SR)) - (C if i < len(secs) - 1 else 0)
        n = a1 - a0
        pre = F if i > 0 else 0
        seg = R._source(tb, s.stems, False, a0 - pre, a1)
        if pre:
            seg[:, :F] *= np.linspace(0, 1, F, dtype=np.float32)
        elif lead:
            seg[:, :F] *= np.linspace(0, 1, F, dtype=np.float32)
        if i < len(secs) - 1:
            seg[:, -F:] *= np.linspace(1, 0, F, dtype=np.float32)
        o0 = pos - pre
        out[:, o0:o0 + seg.shape[1]] += seg
        pos += n
    return out[:, :max(pos, 1)]


def place_vocal(v: np.ndarray, anchors: list[tuple[float, float]], semitones: float,
                total: int, pre: float = 0.0, post: float = 0.0) -> np.ndarray:
    """La voz (o lo que sea de A) con el tempo y el tono cambiados para que cada (tA, tOut)
    de `anchors` (un compás de A y dónde tiene que sonar) caiga en su sitio: ver
    stretch.place."""
    return ST.place(v, anchors, semitones, total, pre, post)


@dataclass
class MashResult(R.Result):
    plan: Plan | None = None
    labels: dict = field(default_factory=dict)      # tipo -> (nombre, corto)
    vocal_gain_db: float = 0.0
    key: str | None = None                          # tonalidad de la base (la de B)
    bpm: float = 0.0                                # tempo del mashup (el del final)
    scale: float = 1.0                              # duración en el mashup / en B
    bpm_from: float = 0.0                           # si cambia de tempo: el de A
    tempos: list = field(default_factory=list)      # tres canciones / transición: los
                                                    # tempos que se oyen, en orden
    names: list = field(default_factory=list)       # (y cómo se llaman las canciones)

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
    if pl.structure == "seq":
        return _render_seq(ta, tb, p, pl, master, names)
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
        out = AU_master(out, p.lufs)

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


def _finish(out: np.ndarray, end: int, p: MashParams, master: bool) -> np.ndarray:
    """Sin silencio detrás (B acaba donde acaba su archivo), fundido de entrada corto y
    volumen y limitador."""
    out = out[:, :end]
    loud = np.flatnonzero(np.abs(out).max(0) > 10 ** (-60 / 20))
    if len(loud):
        stop = min(loud[-1] + int(0.05 * SR), out.shape[1])
        fo = min(int(0.05 * SR), stop)
        out = out[:, :stop]
        out[:, stop - fo:] *= np.linspace(1, 0, fo, dtype=np.float32)
    fi = min(R.FADE_IN, out.shape[1])
    out[:, :fi] *= np.linspace(0, 1, fi, dtype=np.float32)
    out = np.nan_to_num(out).astype(np.float32)
    if master:
        out = AU_master(out, p.lufs)
    return out


def _fade_at(x: np.ndarray, j: int, up: bool) -> None:
    """Corte en la línea de compás j (muestra), como en arrange: se funde en F muestras
    que acaban C antes del golpe. up: entra ahí (antes, nada); si no, sale."""
    n = x.shape[1]
    e = int(np.clip(j - C, 0, n))
    b = int(np.clip(e - F, 0, n))
    ramp = np.linspace(0, 1, e - b, dtype=np.float32)
    if up:
        x[:, :b] = 0
        x[:, b:e] *= ramp
    else:
        x[:, e:] = 0
        x[:, b:e] *= ramp[::-1]


def _render_seq(ta: R.Track, tb: R.Track, p: MashParams, pl: Plan, master: bool,
                names: tuple[str, str] | None) -> MashResult:
    """«Primero A, luego B»: la mezcla de A colocada compás a compás (a su tempo, al de B
    o acelerando en la rampa), la base de B y la voz de A encima en el puente, y B."""
    a, b = ta.analysis, tb.analysis
    secs, obars = pl.sections, np.asarray(pl.obars, float)
    asecs = [s for s in secs if s.kind in A_KINDS]
    bsecs = [s for s in secs if s.kind not in A_KINDS]
    beat_a, beat_b = a.grid.beat, b.grid.beat
    end_t = secs[-1].out_start + secs[-1].length
    n = int(round(end_t * SR)) + int(2 * beat_b * SR) + SR
    out = np.zeros((2, n), np.float32)
    t_ab = bsecs[0].out_start
    j_ab = int(round(t_ab * SR))
    semis = pl.key.semitones
    cf = C + F
    sb = next(s for s in bsecs if s.kind == MASH_B)

    # volumen: A como B (las canciones de pool salen más fuertes que una de rock)
    a_lo, a_hi = int(max(asecs[0].src_start, 0) * SR), int(asecs[-1].src_end * SR)
    # (B puede entrar en el compás 0, que suele empezar antes del archivo: un índice
    # negativo cortaría por el final y dejaría el trozo vacío)
    b_lo = int(max(sb.src_start, 0) * SR)
    b_hi = int(min(sb.src_end, sb.src_start + 60) * SR)

    def _lufs(x: np.ndarray) -> float:
        return lufs(x) if x.shape[1] > SR // 2 else float("-inf")
    la, lb = _lufs(ta.mix[:, a_lo:a_hi]), _lufs(tb.mix[:, b_lo:b_hi])
    g_a = float(np.clip(lb - la, -MATCH_DB, MATCH_DB)) if np.isfinite(la) and np.isfinite(lb) else 0.0

    # 1. A: su mezcla y, donde va sin bombo ni bajo, sus stems; cada compás en su sitio
    amap, anchors = pl.a_map, pl.a_anchors
    sub = (len(anchors) - 1) // max(len(amap) - 1, 1)
    ctx = 2 * cf / SR + 0.02
    amix = place_vocal(ta.mix, anchors, semis, n, 0.0, ctx)
    i = 0
    while i < len(asecs):
        s = asecs[i]
        if s.stems == ("mix",):
            i += 1
            continue
        j = i + 1
        while j < len(asecs) and asecs[j].stems == s.stems:
            j += 1
        k0, k1 = s.b0 - pl.a0, asecs[j - 1].b1 - pl.a0
        off = max(amap[k0][0] - 1.0, 0.0)
        lo = int(round(off * SR))
        src = R._source(ta, s.stems, False, lo, int(round((amap[k1][0] + 1.0) * SR)))
        part = [(x - lo / SR, y) for x, y in anchors[k0 * sub:k1 * sub + 1]]
        y = place_vocal(src, part, semis, n, ctx, ctx)
        mask = np.ones((1, n), np.float32)
        _fade_at(mask, int(round(amap[k0][1] * SR)), up=True)
        if k1 < len(amap) - 1:
            back = np.ones((1, n), np.float32)
            _fade_at(back, int(round(amap[k1][1] * SR)), up=False)
            mask *= back
        amix = amix * (1 - mask) + y * mask
        i = j
    if pl.mode == "ramp":
        # durante la rampa, los graves de A −12 dB (bajan en un pulso)
        r0 = int(round(next(s.out_start for s in asecs if s.kind == MASH_X) * SR))
        r1 = min(j_ab + cf, n)
        low, _ = MP._split(amix[:, r0:r1], RAMP_HZ)
        g = np.full(r1 - r0, 10 ** (RAMP_BASS_DB / 20), np.float32)
        k = min(int(beat_a * SR), r1 - r0)
        g[:k] = np.linspace(1, g[0], k, dtype=np.float32)
        amix[:, r0:r1] -= low * (1 - g)
    _fade_at(amix, j_ab, up=False)
    out += amix * np.float32(10 ** (g_a / 20))

    # 2. B: el puente y su canción, al tempo de la versión
    base = render_base(tb, bsecs, lead=cf)
    lead = cf
    if abs(pl.rate_b - 1) > 1e-6:
        base = ST.stretch(base, pl.rate_b)
        lead = int(round(cf / pl.rate_b))
    o = j_ab - lead
    m_ = min(base.shape[1], n - o)
    out[:, o:o + m_] += base[:, :m_]
    # la anacrusa de B al entrar con su voz (como en «over»)
    pick = int(2 * beat_b * SR)
    a0 = int(round(sb.src_start * SR))
    pv = R._extract(tb.stems["vocals"], a0 - pick, a0)
    ref = level_db(tb.stems["vocals"], sb.src_start, sb.src_start + 4 * beat_b)
    if level_db(pv, 0, pv.shape[1] / SR) > ref - 18:
        env = np.linspace(0, 1, pick, dtype=np.float32) ** 2
        env[-F:] *= np.linspace(1, 0, F, dtype=np.float32)
        o = int(round(sb.out_start * SR)) - pick
        out[:, o:o + pick] += pv * env
    end = int(round(end_t * SR))
    last = secs[-1]
    if last.kind == BEAT_OUTRO:
        kk = int(round(beat_b / pl.rate_b * SR))
        s1 = int(round(last.src_end * SR))
        tail = R._source(tb, INSTRUMENTAL, False, s1, s1 + kk)
        out[:, end:end + kk] += tail * np.linspace(1, 0, kk, dtype=np.float32) ** 2
        end += kk
    elif pl.trimmed:                          # B cortada sin final: se apaga en un pulso
        kk = min(int(round(beat_b * SR)), end)
        out[:, end - kk:end] *= np.linspace(1, 0, kk, dtype=np.float32) ** 2

    # 3. el puente: la voz de A sigue (sin corte) sobre la base de B
    gain_db = g_a + float(p.vocal_db)
    if pl.bridge:
        v = ta.clean_vocals() if p.clean_vocals else ta.stems["vocals"]
        a1 = asecs[-1].b1
        bta = a.bar_times
        ib = int(np.argmin(np.abs(obars - t_ab)))
        nv = max(1, int(round(pl.bridge / pl.tempo.m)))
        anchors = [(float(bta[a1 + k]), _bar_pos(obars, ib + k * pl.tempo.m))
                   for k in range(nv + 1) if a1 + k < len(bta)]
        if len(anchors) >= 2:
            post = 0.5 * beat_a
            voc = place_vocal(v, anchors, semis, n, ctx, post)
            vrate = (anchors[-1][0] - anchors[0][0]) / max(anchors[-1][1] - anchors[0][1], 1e-6)
            _fade_at(voc, j_ab, up=True)
            i_end = int(round(anchors[-1][1] * SR)) - C
            k = int(round(post / vrate * SR))
            voc[:, i_end + k:] = 0
            if k > 0:
                voc[:, i_end:i_end + k] *= np.linspace(1, 0, k, dtype=np.float32)[:voc.shape[1] - i_end] ** 2
            # como en «over» (VOCAL_REL bajo la base), pero sin saltar más de 3 dB
            # respecto a como sonaba en A: es la misma voz que sigue
            g0, g1 = j_ab, int(round(anchors[-1][1] * SR))
            rule = g_a
            if g1 - g0 > 2 * SR:
                lv, lbb = lufs(voc[:, g0:g1]), lufs(out[:, g0:g1])
                if np.isfinite(lv) and np.isfinite(lbb):
                    rule = lbb + VOCAL_REL - lv
            gain_db = g_a + float(np.clip(rule - g_a, -3, 3)) + float(p.vocal_db)
            out += voc * np.float32(10 ** (gain_db / 20))

    out = _finish(out, end, p, master)
    name_a, name_b = names or ((ta.title or "A"), (tb.title or "B"))
    change = {"ramp": ("Cambio de tempo", "Rampa"), "break": ("Parón", "Parón")}
    labels = {MASH_A: (name_a, "A"),
              MASH_X: change.get(pl.mode, ("Cambio", "Cambio")),
              MASH: (f"Voz de {name_a} sobre {name_b}", "Puente"),
              MASH_B: (f"Entra {name_b}", "Entra B"),
              BEAT_OUTRO: ("Final instrumental", "Final")}
    bpm = b.grid.bpm * pl.rate_b
    variable = pl.mode != "same" or (pl.rate_b != 1.0 and a.variable) or \
        (pl.rate_b == 1.0 and b.variable)
    bar_len = float((obars[-1] - obars[0]) / max(len(obars) - 1, 1))
    tc = tempo_change(a.grid.bpm, b.grid.bpm, p)
    r = MashResult(out, secs, make_cues_seq(ta, tb, pl, name_b), bar_len, list(pl.warnings),
                   [float(x) for x in obars], bool(variable), plan=pl, labels=labels,
                   vocal_gain_db=gain_db, key=b.key, bpm=bpm, scale=1.0,
                   bpm_from=tc[0] if tc else 0.0)
    return R.trim_result(r, p, master)


def make_cues_seq(ta: R.Track, tb: R.Track, pl: Plan, name_b: str = "B"
                  ) -> list[tuple[str, str, float]]:
    """Hot cues de «seq»: intro de A, su voz, su estribillo, el paso, entra B (y sus
    estribillos) y el final."""
    a = ta.analysis
    amap = pl.a_map
    a1 = pl.a0 + len(amap) - 1

    def t_of(k: int) -> float:
        return amap[int(np.clip(k - pl.a0, 0, len(amap) - 1))][1]
    cues = []
    if pl.s_a > pl.a0:
        cues.append((BEAT_INTRO, "Intro", 0.0))
    cues.append(("acapella", "Voz", t_of(pl.s_a)))
    for h in a.hook_bars():
        if pl.s_a + 4 <= h < a1 - 2:
            cues.append(("full", "Estribillo", t_of(h)))
    x = next((s for s in pl.sections if s.kind == MASH_X), None)
    if x is not None:
        cues.append(("beat_outro", "Cambio de tempo" if pl.mode == "ramp" else "Parón",
                     x.out_start))
    br = next((s for s in pl.sections if s.kind == MASH), None)
    if br is not None:
        cues.append(("acapella", "Puente", br.out_start))
    for s in pl.sections:
        if s.kind == MASH_B:
            cues.append(("last_hook", f"Entra {name_b}"[:40], s.out_start))
            for h in tb.analysis.hook_bars():
                if s.b0 + 4 <= h < s.b1 - 4:
                    cues.append(("full", "Estribillo", s.to_out(tb.analysis.bar_times[h])))
            break
    outro = next((s for s in pl.sections if s.kind == BEAT_OUTRO), None)
    if outro:
        cues.append((BEAT_OUTRO, "Final instrumental", outro.out_start))
    return _cap_cues(cues)


def _cap_cues(cues: list, n: int = 8) -> list:
    """Como mucho n cues, en orden de tiempo: si sobran, se quitan los últimos
    estribillos (las partes, como «Final instrumental», se quedan)."""
    cues = sorted(cues, key=lambda c: c[2])
    while len(cues) > n:
        hooks = [i for i, c in enumerate(cues) if c[1] == "Estribillo"]
        cues.pop(hooks[-1] if hooks else -1)
    return cues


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
    return _cap_cues(cues)


def mash_bpm(a, b, p: MashParams) -> float:
    """Tempo del mashup (análisis de la voz y de la base): el de B, o el de A. Si cambia
    de tempo («seq» con tempos lejanos), el del final (B)."""
    tp = tempo_plan(a.grid.bpm, b.grid.bpm)
    if structure_for(p, tp) == "seq" and seq_mode(tp) != "same":
        return b.grid.bpm
    if p.tempo == "a":
        tp = tempo_plan(a.grid.bpm, b.grid.bpm)
        if abs(tp.rate - 1) > 1e-4:
            return b.grid.bpm / tp.rate
    return b.grid.bpm
