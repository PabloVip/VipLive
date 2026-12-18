"""Mashup de tres canciones «Una base, dos voces» (mashup3base.py): qué canción es la base,
estructura (intro, una voz, la otra, entra la base), las voces en los compases de la
base, un solo tempo, el límite de estiramiento (si no, en fila con aviso), volumen de
las voces, sin clics, nombre, hot cues, pistas, bordes que se arrastran («ripple»
exacto), que lo demás no cambia y, en la ventana, el selector, deshacer y la sesión."""

import sys
from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

pytest.importorskip("python_stretch")
from viplive import lanes as LN  # noqa: E402
from viplive import mashup as MX  # noqa: E402
from viplive import mashup3 as M3  # noqa: E402
from viplive import mashup3base as MB  # noqa: E402
from viplive import partdrag as PD  # noqa: E402
from viplive import rekordbox as RB  # noqa: E402
from viplive.audio import SR, lufs  # noqa: E402

from test_drag_ripple import drag_errors, edges_of, sig, version  # noqa: E402
from test_mashup import bursts_at  # noqa: E402
from test_mashup3 import song  # noqa: E402
from test_mashup_seq import clicks_near  # noqa: E402


def params(**kw):
    """Como los pone la ventana al elegir «Una base, dos voces»."""
    kw = {"bridge_bars": M3.BRIDGE3_BARS, "max_len": M3.MAX_LEN3,
          "structure": MB.STRUCTURE} | kw
    return MX.MashParams(clean_vocals=False, **kw)


@pytest.fixture(scope="module")
def songs():
    return {"A": song(96, "A", seed=0, hz=330), "B": song(100, "B", seed=1, hz=390),
            "C": song(98, "C", seed=2, hz=450), "L": song(98, "L", seed=3, hz=450, bars=160),
            "F": song(80, "F", seed=4, hz=450)}


@pytest.fixture(scope="module")
def base_b(songs):
    """A (96) y C (98) sobre la base de B (100, elegida a mano)."""
    ts = [songs[k] for k in "ABC"]
    p = params(base_song=1)
    return ts, p, M3.render(ts, p, master=False, names=["A", "B", "C"])


def bpm_per_bar(r):
    return 240 / np.diff(np.array(r.bar_times))


def test_base_choice():
    # la del tempo del medio (las voces se estiran menos); si empatan, B
    assert MB.base_index([96, 100, 98]) == 2
    assert MB.base_index([100, 98, 96]) == 1
    assert MB.base_index([100, 100, 100]) == 1
    assert MB.base_index([96, 100, 98], params(base_song=0)) == 0
    assert MB.voices_of(3, 1) == [0, 2]
    ok, why = MB.check([96, 100, 98], params(base_song=1))
    assert ok and not why
    # 80 → 100 es un 25 %: no se estira tanto
    ok, why = MB.check([80, 100, 98], params(base_song=1), ["Uno", "Dos", "Tres"])
    assert not ok and "Uno" in why and "8 %" in why
    assert not MB.check([80, 100, 98], params())[0]         # ninguna base vale


def test_structure(base_b, songs):
    ts, p, r = base_b
    pl = r.plan
    assert pl.structure == "base2" and pl.base == 1 and not pl.auto_base
    assert [d["kind"] for d in r.display_sections()] == \
        [MB.BEAT_INTRO, MB.MASH_V1, MB.MASH_V2, MB.MASH_B]
    v1, v2 = pl.voices
    assert (v1.i, v2.i) == (0, 2)
    # frases de 8 (16–24 compases de su canción) y una tras otra en la rejilla
    for v in (v1, v2):
        assert v.L % 8 == 0 and MB.V_MIN <= v.n <= MB.V_MAX and v.m == 1
    assert v1.at == MX.INTRO_BARS and v2.at == v1.at + v1.L
    lens = {d["kind"]: d["bars"] for d in r.display_sections()}
    assert lens[MB.BEAT_INTRO] == 8 and lens[MB.MASH_V1] == v1.L and lens[MB.MASH_V2] == v2.L
    # la 2.ª voz acaba con su estribillo; la base entra en el «1» de un estribillo suyo
    assert v2.s + v2.n in [r1 for _, r1 in MB.R.chorus_runs(ts[2].analysis)]
    assert pl.take in ts[1].analysis.hook_bars()
    # bajo las voces, la base sin su voz (lo de justo antes de donde entra con ella)
    under = [s for s in r.sections if s.kind in MB.VOICE_KINDS]
    assert all("vocals" not in s.stems for s in under)
    assert under[-1].b1 == pl.take
    # los dos compases antes de la base, sin graves
    assert under[-1].note == "sin graves" and "bass" not in under[-1].stems
    # un solo tempo: el de la base
    assert np.allclose(bpm_per_bar(r), 100, atol=0.01)
    assert r.bpm == pytest.approx(100) and r.tempos == [pytest.approx(100)]
    assert not r.variable and r.key == ts[1].analysis.key


def test_voice_bars_land_on_the_base_grid(base_b):
    """Cada compás de cada voz (su pitido) cae en una línea de compás de la base."""
    ts, p, r = base_b
    bt = np.array(r.bar_times)
    v1, v2 = r.plan.voices
    want = [bt[k] for v in (v1, v2) for k in range(v.at + 1, v.at + v.L)]
    err = np.abs(bursts_at(r.audio, want) - np.array(want)) * 1000
    assert err.max() < 5, f"error máximo {err.max():.1f} ms"
    assert np.isfinite(r.audio).all()


def test_no_clicks_at_joins(base_b):
    ts, p, r = base_b
    assert not clicks_near(r, list(np.array(r.bar_times)))


def test_vocal_level(base_b):
    """Donde suena cada voz, 2,4 LU por debajo de la base (como «Voz de A sobre B»)."""
    ts, p, r = base_b
    r0 = M3.render(ts, replace(p, vocal_db=-90.0), master=False)    # solo la base
    bt = np.array(r.bar_times)
    for v in r.plan.voices:
        a, b = int(bt[v.at + 1] * SR), int(bt[v.at + v.L - 3] * SR)
        voice = r.audio[:, a:b] - r0.audio[:, a:b]
        rel = lufs(voice) - lufs(r0.audio[:, a:b])
        assert rel == pytest.approx(MX.VOCAL_REL, abs=1.0), rel


def test_auto_base_and_names(songs):
    ts = [songs[k] for k in "ABC"]
    p = params()
    bpms = [96, 100, 98]
    assert M3.name_suffix(bpms, p) == " (Mashup)"
    assert M3.heard_tempos(bpms, p) == [98] and M3.chain_bpm(bpms, p) == 98
    pl = M3.plan(ts, p)
    assert pl.structure == "base2" and pl.base == 2 and pl.auto_base
    assert [v.i for v in pl.voices] == [0, 1]
    assert RB.list_for("A x B x C" + M3.name_suffix(bpms, p)) == "MASHUP"
    an = [replace(t.analysis, camelot=c) for t, c in zip(ts, ("1A", "2A", "3A"))]
    assert M3.chain_camelot(an, p) == "3A" and M3.chain_camelot(an, params(base_song=1)) == "2A"
    from viplive import export as X
    o = X.ExportOptions(out_dir="/tmp", bpm_in_name=True, key_in_name=False)
    name = X.mash_out_name(ts, p, o)
    assert "(Mashup)" in name and "[98]" in name


def test_cues_and_pads(base_b, songs):
    ts, p, r = base_b
    assert [c[1] for c in r.cues] == ["Intro", "Voz de A", "Voz de C", "Entra B"]
    by_pad = {pad: name for pad, _, name, _ in RB.assign_pads(r.cues, 0.0, r.bpm)}
    assert by_pad[RB.PAD_E] == "Intro" and by_pad[RB.PAD_A] == "Voz de A"
    assert by_pad[1] == "Voz de C" and by_pad[2] == "Entra B"
    # con la vuelta de la 1.ª voz, C es la vuelta
    r2 = M3.render(ts, replace(p, back_bars=8), master=False, names=["A", "B", "C"])
    assert [d["kind"] for d in r2.display_sections()] == \
        [MB.BEAT_INTRO, MB.MASH_V1, MB.MASH_V2, MB.MASH_VB, MB.MASH_B]
    by_pad = {pad: name for pad, _, name, _ in RB.assign_pads(r2.cues, 0.0, r2.bpm)}
    assert by_pad[2] == "Vuelve A" and by_pad[3] == "Entra B"
    vb = r2.plan.voices[2]
    assert vb.i == 0 and vb.L == 8 and vb.s in ts[0].analysis.hook_bars()
    assert not clicks_near(r2, list(np.array(r2.bar_times)))


def test_too_far_falls_back_to_the_chain(songs):
    """Si una voz tendría que estirarse más de un 8 %, va en fila, con el aviso."""
    ts = [songs[k] for k in "FBC"]
    p = params(base_song=1)
    r = M3.render(ts, p, master=False, names=["Uno", "B", "C"])
    assert r.plan.structure == "chain"
    assert "no cabe" in r.warnings[0] and "Uno" in r.warnings[0]
    assert M3.name_suffix([80, 100, 98], p) == M3.name_suffix([80, 100, 98], params(structure="seq"))
    assert M3.plan(ts, p).structure == "chain"


def test_chain_and_two_songs_unchanged(songs):
    """Los campos nuevos no cambian las de en fila ni las de dos canciones."""
    ts = [songs[k] for k in "ABC"]
    extra = dict(base_song=0, v1_bars=12, v2_bars=20, back_bars=8, shift2=2, drop1_bars=2)
    p = MX.MashParams(clean_vocals=False, structure="seq", bridge_bars=6)
    r1 = M3.render(ts, p, master=False)
    r2 = M3.render(ts, replace(p, **extra), master=False)
    assert np.array_equal(r1.audio, r2.audio) and r1.bar_times == r2.bar_times
    for q in (MX.MashParams(clean_vocals=False), MX.MashParams(clean_vocals=False, structure="seq")):
        a = MX.render(ts[0], ts[1], q, master=False)
        b = M3.render_any(ts[:2], replace(q, **extra), master=False)
        assert np.array_equal(a.audio, b.audio) and a.cues == b.cues


def test_short_base_loops(songs):
    """Si a la base no le llega lo de antes de donde entra con su voz, vuelve atrás por
    frases (y acaba justo ahí)."""
    ts = [songs[k] for k in "ABC"]
    p = params(base_song=1, v1_bars=24, v2_bars=24)
    pl = M3.plan(ts, p)
    under = [s for s in pl.sections if s.kind in MB.VOICE_KINDS]
    assert sum(s.b1 - s.b0 for s in under) == 48
    assert under[-1].b1 == pl.take
    assert any(s.note == "la base vuelve atrás" for s in under)


def test_drop_before_first_voice(songs):
    ts = [songs[k] for k in "ABC"]
    pl = M3.plan(ts, params(base_song=1, drop1_bars=2))
    intro = [s for s in pl.sections if s.kind == MB.BEAT_INTRO]
    assert sum(s.b1 - s.b0 for s in intro) == 8
    assert intro[-1].note == "sin graves" and intro[-1].b1 - intro[-1].b0 == 2
    assert all("bass" not in s.stems and "drums" not in s.stems for s in intro[-1:])


def test_lanes(base_b):
    ts, p, r = base_b
    ln = LN.lanes_for(r, p)
    keys = [x["key"] for x in ln["lanes"]]
    names = {x["key"]: x["name"] for x in ln["lanes"]}
    assert keys == ["intro", "v1", "v2", "tema", "final"]
    assert names["v1"] == "Voz A" and names["v2"] == "Voz C" and names["tema"] == "Base"
    lanes = {x["key"]: x for x in ln["lanes"]}
    assert all("vocals" in c["stems"] for k in ("v1", "v2") for c in lanes[k]["clips"])
    # la base también se ve debajo de cada voz
    base = lanes["tema"]["clips"]
    assert [c["kind"] for c in base] == [LN.BASE_UNDER, LN.BASE_UNDER, MB.MASH_B]
    assert base[0]["start"] == pytest.approx(lanes["v1"]["clips"][0]["start"])
    assert "vocals" not in base[0]["stems"] and base[0]["label"] == "Base de B"
    # números de Python (los numpy.float64 no le llegan a QML y los clips no se pintaban)
    for lane in ln["lanes"]:
        for c in lane["clips"]:
            assert type(c["start"]) is float and type(c["length"]) is float
            assert type(c["bars"]) is int
    assert all(type(b["start"]) is float for st in ln["stems"] for b in st["blocks"])
    assert type(ln["duration"]) is float
    for e in PD.edges(r, p):
        d = e.to_dict()
        assert all(type(h["t0"]) is float and type(h["t1"]) is float for h in d["handles"])
    drums = next(s for s in ln["stems"] if s["key"] == "drums")
    # la batería todo el rato, menos los 2 compases sin graves antes de la base
    blocks = [b for b in drums["blocks"] if not b["fx"]]
    bt = r.bar_times
    take = next(s for s in r.sections if s.kind == MB.MASH_B).out_start
    assert len(blocks) == 2 and blocks[0]["start"] == 0
    assert blocks[1]["start"] == pytest.approx(take)
    assert blocks[0]["length"] == pytest.approx(bt[bt.index(take) - 2], abs=1e-6)


def test_edges(base_b):
    ts, p, r = base_b
    es = {e.id: e for e in PD.edges(r, p, ts[1].analysis, ts[0].analysis)}
    assert {"intro_end", "v1", "v2", "back"} <= set(es)
    assert es["v1"].unit == 4 and es["v1"].handles[0]["lane"] == "v1"
    assert es["v2"].handles[0]["lane"] == "v2"
    # sin vuelta: su borde, donde acaba la 2.ª voz, en la fila de la 1.ª
    b = es["back"]
    assert b.zero and b.lo == 0 and b.hi >= 4 and b.handles[0]["lane"] == "v1"
    assert b.t == pytest.approx(next(s for s in r.sections if s.kind == MB.MASH_B).out_start)
    assert es["v1"].apply(-4) == {"v1_bars": r.plan.voices[0].L - 4}
    assert es["v1"].apply(-3) == {"v1_bars": r.plan.voices[0].L - 4}     # de frase en frase


BASE = [
    ("base B", "ABC", {"base_song": 1}),
    ("auto", "ABC", {}),
    ("con vuelta", "ABC", {"base_song": 1, "back_bars": 8}),
    ("sin intro", "ABC", {"base_song": 1, "intro_bars": 0}),
    ("base larga acortada", "ABL", {"base_song": 2, "max_len": 150.0}),
    ("acortada sin final", "ABL", {"base_song": 2, "max_len": 150.0, "outro_bars": 0}),
]


@pytest.mark.parametrize("name,keys,extra", BASE, ids=[t[0] for t in BASE])
def test_drags_are_ripples(songs, name, keys, extra):
    ts = [songs[k] for k in keys]
    es, errs = drag_errors(ts, params(**extra))
    assert es and not errs, errs


def test_back_dragged_out_and_in(songs):
    ts = [songs[k] for k in "ABC"]
    p0 = params(base_song=1)
    r0 = version(ts, p0)
    e0 = PD.find(edges_of(ts, r0, p0), "back")
    p = replace(p0, **e0.apply(8))
    assert p.back_bars == 8
    r = version(ts, p)
    e = PD.find(edges_of(ts, r, p), "back")
    assert not e.zero and e.value == 8
    assert sig(version(ts, replace(p, **e.apply(-8)))) == sig(r0)


# --------------------------------------------------------------------------- interfaz

def test_in_the_window(base_b, tmp_path, monkeypatch):
    """En un mashup de tres, «Cómo: Una base, dos voces» cambia la forma (y las
    pastillas dicen quién es la base); la base se elige; ⌘Z vuelve; la sesión lo guarda;
    la ventana lo enseña sin avisos de QML; y si no cabe, lo dice."""
    pytest.importorskip("PySide6")
    from PySide6.QtTest import QTest

    import test_ui_qml as U
    from test_mashup3 import _ctl
    app, C, c = _ctl(tmp_path, monkeypatch)
    monkeypatch.setattr(c, "_start_render", lambda: None)
    monkeypatch.setattr(c.render_timer, "start", lambda *a: None)
    monkeypatch.setattr(c, "select", lambda i: setattr(c, "idx", i))
    ts, p, r = base_b
    paths = []
    for n in ("A.mp3", "B.mp3", "C.mp3"):
        f = tmp_path / n
        f.write_bytes(b"no es audio")
        paths.append(str(f))
    c.add_paths(paths, select=False)
    for it, t in zip(c.items, ts):
        it.status, it.analysis = "lista", t.analysis
    c.makeMashup(0, 1)
    row = next(i for i, it in enumerate(c.items) if it.mash)
    it = c.items[row]
    c.addThirdSong(row, 3)
    assert c.cur["mash"]["threeMode"] == "seq" and c.cur["mash"]["structure"] == "seq"
    c.setMashParam("structure", "base")
    m = c.cur["mash"]
    assert it.mash["params"].structure == "base"
    assert m["structure"] == "base" and m["baseOk"] and m["baseSong"] == 2 and m["baseAuto"]
    assert m["roles"] == ["voz", "voz", "base"]
    assert c.item_name(it) == "A x B x C (Mashup)"
    assert "98 BPM" in c.mash_subtitle(it)
    c.setMashParam("base_song", 1)
    assert c.cur["mash"]["roles"] == ["voz", "base", "voz"] and not c.cur["mash"]["baseAuto"]
    c.setMashParam("shift2", 2)
    assert it.mash["params"].shift2 == 2
    c.undo()
    assert it.mash["params"].shift2 is None and it.mash["params"].base_song == 1
    c.undo()
    c.undo()
    assert it.mash["params"].structure == "seq"
    c.redo()
    c.redo()
    assert it.mash["params"].base_song == 1 and it.mash["params"].structure == "base"
    # la ventana
    c.result, c._result_params = r, (it.path, None, it.mash["params"])
    c.curChanged.emit()
    c.resultChanged.emit()
    eng, win, warns = U.load_main(c)
    QTest.qWait(300)
    assert U.find(win, "threeMode").property("currentIndex") == 1
    assert U.find(win, "baseSong").property("currentIndex") == 1
    assert not U.find(win, "baseWhy").property("visible")
    c.setLanesView(True)
    QTest.qWait(200)
    assert any(e["id"] == "v1" for e in c.partEdges)
    assert c.dragPart("v1", -4)
    assert it.mash["params"].v1_bars == r.plan.voices[0].L - 4
    c.setLanesView(False)
    # una voz que no cabe: el aviso
    it.mash["c"].analysis = replace(ts[2].analysis, grid=replace(ts[2].analysis.grid, bpm=80.0))
    c.curChanged.emit()
    QTest.qWait(100)
    assert not c.cur["mash"]["baseOk"] and "no cabe" in c.cur["mash"]["baseWhy"]
    assert U.find(win, "baseWhy").property("visible")
    it.mash["c"].analysis = ts[2].analysis
    c.curChanged.emit()
    QTest.qWait(100)
    assert not warns, warns
    win.close()
    # la sesión
    c.save_session()
    c2 = C.Controller()
    c2.restore_session()
    m2 = next(x for x in c2.items if x.mash)
    q = m2.mash["params"]
    assert q.structure == "base" and q.base_song == 1 and q.v1_bars == r.plan.voices[0].L - 4
    c2.level_timer.stop()
    # quitar C: vuelve a dos canciones, voz de A sobre B
    c.removeThirdSong()
    assert "c" not in it.mash and it.mash["params"].structure == "over"
    assert it.mash["params"].base_song == -1
    c.level_timer.stop()
    assert app is not None
