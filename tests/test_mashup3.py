"""Mashup de tres canciones (A → B → C en fila, mashup3.py): estructura, tempo de cada
tramo (puente, rampa, parón), compases en orden y en su sitio, sin clics, nombre
«A x B x C (Mashup …)», hot cues (A, B y C = las entradas), lista MASHUP, pistas,
bordes, que el mashup de dos canciones no cambia y, en la ventana, añadir la tercera,
deshacer y guardar la sesión."""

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
from viplive import partdrag as PD  # noqa: E402
from viplive import rekordbox as RB  # noqa: E402

from test_mashup import bursts_at, synth_track  # noqa: E402
from test_mashup_seq import clicks_near  # noqa: E402

HOOKS = [16, 32, 48, 64]


def song(bpm, title, seed=0, bars=72, hz=440.0):
    """Canta del compás 4 al bars − 6, estribillos cada 16; pitido en cada compás."""
    return synth_track(bpm, bars, (4, bars - 6), [h for h in HOOKS if h < bars - 8], "8A",
                       burst=True, seed=seed, title=title, voice_hz=hz)


def render3(bpms, **kw):
    ts = [song(b, "ABC"[i], seed=i, hz=330 + 60 * i) for i, b in enumerate(bpms)]
    p = MX.MashParams(clean_vocals=False, bridge_bars=M3.BRIDGE3_BARS, **kw)
    return ts, p, M3.render(ts, p, master=False, names=["A", "B", "C"])


@pytest.fixture(scope="module")
def same():
    """96 → 100 → 98: los tres a un tempo (el de C), con puentes."""
    return render3((96, 100, 98))


@pytest.fixture(scope="module")
def ramp():
    """96 → 100 (puente) → 120 (rampa)."""
    return render3((96, 100, 120))


@pytest.fixture(scope="module")
def far():
    """90 → 100 (rampa) → 140 (parón: un 40 %)."""
    return render3((90, 100, 140))


def bpm_per_bar(r):
    bt = np.array(r.bar_times)
    return 240 / np.diff(bt)


def test_tempos_and_names():
    tm = M3.chain_tempos([96, 100, 98])
    assert tm.modes == ["same", "same"] and tm.play == pytest.approx([98, 98, 98])
    tm = M3.chain_tempos([96, 100, 120])
    assert tm.modes == ["same", "ramp"] and tm.play[0] == pytest.approx(100)
    assert M3.chain_tempos([90, 100, 140]).modes == ["ramp", "break"]
    # 90 → 130 no es «180 → 130»: cada una con su compás (y es un parón)
    assert M3.chain_tempos([90, 130]).M == [1.0, 1.0]
    assert M3.chain_tempos([70, 141]).M == [2.0, 1.0]       # medio tiempo de verdad
    p = MX.MashParams()
    assert M3.name_suffix([96, 100, 98], p) == " (Mashup)"
    assert M3.name_suffix([96, 100, 120], p) == " (Mashup 100-120)"
    assert M3.name_suffix([90, 100, 140], p) == " (Mashup 90-100-140)"
    assert RB.list_for("A x B x C (Mashup 90-100-140)") == "MASHUP"
    assert RB.list_for("A x B x C (Mashup)") == "MASHUP"


def test_structure_same(same):
    ts, p, r = same
    pl = r.plan
    assert pl.structure == "chain" and [c.mode for c in pl.changes] == ["same", "same"]
    kinds = [d["kind"] for d in r.display_sections()]
    assert kinds == [M3.MASH_A, M3.MASH, M3.MASH_M, M3.MASH2, M3.MASH_C]
    # puentes de 6 compases, sin la voz de la que entra (la voz es la de la que sale)
    assert [c.bridge for c in pl.changes] == [6, 6]
    assert all("vocals" not in s.stems for s in r.sections if s.kind in (M3.MASH, M3.MASH2))
    # B y C entran en el «1» de un estribillo suyo
    assert pl.legs[1].take in ts[1].analysis.hook_bars()
    assert pl.legs[2].take in ts[2].analysis.hook_bars()
    # B tal cual 16–32 compases
    assert M3.MID_MIN <= pl.b_bars <= M3.MID_MAX
    # un solo tempo, el de C (A y B se estiran menos de un 8 %)
    assert np.allclose(bpm_per_bar(r), 98, atol=0.01)
    assert r.bpm == pytest.approx(98) and r.tempos == [pytest.approx(98)]
    # los dos compases antes de cada entrada, sin graves
    for kind in (M3.MASH, M3.MASH2):
        sec = [s for s in r.sections if s.kind == kind]
        assert sec[-1].note == "sin graves" and "bass" not in sec[-1].stems


def test_bars_land_on_the_grid(same):
    """Cada compás de A y de B (el pitido de su voz) cae en su línea de compás."""
    ts, p, r = same
    bt = np.array(r.bar_times)
    pl = r.plan
    a_end = int(np.argmin(np.abs(bt - pl.changes[0].t0)))
    b0 = int(np.argmin(np.abs(bt - pl.changes[0].t1)))
    b1 = int(np.argmin(np.abs(bt - pl.changes[1].t0)))
    want = list(bt[1:a_end]) + list(bt[b0 + 1:b1])
    err = np.abs(bursts_at(r.audio, want) - np.array(want)) * 1000
    assert err.max() < 5, f"error máximo {err.max():.1f} ms"
    assert not clicks_near(r, list(bt))
    assert np.isfinite(r.audio).all()


def test_ramp_between_b_and_c(ramp):
    ts, p, r = ramp
    pl = r.plan
    assert [c.mode for c in pl.changes] == ["same", "ramp"]
    assert [d["kind"] for d in r.display_sections()] == \
        [M3.MASH_A, M3.MASH, M3.MASH_M, M3.MASH_X2, M3.MASH_C]
    bpm = bpm_per_bar(r)
    assert np.all(np.diff(np.array(r.bar_times)) > 0)
    # 100 hasta la rampa, sube sin volver atrás y como mucho un paso cada vez, y 120
    n = pl.tempos.ramps[1]
    assert n == 7
    step = 20 / n
    assert bpm[0] == pytest.approx(100, abs=0.01) and bpm[-1] == pytest.approx(120, abs=0.05)
    assert np.all(np.diff(bpm) >= -0.01) and np.diff(bpm).max() <= step + 0.05
    assert r.variable and r.tempos == [pytest.approx(100), pytest.approx(120)]
    bt = np.array(r.bar_times)
    i_c = int(np.argmin(np.abs(bt - pl.changes[1].t1)))
    want = list(bt[1:i_c])
    want = [w for w in want if not any(abs(w - c.t0) < 0.01 or abs(w - c.t1) < 0.01
                                       for c in pl.changes[:1])]
    # (los compases del puente llevan la voz de A: también caen en su sitio)
    err = np.abs(bursts_at(r.audio, want) - np.array(want)) * 1000
    assert err.max() < 5, f"error máximo {err.max():.1f} ms"
    assert not clicks_near(r, list(bt[:i_c + 2]))


def test_ramp_and_break(far):
    ts, p, r = far
    pl = r.plan
    assert [c.mode for c in pl.changes] == ["ramp", "break"]
    assert [d["kind"] for d in r.display_sections()] == \
        [M3.MASH_A, M3.MASH_X, M3.MASH_M, M3.MASH_X2, M3.MASH_C]
    brk = [s for s in r.sections if s.kind == M3.MASH_X2]
    assert sum(s.b1 - s.b0 for s in brk) == MX.BREAK_BARS
    assert all("drums" not in s.stems and "bass" not in s.stems for s in brk)
    bpm = bpm_per_bar(r)
    assert bpm[0] == pytest.approx(90, abs=0.01) and bpm[-1] == pytest.approx(140, abs=0.05)
    assert np.all(np.diff(np.array(r.bar_times)) > 0)
    assert r.tempos == [pytest.approx(90), pytest.approx(100), pytest.approx(140)]
    assert not clicks_near(r, list(np.array(r.bar_times)))


def test_cues_are_the_entries(same):
    """Hot cues: E = el principio (la intro de A), A = su voz, B = entra B, C = entra C."""
    ts, p, r = same
    names = [c[1] for c in r.cues]
    assert names == ["Intro", "Voz", "Entra B", "Entra C"]
    pads = RB.assign_pads(r.cues, 0.0, r.bpm)
    by_pad = {pad: name for pad, _, name, _ in pads}
    assert by_pad[RB.PAD_E] == "Intro" and by_pad[RB.PAD_A] == "Voz"
    assert by_pad[1] == "Entra B" and by_pad[2] == "Entra C"


def test_lanes_and_edges(same, ramp):
    ts, p, r = same
    ln = LN.lanes_for(r, p)
    keys = [x["key"] for x in ln["lanes"]]
    assert keys[:4] == ["a", "voz", "b", "c"]
    names = {x["key"]: x["name"] for x in ln["lanes"]}
    assert names["a"] == "Tema A" and names["b"] == "Tema B" and names["c"] == "Tema C"
    # en los puentes suena la voz (de la que sale) sobre la base
    voz = next(x for x in ln["lanes"] if x["key"] == "voz")
    assert all("vocals" in c["stems"] for c in voz["clips"])
    edges = {e.id: e for e in PD.edges(r, p, ts[-1].analysis, ts[0].analysis)}
    assert {"a_bars", "bridge", "b_bars", "bridge2"} <= set(edges)
    # cada borde cambia lo suyo y el primer puente no arrastra al segundo
    assert edges["bridge"].apply(2) == {"bridge_bars": 8, "bridge2_bars": 6}
    assert edges["bridge2"].apply(-2) == {"bridge2_bars": 4}
    ch = edges["b_bars"].apply(-8)
    assert ch == {"b_bars": r.plan.b_bars - 8}
    r2 = M3.render(ts, replace(p, **ch), master=False)
    assert r2.plan.b_bars == r.plan.b_bars - 8
    assert sum(s.b1 - s.b0 for s in r2.sections if s.kind == M3.MASH_M) == r2.plan.b_bars
    ch = edges["a_bars"].apply(-4)
    r3 = M3.render(ts, replace(p, **ch), master=False)
    assert r3.plan.a_bars == r.plan.a_bars - 4


def test_two_songs_unchanged():
    """Con dos canciones, render_any es mashup.render tal cual (los campos nuevos de
    MashParams no cambian nada)."""
    ta = song(100, "A", 0, bars=44)
    tb = synth_track(94, 64, (8, 56), [16, 32, 48], "10A", offset=0.4, voice_hz=330,
                     seed=1, title="B")
    for p in (MX.MashParams(clean_vocals=False), MX.MashParams(clean_vocals=False, structure="seq")):
        r1 = MX.render(ta, tb, p, master=False)
        r2 = M3.render_any([ta, tb], replace(p, b_bars=12, bridge2_bars=3), master=False)
        assert np.array_equal(r1.audio, r2.audio)
        assert r1.bar_times == r2.bar_times and r1.cues == r2.cues


def test_long_c_is_trimmed():
    """Con C muy larga, C se acorta tras un estribillo (como mucho max_len) y acaba con
    su final instrumental."""
    ts = [song(100, "A", 0), song(100, "B", 1), song(100, "C", 2, bars=200)]
    for t in ts[2:]:
        t.analysis.hooks = [t.analysis.grid.t0 + h * 2.4 for h in range(16, 190, 16)]
    p = MX.MashParams(clean_vocals=False, max_len=M3.MAX_LEN3)
    r = M3.render(ts, p, master=False)
    assert r.plan.trimmed and r.audio.shape[1] / 44100 <= M3.MAX_LEN3 + 25
    assert r.sections[-1].kind == M3.BEAT_OUTRO


# --------------------------------------------------------------------------- interfaz

def _ctl(tmp_path, monkeypatch):
    pytest.importorskip("PySide6")
    import os
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtCore import QSettings
    from PySide6.QtWidgets import QApplication

    import test_ui_qml as U
    from viplive import controller as C
    app = QApplication.instance() or QApplication([])
    monkeypatch.setattr(C, "QSettings",
                        lambda *a: QSettings(str(tmp_path / "a.ini"), QSettings.IniFormat))
    monkeypatch.setattr(C, "SESSION", tmp_path / "s.json")
    monkeypatch.setattr(C, "AnalyzeWorker", U.FakeAnalyzer)
    c = C.Controller()
    c.audio_out.setMuted(True)
    c.mix_out.setMuted(True)
    return app, C, c


def test_third_song_in_the_list(same, tmp_path, monkeypatch):
    """«Añadir una tercera canción» convierte el mashup en A x B x C (puentes de 6);
    ⌘Z vuelve a dos; la sesión guarda las tres; quitar C quita el mashup; y la ventana
    lo enseña (pastillas A, B y C) sin avisos de QML."""
    pytest.importorskip("PySide6")
    from PySide6.QtTest import QTest

    import test_ui_qml as U
    app, C, c = _ctl(tmp_path, monkeypatch)
    monkeypatch.setattr(c, "_start_render", lambda: None)
    monkeypatch.setattr(c.render_timer, "start", lambda *a: None)
    monkeypatch.setattr(c, "select", lambda i: setattr(c, "idx", i))
    ts, p, r = same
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
    assert [x["title"].split("  ·")[0] for x in c.thirdCandidates(row)] == ["C"]
    c.addThirdSong(row, 3)
    assert it.mash["c"].path == paths[2] and it.path == "mashup:" + "|".join(paths)
    assert it.mash["params"].bridge_bars == 6 and it.mash["params"].structure == "seq"
    assert c.item_name(it) == "A x B x C (Mashup)"
    assert c.cur["mash"]["count"] == 3 and c.cur["mash"]["third"] == "C"
    assert c.thirdCandidates(row) == []
    c.undo()
    assert "c" not in it.mash and it.path == f"mashup:{paths[0]}|{paths[1]}"
    c.redo()
    assert it.mash["c"].path == paths[2]
    # la ventana
    c.result, c._result_params = r, (it.path, None, it.mash["params"])
    c.curChanged.emit()
    c.resultChanged.emit()
    eng, win, warns = U.load_main(c)
    QTest.qWait(300)
    c.setLanesView(True)
    QTest.qWait(200)
    c.setMashParam("bridge_bars", 4)
    QTest.qWait(60)
    assert it.mash["params"].bridge_bars == 4
    c.setLanesView(False)
    QTest.qWait(100)
    assert not warns, warns
    win.close()
    # la sesión
    c.save_session()
    c2 = C.Controller()
    c2.restore_session()
    m2 = next(x for x in c2.items if x.mash)
    assert [x.path for x in m2.mash_items()] == paths and m2.path == it.path
    assert m2.mash["params"].bridge_bars == 4
    c2.level_timer.stop()
    # quitar C quita el mashup de tres
    c.removeAt(next(i for i, x in enumerate(c.items) if x.path == paths[2]))
    assert not any(x.mash for x in c.items)
    c.level_timer.stop()
    assert app is not None
