"""Alargar y acortar las partes arrastrando sus bordes (como recortar un clip en la
Playlist de FL Studio), en vez de contar compases en Ajustes.

Solo datos (sin Qt): `edges(result, params, ...)` dice qué bordes de la versión se
pueden arrastrar, dónde están (segundos y compás de la versión), cuánto se pueden mover
(en compases de la versión) y, con `Edge.apply(d)`, qué ajustes cambian si se mueve d
compases. La interfaz solo pinta y cuadra el ratón a las líneas de compás; vuelve a
montar al soltar.

Dos maneras de mover un borde, según lo que suena a cada lado:

- «ripple» (el borde derecho de una parte que sale de otro sitio: la intro en bucle, el
  tema antes del final instrumental, el final): esa parte se alarga o se acorta y lo de
  después no cambia, solo se desplaza. Así, alargar la intro 4 compases retrasa todo 4.
- «roll» (dos partes seguidas en el original, como la voz con melodía → el tema → el
  final a capela del live, o el borde izquierdo de una parte): se mueve el punto donde
  se pasa de una a otra; lo demás se queda en su sitio. Alargar el final a capela por la
  izquierda acorta el tema lo mismo.

Qué cambia cada borde (d > 0: hacia la derecha):

  Live mashup
    intro_end    borde derecho de la Intro (ripple)       intro_bars + d
    voz_start    borde izquierdo de la Voz (roll)         intro_bars + d, start_bar + d,
                                                          acapella_bars − d  (voz desde
                                                          más tarde; la intro la cubre)
    tema_start   borde izquierdo del Tema sin Voz (roll)  intro_bars + d, start_bar + d
    voz_end      Voz | Tema (roll)                        acapella_bars + d
    final_start  Tema | Final (roll)                      outro_bars − d (end_bar, su fin)
    final_end    borde derecho del Final (ripple)         outro_bars + d y end_bar + d
                 (con «el final sale del último estribillo» pasa a «los últimos compases
                 cantados» hasta end_bar: suena lo mismo, pero ya no se busca el estribillo)
  Extended
    intro_end    (ripple)  intro_bars + d                 tema_start (roll) intro_bars + d,
                                                                            start_bar + d
    · con su propio final (outro_bars = 0, lo de serie):
    tema_end     (ripple)  body_end = fin + d (hasta el final del tema; más a la izquierda
                           se corta antes y se apaga en 2 pulsos; el bucle de ritmo
                           automático del final solo va con el final entero)
    · con final instrumental (outro_bars > 0):
    tema_end     (ripple)  end_bar + d
    final_start  (roll)    end_bar + d, outro_bars − d    final_end (ripple) outro_bars + d
    Con el tema recortado (body_cut, Clásico) Tema | Final mueve el corte:
    final_start  (roll)    body_end + d, outro_bars − d   (el final a capela empieza ahí:
                                                           lo que sigue tras el corte)
    final_end    (ripple)  outro_bars + d                 (y los demás bordes fijan el
                                                           corte en body_end)
  Hype Intro
    intro_end    (ripple)  intro_bars + d (la canción sigue entera desde su principio;
                           a 0 compases, su borde se queda al principio)
    · Hype extendida (el estribillo otra vez, «Otra vez» en la fila del tema):
    repeat_end   borde derecho de «Otra vez» (ripple): repeat_bars + d, con el salto
                 fijo (repeat_at = donde está): se repite desde d compases antes y lo de
                 después solo se desplaza. A 0 compases no se repite nada y su borde se
                 queda en la fila del tema, donde estaba el salto, para sacarlo otra vez.
    repeat_at    Tema | Otra vez: dónde se vuelve atrás (repeat_at + d, el mismo largo):
                 la versión dura lo mismo
  Corta
    intro_end    (ripple)  intro_bars + d                 final_end (ripple) outro_bars + d
    body_end     borde derecho del último estribillo (ripple): body_end + d
    final_start  (roll)    body_end + d, outro_bars − d
  Mashup
    intro_end    (ripple)  intro_bars + d
    a_bars       Voz de A | Entra B (ripple): a_bars (en compases de A; con doble tempo,
                 cada compás de A son 2 de la versión)
    final_end    (ripple, «Solo esta voz» o B acortada)  outro_bars + d
  Mashup «Primero A, luego B»
    a_bars       borde derecho de A tal cual (ripple): a_bars (compases de A, como arriba);
                 el puente o la rampa y B se desplazan
    bridge       borde derecho del puente (ripple): bridge_bars + d (0–16; a 0, corte seco,
                 y su borde se queda donde acaba A para sacarlo otra vez)
    final_end    (ripple, B acortada)  outro_bars + d

  Tres canciones «Una base, dos voces» (mashup3base; compases de la base, de 4 en 4)
    intro_end    borde derecho de la Intro (ripple)  intro_bars + d (a 0, su borde se
                 queda al principio)
    v1           borde derecho de la 1.ª voz (ripple)  v1_bars + d (4 … hasta donde canta)
    v2           borde derecho de la 2.ª voz (ripple)  v2_bars + d
    back         borde derecho de la vuelta de la 1.ª voz (ripple)  back_bars + d (0–16; a
                 0, su borde se queda donde acaba la 2.ª, en la fila de la 1.ª)
    final_end    (ripple, la base acortada)  outro_bars + d
    La base entra con su voz donde lo haría con las voces de serie y dónde acaba por
    max_len se decide con las partes de serie: cada arrastre es un «ripple» exacto.

  Tres canciones (A, B y C en fila) y Transición
    a_bars       borde derecho de A tal cual (ripple), como en «Primero A, luego B»
    bridge       borde derecho del puente de A a B (ripple): bridge_bars + d (0–16)
    b_bars       borde derecho de B tal cual (ripple): b_bars (la del medio de tres, o la
                 B de la transición antes de su final instrumental)
    bridge2      borde derecho del puente de B a C (ripple): bridge2_bars + d
    final_end    (ripple)  outro_bars + d (hasta 0)
    Un puente o el final arrastrados a 0 dejan su borde (en su fila: donde acaba la que
    sale, o al final) para sacarlos otra vez. Los límites de A, B y los puentes son los
    que no cambian el paso a la siguiente (la rampa o el parón necesitan sus compases; el
    puente, voz de la que sale), así cada arrastre es un «ripple» exacto: la siguiente
    entra donde estaba (se elige con el puente de serie) y dónde acaba C por max_len se
    decide con las partes de serie (lo arrastrado no cuenta).

Una parte que se ha arrastrado hasta 0 compases (la intro del live si hay voz detrás, la
de la corta y la del mashup; la voz del live detrás de la intro) no tiene clip, pero
sigue teniendo su borde (`zero`): al principio de la versión para la intro y donde entra
el tema para la voz, para sacarla otra vez arrastrando (intro_bars = d, acapella_bars = d).

En los mashups cada arrastre es un «ripple» exacto: dónde entra B (o la siguiente) se
elige con la voz de A y el puente de serie, no con los arrastrados, y dónde acaba B si
la versión pasa de max_len, con las partes de serie (mashup.DRAGGED); así, alargar A o el
puente 4 compases alarga la versión 4 compases y nada más (puede pasar de max_len).

No se arrastran (no hay un ajuste limpio): el salto de la versión corta, dónde entra B en
el mashup, el principio de la primera parte y el final de una versión que acaba con la
canción (para eso están el Inicio y el Fin). Mover la fuente de un clip sin cambiar su
duración («slip» de FL) tampoco: salvo voz_start / tema_start, que es justo eso para
la voz (empieza más tarde en la canción), cambiaría lo que suena en otras partes.

El Inicio y el Fin (trim_start / trim_end) se guardan en compases desde el principio y
desde el final: al alargar o acortar una parte se quedan a los mismos compases de su
borde (alargar la intro con el Inicio en el compás 5 deja ver esos compases de más)."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable

import numpy as np

from . import arrange as R

MASH, MASH_B = "mashup", "mashup_b"          # (los de mashup.py, sin importarlo)
MASH_A, MASH_X = "mashup_a", "mashup_x"
MASH_M, MASH_X2, MASH2, MASH_C = "mashup_m", "mashup_x2", "mashup2", "mashup_c"
MASH_V1, MASH_V2, MASH_VB = "mashup_v1", "mashup_v2", "mashup_vb"   # (mashup3base)
BRIDGE_MAX = 16                               # el puente: 0–16 compases (medido 0–27)
MAX_BARS = 32                                 # como los pasos de Ajustes (o lo que ya haya)
EPS = 0.05                                    # s: dos bordes en el mismo sitio

_LANE = {MASH_A: "a", MASH_X: "a", MASH_M: "b", MASH_X2: "b", MASH2: "voz", MASH_C: "c",
         MASH_V1: "v1", MASH_VB: "v1", MASH_V2: "v2",
         R.INTRO: "intro", R.BEAT_INTRO: "intro", R.ACAPELLA: "voz",
         MASH: "voz",
         R.FULL: "tema", R.LAST_HOOK: "tema", R.REPEAT: "tema", MASH_B: "tema",
         R.OUTRO: "final", R.BEAT_OUTRO: "final", R.TAIL: "final"}
_SHORT = {R.INTRO: "Intro", R.BEAT_INTRO: "Intro", R.ACAPELLA: "Voz",
          R.FULL: "Tema",
          R.LAST_HOOK: "Estribillo", R.REPEAT: "Otra vez", R.OUTRO: "Final",
          R.BEAT_OUTRO: "Final",
          R.TAIL: "Cola", MASH: "Voz", MASH_B: "Entra B", MASH_A: "A", MASH_X: "Cambio",
          MASH_M: "Entra B", MASH_X2: "Cambio", MASH2: "Puente", MASH_C: "Entra C",
          MASH_V1: "Voz", MASH_V2: "Voz", MASH_VB: "Vuelve"}


@dataclass
class Clip:
    """Partes seguidas del mismo tipo (un clip de la vista de pistas)."""
    kind: str
    b0: int                 # compases del original (de la primera y la última parte)
    b1: int
    bars: int               # compases que suena en la versión
    t0: float               # segundos de la versión
    t1: float

    @property
    def lane(self) -> str:
        return _LANE.get(self.kind, "tema")


@dataclass
class Edge:
    id: str
    t: float                       # dónde está (s de la versión entera)
    bar: int                       # su línea de compás (índice en arrange.version_bars)
    mode: str                      # "ripple" | "roll"
    name: str                      # la parte que se ajusta («Intro», «Final»…)
    value: int                     # sus compases ahora
    sign: int                      # +1: crece hacia la derecha (borde derecho); −1: izquierdo
    lo: int                        # cuánto se puede mover (compases de la versión)
    hi: int
    handles: list[dict]            # dónde se coge en la vista de pistas: fila, lado y clip
    wave: bool = True              # también en la cinta de partes de la onda
    unit: int = 1                  # se mueve de unit en unit compases
    apply_fn: Callable[[int], dict] = field(default=None, repr=False)
    zero: bool = False             # la parte está a 0 compases (no hay clip): se saca
                                   # arrastrando desde este borde

    def clamp(self, d: int) -> int:
        d = int(np.clip(int(round(d)), self.lo, self.hi))
        if self.unit > 1:
            d = int(np.clip(self.unit * round(d / self.unit), self.lo, self.hi))
        return d

    def apply(self, d: int) -> dict:
        """Los ajustes que cambian si el borde se mueve d compases ({} si no se mueve)."""
        d = self.clamp(d)
        return self.apply_fn(d) if d else {}

    def to_dict(self) -> dict:
        return {"id": self.id, "t": self.t, "bar": self.bar, "mode": self.mode,
                "name": self.name, "value": self.value, "sign": self.sign, "lo": self.lo,
                "hi": self.hi, "unit": self.unit, "wave": self.wave, "zero": self.zero,
                "handles": [dict(h) for h in self.handles]}


def clips_of(result) -> list[Clip]:
    """Las partes de la versión como clips (igual que lanes.lanes_for)."""
    scale = float(getattr(result, "scale", 1.0) or 1.0)
    out: list[Clip] = []
    for s in result.sections or []:
        t0, t1 = float(s.out_start * scale), float((s.out_start + s.length) * scale)
        if out and out[-1].kind == s.kind and abs(out[-1].t1 - t0) < EPS:
            c = out[-1]
            c.b1, c.bars, c.t1 = s.b1, c.bars + s.b1 - s.b0, t1
            continue
        out.append(Clip(s.kind, int(s.b0), int(s.b1), int(s.b1 - s.b0), t0, t1))
    return out


def _labels(result) -> dict:
    lab = getattr(result, "labels", None) or {}
    return {k: v[1] for k, v in lab.items()}


def edges(result, params, analysis=None, voice_analysis=None) -> list[Edge]:
    """Los bordes que se pueden arrastrar en la versión montada `result` con `params`
    (sin recortar: la que se ve en la onda). analysis: el de la canción (el de la base
    en un mashup), con el que se montó. voice_analysis: el de la voz (mashup)."""
    if result is None or params is None or not getattr(result, "sections", None):
        return []
    clips = clips_of(result)
    if not clips:
        return []
    bt = R.version_bars(result.bar_times)
    names = {**_SHORT, **_labels(result)}

    def bar_of(t: float) -> int:
        return int(np.argmin(np.abs(np.asarray(bt) - t))) if bt else 0

    def handle(c: Clip, side: str) -> dict:
        return {"lane": c.lane, "side": side, "name": names.get(c.kind, c.kind),
                "value": c.bars, "t0": c.t0, "t1": c.t1, "zero": c.bars == 0}

    out: list[Edge] = []

    def add(id_, at: float, mode, main: Clip, sign, lo, hi, fn, hs, wave=True, unit=1):
        lo, hi = int(min(lo, 0)), int(max(hi, 0))
        if lo == hi == 0:
            return
        out.append(Edge(id_, float(at), bar_of(at), mode, names.get(main.kind, main.kind),
                        main.bars, sign, lo, hi, hs, wave, unit, fn, main.bars == 0))

    plan = getattr(result, "plan", None)
    if plan is not None and getattr(plan, "structure", "over") == "base2":
        _base2_edges(clips, params, plan, add, handle)
    elif plan is not None and getattr(plan, "structure", "over") in ("chain", "transition"):
        _chain_edges(clips, params, plan, add, handle)
    elif plan is not None and getattr(plan, "structure", "over") == "seq":
        _seq_edges(clips, params, plan, voice_analysis, add, handle)
    elif plan is not None:
        _mash_edges(clips, params, plan, voice_analysis, add, handle)
    elif getattr(params, "kind", "live") == "extended":
        _extended_edges(clips, params, analysis, add, handle)
    elif getattr(params, "kind", "live") == "short":
        _short_edges(clips, params, analysis, add, handle)
    elif getattr(params, "hype_intro", False):
        _hype_edges(clips, params, analysis, add, handle)
    else:
        _live_edges(clips, params, analysis, add, handle)
    # en la cinta de la onda, un solo agarre por borde (el primero)
    seen: list[float] = []
    for e in out:
        if e.wave and any(abs(e.t - x) < EPS for x in seen):
            e.wave = False
        if e.wave:
            seen.append(e.t)
    return out


def _none(kind: str, at: Clip, end: bool = False) -> Clip:
    """Una parte a 0 compases (arrastrada hasta desaparecer), pegada al principio (o al
    final) del clip `at`: su borde se coge ahí para sacarla otra vez."""
    b, t = (at.b1, at.t1) if end else (at.b0, at.t0)
    return Clip(kind, b, b, 0, t, t)


def _find(clips, *kinds) -> list[Clip]:
    return [c for c in clips if c.kind in kinds]


def _cap(v: int) -> int:
    return max(MAX_BARS, v)


def _nb(a, clips) -> int:
    return len(a.bar_times) - 1 if a is not None else max(c.b1 for c in clips)


def _live_edges(clips, p, a, add, handle):
    nb = _nb(a, clips)
    intro = _find(clips, R.INTRO)
    voz = _find(clips, R.ACAPELLA)
    full = _find(clips, R.FULL)
    outro = _find(clips, R.OUTRO)
    m = sum(c.bars for c in intro)
    A = sum(c.bars for c in voz)
    F = sum(c.bars for c in full)
    O = sum(c.bars for c in outro)
    voice_mode = p.vocal_start != "hook"
    # Con el tema recortado (body_cut, Clásico) su corte se fija al mover cualquier otro
    # borde: si no, el corte automático podría caer en otra frase.
    cut = full[-1].b1 if getattr(p, "body_cut", False) and outro and full else None
    pin = {"body_end": cut} if cut is not None else {}

    # Intro → (ripple) lo de después se desplaza
    if intro and len(clips) > len(intro):
        c = intro[-1]
        add("intro_end", c.t1, "ripple", c, 1, (0 if A else 1) - m, _cap(m) - m,
            lambda d: {"intro_bars": m + d, **pin}, [handle(c, "end")])
    elif not intro and voz and clips[0] is voz[0]:
        # sin intro (se arrastró a 0 compases; con voz detrás): se saca desde el principio
        c = _none(R.INTRO, clips[0])
        add("intro_end", c.t0, "ripple", c, 1, 0, _cap(0),
            lambda d: {"intro_bars": d, **pin}, [handle(c, "end")])
    # Voz desde más tarde (o antes) en la canción: la intro cubre lo que falta
    if voz and intro and voice_mode:
        c, sb = voz[0], voz[0].b0
        add("voz_start", c.t0, "roll", c, -1, max(-m, -sb), min(A - 1, _cap(m) - m),
            lambda d: {"intro_bars": m + d, "start_bar": sb + d, "acapella_bars": A - d,
                       **pin},
            [handle(c, "start")], wave=False)
    elif not voz and intro and full and voice_mode:
        c, sb = full[0], full[0].b0
        add("tema_start", c.t0, "roll", c, -1, max(1 - m, -sb), min(F - 1, _cap(m) - m),
            lambda d: {"intro_bars": m + d, "start_bar": sb + d, **pin},
            [handle(c, "start")], wave=False)
    # Voz | Tema: dónde entra el tema (seguido en el original)
    if voz and full:
        c = voz[-1]
        add("voz_end", c.t1, "roll", c, 1, (0 if m else 1) - A, F - 1,
            lambda d: {"acapella_bars": A + d, **pin},
            [handle(c, "end"), handle(full[0], "start")])
    elif not voz and intro and full and intro[-1].t1 > full[0].t0 - EPS:
        # sin voz (se arrastró a 0 compases detrás de la intro): se saca en su fila desde
        # donde entra el tema, que empieza igual de tarde
        c = _none(R.ACAPELLA, full[0])
        add("voz_end", c.t0, "roll", c, 1, 0, F - 1,
            lambda d: {"acapella_bars": d, **pin}, [handle(c, "end")])
    if cut is not None:
        _cut_final_edges(clips, p, nb, full, outro, cut, add, handle)
        return
    # Tema | Final: dónde empieza el final a capela (su fin se queda). Se guarda como
    # «los últimos compases cantados» hasta end_bar: con «el último estribillo» (si lo
    # encontró) el final es el mismo, pero ya no se busca al cambiar sus compases.
    if outro:
        c = outro[0]
        out_b, eb = c.b0, outro[-1].b1
        prev = next((x for x in reversed(clips) if x.t1 <= c.t0 + 1e-3), None)
        last = {"outro_source": "last"} if p.outro_source != "last" else {}
        # el tema no puede empezar después de donde entra (ni quedarse sin compases)
        if full:
            drop = voz[-1].b1 if voz else full[0].b0
            if not voz and not intro:       # el tema desde el principio: entra en sb
                sb = R._vocal_start_bar(a, p) if a is not None else p.start_bar
                drop = int(np.clip(sb, 0, eb - 1))
            lo = max(drop, full[0].b0 + 1) - out_b
        else:
            lo = 0
        if prev is not None:
            hs = [handle(c, "start")] + ([handle(prev, "end")] if prev.kind == R.FULL else [])
            add("final_start", c.t0, "roll", c, -1, lo, O - 1,
                lambda d: {"outro_bars": O - d, "end_bar": eb, **last}, hs)
        add("final_end", outro[-1].t1, "ripple", outro[-1], 1, 1 - O,
            min(_cap(O) - O, nb - eb),
            lambda d: {"outro_bars": O + d, "end_bar": eb + d, **last},
            [handle(outro[-1], "end")])


def _cut_final_edges(clips, p, nb, full, outro, cut, add, handle):
    """Tema | Final y el fin del Final de un live con el tema recortado (body_cut). El
    borde Tema | Final mueve el corte (body_end) y el final a capela empieza ahí mismo
    (con «lo que sigue tras el corte», seguido en el original); su fin se queda. Con el
    final del estribillo o de los últimos compases, pasa a «los últimos compases
    cantados» hasta donde acaba ahora (suena igual)."""
    c = outro[0]
    o1 = outro[-1].b1
    O = sum(x.bars for x in outro)
    nxt = p.outro_source == "next"
    prev = next((x for x in reversed(clips) if x.t1 <= c.t0 + 1e-3), None)
    if prev is not None:
        hs = [handle(c, "start")] + ([handle(prev, "end")] if prev.kind == R.FULL else [])
        # (con los últimos compases, el final a capela no puede empezar antes del compás 0)
        lo = full[0].b0 + 1 - cut if nxt else max(full[0].b0 + 1 - cut, O - o1)
        add("final_start", c.t0, "roll", c, -1, lo, O - 1,
            lambda d: {"body_end": cut + d, "outro_bars": O - d,
                       **({} if nxt else {"outro_source": "last", "end_bar": o1})}, hs)
    # (con el primer estribillo, que puede ir antes de que entre el tema, se queda en
    # el estribillo: pasar a «los últimos compases cantados» con end_bar ahí recortaría
    # también la voz del principio, que no puede acabar después de end_bar)
    keep = nxt or p.outro_source == "hook"
    add("final_end", outro[-1].t1, "ripple", outro[-1], 1, 1 - O,
        min(_cap(O) - O, nb - o1),
        lambda d: {"outro_bars": O + d, "body_end": cut,
                   **({} if keep else {"outro_source": "last", "end_bar": o1 + d})},
        [handle(outro[-1], "end")])


def _hype_edges(clips, p, a, add, handle):
    """Hype Intro: la intro de ritmo se alarga o se acorta (ripple), en la extendida los
    bordes del estribillo que se repite y, si lleva final a capela, sus bordes como en
    el live."""
    nb = _nb(a, clips)
    intro = _find(clips, R.BEAT_INTRO)
    outro = _find(clips, R.OUTRO)
    m = sum(c.bars for c in intro)
    if intro and len(clips) > len(intro):
        c = intro[-1]
        add("intro_end", c.t1, "ripple", c, 1, -m, _cap(m) - m,
            lambda d: {"intro_bars": m + d}, [handle(c, "end")])
    elif not intro:                         # sin intro: se saca desde el principio
        c = _none(R.BEAT_INTRO, clips[0])
        add("intro_end", c.t0, "ripple", c, 1, 0, _cap(0),
            lambda d: {"intro_bars": d}, [handle(c, "end")])
    if getattr(p, "hype_extend", False):
        _repeat_edges(clips, p, a, add, handle)
    if outro:
        c = outro[0]
        O = sum(x.bars for x in outro)
        eb = outro[-1].b1
        prev = next((x for x in reversed(clips) if x.t1 <= c.t0 + 1e-3), None)
        if prev is not None and prev.kind == R.FULL:
            add("final_start", c.t0, "roll", c, -1, prev.b0 + 1 - c.b0, O - 1,
                lambda d: {"outro_bars": O - d, "end_bar": eb},
                [handle(c, "start"), handle(prev, "end")])
        add("final_end", outro[-1].t1, "ripple", outro[-1], 1, 1 - O,
            min(_cap(O) - O, nb - eb),
            lambda d: {"outro_bars": O + d, "end_bar": eb + d}, [handle(outro[-1], "end")])


def _repeat_edges(clips, p, a, add, handle):
    """Hype extendida: el borde derecho del tramo repetido (ripple, repeat_bars) y el de
    su izquierda (dónde se salta atrás, repeat_at). Los dos fijan el salto y el largo:
    así, arrastrar uno no hace que lo automático elija otro estribillo."""
    full = _find(clips, R.FULL)
    rep = _find(clips, R.REPEAT)
    if not full:
        return
    s0 = full[0].b0
    end = full[-1].b1                       # donde acaba la canción (o empieza el final)
    hi_x = end - R.REPEAT_TAIL
    if rep:
        c = rep[0]
        x, n = c.b1, c.bars
        add("repeat_end", c.t1, "ripple", c, 1, -n, min(_cap(n), x - s0) - n,
            lambda d: {"repeat_bars": n + d, "repeat_at": x}, [handle(c, "end")])
        prev = full[0]
        if prev.t1 <= c.t0 + 1e-3:
            add("repeat_at", c.t0, "roll", c, -1, s0 + n - x, hi_x - x,
                lambda d: {"repeat_at": x + d, "repeat_bars": n},
                [handle(c, "start"), handle(prev, "end")], wave=False)
        return
    # sin tramo repetido (arrastrado a 0): su borde, en la fila del tema, donde estaba el
    # salto (o al final del 1.er estribillo si nunca se arrastró)
    x = p.repeat_at
    if x is None and a is not None:
        runs = [r for r in R.chorus_runs(a) if r[0] >= s0 and r[1] <= hi_x]
        x = runs[0][1] if runs else None
    c = next((f for f in full if f.b0 < (x or -1) <= f.b1), None)
    if c is None or x is None or x - s0 < 1:
        return
    bt = a.bar_times if a is not None else None
    if bt is not None and bt[c.b1] > bt[c.b0]:
        t = c.t0 + (bt[x] - bt[c.b0]) * (c.t1 - c.t0) / (bt[c.b1] - bt[c.b0])
    else:
        t = c.t0 + (x - c.b0) * (c.t1 - c.t0) / max(c.bars, 1)
    z = Clip(R.REPEAT, x, x, 0, t, t)
    add("repeat_end", t, "ripple", z, 1, 0, min(_cap(0), x - s0),
        lambda d: {"repeat_bars": d, "repeat_at": x}, [handle(z, "end")])


def _extended_edges(clips, p, a, add, handle):
    nb = _nb(a, clips)
    intro = _find(clips, R.BEAT_INTRO)
    full = _find(clips, R.FULL)
    outro = _find(clips, R.BEAT_OUTRO)
    if not full:
        return
    m = sum(c.bars for c in intro)
    O = sum(c.bars for c in outro)
    sb, eb = full[0].b0, full[-1].b1
    F = eb - sb
    if intro:
        c = intro[-1]
        add("intro_end", c.t1, "ripple", c, 1, 1 - m, _cap(m) - m,
            lambda d: {"intro_bars": m + d}, [handle(c, "end")])
        F0 = full[0].b1 - sb
        add("tema_start", full[0].t0, "roll", full[0], -1, max(1 - m, -sb),
            min(F0 - 1, _cap(m) - m),
            lambda d: {"intro_bars": m + d, "start_bar": sb + d},
            [handle(full[0], "start")], wave=False)
    if not getattr(p, "outro_bars", 0):
        # con su propio final: el borde derecho del tema lo corta antes (body_end); el
        # bucle de ritmo que se pone solo al final no se arrastra
        last = full[-1]
        end = last.b1
        add("tema_end", last.t1, "ripple", last, 1, sb + 1 - end, nb - end,
            lambda d: {"body_end": end + d}, [handle(last, "end")])
        return
    if outro:
        add("tema_end", full[-1].t1, "ripple", full[-1], 1, 1 - F, nb - eb,
            lambda d: {"end_bar": eb + d}, [handle(full[-1], "end")])
        add("final_start", outro[0].t0, "roll", outro[0], -1, 1 - F, min(O - 1, nb - eb),
            lambda d: {"end_bar": eb + d, "outro_bars": O - d}, [handle(outro[0], "start")],
            wave=False)
        add("final_end", outro[-1].t1, "ripple", outro[-1], 1, 1 - O, _cap(O) - O,
            lambda d: {"outro_bars": O + d}, [handle(outro[-1], "end")])


def _short_edges(clips, p, a, add, handle):
    nb = _nb(a, clips)
    intro = _find(clips, R.BEAT_INTRO)
    body = _find(clips, R.FULL, R.LAST_HOOK)
    outro = _find(clips, R.BEAT_OUTRO)
    if not body:
        return
    m = sum(c.bars for c in intro)
    O = sum(c.bars for c in outro)
    last = body[-1]
    end = last.b1
    if intro:
        c = intro[-1]
        add("intro_end", c.t1, "ripple", c, 1, -m, _cap(m) - m,
            lambda d: {"intro_bars": m + d}, [handle(c, "end")])
    else:                                   # sin intro: se saca desde el principio
        c = _none(R.BEAT_INTRO, clips[0])
        add("intro_end", c.t0, "ripple", c, 1, 0, _cap(0),
            lambda d: {"intro_bars": d}, [handle(c, "end")])
    lo = last.b0 + 1 - end
    add("body_end", last.t1, "ripple", last, 1, lo, nb - end,
        lambda d: {"body_end": end + d}, [handle(last, "end")])
    if outro:
        add("final_start", outro[0].t0, "roll", outro[0], -1, lo, min(O - 1, nb - end),
            lambda d: {"body_end": end + d, "outro_bars": O - d}, [handle(outro[0], "start")],
            wave=False)
        add("final_end", outro[-1].t1, "ripple", outro[-1], 1, 1 - O, _cap(O) - O,
            lambda d: {"outro_bars": O + d}, [handle(outro[-1], "end")])


def _mash_edges(clips, p, plan, va, add, handle):
    intro = _find(clips, R.BEAT_INTRO)
    voz = _find(clips, MASH)
    outro = _find(clips, R.BEAT_OUTRO)
    i = sum(c.bars for c in intro)
    if intro and len(clips) > len(intro):
        c = intro[-1]
        add("intro_end", c.t1, "ripple", c, 1, -i, _cap(i) - i,
            lambda d: {"intro_bars": i + d}, [handle(c, "end")])
    elif not intro:                          # sin intro: se saca desde el principio
        c = _none(R.BEAT_INTRO, clips[0])
        add("intro_end", c.t0, "ripple", c, 1, 0, _cap(0),
            lambda d: {"intro_bars": d}, [handle(c, "end")])
    if voz and plan.take is not None and any(c.kind == MASH_B for c in clips):
        c = voz[-1]
        n = sum(x.bars for x in voz)
        m = float(plan.tempo.m) or 1.0
        e_a = None
        if va is not None:
            nba = len(va.bar_times) - 1
            e_a = int(np.clip(va.last_vocal_bar + 1, plan.s_a + 4, nba))
        a_max = max(4, 4 * ((e_a - plan.s_a) // 4)) if e_a is not None else max(plan.a_bars, 48)
        lo, hi = int(round(4 * m)) - n, int(round(a_max * m)) - n

        def a_fn(d, n=n, m=m, a_max=a_max):
            return {"a_bars": int(np.clip(round((n + d) / m), 4, a_max))}
        add("a_bars", c.t1, "ripple", c, 1, lo, hi, a_fn, [handle(c, "end")],
            unit=max(1, int(round(m))))
    if outro:
        O = sum(c.bars for c in outro)
        add("final_end", outro[-1].t1, "ripple", outro[-1], 1, 1 - O, _cap(O) - O,
            lambda d: {"outro_bars": O + d}, [handle(outro[-1], "end")])


def _a_max(plan, va) -> int:
    """Compases de A que puede durar su voz (hasta donde deja de cantar)."""
    if va is None:
        return max(plan.a_bars, 48)
    nba = len(va.bar_times) - 1
    e_a = int(np.clip(va.last_vocal_bar + 1, plan.s_a + 4, nba))
    return max(4, 4 * ((e_a - plan.s_a) // 4))


def _seq_edges(clips, p, plan, va, add, handle):
    a_part = _find(clips, MASH_A)
    bridge = _find(clips, MASH)
    outro = _find(clips, R.BEAT_OUTRO)
    m = float(plan.tempo.m) or 1.0
    if a_part and len(clips) > len(a_part):
        c = a_part[-1]
        n_a, a_max = int(plan.a_bars), _a_max(plan, va)
        if plan.bridge:                       # que le quede voz a A para el puente
            a_max = max(n_a, a_max - int(np.ceil(plan.bridge / m)))
        x = plan.ramp or plan.brk
        if x and va is not None:              # y compases de A para la rampa o el parón
            nba = len(va.bar_times) - 1
            a_max = max(min(n_a, a_max), min(a_max, nba - int(np.ceil(x / m)) - plan.s_a))
        lo, hi = int(round((4 - n_a) * m)), int(round((a_max - n_a) * m))

        def a_fn(d, n_a=n_a, m=m, a_max=a_max):
            return {"a_bars": int(np.clip(n_a + round(d / m), 4, a_max))}
        add("a_bars", c.t1, "ripple", c, 1, lo, hi, a_fn, [handle(c, "end")],
            unit=max(1, int(round(m))))
    if bridge:
        c = bridge[-1]
        n = sum(x.bars for x in bridge)
        add("bridge", c.t1, "ripple", c, 1, -n, max(BRIDGE_MAX, n) - n,
            lambda d: {"bridge_bars": n + d}, [handle(c, "end")])
    elif a_part and plan.mode == "same" and not getattr(p, "bridge_bars", 0) \
            and len(clips) > len(a_part):
        # sin puente (arrastrado a 0: corte seco): su borde se queda donde acaba A, en su
        # fila, para sacarlo otra vez
        c = _none(MASH, a_part[-1], end=True)
        add("bridge", c.t0, "ripple", c, 1, 0, BRIDGE_MAX,
            lambda d: {"bridge_bars": d}, [handle(c, "end")], wave=False)
    if outro:
        O = sum(c.bars for c in outro)
        add("final_end", outro[-1].t1, "ripple", outro[-1], 1, 1 - O, _cap(O) - O,
            lambda d: {"outro_bars": O + d}, [handle(outro[-1], "end")])


def _chain_edges(clips, p, plan, add, handle):
    """Tres canciones en fila y la transición (mashup3): el final de A tal cual, el de
    cada puente, el de B tal cual y el del final instrumental (todos «ripple»: lo de
    después se desplaza). Los límites salen del plan (a_min/a_max, b_min/b_max y los de
    cada puente): hasta donde el paso a la siguiente no cambia. Un puente o el final a 0
    compases dejan su borde (en su fila) para sacarlos otra vez."""
    M = list(plan.tempos.M)
    changes = list(getattr(plan, "changes", []) or [])
    a_part = _find(clips, MASH_A)
    if a_part and len(clips) > len(a_part):
        c = a_part[-1]
        n_a, m = int(plan.a_bars), M[0]
        a_lo = min(int(getattr(plan, "a_min", 4)), n_a)
        a_hi = max(int(plan.a_max), n_a)
        lo, hi = int(round((a_lo - n_a) * m)), int(round((a_hi - n_a) * m))

        def a_fn(d, n_a=n_a, m=m, a_lo=a_lo, a_hi=a_hi):
            return {"a_bars": int(np.clip(n_a + round(d / m), a_lo, a_hi))}
        add("a_bars", c.t1, "ripple", c, 1, lo, hi, a_fn, [handle(c, "end")],
            unit=max(1, int(round(m))))
    mid = _find(clips, MASH_M) if plan.structure == "chain" else _find(clips, MASH_B)
    for i, (kind, key, eid) in enumerate(((MASH, "bridge_bars", "bridge"),
                                          (MASH2, "bridge2_bars", "bridge2"))):
        ch = changes[i] if i < len(changes) else None
        br = _find(clips, kind)
        # el primer puente no arrastra al segundo (que con −1 va «como el primero»)
        keep = {"bridge2_bars": int(p.bridge_bars)} \
            if key == "bridge_bars" and getattr(p, "bridge2_bars", 0) < 0 else {}
        if br:
            c = br[-1]
            n = sum(x.bars for x in br)
            b_lo = int(getattr(ch, "bridge_lo", 0)) if ch is not None else 0
            b_hi = max(int(getattr(ch, "bridge_max", BRIDGE_MAX)), n) if ch is not None \
                else max(BRIDGE_MAX, n)
            add(eid, c.t1, "ripple", c, 1, min(b_lo, n) - n, b_hi - n,
                lambda d, n=n, key=key, keep=keep: {key: n + d, **keep}, [handle(c, "end")])
        elif ch is not None and ch.mode == "same" and not ch.want and ch.bridge_max > 0:
            # sin puente (arrastrado a 0: corte seco): su borde se queda donde acaba la
            # que sale, en la fila de los puentes, para sacarlo otra vez
            prev = a_part if i == 0 else _find(clips, MASH_M)
            if prev:
                z = _none(kind, prev[-1], end=True)
                add(eid, z.t0, "ripple", z, 1, 0, int(ch.bridge_max),
                    lambda d, key=key, keep=keep: {key: d, **keep}, [handle(z, "end")],
                    wave=False)
    if mid and plan.b_bars and (plan.structure == "chain" or len(clips) > len(mid)
                                or _find(clips, R.BEAT_OUTRO)):
        c = mid[-1]
        k = 1 if plan.structure == "chain" else len(M) - 1
        n_b, m = int(plan.b_bars), M[k]
        b_lo = min(int(getattr(plan, "b_min", 4)), n_b)
        b_hi = max(int(plan.b_max), n_b)
        lo, hi = int(round((b_lo - n_b) * m)), int(round((b_hi - n_b) * m))

        def b_fn(d, n_b=n_b, m=m, b_lo=b_lo, b_hi=b_hi):
            return {"b_bars": int(np.clip(n_b + round(d / m), b_lo, b_hi))}
        add("b_bars", c.t1, "ripple", c, 1, lo, hi, b_fn, [handle(c, "end")],
            unit=max(1, int(round(m))))
    outro = _find(clips, R.BEAT_OUTRO)
    if outro:
        O = sum(c.bars for c in outro)
        add("final_end", outro[-1].t1, "ripple", outro[-1], 1, -O, _cap(O) - O,
            lambda d: {"outro_bars": O + d}, [handle(outro[-1], "end")])
    elif getattr(plan, "trimmed", False) and not getattr(p, "outro_bars", 0):
        # sin final (arrastrado a 0): su borde se queda al final, para sacarlo otra vez
        z = _none(R.BEAT_OUTRO, clips[-1], end=True)
        add("final_end", z.t1, "ripple", z, 1, 0, _cap(0),
            lambda d: {"outro_bars": d}, [handle(z, "end")])


def _base2_edges(clips, p, plan, add, handle):
    """«Una base, dos voces» (mashup3base): la intro, cada voz y la vuelta de la 1.ª
    (todos «ripple», de frase en frase) y el final instrumental si la base se acorta."""
    intro = _find(clips, R.BEAT_INTRO)
    i = sum(c.bars for c in intro)
    if intro and len(clips) > len(intro):
        c = intro[-1]
        add("intro_end", c.t1, "ripple", c, 1, -i, _cap(i) - i,
            lambda d: {"intro_bars": i + d}, [handle(c, "end")])
    elif not intro:                          # sin intro: se saca desde el principio
        c = _none(R.BEAT_INTRO, clips[0])
        add("intro_end", c.t0, "ripple", c, 1, 0, _cap(0),
            lambda d: {"intro_bars": d}, [handle(c, "end")])
    voices = {v.kind: v for v in plan.voices}
    for kind, key, eid in ((MASH_V1, "v1_bars", "v1"), (MASH_V2, "v2_bars", "v2")):
        part, v = _find(clips, kind), voices.get(kind)
        if not part or v is None:
            continue
        c = part[-1]
        n, top = int(v.L), max(int(v.L_max), int(v.L))
        add(eid, c.t1, "ripple", c, 1, min(4 - n, 0), top - n,
            lambda d, n=n, key=key: {key: n + d}, [handle(c, "end")], unit=4)
    back = _find(clips, MASH_VB)
    top = int(getattr(plan, "back_max", 0))
    if back:
        c = back[-1]
        n = sum(x.bars for x in back)
        add("back", c.t1, "ripple", c, 1, -n, max(top, n) - n,
            lambda d, n=n: {"back_bars": n + d}, [handle(c, "end")], unit=4)
    elif top >= 4 and _find(clips, MASH_V2):
        # sin vuelta (0 compases): su borde se queda donde acaba la 2.ª voz, en la fila
        # de la 1.ª, para sacarla
        z = _none(MASH_VB, _find(clips, MASH_V2)[-1], end=True)
        add("back", z.t0, "ripple", z, 1, 0, top, lambda d: {"back_bars": d},
            [handle(z, "end")], wave=False, unit=4)
    outro = _find(clips, R.BEAT_OUTRO)
    if outro:
        O = sum(c.bars for c in outro)
        add("final_end", outro[-1].t1, "ripple", outro[-1], 1, -O, _cap(O) - O,
            lambda d: {"outro_bars": O + d}, [handle(outro[-1], "end")])
    elif getattr(plan, "trimmed", False) and not getattr(p, "outro_bars", 0):
        z = _none(R.BEAT_OUTRO, clips[-1], end=True)
        add("final_end", z.t1, "ripple", z, 1, 0, _cap(0),
            lambda d: {"outro_bars": d}, [handle(z, "end")])


def find(edge_list: list[Edge], id_: str) -> Edge | None:
    return next((e for e in edge_list if e.id == id_), None)
