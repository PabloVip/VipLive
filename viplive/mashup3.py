"""Mashup de tres canciones («A x B x C») y modo «Transición» (cambiar de tempo en la
sesión). Los dos son canciones en fila, cada una tal cual, con un paso entre medias como
el de «Primero A, luego B» de mashup.py; aquí con N canciones.

Tres canciones (el 10 % del catálogo del USB del DJ; 5 de sus 14 mashups). Forma medida
más clara, «en fila» (Bandoleros x Badgyal x Conteo, Dirty Sou: A 30 compases → B 38 →
C 60, puentes de ~6):

  1. A tal cual      desde su intro hasta el final de su 1.er estribillo (como en «seq»)
  2. Paso A → B      con tempos a menos de un 8 %: puente (la voz de A sobre la base de
                     B, 6 compases) y compases sin graves; más lejos, rampa de tempo
                     (graves −12 dB) o, con más de un 30 %, un parón de 2 compases
  3. B tal cual      desde su estribillo, 16–32 compases (hasta el final de un estribillo)
  4. Paso B → C      igual
  5. C tal cual      desde su estribillo hasta el final (o acortada si pasa de 6 min)

Tempo: cada canción va al tempo de la siguiente si están a menos de un 8 % (se estira
la que se va, como en «seq»); si no, a su tempo, y el cambio es la rampa o el parón.

Transición (101 en el USB; 18 medidas): una edición para pasar de un tempo a otro.

  1. A tal cual      16–32 compases desde un estribillo (empieza fuerte: la edición es
                     corta; en las referencias A suena 7–48 compases, mediana ~28, antes
                     del cambio y casi todas empiezan con el ritmo entero)
  2. Cambio          ≤ 2 %: 4 compases de la voz de B sobre la base de A («Toneplay»);
                     ≤ 30 %: rampa de clip(|ΔBPM| / 3, 3, 8) compases con los graves
                     −12 dB (10 de 16); más: parón de 2 compases, solo la voz, y B en el «1»
  3. B tal cual      desde su estribillo, a su tempo, 16–32 compases, y 8 de final
                     instrumental para mezclar con la siguiente

Se llama «A x B (Transition 97-126)» y va a la lista TRANSITION del XML de rekordbox,
con E y A = el principio, B = el cambio y C = donde entra B.

Solo numpy/scipy y stretch: se prueba sin Qt."""

from __future__ import annotations

from dataclasses import dataclass, field, replace

import numpy as np

from . import arrange as R
from . import mashup as MX
from . import mashup3base as MB
from . import stretch as ST
from .analysis import level_db
from .audio import SR, lufs

MASH, MASH_A, MASH_X, MASH_B = MX.MASH, MX.MASH_A, MX.MASH_X, MX.MASH_B
MASH_M = "mashup_m"        # B tal cual (la del medio de tres)
MASH_X2 = "mashup_x2"      # el cambio de B a C (rampa o parón)
MASH2 = "mashup2"          # puente de B a C: la voz de B sobre la base de C
MASH_C = "mashup_c"        # entra C (la última de tres)
BEAT_OUTRO, BEAT_INTRO = R.BEAT_OUTRO, R.BEAT_INTRO
INSTRUMENTAL = R.INSTRUMENTAL
CHAIN_KINDS = (MASH_M, MASH_X2, MASH2, MASH_C)

BRIDGE3_BARS = 6           # tres canciones: puentes de ~6 compases (Dirty Sou)
MID_MIN, MID_MAX = 16, 32  # B tal cual (la del medio): 16–32 compases (medido 38)
MAX_LEN3 = 360.0           # s; con tres, C se acorta si pasa de 6 min
TR_SAME = 0.02             # transición: hasta un 2 %, voz de B sobre la base de A
TR_OVERLAY = 4             # …durante 4 compases
TR_MIN, TR_MAX = 16, 32    # A y B tal cual en la transición
C, F = MX.C, MX.F
CF = C + F

KIND_OF = {"as_is": (MASH_A, MASH_M, MASH_C, MASH_B), "change": (MASH_X, MASH_X2),
           "bridge": (MASH, MASH2)}


# --------------------------------------------------------------------------- tempo

@dataclass
class Tempos:
    play: list[float]      # BPM al que suena cada canción (el suyo o el de la siguiente)
    rate: list[float]      # velocidad de cada una (1 = a su tempo)
    M: list[float]         # compases de la versión por compás de cada canción
    modes: list[str]       # cada paso: "same" | "ramp" | "break" | "overlay"
    ramps: list[int] = field(default_factory=list)   # compases de cada rampa


def pair_tempo(bpm_a: float, bpm_b: float) -> tuple[float, float]:
    """(velocidad de A para ir al tempo de B, compases de B por compás de A). 70 y 140
    cuentan como el mismo tempo solo si así quedan a menos de un 8 % (como en
    mashup.tempo_plan); si no, cada una con su compás: 90 → 130 es un 44 % (parón), no
    180 → 130 (una rampa que frenaría A hasta 65)."""
    tp = MX.tempo_plan(bpm_a, bpm_b)
    if tp.m != 1 and tp.far:
        return float(bpm_b) / float(bpm_a), 1.0
    return float(tp.rate), float(tp.m)


def chain_tempos(bpms: list[float], transition: bool = False) -> Tempos:
    """De la última hacia atrás: cada canción va al tempo de la siguiente si están a
    menos de un 8 % («same», se estira); si no, a su tempo y con rampa (hasta un 30 %) o
    parón. En la transición nadie se estira y el paso sale de la diferencia: hasta un
    2 %, la voz de B sobre la base de A; hasta un 30 %, rampa; más, parón."""
    n = len(bpms)
    play, rate, M = [float(b) for b in bpms], [1.0] * n, [1.0] * n
    modes, ramps = [""] * (n - 1), [0] * (n - 1)
    for i in range(n - 2, -1, -1):
        r, m = pair_tempo(bpms[i], play[i + 1])
        M[i] = m * M[i + 1]
        big = max(r, 1 / r) - 1
        ramps[i] = int(np.clip(round(abs(play[i + 1] - bpms[i] * m) / MX.RAMP_BPM),
                               MX.RAMP_MIN, MX.RAMP_MAX))
        if transition:
            modes[i] = "overlay" if big <= TR_SAME + 1e-9 else \
                "ramp" if big <= MX.BREAK_DIFF + 1e-9 else "break"
        elif abs(r - 1) <= MX.MAX_STRETCH + 1e-9:
            modes[i] = "same"
            rate[i] = r
            play[i] = float(bpms[i]) * r
        else:
            modes[i] = "ramp" if big <= MX.BREAK_DIFF + 1e-9 else "break"
    return Tempos(play, rate, M, modes, ramps)


def heard_tempos(bpms: list[float], p: MX.MashParams) -> list[float]:
    """Los tempos que se oyen, en orden y sin repetir (para el nombre: «Mashup 88-104»).
    Con «Una base, dos voces», uno: el de la base."""
    if MB.usable(bpms, p):
        return [float(bpms[MB.base_index(bpms, p)])]
    tr = p.kind == "transition"
    tm = chain_tempos(bpms, tr)
    out: list[float] = []
    for i, b in enumerate(tm.play):
        if tr or i == len(tm.play) - 1 or tm.modes[i] != "same":
            if not out or round(out[-1]) != round(b):
                out.append(float(b))
    return out


def name_suffix(bpms: list[float], p: MX.MashParams) -> str:
    """« (Mashup)», « (Mashup 88-104)» o « (Transition 97-126)»."""
    t = heard_tempos(bpms, p)
    word = "Transition" if p.kind == "transition" else "Mashup"
    if len(t) >= 2:
        return f" ({word} " + "-".join(str(round(x)) for x in t) + ")"
    return f" ({word})"


def chain_bpm(bpms: list[float], p: MX.MashParams) -> float:
    """El tempo del final (el de la última canción, que no se estira; con «Una base, dos
    voces», el de la base)."""
    if MB.usable(bpms, p):
        return float(bpms[MB.base_index(bpms, p)])
    return float(bpms[-1])


def chain_camelot(analyses: list, p: MX.MashParams) -> str | None:
    """La tonalidad del mashup: la de la última canción (con «Una base, dos voces», la
    de la base)."""
    bpms = [a.grid.bpm for a in analyses]
    if MB.usable(bpms, p):
        return analyses[MB.base_index(bpms, p)].camelot
    return analyses[-1].camelot


# --------------------------------------------------------------------------- estructura

@dataclass
class Leg:
    """Lo que suena de una canción de la fila (compases de la canción)."""
    i: int
    k0: int                # primer compás que suena (con la base del puente, si la hay)
    take: int              # donde entra tal cual
    k1: int                # donde deja de sonar tal cual
    x: int = 0             # compases tras k1: rampa, parón o la base bajo la voz de la otra
    rows: list = field(default_factory=list)    # (tipo, stems, nota) de k0 a k1 + x
    secs: list = field(default_factory=list)    # partes con sus tiempos
    anchors: list = field(default_factory=list)  # (s en la canción, s en la versión)
    lines: list = field(default_factory=list)   # líneas de compás de la versión (s)
    amap: list = field(default_factory=list)    # (s en la canción, s en la versión) por compás
    gain: float = 0.0


@dataclass
class Change:
    mode: str              # "same" (puente o corte), "ramp", "break", "overlay"
    bridge: int = 0        # compases de la versión con la voz de la que sale encima
    bars: int = 0          # compases de rampa, parón o voz de la siguiente encima
    drop: int = 0          # compases sin graves antes de entrar
    vbars: int = 0         # compases de la canción de la voz (puente o voz encima)
    want: int = 0          # compases de puente pedidos (puede quedar en 0: sin voz, sin base)
    req: int = 0           # …y los que caben en la base de la siguiente
    bridge_lo: int = 0     # el puente se puede arrastrar entre bridge_lo y bridge_max sin
    bridge_max: int = 0    # que desaparezca (la voz de la que sale y la base de la siguiente)
    t0: float = 0.0        # dónde empieza el paso (s de la versión)
    t1: float = 0.0        # dónde entra la siguiente


@dataclass
class ChainPlan:
    structure: str         # "chain" (tres canciones) | "transition"
    legs: list[Leg]
    changes: list[Change]
    tempos: Tempos
    sections: list
    obars: np.ndarray
    s_a: int = 0           # compás de A donde empieza su voz (o la transición)
    a_bars: int = 0        # compases de A tal cual desde s_a
    a_max: int = 0         # hasta dónde se puede arrastrar el final de A (y de B) sin que
    b_bars: int = 0        # cambie nada más (el paso a la siguiente sigue igual)
    b_max: int = 0         # compases de B tal cual (la del medio o la B de la transición)
    a_min: int = 4
    b_min: int = 4
    t_take: float = 0.0    # dónde entra la última tal cual (s de la versión)
    trimmed: bool = False
    end_t: float = 0.0
    warnings: list[str] = field(default_factory=list)


def _first_beat(t: R.Track) -> int:
    return MX.beat_span(t)[0]


def entry_bar(t: R.Track, before: int) -> int:
    """Donde entra una canción: el «1» de su estribillo (el primero con `before`
    compases de base antes, como mucho 16); sin estribillos, donde empieza a cantar."""
    a = t.analysis
    nb = len(a.bar_times) - 1
    first, _ = MX.beat_span(t)
    hooks = [h for h in a.hook_bars() if h < nb - 4]
    cands = [h for h in hooks if h - first >= min(before, 16)] or \
        [h for h in hooks if h > first] or [max(a.first_vocal_bar, first)]
    return int(cands[0])


def auto_run(t: R.Track, start: int, lo: int, hi: int) -> int:
    """Compases desde `start` hasta el final de un estribillo, entre lo y hi (el más
    largo que quepa: un estribillo y lo que sigue hasta el siguiente); si no acaba
    ninguno ahí, hi, en frases de 8."""
    ends = [r1 - start for _, r1 in R.chorus_runs(t.analysis) if lo <= r1 - start <= hi]
    if ends:
        return int(4 * round(max(ends) / 4))
    return hi


def tr_start(t: R.Track) -> int:
    """Donde empieza A en la transición: en un compás fuerte (su primer estribillo con
    el ritmo entero); si no tiene, donde empieza a sonar la batería."""
    a = t.analysis
    nb = len(a.bar_times) - 1
    first, _ = MX.beat_span(t)
    ok = MX._drums_ok(t)
    for h in a.hook_bars():
        if first <= h < nb - 8 and all(ok[k] for k in range(h, min(h + 2, nb))):
            return int(h)
    return int(first)


BRIDGE_MAX = 16            # el puente se arrastra hasta 16 compases (como en partdrag)


def _bridge_ok(a, k1: int, nv: int, nb: int) -> bool:
    """Si cabe un puente de nv compases de la canción con la voz desde k1: la voz de la
    que sale suena ahí (y la canción no se acaba antes)."""
    if nv <= 0:
        return True
    return bool(a.has_vocals) and k1 + nv <= nb and _vocal_mean(a, k1, k1 + nv) >= 0.25


def _no_bass(st):
    return MX._no_bass(st)


def _vocal_mean(a, k0: int, k1: int) -> float:
    vf = a.vocal_frac[max(k0, 0):max(k1, 0)]
    return float(np.mean(vf)) if len(vf) else 0.0


def plan(tracks: list[R.Track], p: MX.MashParams):
    """Qué suena en cada compás de cada canción y dónde cae en la versión (con «Una base,
    dos voces», si se puede, el plan de mashup3base)."""
    if MB.usable([t.analysis.grid.bpm for t in tracks], p):
        return MB.plan(tracks, p)
    return _plan_chain(tracks, p)


def _plan_chain(tracks: list[R.Track], p: MX.MashParams) -> ChainPlan:
    """En fila (o la transición)."""
    tr = p.kind == "transition"
    n = len(tracks)
    an = [t.analysis for t in tracks]
    bts = [np.asarray(a.bar_times, float) for a in an]
    nbs = [len(bt) - 1 for bt in bts]
    tm = chain_tempos([a.grid.bpm for a in an], tr)
    warn: list[str] = []
    last_kind = MASH_B if tr else MASH_C
    as_is = [MASH_A] + [MASH_M] * (n - 2) + [last_kind]
    chg_kind = [MASH_X, MASH_X2][:n - 1] if n <= 3 else [MASH_X] + [MASH_X2] * (n - 2)
    brg_kind = [MASH, MASH2][:n - 1] if n <= 3 else [MASH] + [MASH2] * (n - 2)

    def m_of(i: int) -> float:              # compases de la siguiente por compás de i
        return tm.M[i] / tm.M[i + 1]

    def in_song(i: int, nxt: int) -> int:   # compases de la siguiente → de i
        return max(1, int(round(nxt / m_of(i)))) if nxt else 0

    # ---- A
    t0, a0_ = tracks[0], an[0]
    nba = nbs[0]
    if tr:
        s_a = tr_start(t0)
        a_max = max(4, nba - s_a - 8)
        n_a = int(p.a_bars) if p.a_bars else auto_run(t0, s_a, TR_MIN, TR_MAX)
        n_a = int(np.clip(n_a, 4, a_max))
        lead_in = s_a
    else:
        s_a, _ = MX.phrase_start(t0, int(np.clip(MX.vocal_start(t0, p), 0, max(nba - 4, 0))))
        e_a = int(np.clip(a0_.last_vocal_bar + 1, s_a + 4, nba))
        a_max = max(4, 4 * ((e_a - s_a) // 4))
        n_a = int(p.a_bars) if p.a_bars else MX.auto_a_bars(t0, s_a)
        n_a = int(max(4, min(n_a, a_max)))
        lead_in = max(s_a - max(int(p.intro_bars), 0), 0)
    legs = [Leg(0, lead_in, s_a, min(s_a + n_a, nba))]
    legs[0].rows = [(MASH_A, ("mix",), "") for _ in range(legs[0].k0, legs[0].k1)]
    changes: list[Change] = []
    b_bars = b_max = 0
    t_last = tracks[-1]
    bsecs: list[R.Section] = []

    for i in range(n - 1):
        cur, nxt = legs[i], i + 1
        tn, a_n = tracks[nxt], an[nxt]
        mode = tm.modes[i]
        ch = Change(mode)
        bridge = 0
        if mode == "same":
            want = int(p.bridge_bars) if i == 0 or p.bridge2_bars < 0 else int(p.bridge2_bars)
            bridge = ch.want = max(want, 0)
        # la siguiente entra con el puente de serie, no con el elegido: al arrastrar el
        # borde del puente entra en el mismo sitio y lo de después solo se desplaza
        take = entry_bar(tn, BRIDGE3_BARS if mode == "same" else 0)
        first_n = _first_beat(tn)
        if mode == "same":
            room = max(take - first_n, 0)          # base de la siguiente antes de entrar
            ok = [_bridge_ok(an[i], cur.k1, in_song(i, b), nbs[i])
                  for b in range(max(BRIDGE_MAX, bridge) + 1)]
            if bridge:
                bridge = ch.req = min(bridge, room)
                if not ok[bridge]:
                    bridge = 0
            # hasta dónde se arrastra sin que desaparezca (todos los de en medio valen)
            ref = bridge or 0
            hi_ = ref
            while hi_ < min(max(BRIDGE_MAX, ref), room) and ok[hi_ + 1]:
                hi_ += 1
            lo_b = ref
            while lo_b > 1 and ok[lo_b - 1]:
                lo_b -= 1
            ch.bridge_lo = 0 if lo_b <= 1 else lo_b
            ch.bridge_max = hi_
            ch.vbars = in_song(i, bridge)
        ch.bridge = bridge
        # lo que suena de la que sale después de k1
        x = 0
        if mode == "ramp":
            x = in_song(i, tm.ramps[i])
        elif mode == "break":
            x = in_song(i, MX.BREAK_BARS)
        elif mode == "overlay":
            x = in_song(i, TR_OVERLAY)
            if _vocal_mean(a_n, take - TR_OVERLAY, take) < 0.15 or take - TR_OVERLAY < 0:
                ch.mode = mode = "cut"         # B no canta antes de su entrada: corte
                x = 0
        if cur.k1 + x > nbs[i]:
            cur.k1 = max(nbs[i] - x, cur.take + 1)
            cur.rows = cur.rows[:cur.k1 - cur.k0]
        cur.x = x
        if mode == "ramp":
            cur.rows += [(chg_kind[i], ("mix",), "rampa") for _ in range(x)]
        elif mode == "break":
            st = ("vocals",) if _vocal_mean(an[i], cur.k1, cur.k1 + x) > 0.3 else ("vocals", "other")
            cur.rows += [(chg_kind[i], st, "parón") for _ in range(x)]
        elif mode == "overlay":
            cur.rows += [(chg_kind[i], INSTRUMENTAL, "voz de B") for _ in range(x)]
        ch.bars = int(round(x * m_of(i))) if x else 0
        # compases sin graves antes de entrar
        drop = 0 if tr else max(int(p.drop_bars), 0)
        if mode == "break":
            drop = 0
        elif mode == "same" and not bridge and drop:
            kd = min(in_song(i, drop), max(cur.k1 - cur.take - 4, 0))
            for k in range(len(cur.rows) - kd, len(cur.rows)):
                cur.rows[k] = (cur.rows[k][0], _no_bass(cur.rows[k][1]), "sin graves")
            drop = int(round(kd * m_of(i)))
        elif mode == "ramp" and drop:
            kd = min(in_song(i, drop), x)
            for k in range(len(cur.rows) - kd, len(cur.rows)):
                cur.rows[k] = (cur.rows[k][0], _no_bass(cur.rows[k][1]), "sin graves")
            drop = int(round(kd * m_of(i)))
        elif bridge:
            drop = min(drop, bridge)
        else:
            drop = 0
        ch.drop = drop
        changes.append(ch)

        # la siguiente
        nb_n = nbs[nxt]
        k0 = take - bridge
        if nxt < n - 1:                       # la del medio: tal cual unos compases
            room = nb_n - 8
            b_max = max(8, room - take)
            nbb = int(p.b_bars) if p.b_bars else auto_run(tn, take, MID_MIN, MID_MAX)
            nbb = int(np.clip(nbb, 4, b_max))
            b_bars = nbb
            leg = Leg(nxt, k0, take, min(take + nbb, nb_n))
            rows = [(brg_kind[i], INSTRUMENTAL, "") for _ in range(bridge)]
            for k in range(max(len(rows) - drop, 0), len(rows)):
                rows[k] = (rows[k][0], _no_bass(rows[k][1]), "sin graves")
            leg.rows = rows + [(as_is[nxt], ("mix",), "") for _ in range(take, leg.k1)]
            legs.append(leg)
        else:                                 # la última: secciones como la B de «seq»
            leg = Leg(nxt, k0, take, nb_n)
            if bridge:
                bsecs = [R.Section(brg_kind[i], k0, take, INSTRUMENTAL)]
                bsecs = MX._drop_last(bsecs, drop)
            legs.append(leg)

    # ---- tiempos: las canciones que se colocan compás a compás (todas menos la última)
    lo_ = [0.0] * n                            # duración de un compás de la versión
    lo_[-1] = float(np.mean(np.diff(bts[-1]))) if nbs[-1] > 0 else an[-1].grid.bar
    for i in range(n - 2, -1, -1):
        lo_[i] = lo_[i + 1] if tm.modes[i] == "same" else \
            float(np.mean(np.diff(bts[i]))) / tm.M[i]
    t = 0.0
    lines: list[float] = []
    for i, leg in enumerate(legs[:-1]):
        bt, M = bts[i], tm.M[i]
        sub = int(round(M)) if M >= 1 else 1
        step = int(round(1 / M)) if M < 1 else 1
        native = tm.modes[i] != "same"
        d0 = an[i].bar_len_at(leg.k1 - 1) / M
        nl = legs[i + 1]
        if i + 1 == n - 1 or tm.modes[i + 1] != "same":
            d1 = an[i + 1].bar_len_at(nl.k0) / tm.M[i + 1]
        else:
            d1 = lo_[i + 1]
        f = M / sub                            # compases de la versión por tramo
        ramp = tm.modes[i] == "ramp"
        nramp = leg.x * sub if ramp else 0
        u = 0
        anchors = [(float(bt[leg.k0]), t)]
        for j, k in enumerate(range(leg.k0, leg.k1 + leg.x)):
            src = float(bt[k + 1] - bt[k])
            for h in range(sub):
                if ramp and k >= leg.k1:
                    u += 1
                    d = f / (1 / d0 + (1 / d1 - 1 / d0) * u / max(nramp, 1))
                elif native:
                    d = src / sub
                else:
                    d = M * lo_[i + 1] / sub
                t += d
                anchors.append((float(bt[k] + src * (h + 1) / sub), t))
        leg.anchors = anchors
        leg.amap = anchors[::sub]
        pts = [y for _, y in anchors]
        leg.lines = pts[::step] if step > 1 else pts
        lines += leg.lines[:-1]
        # partes (seguidas e iguales, juntas; la rampa, compás a compás)
        secs, j = [], 0
        while j < len(leg.rows):
            e = j + 1
            while e < len(leg.rows) and leg.rows[e] == leg.rows[j] and leg.rows[j][2] != "rampa":
                e += 1
            kind, st, note = leg.rows[j]
            s = R.Section(kind, leg.k0 + j, leg.k0 + e, st, note=note)
            s.src_start, s.src_end = float(bt[leg.k0 + j]), float(bt[leg.k0 + e])
            s.out_start = leg.amap[j][1]
            s.rate = (s.src_end - s.src_start) / max(leg.amap[e][1] - leg.amap[j][1], 1e-9)
            secs.append(s)
            j = e
        leg.secs = secs

    # ---- la última, a su tempo
    lg = legs[-1]
    btl = bts[-1]

    def place(secs_b, t0_):
        for s in secs_b:
            s.src_start, s.src_end = float(btl[s.b0]), float(btl[s.b1])
            s.rate, s.out_start = 1.0, t0_
            t0_ += s.length
        return t0_
    t_take = place(bsecs, t)
    trimmed = False
    if tr:
        nbb = int(p.b_bars) if p.b_bars else auto_run(t_last, lg.take, TR_MIN, TR_MAX)
        b_max = max(4, nbs[-1] - lg.take)
        nbb = int(np.clip(nbb, 4, b_max))
        b_bars = nbb
        e = min(lg.take + nbb, nbs[-1])
        trimmed = e < nbs[-1]
    else:
        # dónde acaba C (max_len) con A, B y los puentes de serie (mashup.DRAGGED)
        t_b = t_take
        q = MX._budget_params(p, "chain", {"a_bars": 0, "b_bars": 0,
                                           "bridge_bars": BRIDGE3_BARS, "bridge2_bars": -1})
        if q is not None:
            t_b = plan(tracks, q).t_take
        e = MX._tail_end(t_last, lg.take, t_b, 1.0, p)
        trimmed = e is not None
        e = e if e is not None else nbs[-1]
    tail = [R.Section(last_kind, lg.take, e, ("mix",))]
    if trimmed and p.outro_bars:
        tail += MX._inst(R._beat_outro(t_last, lg.take, e, int(p.outro_bars)))
    place(tail, t_take)
    bsecs = [s for s in bsecs + tail if s.b1 > s.b0]
    lg.k1 = e
    lg.secs = bsecs
    for i, ch in enumerate(changes):
        nl = legs[i + 1]
        ch.t1 = next(s.out_start for s in nl.secs if s.kind in KIND_OF["as_is"])
        x = next((s for s in legs[i].secs if s.kind in KIND_OF["change"]), None)
        if x is not None:
            ch.t0 = x.out_start
        elif ch.bridge:
            ch.t0 = nl.secs[0].out_start
        else:
            ch.t0 = ch.t1
    obars = np.concatenate([np.asarray(lines, float),
                            R.output_bars(btl, bsecs, end=True)])
    secs = [s for leg in legs for s in leg.secs]
    end_t = secs[-1].out_start + secs[-1].length
    for i, ch in enumerate(changes):
        if ch.mode == "same" and tm.M[i] != tm.M[i + 1]:
            warn.append("Una va a doble tempo que la otra: se cuadran contando el doble")
            break
    # hasta dónde se arrastra el final de A (y el de B) sin que cambie el paso a la
    # siguiente: compases para la rampa, el parón o la voz de B encima, y que el puente
    # siga (o siga sin estar)
    def can_end(i: int, k1: int) -> bool:
        if k1 > nbs[i]:
            return False
        if i == n - 1:                        # la B de la transición: con su final
            return not (trimmed and p.outro_bars) or k1 < nbs[i]
        leg, ch = legs[i], changes[i]
        if leg.x and k1 + leg.x > nbs[i]:
            return False
        if ch.mode == "same" and ch.req:
            return _bridge_ok(an[i], k1, in_song(i, ch.req), nbs[i]) == bool(ch.bridge)
        return True

    def span(i: int, start: int, now: int, top: int) -> tuple[int, int]:
        lo_, hi_ = now, now
        while hi_ < top and can_end(i, start + hi_ + 1):
            hi_ += 1
        while lo_ > 4 and can_end(i, start + lo_ - 1):
            lo_ -= 1
        return lo_, hi_
    n_now = legs[0].k1 - s_a
    a_min, a_max = span(0, s_a, n_now, max(a_max, n_now))
    b_min = 4
    if b_bars:
        k = 1 if not tr else n - 1
        b_min, b_max = span(k, legs[k].take, b_bars, max(b_max, b_bars))
    pl = ChainPlan("transition" if tr else "chain", legs, changes, tm, secs, obars,
                   s_a=s_a, a_bars=n_now, a_max=a_max, b_bars=b_bars,
                   b_max=b_max, a_min=a_min, b_min=b_min, t_take=t_take, trimmed=trimmed,
                   end_t=end_t, warnings=warn)
    return pl


# --------------------------------------------------------------------------- audio

def _place_win(v: np.ndarray, anchors: list, n: int, pre: float, post: float,
               semis: float = 0.0) -> tuple[int, np.ndarray]:
    """stretch.place solo en la ventana que ocupa (no un array de toda la versión):
    devuelve (muestra donde empieza, audio)."""
    if len(anchors) < 2:
        return 0, np.zeros((2, 0), np.float32)
    rate0 = (anchors[1][0] - anchors[0][0]) / max(anchors[1][1] - anchors[0][1], 1e-6)
    w0 = max(int((anchors[0][1] - pre / max(rate0, 0.25) - 0.5) * SR), 0)
    w1 = min(int((anchors[-1][1] + post * 4 + 0.5) * SR), n)
    sh = w0 / SR
    y = ST.place(v, [(a, b - sh) for a, b in anchors], semis, max(w1 - w0, 0), pre, post)
    return w0, y


def _fade_at(x: np.ndarray, j: int, up: bool) -> None:
    MX._fade_at(x, j, up)


def _leg_audio(t: R.Track, leg: Leg, n: int, first: bool, last_line: bool,
               mode_out: str | None, beat: float) -> tuple[int, np.ndarray]:
    """Una canción colocada compás a compás: su mezcla y, donde suena otra cosa (sin
    graves, solo la voz, la base del puente), sus stems; entra y sale en sus líneas de
    compás (12 ms antes del golpe)."""
    ctx = 2 * CF / SR + 0.02
    pre = 0.0 if first else ctx
    w0, y = _place_win(t.mix, leg.anchors, n, pre, ctx)
    m = y.shape[1]
    sub = max(1, (len(leg.anchors) - 1) // max(len(leg.amap) - 1, 1))
    j = 0
    rows = leg.rows
    while j < len(rows):
        st = rows[j][1]
        if st == ("mix",):
            j += 1
            continue
        e = j + 1
        while e < len(rows) and rows[e][1] == st:
            e += 1
        lo_s = max(leg.amap[j][0] - 1.0, 0.0)
        lo = int(round(lo_s * SR))
        src = R._source(t, st, False, lo, int(round((leg.amap[e][0] + 1.0) * SR)))
        part = [(a - lo / SR, b) for a, b in leg.anchors[j * sub:e * sub + 1]]
        w0b, yb = _place_win(src, part, n, ctx, ctx)
        seg = np.zeros_like(y)
        o0, o1 = max(w0b, w0), min(w0b + yb.shape[1], w0 + m)
        if o1 > o0:
            seg[:, o0 - w0:o1 - w0] = yb[:, o0 - w0b:o1 - w0b]
        mask = np.ones((1, m), np.float32)
        if j > 0:
            _fade_at(mask, int(round(leg.amap[j][1] * SR)) - w0, up=True)
        else:
            mask[:] = 1.0
        if e < len(rows):
            back = np.ones((1, m), np.float32)
            _fade_at(back, int(round(leg.amap[e][1] * SR)) - w0, up=False)
            mask *= back
        y = y * (1 - mask) + seg * mask
        j = e
    if mode_out == "ramp":
        # durante la rampa, los graves −12 dB (bajan en un pulso)
        r = leg.k1 - leg.k0 if leg.x else None
        if r is not None:
            from . import mixpreview as MP
            r0 = int(round(leg.amap[r][1] * SR)) - w0
            r1 = min(int(round(leg.amap[-1][1] * SR)) - w0 + CF, m)
            if r1 > r0 > 0:
                low, _ = MP._split(y[:, r0:r1], MX.RAMP_HZ)
                g = np.full(r1 - r0, 10 ** (MX.RAMP_BASS_DB / 20), np.float32)
                k = min(int(beat * SR), r1 - r0)
                g[:k] = np.linspace(1, g[0], k, dtype=np.float32)
                y[:, r0:r1] -= low * (1 - g)
    if not first:
        _fade_at(y, int(round(leg.anchors[0][1] * SR)) - w0, up=True)
    if last_line:
        _fade_at(y, int(round(leg.anchors[-1][1] * SR)) - w0, up=False)
    return w0, y


def _add(out: np.ndarray, w0: int, y: np.ndarray, g: float = 1.0) -> None:
    if w0 < 0:
        y, w0 = y[:, -w0:], 0
    k = min(y.shape[1], out.shape[1] - w0)
    if k > 0:
        out[:, w0:w0 + k] += y[:, :k] * np.float32(g)


def _bar_pos(obars, x: float) -> float:
    return MX._bar_pos(obars, x)


def _pickup(out: np.ndarray, t: R.Track, sec: R.Section, beat: float) -> None:
    """La anacrusa de una canción al entrar con su voz (como en mashup.py)."""
    pick = int(2 * beat * SR)
    a0 = int(round(sec.src_start * SR))
    pv = R._extract(t.stems["vocals"], a0 - pick, a0)
    ref = level_db(t.stems["vocals"], sec.src_start, sec.src_start + 4 * beat)
    if level_db(pv, 0, pv.shape[1] / SR) > ref - 18:
        env = np.linspace(0, 1, pick, dtype=np.float32) ** 2
        env[-F:] *= np.linspace(1, 0, F, dtype=np.float32)
        o = int(round(sec.out_start * SR)) - pick
        _add(out, o, pv * env)


def _voice_over(out: np.ndarray, v: np.ndarray, anchors: list, n: int, j_in: int,
                beat: float, g_ref: float, extra_db: float, j_out: int | None = None
                ) -> float:
    """Una voz encima de lo que ya suena (el puente o la voz de B sobre la base de A):
    entra en j_in, se apaga medio pulso después de su último compás (o corta en j_out)
    y queda VOCAL_REL por debajo de la base, sin alejarse más de 3 dB de g_ref."""
    if len(anchors) < 2:
        return g_ref
    ctx = 2 * CF / SR + 0.02
    post = 0.5 * beat
    w0, y = _place_win(v, anchors, n, ctx, post)
    _fade_at(y, j_in - w0, up=True)
    vrate = (anchors[-1][0] - anchors[0][0]) / max(anchors[-1][1] - anchors[0][1], 1e-6)
    if j_out is not None:
        _fade_at(y, j_out - w0, up=False)
    else:
        i_end = int(round(anchors[-1][1] * SR)) - C - w0
        k = int(round(post / vrate * SR))
        if 0 <= i_end < y.shape[1]:
            y[:, i_end + k:] = 0
            if k > 0:
                y[:, i_end:i_end + k] *= np.linspace(1, 0, k, dtype=np.float32)[:y.shape[1] - i_end] ** 2
    g0, g1 = j_in, int(round(anchors[-1][1] * SR))
    rule = g_ref
    if g1 - g0 > 2 * SR:
        lv = lufs(y[:, max(g0 - w0, 0):max(g1 - w0, 0)])
        lb = lufs(out[:, g0:g1])
        if np.isfinite(lv) and np.isfinite(lb):
            rule = lb + MX.VOCAL_REL - lv
    gain = g_ref + float(np.clip(rule - g_ref, -3, 3)) + extra_db
    _add(out, w0, y, 10 ** (gain / 20))
    return gain


def render(tracks: list[R.Track], p: MX.MashParams, master: bool = True,
           names: list[str] | None = None) -> MX.MashResult:
    """Tres canciones en fila, «Una base, dos voces» (mashup3base) o una transición. Si
    se pide «Una base, dos voces» y una voz tendría que estirarse más de un 8 %, va en
    fila con el aviso."""
    why = ""
    if MB.wanted(p) and len(tracks) == 3:
        nm = list(names or [t.title or "ABC"[i] for i, t in enumerate(tracks)])
        ok, why = MB.check([t.analysis.grid.bpm for t in tracks], p, nm)
        if ok:
            return MB.render(tracks, p, master, names)
    r = _render_chain(tracks, p, master, names)
    if why:
        r.warnings.insert(0, why)
    return r


def _render_chain(tracks: list[R.Track], p: MX.MashParams, master: bool = True,
                  names: list[str] | None = None) -> MX.MashResult:
    """Tres canciones en fila o una transición: cada canción en su sitio, los puentes y
    voces encima, la última tal cual y el final."""
    tracks = [t.pinned(p.clean_vocals and i < len(tracks) - 1) for i, t in enumerate(tracks)]
    pl = plan(tracks, p)
    tr = pl.structure == "transition"
    an = [t.analysis for t in tracks]
    names = list(names or [t.title or "ABC"[i] for i, t in enumerate(tracks)])
    legs, chs = pl.legs, pl.changes
    obars = np.asarray(pl.obars, float)
    beat_last = an[-1].grid.beat
    n = int(round(pl.end_t * SR)) + int(2 * beat_last * SR) + SR
    out = np.zeros((2, n), np.float32)

    # volumen: cada una como la última (como mucho ±6 dB), medida donde suena tal cual
    lg = legs[-1]
    sb = next(s for s in lg.secs if s.kind in KIND_OF["as_is"])
    b_lo, b_hi = int(sb.src_start * SR), int(min(sb.src_end, sb.src_start + 60) * SR)
    l_last = lufs(tracks[-1].mix[:, b_lo:b_hi])
    for leg in legs[:-1]:
        t = tracks[leg.i]
        bt = t.analysis.bar_times
        a_lo, a_hi = int(max(bt[leg.take], 0) * SR), int(bt[leg.k1] * SR)
        la = lufs(t.mix[:, a_lo:a_hi])
        leg.gain = float(np.clip(l_last - la, -MX.MATCH_DB, MX.MATCH_DB)) \
            if np.isfinite(la) and np.isfinite(l_last) else 0.0

    # 1. las canciones colocadas compás a compás
    for leg in legs[:-1]:
        i = leg.i
        w0, y = _leg_audio(tracks[i], leg, n, i == 0, True, chs[i].mode, an[i].grid.beat)
        _add(out, w0, y, 10 ** (leg.gain / 20))
        del y
    # 2. la última: el puente (su base) y su canción, a su tempo
    bsecs = lg.secs
    j_last = int(round(bsecs[0].out_start * SR))
    base = MX.render_base(tracks[-1], bsecs, lead=CF)
    _add(out, j_last - CF, base)
    del base
    # 3. la anacrusa de cada una al entrar con su voz
    for leg in legs[1:]:
        s = next(x for x in leg.secs if x.kind in KIND_OF["as_is"])
        if s.out_start > 0:
            _pickup(out, tracks[leg.i], s, an[leg.i].grid.beat)
    end = int(round(pl.end_t * SR))
    last = bsecs[-1]
    if last.kind == BEAT_OUTRO:
        kk = int(round(beat_last * SR))
        s1 = int(round(last.src_end * SR))
        tail = R._source(tracks[-1], INSTRUMENTAL, False, s1, s1 + kk)
        _add(out, end, tail * np.linspace(1, 0, kk, dtype=np.float32) ** 2)
        end += kk
    elif pl.trimmed:
        kk = min(int(round(beat_last * SR)), end)
        out[:, end - kk:end] *= np.linspace(1, 0, kk, dtype=np.float32) ** 2

    # 4. voces encima: el puente (la voz de la que sale sobre la base de la siguiente)
    #    o, en la transición casi al mismo tempo, la voz de B sobre la base de A
    gain_db = legs[0].gain + float(p.vocal_db)
    for i, ch in enumerate(chs):
        cur, nl = legs[i], legs[i + 1]
        t = tracks[i]
        if ch.mode == "same" and ch.bridge:
            v = t.clean_vocals() if p.clean_vocals else t.stems["vocals"]
            bt = t.analysis.bar_times
            ib = int(np.argmin(np.abs(obars - ch.t0)))
            m = pl.tempos.M[i] / pl.tempos.M[i + 1]
            # en compases de la versión: un compás de i son M[i] de la versión
            anchors = [(float(bt[cur.k1 + k]), _bar_pos(obars, ib + k * pl.tempos.M[i]))
                       for k in range(ch.vbars + 1) if cur.k1 + k < len(bt)]
            del m
            g = _voice_over(out, v, anchors, n, int(round(ch.t0 * SR)), t.analysis.grid.beat,
                            cur.gain, float(p.vocal_db))
            if i == 0:
                gain_db = g
        elif ch.mode == "overlay":
            tn = tracks[i + 1]
            v = tn.stems["vocals"]
            btn = tn.analysis.bar_times
            ib = int(np.argmin(np.abs(obars - ch.t0)))
            k0 = nl.take - TR_OVERLAY
            anchors = [(float(btn[k0 + k]), _bar_pos(obars, ib + k * pl.tempos.M[i + 1]))
                       for k in range(TR_OVERLAY + 1) if 0 <= k0 + k < len(btn)]
            _voice_over(out, v, anchors, n, int(round(ch.t0 * SR)), tn.analysis.grid.beat,
                        nl.gain, float(p.vocal_db), j_out=int(round(ch.t1 * SR)))

    out = MX._finish(out, end, p, master)
    labels = _labels(pl, names)
    bar_len = float((obars[-1] - obars[0]) / max(len(obars) - 1, 1))
    tempos = heard_tempos([a.grid.bpm for a in an], p)
    variable = len(tempos) > 1 or any(m != "same" for m in pl.tempos.modes) or an[-1].variable
    r = MX.MashResult(out, pl.sections, make_cues(tracks, pl, names), bar_len,
                      list(pl.warnings), [float(x) for x in obars], bool(variable), plan=pl,
                      labels=labels, vocal_gain_db=gain_db, key=an[-1].key,
                      bpm=float(an[-1].grid.bpm), scale=1.0,
                      bpm_from=tempos[0] if len(tempos) > 1 else 0.0)
    r.tempos = tempos
    r.names = names
    return R.trim_result(r, p, master)


def render_any(tracks: list[R.Track], p: MX.MashParams, master: bool = True,
               names: list[str] | None = None) -> MX.MashResult:
    """Un mashup de la lista: de dos canciones (mashup.render, igual que siempre), de
    tres o una transición."""
    if len(tracks) == 2 and p.kind != "transition":
        return MX.render(tracks[0], tracks[1], p, master, tuple(names) if names else None)
    return render(tracks, p, master, names)


CHANGE_NAMES = {"ramp": ("Cambio de tempo", "Rampa"), "break": ("Parón", "Parón"),
                "same": ("Cambio", "Cambio"), "cut": ("Cambio", "Cambio")}


def _change_label(mode: str, nxt: str) -> tuple[str, str]:
    if mode == "overlay":
        return (f"Voz de {nxt}", "Voz de B")
    return CHANGE_NAMES.get(mode, ("Cambio", "Cambio"))


def _labels(pl: ChainPlan, names: list[str]) -> dict:
    a = names[0]
    if pl.structure == "transition":
        b = names[1]
        return {MASH_A: (a, "A"), MASH_X: _change_label(pl.changes[0].mode, b),
                MASH_B: (f"Entra {b}", "Entra B"),
                BEAT_OUTRO: ("Final instrumental", "Final")}
    b, c = names[1], names[2]
    return {MASH_A: (a, "A"), MASH_X: _change_label(pl.changes[0].mode, b),
            MASH: (f"Voz de {a} sobre {b}", "Puente"),
            MASH_M: (f"Entra {b}", "Entra B"),
            MASH_X2: _change_label(pl.changes[1].mode, c),
            MASH2: (f"Voz de {b} sobre {c}", "Puente"),
            MASH_C: (f"Entra {c}", "Entra C"),
            BEAT_OUTRO: ("Final instrumental", "Final")}


def make_cues(tracks: list[R.Track], pl: ChainPlan, names: list[str]
              ) -> list[tuple[str, str, float]]:
    """Hot cues. Tres canciones: intro, voz de A, entra B, entra C y final (así A, B y C
    de rekordbox son las entradas de cada una). Transición: el principio, el cambio,
    entra B y el final (E y A = el principio, B = el cambio, C = entra B)."""
    secs = pl.sections
    first_out = lambda kinds: next((s for s in secs if s.kind in kinds), None)
    cues = []
    if pl.structure == "transition":
        cues.append(("full", names[0][:40], 0.0))
        x = first_out((MASH_X,))
        if x is not None:
            cues.append(("beat_outro", _change_label(pl.changes[0].mode, names[1])[1], x.out_start))
        sb = first_out((MASH_B,))
        if sb is not None:
            cues.append(("last_hook", f"Entra {names[1]}"[:40], sb.out_start))
    else:
        leg = pl.legs[0]
        amap = leg.amap
        t_of = lambda k: amap[int(np.clip(k - leg.k0, 0, len(amap) - 1))][1]
        if pl.s_a > leg.k0:
            cues.append((BEAT_INTRO, "Intro", 0.0))
        cues.append(("acapella", "Voz", t_of(pl.s_a)))
        for kinds, nm in (((MASH_M,), names[1]), ((MASH_C,), names[2])):
            s = first_out(kinds)
            if s is not None:
                cues.append(("last_hook", f"Entra {nm}"[:40], s.out_start))
    outro = first_out((BEAT_OUTRO,))
    if outro is not None:
        cues.append((BEAT_OUTRO, "Final instrumental", outro.out_start))
    return MX._cap_cues(cues)
