"""Arrastrar los bordes de las partes de un mashup (de dos, de tres y la transición) es un
«ripple» exacto: el borde queda donde se suelta, la versión cambia justo lo arrastrado,
y volver atrás deja lo mismo. (Los fuzzers de la revisión, con
canciones de juguete en vez de las del DJ.)

Lo que se arreglaba:
- «Primero A, luego B»: dónde entra B dependía del puente (acortarlo de 8 a 4 la
  adelantaba a otro estribillo; la versión cambiaba 24 compases). Ahora B entra donde lo
  haría con el puente de serie.
- «Voz de A sobre B»: con la voz de A más corta que 16 compases, B entraba en otro
  estribillo. Ahora, donde lo haría con la voz de serie.
- Con B (o C) acortada por max_len, dónde acaba se decidía con lo arrastrado (cabía un
  estribillo menos, o uno más). Ahora con las partes de serie (mashup.DRAGGED).
- Tres canciones y transición: el puente, el segundo puente y el final a 0 compases
  perdían su borde; el borde de A pasaba 2 compases de lo que se podía montar con rampa;
  la B de la transición llegaba hasta su final y perdía el final instrumental."""

import sys
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

pytest.importorskip("python_stretch")
from viplive import arrange as R  # noqa: E402
from viplive import lanes as LN  # noqa: E402
from viplive import mashup as MX  # noqa: E402
from viplive import mashup3 as M3  # noqa: E402
from viplive import partdrag as PD  # noqa: E402

from test_mashup import synth_track  # noqa: E402
from test_mashup3 import song  # noqa: E402
from test_mashup_seq import base  # noqa: E402


@pytest.fixture(scope="module")
def voice():
    return synth_track(100, 44, (4, 40), [12, 28], "8A", burst=True, title="Voz")


@pytest.fixture(scope="module")
def bases():
    # (94, 9): el primer estribillo de B solo 8 compases después de que empiece el ritmo
    return {(94, 64): base(94), (94, 160): base(94, bars=160), (120, 160): base(120, bars=160),
            (94, 9): synth_track(94, 64, (8, 56), [8, 32, 48], "10A", offset=0.4,
                                 voice_hz=330, seed=1, title="Base")}


@pytest.fixture(scope="module")
def chain_songs():
    return {"A": song(96, "A", seed=0, hz=330), "B": song(100, "B", seed=1, hz=390),
            "C": song(98, "C", seed=2, hz=450, bars=160), "R": song(120, "R", seed=3, hz=450,
                                                               bars=160)}


def version(tracks, p):
    """La versión de un plan (sin audio: los bordes solo miran partes y compases)."""
    if len(tracks) == 2 and p.kind != "transition":
        pl = MX.plan(tracks[0], tracks[1], p)
        bt = pl.obars if pl.obars is not None else \
            R.output_bars(tracks[1].analysis.bar_times, pl.sections, end=True)
    else:
        pl = M3.plan(tracks, p)
        bt = pl.obars
    return SimpleNamespace(sections=pl.sections, bar_times=[float(x) for x in bt], plan=pl,
                           scale=1.0, labels={})


def nbars(r):
    return len(R.version_bars(r.bar_times)) - 1


def sig(r):
    return [(s.kind, s.b0, s.b1) for s in r.sections]


def edges_of(tracks, r, p):
    return PD.edges(r, p, tracks[-1].analysis, tracks[0].analysis)


def drag_errors(tracks, p):
    """Lo que no cuadra al mover cada borde a sus límites, ±1, ±4 y la mitad."""
    r = version(tracks, p)
    es = edges_of(tracks, r, p)
    errs = []
    for e in es:
        for d in sorted({e.clamp(x) for x in (e.lo, e.hi, e.lo // 2, e.hi // 2, -4, 4, -1, 1)}
                        - {0}):
            p2 = replace(p, **e.apply(d))
            r2 = version(tracks, p2)
            e2 = PD.find(edges_of(tracks, r2, p2), e.id)
            dn = nbars(r2) - nbars(r)
            msg = f"{e.id} d={d} {e.apply(d)}"
            if e2 is None:
                errs.append(f"{msg}: el borde desaparece")
                continue
            if e2.bar != e.bar + d:
                errs.append(f"{msg}: borde en {e2.bar} (esperado {e.bar + d})")
            if dn != d:
                errs.append(f"{msg}: la versión cambia {dn:+d} compases")
            if e2.lo <= -d <= e2.hi:
                r3 = version(tracks, replace(p2, **e2.apply(-d)))
                if sig(r3) != sig(r):
                    errs.append(f"{msg}: ida y vuelta no deja lo mismo")
    return es, errs


# --------------------------------------------------------------------------- dos canciones

TWO = [
    ("over", (94, 64), {}),
    ("over B larga", (94, 160), {}),
    ("over sin intro", (94, 160), {"intro_bars": 0}),
    ("over estribillo pronto", (94, 9), {}),
    ("seq", (94, 64), {"structure": "seq"}),
    ("seq estribillo pronto", (94, 9), {"structure": "seq"}),
    ("seq B larga", (94, 160), {"structure": "seq"}),
    ("seq sin puente", (94, 160), {"structure": "seq", "bridge_bars": 0}),
    ("seq puente 4", (94, 160), {"structure": "seq", "bridge_bars": 4}),
    ("seq rampa", (120, 160), {"structure": "seq"}),
]


@pytest.mark.parametrize("name,b,extra", TWO, ids=[t[0] for t in TWO])
def test_two_song_drags_are_ripples(voice, bases, name, b, extra):
    p = MX.MashParams(clean_vocals=False, **({"structure": "over"} | extra))
    es, errs = drag_errors([voice, bases[b]], p)
    assert es and not errs, errs


def test_seq_b_entry_does_not_depend_on_bridge(voice, bases):
    """Acortar o alargar el puente no cambia dónde entra B (antes, de 8 a 4 compases B
    pasaba a entrar en otro estribillo y la versión cambiaba 24 compases)."""
    tb = bases[(94, 9)]
    p = MX.MashParams(structure="seq", clean_vocals=False)
    takes = {MX.plan(voice, tb, replace(p, bridge_bars=n)).take for n in range(0, 17)}
    assert len(takes) == 1
    n0 = nbars(version([voice, tb], p))
    for n in (0, 4, 12, 16):
        assert nbars(version([voice, tb], replace(p, bridge_bars=n))) == n0 + n - 8


def test_over_b_entry_does_not_depend_on_a_bars(voice, bases):
    """«Voz de A sobre B»: con la voz de A corta (menos de 16 compases), B entra en el
    mismo estribillo que con la de serie; la base que falta bajo la voz va en bucle."""
    tb = bases[(94, 9)]
    p = MX.MashParams(structure="over", clean_vocals=False)
    takes = {MX.plan(voice, tb, replace(p, a_bars=n)).take for n in (4, 8, 12, 16, 24, 32)}
    assert len(takes) == 1


def test_trimmed_b_end_does_not_depend_on_dragged_parts(voice, bases):
    """Con B acortada (max_len), dónde acaba no cambia al arrastrar A, el puente o la
    intro: se decide con las partes de serie."""
    tb = bases[(94, 160)]
    for p in (MX.MashParams(structure="over", clean_vocals=False),
              MX.MashParams(structure="seq", clean_vocals=False)):
        pl = MX.plan(voice, tb, p)
        assert pl.trimmed
        end = next(s for s in pl.sections if s.kind == MX.MASH_B).b1
        for ch in ({"a_bars": 4}, {"a_bars": 36}, {"bridge_bars": 16}, {"bridge_bars": 0},
                   {"intro_bars": 0}, {"intro_bars": 16}):
            pl2 = MX.plan(voice, tb, replace(p, **ch))
            assert next(s for s in pl2.sections if s.kind == MX.MASH_B).b1 == end, (p, ch)


# --------------------------------------------------------------------------- tres y transición

def chain_params(**kw):
    """Como los pone la ventana al añadir la tercera canción."""
    kw = {"bridge_bars": M3.BRIDGE3_BARS, "max_len": M3.MAX_LEN3} | kw
    return MX.MashParams(clean_vocals=False, structure="seq", **kw)


THREE = [
    ("A>B>C", "ABC", {}),
    ("A>B>C sin puentes", "ABC", {"bridge_bars": 0}),
    ("A>B>C sin el segundo", "ABC", {"bridge2_bars": 0}),
    ("A>B>R rampa", "ABR", {}),
    ("A>B>C corta", "ABC", {"max_len": 200.0}),
    ("A>B>C corta sin final", "ABC", {"max_len": 200.0, "outro_bars": 0}),
]


@pytest.mark.parametrize("name,keys,extra", THREE, ids=[t[0] for t in THREE])
def test_three_song_drags_are_ripples(chain_songs, name, keys, extra):
    ts = [chain_songs[k] for k in keys]
    es, errs = drag_errors(ts, chain_params(**extra))
    assert es and not errs, errs


TRANS = [
    ("rampa", "AR", {}),
    ("rampa sin final", "AR", {"outro_bars": 0}),
    ("casi igual", "AC", {}),
]


@pytest.mark.parametrize("name,keys,extra", TRANS, ids=[t[0] for t in TRANS])
def test_transition_drags_are_ripples(chain_songs, name, keys, extra):
    ts = [chain_songs[k] for k in keys]
    es, errs = drag_errors(ts, MX.MashParams(kind="transition", clean_vocals=False, **extra))
    assert es and not errs, errs


@pytest.mark.parametrize("eid,key", [("bridge", "bridge_bars"), ("bridge2", "bridge2_bars")])
def test_three_song_bridge_dragged_to_zero_comes_back(chain_songs, eid, key):
    """Un puente arrastrado a 0 compases deja su borde (donde acaba la que sale, en la
    fila de los puentes, que se sigue viendo) para sacarlo otra vez."""
    ts = [chain_songs[k] for k in "ABC"]
    p0 = chain_params()
    r0 = version(ts, p0)
    e0 = PD.find(edges_of(ts, r0, p0), eid)
    assert e0 is not None and e0.lo == -e0.value
    p = replace(p0, **e0.apply(e0.lo))
    assert getattr(p, key) == 0
    r = version(ts, p)
    e = PD.find(edges_of(ts, r, p), eid)
    assert e is not None and e.zero and e.lo == 0 and e.hi > 0
    assert e.handles[0]["lane"] == "voz"
    assert "voz" in [ln["key"] for ln in LN.lanes_for(r, p)["lanes"]] or eid == "bridge2"
    back = replace(p, **e.apply(e0.value))
    assert sig(version(ts, back)) == sig(r0)


def test_final_dragged_to_zero_comes_back(chain_songs):
    """El final instrumental de tres canciones (con C acortada) y el de la transición, a
    0 compases: su borde se queda al final para sacarlo otra vez."""
    for ts, p0 in (([chain_songs[k] for k in "ABC"], chain_params(max_len=200.0)),
                   ([chain_songs[k] for k in "AR"],
                    MX.MashParams(kind="transition", clean_vocals=False))):
        r0 = version(ts, p0)
        e0 = PD.find(edges_of(ts, r0, p0), "final_end")
        p = replace(p0, **e0.apply(e0.lo))
        assert p.outro_bars == 0
        r = version(ts, p)
        e = PD.find(edges_of(ts, r, p), "final_end")
        assert e is not None and e.zero and e.lo == 0 and e.handles[0]["lane"] == "final"
        assert e.t == pytest.approx(r.sections[-1].out_start + r.sections[-1].length)
        assert sig(version(ts, replace(p, **e.apply(-e0.lo)))) == sig(r0)


def test_three_song_a_bars_limit_with_ramp(chain_songs):
    """Con rampa de A a B, el borde de A llega justo hasta donde se puede montar (antes
    se pasaba 2 compases y se quedaba antes de donde se soltaba)."""
    # (A canta hasta el final: sin compases de sobra para la rampa)
    ts = [synth_track(90, 44, (4, 44), [12, 28], "8A", burst=True, title="A", voice_hz=330),
          chain_songs["B"], chain_songs["C"]]
    p = chain_params()
    r = version(ts, p)
    assert r.plan.tempos.modes[0] == "ramp"
    e = PD.find(edges_of(ts, r, p), "a_bars")
    for d in (e.hi, e.hi - 1):
        q = replace(p, **e.apply(d))
        e2 = PD.find(edges_of(ts, version(ts, q), q), "a_bars")
        assert e2.bar == e.bar + d
