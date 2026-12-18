"""Hype Intro extendida (4.ª variante de la Hype Intro): la de siempre, pero el 1.er
estribillo suena dos veces seguidas (como las Hype Intro alargadas de las pools); su
tramo en la vista de pistas, sus bordes (ripple estable) y que las demás no cambian."""

import os
import sys
from dataclasses import asdict, replace
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

from viplive import arrange as R  # noqa: E402
from viplive import export as X  # noqa: E402
from viplive import lanes as LN  # noqa: E402
from viplive import partdrag as PD  # noqa: E402
from viplive.audio import SR  # noqa: E402

from test_core import synth_structured  # noqa: E402


@pytest.fixture(scope="module")
def structured():
    return synth_structured()


def secs_of(t, p):
    secs, warn = R.make_sections(t, p)
    return [(s.kind, s.b0, s.b1) for s in secs], warn


def test_preset_is_a_hype_variant():
    full = lambda n: {**asdict(R.LiveParams()), **R.PRESETS[n]}
    assert {k for k in full(R.HYPE_EXT) if full(R.HYPE_EXT)[k] != full(R.HYPE_INTRO)[k]} \
        == {"hype_extend"}
    assert R.VARIANTS[R.HYPE_INTRO][-1] == R.HYPE_EXT
    assert R.base_preset(R.HYPE_EXT) == R.HYPE_INTRO


def test_repeats_the_first_chorus(structured):
    """La canción hasta el final del 1.er estribillo, otra vez ese estribillo y desde ahí
    hasta su final: 8 compases más que la Hype Intro, con su propio final."""
    t, bt = structured
    bar = lambda b: t.analysis.bar_at(bt(b))
    pn = R.default_params(t, R.HYPE_INTRO)
    pe = R.default_params(t, R.HYPE_EXT)
    sn, _ = secs_of(t, pn)
    se, warn = secs_of(t, pe)
    assert not warn
    assert [k for k, *_ in se] == [R.BEAT_INTRO, R.BEAT_INTRO, R.FULL, R.REPEAT, R.FULL]
    full0, rep, full1 = se[2:]
    assert full0[1] == sn[-1][1] and full1[2] == sn[-1][2]        # mismo principio y final
    assert (rep[1], rep[2]) == (bar(16), bar(24))                 # el 1.er estribillo
    assert full0[2] == rep[2] == full1[1]                         # vuelve atrás y sigue
    rn, re_ = R.render(t, pn, master=False), R.render(t, pe, master=False)
    bl = t.analysis.grid.bar
    assert (re_.audio.shape[1] - rn.audio.shape[1]) / SR == pytest.approx(8 * bl, abs=0.05)
    assert np.isfinite(re_.audio).all()
    # el tramo repetido suena igual que la primera vez (y no hay clic en el salto)
    s_rep = next(s for s in re_.sections if s.kind == R.REPEAT)
    s_full = re_.sections[2]
    o_rep = int(round(s_rep.out_start * SR))
    o_first = int(round((s_full.out_start + s_rep.src_start - s_full.src_start) * SR))
    k = int(2 * bl * SR)
    a, b = re_.audio[:, o_rep + 2048:o_rep + k], re_.audio[:, o_first + 2048:o_first + k]
    assert np.abs(a - b).max() < 1e-3
    # sin clic: en el salto, nada más brusco que en la misma línea de compás la 1.ª vez
    jump = np.abs(np.diff(re_.audio[:, o_rep - 600:o_rep + 600], axis=1)).max()
    first = np.abs(np.diff(re_.audio[:, o_first - 600:o_first + 600], axis=1)).max()
    assert jump <= 1.2 * first
    # el cue del estribillo otra vez, y el final es el de la canción (como la Hype Intro)
    assert any(n == "Estribillo otra vez" for _, n, _ in re_.cues)
    tail = 2 * int(SR)
    assert np.allclose(re_.audio[:, -tail:], rn.audio[:, -tail:], atol=1e-4)


def test_other_hype_variants_do_not_change(structured):
    """Sin la bandera (o con el tramo a 0 compases) la Hype Intro es la de siempre."""
    t, _ = structured
    pn = R.default_params(t, R.HYPE_INTRO)
    r0 = R.render(t, pn)
    r1 = R.render(t, replace(pn, hype_extend=True, repeat_bars=0))
    assert np.array_equal(r0.audio, r1.audio)
    r2 = R.render(t, replace(pn, repeat_bars=12, repeat_at=30))   # sin la bandera: nada
    assert np.array_equal(r0.audio, r2.audio)


def test_avoids_cutting_a_word(structured, monkeypatch):
    """Si una palabra cruza la línea del salto, se prueba un compás antes o después."""
    t, bt = structured
    x0 = t.analysis.bar_at(bt(24))
    monkeypatch.setattr(R, "_cuts_word", lambda a, b: b == x0)
    (x, y), _ = R.plan_repeat(t, R.default_params(t, R.HYPE_EXT), 1, 60)
    assert x in (x0 - 1, x0 + 1) and x - y == 8


def test_no_chorus_warns(structured, monkeypatch):
    t, _ = structured
    monkeypatch.setattr(R, "chorus_runs", lambda a: [])
    se, warn = secs_of(t, R.default_params(t, R.HYPE_EXT))
    assert R.REPEAT not in [k for k, *_ in se] and any("estribillo" in w for w in warn)


def test_pinned_repeat(structured):
    """repeat_at / repeat_bars (los bordes arrastrados) mandan."""
    t, _ = structured
    p = replace(R.default_params(t, R.HYPE_EXT), repeat_at=41, repeat_bars=12)
    se, _ = secs_of(t, p)
    assert se[3] == (R.REPEAT, 29, 41) and se[2][2] == 41 == se[4][1]


def test_lanes_and_edges_ripple(structured):
    """En la fila del tema: Tema | Otra vez | Tema. El borde derecho de «Otra vez» lo
    alarga (ripple): lo de después es lo mismo, 4 compases más tarde."""
    t, _ = structured
    p = R.default_params(t, R.HYPE_EXT)
    r = R.render(t, p, master=False)
    tema = next(ln for ln in LN.lanes_for(r, p)["lanes"] if ln["key"] == "tema")
    assert [c["kind"] for c in tema["clips"]] == [R.FULL, R.REPEAT, R.FULL]
    assert tema["clips"][1]["short"] == "Otra vez" and tema["clips"][1]["bars"] == 8
    es = PD.edges(r, p, t.analysis)
    e = PD.find(es, "repeat_end")
    assert e.mode == "ripple" and e.value == 8 and e.handles[0]["lane"] == "tema"
    rep = next(s for s in r.sections if s.kind == R.REPEAT)
    assert e.apply(4) == {"repeat_bars": 12, "repeat_at": rep.b1}
    p2 = replace(p, **e.apply(4))
    r2 = R.render(t, p2, master=False)
    rep2 = next(s for s in r2.sections if s.kind == R.REPEAT)
    assert (rep2.b0, rep2.b1) == (rep.b0 - 4, rep.b1)
    bl = t.analysis.grid.bar
    o1 = int(round(r.sections[-1].out_start * SR)) + 4096
    o2 = int(round(r2.sections[-1].out_start * SR)) + 4096
    assert (o2 - o1) / SR == pytest.approx(4 * bl, abs=0.01)
    n = min(r.audio.shape[1] - o1, r2.audio.shape[1] - o2)
    assert np.abs(r.audio[:, o1:o1 + n] - r2.audio[:, o2:o2 + n]).max() < 1e-4
    # dónde se salta atrás (el mismo largo: dura lo mismo)
    ea = PD.find(es, "repeat_at")
    assert ea.mode == "roll" and ea.apply(8) == {"repeat_at": rep.b1 + 8, "repeat_bars": 8}
    r3 = R.render(t, replace(p, **ea.apply(8)), master=False)
    assert r3.audio.shape[1] == pytest.approx(r.audio.shape[1], abs=SR * 0.02)


def test_repeat_dragged_to_zero_keeps_its_edge(structured):
    t, _ = structured
    p = R.default_params(t, R.HYPE_EXT)
    r = R.render(t, p, master=False)
    rep = next(s for s in r.sections if s.kind == R.REPEAT)
    e = PD.find(PD.edges(r, p, t.analysis), "repeat_end")
    p0 = replace(p, **e.apply(-8))
    assert p0.repeat_bars == 0 and p0.repeat_at == rep.b1
    r0 = R.render(t, p0, master=False)
    assert R.REPEAT not in [s.kind for s in r0.sections]
    z = PD.find(PD.edges(r0, p0, t.analysis), "repeat_end")
    assert z is not None and z.zero and z.lo == 0
    assert z.t == pytest.approx(rep.out_start, abs=0.05)       # donde estaba el salto
    assert z.apply(8) == {"repeat_bars": 8, "repeat_at": rep.b1}


def test_name_and_list(structured):
    """Se exporta « (Hype Intro)» a la lista HYPE INTRO: las Hype Intro de las pools que
    repiten estribillos (4 de 4 medidas) se llaman así; «(Hype Intro) (Extended Latino)»
    es la serie de una pool (128 archivos de todos los tipos) y «(Hype Intro Extended)»
    solo lo escriben 2 de 216."""
    t, _ = structured
    p = R.default_params(t, R.HYPE_EXT)
    assert X.suffix_for(p) == X.preset_suffix(R.HYPE_EXT) == " (Hype Intro)"
    assert X.list_for(p) == "HYPE INTRO"


# --------------------------------------------------------------------------- controlador

pytest.importorskip("PySide6")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from test_trim_ui import FakeAnalyzer, ctl, song  # noqa: E402,F401


def test_variant_key_d_and_settings(ctl):  # noqa: F811
    ctl.setPreset(R.HYPE_INTRO)
    it = ctl.items[0]
    assert [x["label"] for x in ctl.variants[R.HYPE_INTRO]][-1] == "Extendida"
    for _ in range(3):
        ctl.cycleVariant()
    assert it.preset == R.HYPE_EXT and ctl.cur["variant"] == 3
    assert ctl.cur["versionLabel"] == "Hype Intro"
    ctl.cycleVariant()
    assert it.preset == R.HYPE_INTRO
    # personalizada: la extendida solo cambia lo suyo
    ctl.setParam("build", "riser")
    ctl.pickVariant(3)
    assert it.params.hype_extend and it.params.build == "riser" and ctl.cur["variant"] == 3
    ctl.setParams({"hype_extend": False})
    assert ctl.cur["variant"] == 0
