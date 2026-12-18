"""La versión como pistas (al estilo de la Playlist de FL Studio): una fila por tipo de
parte (intro, voz, tema, final) con sus partes como clips, y debajo una fila por stem
(voz, batería, bajo, melodía) con dónde suena cada uno.

Solo datos (sin Qt): `lanes_for(result, params)` devuelve listas y diccionarios que la
interfaz pinta tal cual. Los tiempos, en segundos de la versión (con el tempo y el tono
ya cambiados, y en un mashup con la base estirada si va al tempo de la voz)."""

from __future__ import annotations

import numpy as np

from . import arrange as R
from .audio import SR

MASH, MASH_B = "mashup", "mashup_b"          # (los de mashup.py, sin importarlo)
MASH_A, MASH_X = "mashup_a", "mashup_x"      # «Primero A, luego B»: A tal cual / cambio
MASH_M, MASH_X2 = "mashup_m", "mashup_x2"    # tres canciones: B tal cual / cambio a C
MASH2, MASH_C = "mashup2", "mashup_c"        # …puente de B a C / entra C (mashup3.py)
MASH_V1, MASH_V2 = "mashup_v1", "mashup_v2"  # «Una base, dos voces»: cada voz sobre la base
MASH_VB = "mashup_vb"                        # …y la vuelta de la 1.ª (mashup3base.py)
VOICE_KINDS = (MASH_V1, MASH_V2, MASH_VB)
BASE_UNDER = "base_under"                    # (la base bajo las voces: solo en las pistas)

# (clave, nombre, tipos de parte que van en esa fila)
LIVE_LANES = [
    ("intro", "Intro", (R.INTRO, R.BEAT_INTRO, R.OPEN_INTRO)),
    ("voz", "Voz", (R.ACAPELLA,)),
    ("tema", "Tema", (R.FULL, R.LAST_HOOK)),
    ("final", "Final", (R.OUTRO, R.BEAT_OUTRO, R.TAIL)),
]
MASH_LANES = [
    ("a", "Tema A", (MASH_A, MASH_X)),          # solo en «Primero A, luego B»
    ("intro", "Intro", (R.BEAT_INTRO, R.INTRO)),
    ("voz", "Voz de A", (MASH, R.ACAPELLA)),
    ("tema", "Entra B", (MASH_B, R.FULL, R.LAST_HOOK)),
    ("final", "Final", (R.BEAT_OUTRO, R.OUTRO, R.TAIL)),
]
CHAIN_LANES = [                                 # tres canciones en fila
    ("a", "Tema A", (MASH_A, MASH_X)),
    ("voz", "Puentes", (MASH, MASH2)),
    ("b", "Tema B", (MASH_M, MASH_X2)),
    ("c", "Tema C", (MASH_C,)),
    ("final", "Final", (R.BEAT_OUTRO, R.OUTRO, R.TAIL)),
]
def base2_lanes(result) -> list:
    """«Una base, dos voces»: la intro, una fila por voz («Voz A», «Voz C»), la base (que
    también se ve debajo de las voces) y el final."""
    plan = getattr(result, "plan", None)
    vs = list(getattr(plan, "voices", None) or [])
    let = lambda k: "ABC"[vs[k].i] if k < len(vs) and 0 <= vs[k].i < 3 else ("1", "2")[k]
    return [("intro", "Intro", (R.BEAT_INTRO, R.INTRO)),
            ("v1", f"Voz {let(0)}", (MASH_V1, MASH_VB)),
            ("v2", f"Voz {let(1)}", (MASH_V2,)),
            ("tema", "Base", (MASH_B, BASE_UNDER, R.FULL, R.LAST_HOOK)),
            ("final", "Final", (R.BEAT_OUTRO, R.OUTRO, R.TAIL))]


# filas que salen aunque no tengan nada (así se ve que esa versión no lleva intro, p. ej.)
ALWAYS = {"intro", "tema", "final"}
LANE_COLORS = {"a": "#5fd3c6", "intro": "#4aa8ff", "voz": "#c084fc", "tema": "#e5e7eb",
               "final": "#ff6fae", "b": "#7dd87d", "c": "#e5e7eb", "v1": "#c084fc",
               "v2": "#5fd3c6"}

STEM_LANES = [("vocals", "Voz", "#c084fc"), ("drums", "Batería", "#ff8a5c"),
              ("bass", "Bajo", "#4aa8ff"), ("other", "Melodía", "#5fd38d")]
ALL_STEMS = tuple(k for k, _, _ in STEM_LANES)

_SHORT = {R.BEAT_INTRO: "Intro", R.INTRO: "Intro", R.OPEN_INTRO: "Intro", R.ACAPELLA: "Voz",
          R.FULL: "Tema",
          R.OUTRO: "Final", R.BEAT_OUTRO: "Final", R.TAIL: "Cola", R.LAST_HOOK: "Estribillo"}
EPS = 1e-3


def _stems_of(kind: str, stems: tuple[str, ...], note: str = "") -> tuple[str, ...]:
    """Los stems que suenan en una parte: («mix»,) son los cuatro; en el cuerpo de un
    mashup (y en sus puentes), la base de B y encima la voz de A; en la transición casi
    al mismo tempo, la base de A y encima la voz de B."""
    if tuple(stems) == ("mix",):
        return ALL_STEMS
    stems = tuple("drums" if s == R.HATS else s for s in stems)    # charles: la batería
    out = tuple(s for s in ALL_STEMS if s in stems)
    over = kind in (MASH, MASH2) + VOICE_KINDS or (kind == MASH_X and note == "voz de B")
    if over and "vocals" not in out:
        out = ("vocals",) + out
    return out


def _bar_times(result, secs_out: list[tuple]) -> list[float]:
    bt = [float(x) for x in (getattr(result, "bar_times", None) or [])]
    if len(bt) >= 2:
        return bt
    # sin compases guardados: los de tempo fijo desde el principio
    end = max((s + n for s, n, *_ in secs_out), default=0.0)
    bl = float(getattr(result, "bar_len", 0) or 2.0)
    return [float(x) for x in np.arange(0, end + bl / 2, bl)] if end > 0 else []


def _bar_at(bt: list[float], t: float) -> int:
    """Índice del compás de la versión que empieza más cerca de t."""
    if not bt:
        return 0
    return int(np.argmin(np.abs(np.asarray(bt) - t)))


def _merge(blocks: list[dict]) -> list[dict]:
    """Junta los tramos seguidos (o que se pisan) con el mismo aspecto."""
    out: list[dict] = []
    for b in sorted(blocks, key=lambda b: (b["fx"], b["start"])):
        last = out[-1] if out else None
        if last and last["fx"] == b["fx"] and b["start"] <= last["start"] + last["length"] + EPS \
                and last["note"] == b["note"]:
            end = max(last["start"] + last["length"], b["start"] + b["length"])
            last["length"] = end - last["start"]
        else:
            out.append(dict(b))
    return sorted(out, key=lambda b: (b["start"], b["fx"]))


def _effects(secs: list, bt: list[float], p, duration: float) -> list[tuple[str, float, float, str]]:
    """Capas que añade el montaje encima de las partes (stem, inicio, fin, nota): la
    batería de la intro (y lo que sigue bajo la voz apagándose) y el redoble antes del
    tema. Salen de los ajustes, igual que en arrange.render."""
    out = []
    if p is None or not secs:
        return out
    intro = [s for s in secs if s.kind == R.INTRO]
    full = next((s for s in secs if s.kind == R.FULL), None)
    if getattr(p, "intro_drums", "none") in ("half", "all") and intro and full \
            and secs[0].kind == R.INTRO:
        nbars = sum(s.b1 - s.b0 for s in intro)
        n_out = R.drums_out_bars(secs, p)
        first = nbars // 2 if p.intro_drums == "half" and nbars >= 4 else 0

        def at(k):
            return bt[k] if k < len(bt) else bt[-1]
        if bt and at(nbars) > at(first):
            out.append(("drums", at(first), at(nbars), "Batería de la intro"))
            if getattr(p, "intro_bass", False):
                out.append(("bass", at(first), at(nbars), "Bajo de la intro"))
        if bt and n_out and at(nbars + n_out) > at(nbars):
            out.append(("drums", at(nbars), at(nbars + n_out), "La batería se apaga"))
    # Hype Intro: la batería de la intro sigue debajo del principio de la canción
    under = next((s for s in secs if s.kind == R.FULL and getattr(s, "under", 0)), None)
    if under is not None and bt and any(s.kind == R.BEAT_INTRO for s in secs):
        k = _bar_at(bt, under.out_start)
        e = min(k + under.under, len(bt) - 1)
        if bt[e] > bt[k]:
            out.append(("drums", bt[k], bt[e], "La batería de la intro sigue debajo"))
    # stop en el «1»: el instrumental da su golpe y deja una cola de eco
    if getattr(p, "beat_stop", False) and bt:
        for s, nxt in zip(secs, secs[1:]):
            if s.kind == R.FULL and nxt.kind == R.OUTRO:
                k = _bar_at(bt, nxt.out_start)
                e = min(k + 1, len(bt) - 1)
                if bt[e] > bt[k]:
                    for st in R.INSTRUMENTAL:
                        out.append((st, bt[k], bt[e], "El ritmo para en el «1» y deja eco"))
    if getattr(p, "build", "none") == "roll" and full is not None and full.out_start > 0 and bt:
        d = _bar_at(bt, full.out_start)
        k = max(d - max(int(p.build_bars), 1), 0)
        if bt[d] > bt[k]:
            out.append(("drums", bt[k], bt[d], "Redoble"))
    return out


def lanes_for(result, params=None, colors: dict | None = None) -> dict:
    """Las pistas de una versión montada.

    Devuelve {"lanes": [...], "stems": [...], "bars": [...], "duration": s, "mashup": bool}:
    - lanes: {"key", "name", "color", "clips": [{"kind", "label", "short", "start",
      "length", "bars", "color", "stems"}]} (partes seguidas del mismo tipo, juntas).
    - stems: {"key", "name", "color", "blocks": [{"start", "length", "fx", "note"}]};
      fx = capa de efecto (batería de la intro, redoble, la cola del final).
    - bars: inicios de compás de la versión (s), con el final de la última parte.
    params: los LiveParams con que se montó (para las capas de efectos; sin ellos, solo
    las partes)."""
    colors = colors or {}
    if result is None:
        return {"lanes": [], "stems": [], "bars": [], "duration": 0.0, "mashup": False}
    secs = list(result.sections or [])
    labels = getattr(result, "labels", None) or {}
    mashup = bool(labels) or any(s.kind in (MASH, MASH_B) for s in secs)
    scale = float(getattr(result, "scale", 1.0) or 1.0)
    audio = getattr(result, "audio", None)
    duration = float(audio.shape[1] / SR) if audio is not None and audio.ndim == 2 else 0.0

    # cada parte en la versión: (inicio, duración, sección)
    # (en float de Python: los numpy.float64 no le llegan a QML como números y los clips
    # no se pintaban)
    spans = [(float(s.out_start * scale), float(s.length * scale), s) for s in secs]
    if spans:
        duration = float(max(duration, spans[-1][0] + spans[-1][1]))
    bt = _bar_times(result, spans)

    chain = any(s.kind in (MASH_M, MASH_C) for s in secs)
    base2 = any(s.kind in VOICE_KINDS for s in secs)
    lane_def = base2_lanes(result) if base2 else CHAIN_LANES if chain else \
        MASH_LANES if mashup else LIVE_LANES
    lane_of = {k: key for key, _, kinds in lane_def for k in kinds}
    lanes = [{"key": key, "name": name, "color": LANE_COLORS[key], "clips": []}
             for key, name, _ in lane_def]
    by_key = {ln["key"]: ln for ln in lanes}
    last = None
    for start, length, s in spans:
        if last is not None and last["kind"] == s.kind and \
                abs(last["start"] + last["length"] - start) < 0.05:
            last["length"] = start + length - last["start"]
            last["bars"] += s.b1 - s.b0
            last["stems"] = sorted(set(last["stems"]) | set(_stems_of(s.kind, s.stems, s.note)),
                                   key=ALL_STEMS.index)
            continue
        if s.kind in labels:
            label, short = labels[s.kind]
        else:
            label, short = R.SECTION_NAMES.get(s.kind, s.kind), _SHORT.get(s.kind, s.kind)
            if s.kind == R.FULL and any(x.kind == R.LAST_HOOK for x in secs):
                label = "Estrofa y estribillo"      # la corta: hasta el salto al último
        last = {"kind": s.kind, "label": label, "short": short, "start": start,
                "length": length, "bars": int(s.b1 - s.b0),
                "color": colors.get(s.kind, "#e5e7eb"),
                "stems": list(_stems_of(s.kind, s.stems, s.note))}
        by_key[lane_of.get(s.kind, "tema")]["clips"].append(last)
    if base2:
        # la base sigue debajo de cada voz: en su fila, un clip por voz (así, al arrastrar
        # el borde de una voz, la base se alarga con ella)
        under = [dict(c, kind=BASE_UNDER, label=labels.get(BASE_UNDER, ("Base", "Base"))[0],
                      short="Base", color=colors.get(BASE_UNDER, LANE_COLORS["tema"]),
                      stems=[st for st in c["stems"] if st != "vocals"])
                 for key in ("v1", "v2") for c in by_key[key]["clips"]]
        by_key["tema"]["clips"] = sorted(by_key["tema"]["clips"] + under,
                                         key=lambda c: c["start"])
    # en el live con intro y tema, también la fila de la voz sin voz (arrastrada a 0
    # compases): ahí está su borde para sacarla otra vez (partdrag)
    always = ALWAYS | ({"voz"} if not mashup and isinstance(params, R.LiveParams)
                       and getattr(params, "kind", "live") == "live"
                       and any(s.kind == R.INTRO for s in secs)
                       and any(s.kind == R.FULL for s in secs) else set())
    # «Primero A, luego B» no tiene intro de la base: A empieza con la suya
    if any(s.kind == MASH_A for s in secs):
        always = always - {"intro"}
        # sin puente (bridge_bars = 0): su fila, con el borde para sacarlo (partdrag)
        plan = getattr(result, "plan", None)
        if getattr(plan, "mode", "") == "same" and params is not None \
                and getattr(params, "bridge_bars", None) == 0:
            always = always | {"voz"}
        # tres canciones con un puente a 0 compases: igual (mashup3.Change)
        if any(getattr(ch, "mode", "") == "same" and not getattr(ch, "want", 1)
               and getattr(ch, "bridge_max", 0) > 0
               for ch in getattr(plan, "changes", None) or []):
            always = always | {"voz"}
    lanes = [ln for ln in lanes if ln["clips"] or ln["key"] in always]
    for ln in lanes:
        if ln["clips"]:
            ln["color"] = ln["clips"][0]["color"] if colors else ln["color"]

    # stems: lo que suena en cada parte, la cola tras la última y las capas de efectos
    blocks: dict[str, list[dict]] = {k: [] for k in ALL_STEMS}
    for start, length, s in spans:
        for st in _stems_of(s.kind, s.stems, s.note):
            hats = st == "drums" and R.HATS in s.stems      # (Open Show) sin bombo
            blocks[st].append({"start": start, "length": length, "fx": hats,
                               "note": "Charles (sin bombo)" if hats else ""})
    if spans:
        start, length, s = spans[-1]
        end = start + length
        if duration - end > 0.05:
            for st in _stems_of(s.kind, s.stems, s.note):
                blocks[st].append({"start": end, "length": duration - end, "fx": True,
                                   "note": "Cola del final"})
    live_p = params if isinstance(params, R.LiveParams) and not mashup else None
    for st, t0, t1, note in _effects(secs if scale == 1.0 else [], bt, live_p, duration):
        blocks[st].append({"start": t0, "length": t1 - t0, "fx": True, "note": note})
    stems = [{"key": k, "name": n, "color": c, "blocks": _merge(blocks[k])}
             for k, n, c in STEM_LANES]
    return {"lanes": lanes, "stems": stems, "bars": bt, "duration": duration,
            "mashup": mashup}
