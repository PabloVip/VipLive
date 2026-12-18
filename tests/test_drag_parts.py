"""Alargar y acortar las partes arrastrando sus bordes (partdrag): qué ajuste cambia cada
borde, que al volver a montar el borde queda donde se soltó (y lo demás donde debe:
desplazado o quieto), los límites y que sin tocar nada la versión no cambia."""

import sys
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from viplive import arrange as R  # noqa: E402
from viplive import mashup as MX  # noqa: E402
from viplive import partdrag as PD  # noqa: E402

from test_core import make_track, synth_song  # noqa: E402
from test_mashup import synth_track  # noqa: E402

LIVE_PRESETS = ["Hype (con efectos)", "Live Mashup (como tus ejemplos)", "Hype Intro",
                "Live Mashup desde el estribillo", "Solo final a capela",
                "Solo entrada a capela"]
ALL_PRESETS = LIVE_PRESETS + ["Extended", "Short Edit"]


@pytest.fixture(scope="module")
def track():
    t = make_track(synth_song(bars=64, vocal_bars=(8, 56)))
    # estribillos en 16, 32 y 48 (para «desde el estribillo» y la versión corta)
    a = t.analysis
    a.hooks = [a.bar_times[h] + 0.01 for h in (16, 32, 48)]
    return t


def version(t, p):
    """Una versión «de mentira» con las partes de make_sections (sin audio: rápido)."""
    secs, _ = R.make_sections(t, p)
    bars = [float(x) for x in R.output_bars(t.analysis.bar_times, secs, end=True)]
    return R.Result(np.zeros((2, 1), np.float32), secs, [], t.analysis.grid.bar, [], bars)


def layout(r):
    """(tipo, compás donde empieza, compás donde acaba) de cada clip."""
    bt = np.asarray(R.version_bars(r.bar_times))
    at = lambda x: int(np.argmin(np.abs(bt - x)))      # noqa: E731
    return [(c.kind, at(c.t0), at(c.t1)) for c in PD.clips_of(r)]


def predict(lay, e, d):
    """Dónde tiene que quedar cada clip si el borde e se mueve d compases (una parte a 0
    compases, e.zero, sale como clip nuevo de e.bar a e.bar + d)."""
    out = []
    if e.zero and d > 0:
        out.append((None, e.bar, e.bar + d))
    for k, s, en in lay:
        if e.mode == "ripple":
            if s >= e.bar:
                s, en = s + d, en + d
            elif en == e.bar:
                en += d
        else:
            if en == e.bar and not e.zero:     # (la parte a 0 sale entre las dos)
                en += d
            if s == e.bar:
                s += d
        if en > s:
            out.append((k, s, en))
    return sorted(out, key=lambda c: (c[1], c[2]))


def deltas(e):
    return sorted({d for d in (e.lo, e.lo + 1, -4, -1, 1, 3, 4, e.hi - 1, e.hi)
                   if d and e.lo <= d <= e.hi})


@pytest.mark.parametrize("preset", ALL_PRESETS)
def test_each_edge_lands_where_it_was_dropped(track, preset):
    """Para cada borde y varios desplazamientos (también los límites): al montar con los
    ajustes que salen, ese borde está d compases más allá; con «ripple» lo de después se
    desplaza igual y con «roll» lo demás se queda en su sitio."""
    p = R.default_params(track, preset)
    r = version(track, p)
    lay = layout(r)
    es = PD.edges(r, p, track.analysis)
    assert es, "sin bordes que arrastrar"
    for e in es:
        for d in deltas(e):
            ch = e.apply(d)
            assert ch, (e.id, d)
            got = layout(version(track, replace(p, **ch)))
            want = predict(lay, e, d)
            if e.zero:      # (el tipo de la parte nueva: el que salga)
                want = [(g[0], *w[1:]) if w[0] is None else w for g, w in zip(got, want)]
            assert got == want, (preset, e.id, d, ch)


def test_live_mapping(track):
    p = R.default_params(track, "Hype (con efectos)")
    r = version(track, p)
    es = {e.id: e for e in PD.edges(r, p, track.analysis)}
    assert set(es) == {"intro_end", "voz_start", "voz_end", "final_start", "final_end"}
    m, A, O = p.intro_bars, p.acapella_bars, p.outro_bars
    assert es["intro_end"].apply(8) == {"intro_bars": m + 8}
    assert es["intro_end"].mode == "ripple" and es["intro_end"].sign == 1
    assert es["voz_end"].apply(-2) == {"acapella_bars": A - 2}
    assert es["voz_start"].apply(2) == {"intro_bars": m + 2, "start_bar": p.start_bar + 2,
                                        "acapella_bars": A - 2}
    eb = next(s for s in reversed(r.sections) if s.kind == R.OUTRO).b1
    assert es["final_start"].apply(-4) == {"outro_bars": O + 4, "end_bar": eb}
    assert es["final_end"].apply(-3) == {"outro_bars": O - 3, "end_bar": eb - 3}
    # el borde que se coge en cada fila de la vista de pistas
    assert [(h["lane"], h["side"]) for h in es["voz_end"].handles] == [("voz", "end"),
                                                                       ("tema", "start")]
    assert [(h["lane"], h["side"]) for h in es["final_start"].handles] == [("final", "start"),
                                                                           ("tema", "end")]
    # en la onda, un agarre por borde
    assert [e.id for e in es.values() if e.wave] == ["intro_end", "voz_end", "final_start",
                                                     "final_end"]


def test_limits(track):
    p = R.default_params(track, "Hype (con efectos)")
    r = version(track, p)
    es = {e.id: e for e in PD.edges(r, p, track.analysis)}
    nb = len(track.analysis.bar_times) - 1
    # la intro puede quitarse (hay voz detrás); hasta 32 compases
    assert es["intro_end"].lo == -p.intro_bars and es["intro_end"].hi == 32 - p.intro_bars
    assert es["intro_end"].clamp(100) == 32 - p.intro_bars
    assert es["intro_end"].apply(-100) == {"intro_bars": 0}
    # el final, al menos 1 compás y sin pasar del final de la canción
    eb = next(s for s in reversed(r.sections) if s.kind == R.OUTRO).b1
    assert es["final_end"].lo == 1 - p.outro_bars
    assert es["final_end"].hi == min(32 - p.outro_bars, nb - eb)
    # el tema no se queda sin compases
    full = next(s for s in r.sections if s.kind == R.FULL)
    assert es["voz_end"].hi == full.b1 - full.b0 - 1
    assert es["final_start"].lo == 1 - (full.b1 - full.b0)
    # sin moverse, nada cambia
    assert all(e.apply(0) == {} for e in es.values())


def test_hook_final_becomes_last_bars(track):
    """«Desde el estribillo»: el final a capela es el último estribillo; al arrastrar su
    borde pasa a ser «los últimos compases» hasta su fin (que suena igual)."""
    p = R.default_params(track, "Live Mashup desde el estribillo")
    assert p.outro_source == "hook"
    r = version(track, p)
    outro = [s for s in r.sections if s.kind == R.OUTRO]
    assert outro[0].b0 == 48                       # el último estribillo
    es = {e.id: e for e in PD.edges(r, p, track.analysis)}
    ch = es["final_end"].apply(2)
    assert ch["outro_source"] == "last" and ch["end_bar"] == outro[-1].b1 + 2
    q = replace(p, **ch)
    assert [s for s in version(track, q).sections if s.kind == R.OUTRO][0].b0 == 48


def test_extended_and_short_mapping(track):
    # el Extended de serie acaba con su propio final (ver test_extended_pro); con final
    # instrumental, los bordes de siempre
    p = replace(R.default_params(track, "Extended"), outro_bars=8)
    r = version(track, p)
    es = {e.id: e for e in PD.edges(r, p, track.analysis)}
    assert set(es) == {"intro_end", "tema_start", "tema_end", "final_start", "final_end"}
    full = next(s for s in r.sections if s.kind == R.FULL)
    assert es["tema_end"].apply(4) == {"end_bar": full.b1 + 4}
    assert es["final_start"].apply(4) == {"end_bar": full.b1 + 4, "outro_bars": 4}
    assert es["tema_start"].apply(4) == {"intro_bars": 12, "start_bar": full.b0 + 4}
    assert es["intro_end"].lo == -7                # 0 sería «la intro original»: no

    p = R.default_params(track, "Short Edit")
    r = version(track, p)
    es = {e.id: e for e in PD.edges(r, p, track.analysis)}
    assert set(es) == {"intro_end", "body_end", "final_start", "final_end"}
    last = [s for s in r.sections if s.kind in (R.FULL, R.LAST_HOOK)][-1]
    assert es["body_end"].apply(-4) == {"body_end": last.b1 - 4}
    assert es["body_end"].handles[0]["name"] == ("Estribillo" if last.kind == R.LAST_HOOK
                                                 else "Tema")


def test_body_end_untouched_is_identical(track):
    """body_end = None es lo de siempre; con el valor automático, las mismas partes."""
    p = R.default_params(track, "Short Edit")
    assert p.body_end is None
    a = R.make_sections(track, p)[0]
    end = [s for s in a if s.kind in (R.FULL, R.LAST_HOOK)][-1].b1
    b = R.make_sections(track, replace(p, body_end=end))[0]
    assert [(s.kind, s.b0, s.b1, s.stems) for s in a] == [(s.kind, s.b0, s.b1, s.stems) for s in b]


def test_body_end_render_is_byte_identical(track):
    """Sin tocar nada, el montaje es el mismo byte a byte (el ajuste nuevo no se usa)."""
    p = R.default_params(track, "Short Edit")
    r1 = R.render(track, p)
    r2 = R.render(track, replace(p, body_end=None))
    assert r1.audio.tobytes() == r2.audio.tobytes()
    q = R.default_params(track, "Hype (con efectos)")
    assert R.render(track, q).audio.tobytes() == R.render(track, replace(q)).audio.tobytes()


def test_edges_survive_tempo_change(track):
    """Con otro tempo los tiempos cambian, pero los bordes y sus compases no."""
    pytest.importorskip("python_stretch")
    p = R.default_params(track, "Hype (con efectos)")
    q = replace(p, target_bpm=104.0)
    r = R.render(track, q)
    es = PD.edges(r, q, track.analysis)
    bt = R.version_bars(r.bar_times)
    for e in es:
        assert e.t == pytest.approx(bt[e.bar], abs=1e-3)
    assert {e.id for e in es} == {e.id for e in PD.edges(version(track, p), p, track.analysis)}


def test_to_dict_for_qml(track):
    p = R.default_params(track, "Hype (con efectos)")
    d = PD.edges(version(track, p), p, track.analysis)[0].to_dict()
    assert set(d) >= {"id", "t", "bar", "mode", "name", "value", "sign", "lo", "hi", "unit",
                      "wave", "handles"}
    assert d["name"] == "Intro" and d["handles"][0]["lane"] == "intro"
    assert "apply_fn" not in d


# --------------------------------------------------------------------------- mashup

@pytest.fixture(scope="module")
def pair():
    ta = synth_track(100, 44, (4, 40), [12, 28], "8A", title="Voz")
    tb = synth_track(94, 64, (8, 56), [16, 32, 48], "10A", offset=0.4, voice_hz=330, seed=1,
                     title="Base")
    return ta, tb


def mash_version(ta, tb, p):
    pl = MX.plan(ta, tb, p)
    bars = [float(x) for x in R.output_bars(tb.analysis.bar_times, pl.sections, end=True)]
    return SimpleNamespace(sections=pl.sections, bar_times=bars, plan=pl, scale=1.0,
                           labels={MX.MASH: ("Voz de A", "Voz"), MX.MASH_B: ("Entra B", "Entra B")})


@pytest.mark.parametrize("ending", ["b", "a"])
def test_mashup_edges(pair, ending):
    ta, tb = pair
    p = MX.MashParams(ending=ending, clean_vocals=False)
    r = mash_version(ta, tb, p)
    lay = layout(r)
    es = {e.id: e for e in PD.edges(r, p, tb.analysis, ta.analysis)}
    assert set(es) == ({"intro_end", "a_bars"} if ending == "b" else {"intro_end", "final_end"})
    for e in es.values():
        for d in deltas(e):
            d = e.clamp(d)
            if not d:
                continue
            got = layout(mash_version(ta, tb, replace(p, **e.apply(d))))
            assert got == predict(lay, e, d), (e.id, d)
    if ending == "b":
        e = es["a_bars"]
        assert e.handles[0]["name"] == "Voz" and e.handles[0]["lane"] == "voz"
        n = r.plan.a_bars
        assert e.apply(4) == {"a_bars": n + 4}
        assert e.apply(e.lo) == {"a_bars": 4}       # al menos 4 compases de A


def test_mashup_double_tempo_unit():
    """A a doble tempo que B: cada compás de A son 2 de la versión (de 2 en 2)."""
    ta = synth_track(140, 60, (4, 56), [12, 28], "8A", title="Voz")
    tb = synth_track(70, 48, (8, 44), [16, 32], "8A", offset=0.4, seed=1, title="Base")
    p = MX.MashParams(clean_vocals=False)
    r = mash_version(ta, tb, p)
    if r.plan.tempo.m == 1:
        pytest.skip("estos tempos no salen a doble tiempo")
    e = PD.find(PD.edges(r, p, tb.analysis, ta.analysis), "a_bars")
    m = r.plan.tempo.m
    assert e.unit == max(1, round(m))
    assert e.clamp(3) % e.unit == 0


# --------------------------------------------------------------------------- partes a 0

def check_lands(make, p, e):
    """Cada desplazamiento de e lleva los clips a donde se espera (como en
    test_each_edge_lands_where_it_was_dropped)."""
    lay = layout(make(p))
    for d in deltas(e):
        d = e.clamp(d)
        if not d:
            continue
        got = layout(make(replace(p, **e.apply(d))))
        want = predict(lay, e, d)
        if e.zero:
            want = [(g[0], *w[1:]) if w[0] is None else w for g, w in zip(got, want)]
        assert got == want, (e.id, d)


@pytest.mark.parametrize("preset,edge,lane", [
    ("Hype (con efectos)", "intro_end", "intro"),
    ("Live Mashup (como tus ejemplos)", "voz_end", "voz"),
    ("Short Edit", "intro_end", "intro"),
    ("Hype Intro", "intro_end", "intro"),
])
def test_part_dragged_to_zero_can_come_back(track, preset, edge, lane):
    """Una parte arrastrada hasta 0 compases desaparece, pero su borde sigue ahí (al
    principio para la intro, donde entra el tema para la voz) y se puede sacar otra vez
    arrastrando: vuelve a estar como antes de quitarla."""
    p0 = R.default_params(track, preset)
    e0 = PD.find(PD.edges(version(track, p0), p0, track.analysis), edge)
    p = replace(p0, **e0.apply(e0.lo))                     # hasta 0 compases
    r = version(track, p)
    assert not any(PD._LANE.get(c.kind) == lane for c in PD.clips_of(r))
    e = PD.find(PD.edges(r, p, track.analysis), edge)
    assert e is not None and e.zero and e.value == 0 and e.lo == 0 and e.hi > 0
    h = e.handles[0]
    assert h["lane"] == lane and h["side"] == "end" and h["zero"] and h["t0"] == h["t1"] == e.t
    assert e.to_dict()["zero"] is True
    if lane == "intro":
        assert e.t == pytest.approx(0) and e.wave              # también en la cinta de la onda
    else:
        full = next(c for c in PD.clips_of(r) if c.kind == R.FULL)
        assert e.t == pytest.approx(full.t0) and not e.wave    # (ahí ya está el de la intro)
    check_lands(lambda q: version(track, q), p, e)
    # arrastrar lo mismo que se quitó la deja como estaba
    back = replace(p, **e.apply(-e0.lo))
    assert layout(version(track, back)) == layout(version(track, p0))


def test_mashup_intro_dragged_to_zero_comes_back(pair):
    ta, tb = pair
    p0 = MX.MashParams(clean_vocals=False)
    make = lambda q: mash_version(ta, tb, q)                 # noqa: E731
    e0 = PD.find(PD.edges(make(p0), p0, tb.analysis, ta.analysis), "intro_end")
    p = replace(p0, **e0.apply(e0.lo))
    e = PD.find(PD.edges(make(p), p, tb.analysis, ta.analysis), "intro_end")
    assert e is not None and e.zero and e.t == pytest.approx(0)
    check_lands(make, p, e)


def test_clasico_hook_final_end_keeps_the_voice_entry():
    """Clásico (tema recortado) con el final a capela del primer estribillo, que empieza
    donde entra la voz: acortar el final por su borde derecho no puede recortar la voz
    del principio (antes pasaba a «los últimos compases cantados» con end_bar dentro de
    la voz y la entrada se quedaba en 1 compás)."""
    t = make_track(synth_song(bars=64, vocal_bars=(8, 56)))
    a = t.analysis
    a.hooks = [a.bar_times[h] + 0.01 for h in (8, 32, 48)]
    p = replace(R.default_params(t, "Live Mashup (como tus ejemplos)"), outro_source="hook",
                acapella_bars=4, start_bar=8)
    r = version(t, p)
    voz = [(s.b0, s.b1) for s in r.sections if s.kind == R.ACAPELLA]
    assert voz and next(s for s in r.sections if s.kind == R.OUTRO).b0 == 8
    e = PD.find(PD.edges(r, p, a), "final_end")
    for d in (e.lo, -1):
        q = replace(p, **e.apply(d))
        r2 = version(t, q)
        assert [(s.b0, s.b1) for s in r2.sections if s.kind == R.ACAPELLA] == voz
        e2 = PD.find(PD.edges(r2, q, a), "final_end")
        assert e2.bar == e.bar + d
