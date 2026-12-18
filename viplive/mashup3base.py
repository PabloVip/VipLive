"""Mashup de tres canciones «Una base, dos voces» (MashParams.structure = "base").

La forma de «La placita x Buenos genes x La noche de anoche» (de los mashups del propio
DJ: 5 de sus 14 son de tres canciones o más): la base (batería, bajo y melodía) de una
canción de principio a fin y, por turnos encima, la voz de cada una de las otras dos;
cambian en el «1» de una frase de 8 y al final entra la canción de la base con su voz:

  1. Intro          8 compases de la base con ritmo y sin voz (como «Voz de A sobre B»)
  2. 1.ª voz        la de la primera de las otras dos en la lista: su estrofa y su 1.er
                    estribillo (16–24 compases, en frases de 8; La placita: ~22)
  3. 2.ª voz        la otra: la frase que acaba con su 1.er estribillo limpio (16–24; ~24)
  4. Vuelve         (opcional, back_bars) el estribillo de la 1.ª voz otra vez
  5. Entra la base  con su voz, en el «1» de su estribillo, tal cual hasta el final (con
                    drop_bars sin graves antes, y acortada si pasa de max_len)

Las dos voces se colocan compás a compás en la rejilla de la base (stretch.place) y
cada una queda VOCAL_REL (−2,4 LU) por debajo de la base, como en «Voz de A sobre B».
Al pasar de una voz a otra: la que sale sigue medio pulso y se apaga, deja un eco corto
de su último pulso (fx.echo_out) y la que entra sube durante su anacrusa (un pulso).
Bajo las voces suena lo que hay en la base justo antes de donde entra con su voz; si no
le llega, vuelve atrás por frases (como el bucle de un DJ), siempre acabando ahí.

Un solo tempo, el de la base: solo se estiran las voces (70 y 140 BPM cuentan como el
mismo). Si alguna tuviera que cambiar más de un 8 % (MAX_STRETCH), no se hace: se avisa y
el mashup va seguido (A → B → C, mashup3.py). Las voces no se transportan solas
(MAX_SHIFT = 0); shift y shift2 las mueven a mano.

Qué canción es la base (base_song = −1, automático): la del tempo del medio, la que deja
a las otras dos más cerca de su tempo (así ninguna voz se estira mucho); si empatan, B,
la del medio de la lista. Las voces van en el orden de la lista.

Se llama «A x B x C (Mashup)» (un solo tempo) y los hot cues son E = el principio, A = la
1.ª voz, B = la 2.ª y C = lo que sigue (la vuelta de la 1.ª o la entrada de la base).

Solo numpy/scipy y stretch: se prueba sin Qt."""

from __future__ import annotations

from dataclasses import dataclass, field, replace

import numpy as np

from . import arrange as R
from . import fx
from . import mashup as MX
from .audio import SR, lufs

STRUCTURE = "base"         # MashParams.structure con tres canciones
MASH_V1 = "mashup_v1"      # la 1.ª voz sobre la base
MASH_V2 = "mashup_v2"      # la 2.ª voz sobre la base
MASH_VB = "mashup_vb"      # vuelve la 1.ª voz (su estribillo)
VOICE_KINDS = (MASH_V1, MASH_V2, MASH_VB)
BASE_UNDER = "base_under"  # (la base bajo las voces: solo en las pistas, lanes.py)
MASH_B = MX.MASH_B         # entra la canción de la base, con su voz
BEAT_INTRO, BEAT_OUTRO = R.BEAT_INTRO, R.BEAT_OUTRO
INSTRUMENTAL = R.INSTRUMENTAL

V_MIN, V_MAX = 16, 24      # compases de cada voz (de su canción): La placita 22 y 24
BACK_MAX = 16              # la vuelta de la 1.ª voz, hasta 16 compases
UNIT = 4                   # los bordes de las voces se mueven de frase en frase
ECHO_DB = -6.0             # el eco de la voz que sale, respecto a ella
ECHO_REPEATS, ECHO_FB = 4, 0.45
C, F = MX.C, MX.F
# lo que se arrastra en la vista de pistas, con su valor de serie: dónde acaba la base
# (max_len) se decide con estos (ver mashup.DRAGGED)
DRAGGED = {"intro_bars": MX.INTRO_BARS, "v1_bars": 0, "v2_bars": 0, "back_bars": 0}


def wanted(p) -> bool:
    """Si los ajustes piden «Una base, dos voces» (con tres canciones)."""
    return getattr(p, "structure", "") == STRUCTURE and getattr(p, "kind", "mashup") != "transition"


def base_index(bpms: list[float], p=None) -> int:
    """La canción que pone la base: la elegida o, en automático, la del tempo del medio
    (la que deja a las otras dos con menos estiramiento; si empatan, B)."""
    n = len(bpms)
    b = int(getattr(p, "base_song", -1)) if p is not None else -1
    if 0 <= b < n:
        return b

    def worst(i: int) -> float:
        return max(MX.tempo_plan(bpms[j], bpms[i]).diff for j in range(n) if j != i)
    return min(range(n), key=lambda i: (round(worst(i) * 200), i != 1, i))


def voices_of(n: int, bi: int) -> list[int]:
    return [i for i in range(n) if i != bi]


def check(bpms: list[float], p, names: list[str] | None = None) -> tuple[bool, str]:
    """(se puede, por qué no): cada voz a menos de un 8 % del tempo de la base."""
    if len(bpms) != 3:
        return False, ""
    bi = base_index(bpms, p)
    for i in voices_of(len(bpms), bi):
        tp = MX.tempo_plan(bpms[i], bpms[bi])
        if tp.far:
            nm = names[i] if names else "ABC"[i]
            return False, (f"«Una base, dos voces» no cabe: la voz de {nm} tendría que cambiar "
                           f"un {tp.diff * 100:.0f} % de tempo (como mucho un 8 %). Va seguida "
                           "(A → B → C)")
    return True, ""


def usable(bpms: list[float], p) -> bool:
    return wanted(p) and len(bpms) == 3 and check(bpms, p)[0]


# --------------------------------------------------------------------------- estructura

@dataclass
class Voice:
    """Una voz encima de la base: compases de su canción y dónde va en la versión."""
    i: int                 # canción
    kind: str              # MASH_V1, MASH_V2 o MASH_VB
    s: int                 # primer compás de la canción
    n: int                 # compases de la canción
    L: int                 # compases de la base (n · m)
    m: float               # compases de la base por compás de la voz (1, 2 o 0,5)
    rate: float            # velocidad de la voz
    at: int = 0            # compás de la versión donde entra
    lead: int = 0          # compases que canta antes de s (sobre el final de la intro)
    L_auto: int = 0        # sus compases de serie y hasta dónde se puede alargar
    L_max: int = 0
    semis: int = 0
    level: str = ""        # tono frente a la base: "same" | "good" | "clash" | ""


@dataclass
class BasePlan:
    base: int              # la canción de la base
    voices: list[Voice]
    sections: list
    obars: np.ndarray
    take: int              # compás de la base donde entra con su voz
    intro: int = 0
    drop: int = 0
    drop1: int = 0
    back_max: int = 0      # hasta dónde se puede alargar la vuelta de la 1.ª voz
    trimmed: bool = False
    end_t: float = 0.0
    warnings: list[str] = field(default_factory=list)
    structure: str = "base2"
    auto_base: bool = True


def _vocal_mean(a, k0: int, k1: int) -> float:
    vf = a.vocal_frac[max(k0, 0):max(k1, 0)]
    return float(np.mean(vf)) if len(vf) else 0.0


def _quad(n: float) -> int:
    """Compases de la base en frases de 4 (como poco 4)."""
    return max(4, 4 * int(round(n / 4)))


def first_voice(t: R.Track, p) -> tuple[int, int, int, int]:
    """La 1.ª voz: (compás donde empieza, compases de entrada, compases de serie, fin de
    su voz). Desde que canta (o su estribillo, con vocal_start="hook"), hasta el final
    de su 1.er estribillo en frases de 8 (16–24)."""
    a = t.analysis
    nb = len(a.bar_times) - 1
    s, lead = MX.phrase_start(t, int(np.clip(MX.vocal_start(t, p), 0, max(nb - 4, 0))))
    e = int(np.clip(a.last_vocal_bar + 1, s + 4, nb))
    n = V_MIN
    for _, r1 in R.chorus_runs(a):
        if r1 >= s + 12:
            n = int(np.clip(8 * round((r1 - s) / 8), V_MIN, V_MAX))
            break
    return s, lead, int(min(n, 4 * ((e - s) // 4) or 4)), e


def second_voice(t: R.Track) -> tuple[int, int, int]:
    """La 2.ª voz: (compás donde empieza, compases de serie, fin de su voz). La frase que
    acaba con su primer estribillo con la voz limpia (16–24 compases: entra con lo de
    antes del estribillo y acaba arriba); si antes no canta, desde el estribillo."""
    a = t.analysis
    nb = len(a.bar_times) - 1
    for r0, r1 in R.chorus_runs(a):
        if r1 > nb or _vocal_mean(a, r0, r1) < 0.4:
            continue
        n = int(np.clip(8 * int(np.ceil((r1 - r0) / 8)), V_MIN, V_MAX))
        s = r1 - n
        if s < 0 or _vocal_mean(a, s, r0) < 0.2:
            s = r0
        e = int(np.clip(a.last_vocal_bar + 1, s + 4, nb))
        return int(s), int(min(n, 4 * ((e - s) // 4) or 4)), e
    s, _ = MX.phrase_start(t, int(np.clip(a.first_vocal_bar, 0, max(nb - 4, 0))))
    e = int(np.clip(a.last_vocal_bar + 1, s + 4, nb))
    return int(s), int(min(V_MIN, 4 * ((e - s) // 4) or 4)), e


def _base_run(lo: int, hi: int, L: int) -> list[tuple[int, int]]:
    """L compases de la base que acaban en hi, de lo que hay entre lo y hi: si no llega,
    vuelve atrás a lo cada vez (el último trozo es entero; el primero, lo que falte)."""
    if L <= 0:
        return []
    span = max(hi - lo, 1)
    if L <= span:
        return [(hi - L, hi)]
    k, r = divmod(L, span)
    out = [(hi - r, hi)] if r else []
    return out + [(hi - span, hi)] * k


def _split_many(secs: list[R.Section], parts: list[tuple[int, str]]) -> list[R.Section]:
    """Las partes-compás seguidas, repartidas en tramos de (compases, tipo)."""
    bounds, acc = [], 0
    for n, kind in parts:
        bounds.append((acc, acc + n, kind))
        acc += n
    out, pos = [], 0
    for s in secs:
        nb = s.b1 - s.b0
        for lo, hi, kind in bounds:
            a, b = max(lo, pos), min(hi, pos + nb)
            if b > a:
                out.append(replace(s, kind=kind, b0=s.b0 + a - pos, b1=s.b0 + b - pos))
        pos += nb
    return out


def plan(tracks: list[R.Track], p) -> BasePlan:
    """Qué suena en cada compás (compases de la base) y dónde va cada voz."""
    bpms = [t.analysis.grid.bpm for t in tracks]
    bi = base_index(bpms, p)
    tb = tracks[bi]
    b = tb.analysis
    btb = np.asarray(b.bar_times, float)
    nbb = len(btb) - 1
    warn: list[str] = []
    first, _ = MX.beat_span(tb)
    vi = voices_of(len(tracks), bi)
    voices: list[Voice] = []
    shifts = [getattr(p, "shift", None), getattr(p, "shift2", None)]
    ends = []
    for k, i in enumerate(vi):
        t = tracks[i]
        a = t.analysis
        tp = MX.tempo_plan(a.grid.bpm, b.grid.bpm)
        m = float(tp.m)
        if k == 0:
            s, lead, n_auto, e = first_voice(t, p)
        else:
            (s, n_auto, e), lead = second_voice(t), 0
        ends.append(e)
        L_auto = _quad(n_auto * m)
        L_max = max(4, 4 * int((4 * ((e - s) // 4) or 4) * m // 4))
        L_auto = min(L_auto, L_max)
        want = int(getattr(p, ("v1_bars", "v2_bars")[k], 0) or 0)
        L = int(np.clip(want if want > 0 else L_auto, 4, L_max))
        n = max(1, int(round(L / m)))
        L = int(round(n * m))
        kp = MX.key_plan(a.camelot, b.camelot)
        semis = kp.semitones if shifts[k] is None else int(shifts[k])
        level = kp.level if shifts[k] is None else \
            MX.MP.key_match(MX.shift_camelot(a.camelot, semis), b.camelot)
        voices.append(Voice(i, (MASH_V1, MASH_V2)[k], s, n, L, m, float(tp.rate), lead=lead,
                            L_auto=L_auto, L_max=L_max, semis=semis, level=level))
        if not a.has_vocals:
            warn.append(f"No encuentro voz en {t.title or 'ABC'[i]}")
        if level == "clash":
            warn.append(f"Los tonos de la voz de {t.title or 'ABC'[i]} y la base chocan: si "
                        "desafina, muévela unos semitonos")
    # la vuelta: el estribillo de la 1.ª voz otra vez
    v1, a1 = voices[0], tracks[vi[0]].analysis
    hooks1 = [h for h in a1.hook_bars() if v1.s <= h < ends[0] - 4 and _vocal_mean(a1, h, h + 4) >= 0.3]
    s3 = int(hooks1[0]) if hooks1 else v1.s
    back_max = max(0, 4 * int(((ends[0] - s3) * v1.m) // 4))
    back_max = min(back_max, max(BACK_MAX, int(getattr(p, "back_bars", 0) or 0)))
    L3 = int(np.clip(int(getattr(p, "back_bars", 0) or 0), 0, back_max))
    if L3 >= 1:
        n3 = max(1, int(round(L3 / v1.m)))
        voices.append(Voice(v1.i, MASH_VB, s3, n3, int(round(n3 * v1.m)), v1.m, v1.rate,
                            semis=v1.semis, level=v1.level))
    if any(v.m != 1 for v in voices):
        warn.append("Una va a doble tempo que la otra: se cuadran contando el doble")

    # la base entra con su voz en el «1» de un estribillo: el primero con la base de las
    # dos voces de serie antes (como mucho 32 compases; con las de serie, no las
    # arrastradas: al alargar una voz la base entra en el mismo sitio)
    hooks_b = [h for h in b.hook_bars() if h < nbb - 4]
    need = min(voices[0].L_auto + voices[1].L_auto, 32)
    late = [h for h in hooks_b if h > first]
    cands = [h for h in hooks_b if h - first >= need] or ([max(late)] if late else []) or \
        [int(np.clip(max(b.first_vocal_bar, first), 0, max(nbb - 1, 0)))]
    take = int(cands[0])
    L = sum(v.L for v in voices)
    lo = take - 4 * ((take - first) // 4)
    if take - lo < 4:
        lo = max(take - 4, 0)
    hi = take if take > lo else min(take + 4, nbb)
    body = [R.Section(MX.MASH, b0, b1, INSTRUMENTAL, note="la base vuelve atrás" if j else "")
            for j, (b0, b1) in enumerate(_base_run(lo, hi, L))]
    s0 = body[0].b0 if body else take
    intro = max(int(p.intro_bars), 0)
    pre = [replace(s, kind=BEAT_INTRO) for s in
           MX._inst(R._beat_intro(tb, s0, take, intro))] if intro else []
    drop1 = min(max(int(getattr(p, "drop1_bars", 0) or 0), 0), sum(s.b1 - s.b0 for s in pre))
    pre = MX._drop_last(pre, drop1)
    body = _split_many(body, [(v.L, v.kind) for v in voices])
    drop = min(max(int(p.drop_bars), 0), L)
    body = MX._drop_last(body, drop)
    at = sum(s.b1 - s.b0 for s in pre)
    for v in voices:
        v.at = at
        at += v.L
    secs = MX._timeline([s for s in pre + body if s.b1 > s.b0] +
                        [R.Section(MASH_B, take, nbb, ("mix",))], btb)
    # si pasa de max_len, la base acaba tras un estribillo (con las partes de serie)
    t_b = secs[-1].out_start
    q = MX._budget_params(p, STRUCTURE, DRAGGED)
    if q is not None:
        t_b = next(s for s in plan(tracks, q).sections if s.kind == MASH_B).out_start
    e = MX._tail_end(tb, take, t_b, 1.0, p)
    trimmed = e is not None
    if trimmed:
        secs[-1] = R.Section(MASH_B, take, e, ("mix",))
        outro = MX._inst(R._beat_outro(tb, take, e, int(p.outro_bars))) if p.outro_bars else []
        secs = MX._timeline(secs + outro, btb)
    obars = R.output_bars(btb, secs, end=True)
    end_t = secs[-1].out_start + secs[-1].length
    return BasePlan(bi, voices, secs, obars, take, intro=sum(s.b1 - s.b0 for s in pre),
                    drop=drop, drop1=drop1, back_max=back_max, trimmed=trimmed, end_t=end_t,
                    warnings=warn, auto_base=not (0 <= int(getattr(p, "base_song", -1)) < 3))


# --------------------------------------------------------------------------- audio

def render(tracks: list[R.Track], p, master: bool = True,
           names: list[str] | None = None) -> MX.MashResult:
    """La base de una canción, las voces de las otras dos por turnos encima y la canción
    de la base al final."""
    from . import mashup3 as M3
    bpms = [t.analysis.grid.bpm for t in tracks]
    bi = base_index(bpms, p)
    tracks = [t.pinned(p.clean_vocals and i != bi) for i, t in enumerate(tracks)]
    pl = plan(tracks, p)
    names = list(names or [t.title or "ABC"[i] for i, t in enumerate(tracks)])
    tb = tracks[bi]
    b = tb.analysis
    secs, obars = pl.sections, np.asarray(pl.obars, float)
    beat_b = b.grid.beat
    n = int(round(pl.end_t * SR)) + int(2 * beat_b * SR) + SR

    # 1. la base, a su tempo: sus partes, la anacrusa de su voz al entrar y la cola
    base = MX.render_base(tb, secs)
    end = base.shape[1]
    out = np.zeros((2, n), np.float32)
    k = min(end, n)
    out[:, :k] = base[:, :k]
    sb = next(s for s in secs if s.kind == MASH_B)
    if sb.out_start > 0:
        M3._pickup(out, tb, sb, beat_b)
    last = secs[-1]
    if last.kind == BEAT_OUTRO:
        kk = int(round(beat_b * SR))
        s1 = int(round(last.src_end * SR))
        tail = R._source(tb, INSTRUMENTAL, False, s1, s1 + kk)
        M3._add(out, end, tail * np.linspace(1, 0, kk, dtype=np.float32) ** 2)
        end += kk
    elif pl.trimmed:
        kk = min(int(round(beat_b * SR)), end)
        out[:, end - kk:end] *= np.linspace(1, 0, kk, dtype=np.float32) ** 2

    # 2. las voces, cada una compás a compás en la rejilla de la base
    gains: list[float] = []
    for j, v in enumerate(pl.voices):
        t = tracks[v.i]
        a = t.analysis
        src = t.clean_vocals() if p.clean_vocals else t.stems["vocals"]
        bt = a.bar_times
        anchors = [(float(bt[v.s + q]), MX._bar_pos(obars, v.at + q * v.m))
                   for q in range(v.n + 1) if v.s + q < len(bt)]
        if len(anchors) < 2:
            gains.append(0.0)
            continue
        beat_v = a.grid.beat
        # anacrusa: la 1.ª, lo que canta antes del «1» (2 pulsos, o su compás de entrada);
        # las demás, un pulso (entran sobre el final de la anterior)
        if v.at <= 0:
            pre = 0.0
        elif j == 0:
            pre = v.lead * a.bar_len_at(v.s - 1) + 2 * beat_v
        else:
            pre = beat_v
        post = 0.5 * beat_v
        voc = MX.place_vocal(src, anchors, v.semis, n, pre, post)
        vrate = (anchors[-1][0] - anchors[0][0]) / max(anchors[-1][1] - anchors[0][1], 1e-6)
        i_in = int(round(anchors[0][1] * SR))
        if pre:
            k0 = max(i_in - int(round(pre / vrate * SR)), 0)
            k1 = min(k0 + int(round(beat_v / vrate * SR)), i_in)     # sube durante un pulso
            voc[:, :k0] = 0
            voc[:, k0:k1] *= np.linspace(0, 1, k1 - k0, dtype=np.float32) ** 2
        i_end = int(round(anchors[-1][1] * SR)) - C
        kb = int(round(beat_v / vrate * SR))
        changes = j + 1 < len(pl.voices)          # la sigue otra voz: deja un eco
        echo_src = voc[:, max(i_end - kb, 0):i_end].copy() if changes else None
        kp = int(round(post / vrate * SR))
        voc[:, i_end + kp:] = 0
        if kp > 0:
            voc[:, i_end:i_end + kp] *= np.linspace(1, 0, kp, dtype=np.float32)[:max(n - i_end, 0)] ** 2
        # volumen: VOCAL_REL LU por debajo de la base donde suenan juntas
        g0, g1 = i_in, int(round(anchors[-1][1] * SR))
        gain = 0.0
        if g1 - g0 > 2 * SR:
            lv, lb = lufs(voc[:, g0:g1]), lufs(base[:, g0:min(g1, base.shape[1])])
            if np.isfinite(lv) and np.isfinite(lb):
                gain = float(np.clip(lb + MX.VOCAL_REL - lv, -12, 12))
        gain += float(p.vocal_db)
        gains.append(gain)
        g = np.float32(10 ** (gain / 20))
        out += voc * g
        del voc
        if echo_src is not None and echo_src.shape[1] > 0:
            tail = fx.echo_out(echo_src, kb / SR, repeats=ECHO_REPEATS, feedback=ECHO_FB,
                               tail_beats=ECHO_REPEATS)
            M3._add(out, i_end, tail, float(g) * 10 ** (ECHO_DB / 20))
    del base

    out = MX._finish(out, end, p, master)
    lab = _labels(pl, names)
    r = MX.MashResult(out, secs, make_cues(pl, names), b.grid.bar, list(pl.warnings),
                      [float(x) for x in obars], bool(b.variable), plan=pl, labels=lab,
                      vocal_gain_db=gains[0] if gains else 0.0, key=b.key,
                      bpm=float(b.grid.bpm), scale=1.0)
    r.tempos = [float(b.grid.bpm)]
    r.names = names
    return R.trim_result(r, p, master)


def letter(i: int) -> str:
    return "ABC"[i] if 0 <= i < 3 else "?"


def _labels(pl: BasePlan, names: list[str]) -> dict:
    v1, v2 = pl.voices[0], pl.voices[1]
    return {BEAT_INTRO: ("Intro", "Intro"),
            MASH_V1: (f"Voz de {names[v1.i]}", f"Voz {letter(v1.i)}"),
            MASH_V2: (f"Voz de {names[v2.i]}", f"Voz {letter(v2.i)}"),
            MASH_VB: (f"Vuelve {names[v1.i]}", f"Vuelve {letter(v1.i)}"),
            MASH_B: (f"Entra {names[pl.base]}", f"Entra {letter(pl.base)}"),
            BASE_UNDER: (f"Base de {names[pl.base]}", "Base"),
            BEAT_OUTRO: ("Final instrumental", "Final")}


def make_cues(pl: BasePlan, names: list[str]) -> list[tuple[str, str, float]]:
    """Hot cues: la intro (E), cada voz (A = la 1.ª, B = la 2.ª, C = la vuelta o la
    entrada de la base), la entrada de la base y el final."""
    secs = pl.sections
    first = lambda kind: next((s for s in secs if s.kind == kind), None)
    cues = []
    if pl.intro:
        cues.append((BEAT_INTRO, "Intro", 0.0))
    for v in pl.voices:
        s = first(v.kind)
        if s is not None:
            word = "Vuelve" if v.kind == MASH_VB else "Voz de"
            cues.append(("acapella", f"{word} {names[v.i]}"[:40], s.out_start))
    s = first(MASH_B)
    if s is not None:
        cues.append(("last_hook", f"Entra {names[pl.base]}"[:40], s.out_start))
    s = first(BEAT_OUTRO)
    if s is not None:
        cues.append((BEAT_OUTRO, "Final instrumental", s.out_start))
    return MX._cap_cues(cues)
