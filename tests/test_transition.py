"""Modo «Transición» (mashup3.py, kind="transition"): A tal cual desde un estribillo
16–32 compases, el cambio según la diferencia de tempo (≤ 2 %: voz de B sobre la base
de A; ≤ 30 %: rampa con los graves −12 dB; más: parón de 2 compases solo con la voz),
B a su tempo 16–32 compases y su final instrumental. Compases en orden, rampa sin
saltos, nombre «A x B (Transition 97-126) [126]», lista TRANSITION, hot cues (E y A =
el principio, B = el cambio, C = entra B), bordes y, en la ventana, crearla, pasar de
mashup a transición y guardarla en la sesión."""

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
from viplive.audio import SR  # noqa: E402

from test_mashup import bursts_at  # noqa: E402
from test_mashup3 import song  # noqa: E402
from test_mashup_seq import band_db, clicks_near  # noqa: E402

TP = MX.MashParams(kind="transition", clean_vocals=False)


def render_tr(bpm_a, bpm_b, **kw):
    ts = [song(bpm_a, "A", 0), song(bpm_b, "B", 1, hz=390)]
    p = replace(TP, **kw)
    return ts, p, M3.render(ts, p, master=False, names=["A", "B"])


@pytest.fixture(scope="module")
def ramp():
    return render_tr(97, 126)


@pytest.fixture(scope="module")
def near():
    return render_tr(100, 101)


@pytest.fixture(scope="module")
def jump():
    return render_tr(90, 130)


def bpm_per_bar(r):
    return 240 / np.diff(np.array(r.bar_times))


def test_change_by_tempo_difference():
    modes = lambda a, b: M3.chain_tempos([a, b], True).modes[0]
    assert modes(100, 101) == "overlay" and modes(100, 102) == "overlay"   # ≤ 2 %
    assert modes(100, 104) == "ramp" and modes(97, 126) == "ramp"          # ≤ 30 %
    assert modes(90, 120) == "break" and modes(128, 98) == "break"         # más
    assert modes(90, 130) == "break"
    assert M3.chain_tempos([97, 126], True).ramps == [8]                   # 29 BPM → 8
    assert M3.chain_tempos([111, 104], True).ramps == [3]                  # al menos 3
    # nadie se estira
    assert M3.chain_tempos([100, 104], True).rate == [1.0, 1.0]


def test_ramp_structure(ramp):
    ts, p, r = ramp
    pl = r.plan
    assert pl.structure == "transition" and pl.changes[0].mode == "ramp"
    ds = r.display_sections()
    assert [d["kind"] for d in ds] == [M3.MASH_A, M3.MASH_X, M3.MASH_B, M3.BEAT_OUTRO]
    # A desde un estribillo (compás fuerte) y 16–32 compases; B 16–32 y 8 de final
    assert pl.s_a in ts[0].analysis.hook_bars()
    assert M3.TR_MIN <= pl.a_bars <= M3.TR_MAX and M3.TR_MIN <= pl.b_bars <= M3.TR_MAX
    assert ds[0]["bars"] == pl.a_bars and ds[1]["bars"] == 8 and ds[2]["bars"] == pl.b_bars
    assert ds[3]["bars"] == MX.OUTRO_BARS
    assert pl.legs[1].take in ts[1].analysis.hook_bars()
    assert all(s.stems == ("mix",) for s in r.sections if s.kind in (M3.MASH_A, M3.MASH_X))
    assert r.audio.shape[1] / SR < 150            # una edición corta


def test_ramp_continuity(ramp):
    """97 → 126: compases en orden, la rampa sube sin volver atrás ni saltar más de un
    paso, A y B a su tempo, y cada compás de A (su pitido) en su línea."""
    ts, p, r = ramp
    bt = np.array(r.bar_times)
    assert np.all(np.diff(bt) > 0)
    bpm = bpm_per_bar(r)
    n = r.plan.tempos.ramps[0]
    assert bpm[0] == pytest.approx(97, abs=0.01) and bpm[-1] == pytest.approx(126, abs=0.05)
    assert np.all(np.diff(bpm) >= -0.01) and np.diff(bpm).max() <= (126 - 97) / n + 0.05
    i_b = int(np.argmin(np.abs(bt - r.plan.changes[0].t1)))
    want = list(bt[1:i_b])
    err = np.abs(bursts_at(r.audio, want) - np.array(want)) * 1000
    assert err.max() < 5, f"error máximo {err.max():.1f} ms"
    assert not clicks_near(r, list(bt))
    assert r.variable and r.bpm == pytest.approx(126)


def test_ramp_pulls_the_bass_down(ramp):
    ts, p, r = ramp
    ch = r.plan.changes[0]
    beat = 60 / 97
    before = band_db(r.audio, ch.t0 - 8 * beat, ch.t0)
    during = band_db(r.audio, ch.t0 + 2 * beat, ch.t1 - beat)
    after = band_db(r.audio, ch.t1 + beat, ch.t1 + 9 * beat)
    assert during < before - 8 and after > during + 8


def test_near_tempo_vocal_over(near):
    """100 → 101: 4 compases de la voz de B sobre la base de A (sin la voz de A)."""
    ts, p, r = near
    ch = r.plan.changes[0]
    assert ch.mode == "overlay" and ch.bars == 4
    x = [s for s in r.sections if s.kind == M3.MASH_X]
    assert sum(s.b1 - s.b0 for s in x) == 4 and all("vocals" not in s.stems for s in x)
    assert r.labels[M3.MASH_X][0] == "Voz de B"
    # en esos compases suena la voz de B (390 Hz) y no la de A (330 Hz)
    from scipy.signal import welch
    seg = r.audio.mean(0)[int((ch.t0 + 0.3) * SR):int((ch.t1 - 0.3) * SR)]
    f, pw = welch(seg, SR, nperseg=8192)
    near_hz = lambda hz: pw[np.argmin(np.abs(f - hz))]
    assert near_hz(390) > 10 * near_hz(330)
    ln = LN.lanes_for(r, p)
    voc = next(s for s in ln["stems"] if s["key"] == "vocals")
    assert any(b["start"] <= ch.t0 + 0.1 and b["start"] + b["length"] >= ch.t1 - 0.1
               for b in voc["blocks"])
    assert np.all(np.diff(np.array(r.bar_times)) > 0)
    assert not clicks_near(r, list(np.array(r.bar_times)))


def test_big_jump_break(jump):
    """90 → 130 (44 %): parón de 2 compases solo con la voz y B en el «1»."""
    ts, p, r = jump
    ch = r.plan.changes[0]
    assert ch.mode == "break" and ch.bars == 2
    x = [s for s in r.sections if s.kind == M3.MASH_X]
    assert all("drums" not in s.stems and "bass" not in s.stems for s in x)
    bpm = bpm_per_bar(r)
    assert bpm[0] == pytest.approx(90, abs=0.01) and bpm[-1] == pytest.approx(130, abs=0.05)
    assert set(np.round(bpm)) == {90, 130}           # sin compases a medias
    assert band_db(r.audio, ch.t0 + 0.2, ch.t1 - 0.2) < band_db(r.audio, ch.t0 - 5, ch.t0) - 15


def test_names_cues_and_list(ramp, near, tmp_path):
    """«A x B (Transition 97-126) [126]», lista TRANSITION; hot cues E y A = el
    principio, B = la rampa, C = entra B."""
    import xml.etree.ElementTree as ET

    from viplive import export as X
    assert M3.name_suffix([97, 126], TP) == " (Transition 97-126)"
    assert M3.name_suffix([94.2, 94.4], TP) == " (Transition)"
    assert RB.list_for("A x B (Transition 97-126)") == "TRANSITION"
    assert RB.list_for("A x B (Transition)") == "TRANSITION"
    assert RB.list_for("A x B (Mashup 97-126)") == "MASHUP"
    assert "TRANSITION" in RB.LISTS
    ts, p, r = ramp
    assert [c[1] for c in r.cues] == ["A", "Rampa", "Entra B", "Final instrumental"]
    pads = {pad: name for pad, _, name, _ in RB.assign_pads(r.cues, 0.0, r.bpm)}
    assert pads[RB.PAD_E] == "A" and pads[RB.PAD_A] == "A"
    assert pads[1] == "Rampa" and pads[2] == "Entra B"
    o = X.ExportOptions(out_dir=str(tmp_path), ext=".wav")
    assert X.mash_out_name(ts, p, o) == "A x B (Transition 97-126) [126].wav"
    out = X.export_chain(ts, p, o, result=r)
    assert out.name == "A x B (Transition 97-126) [126].wav"
    root = ET.parse(tmp_path / X.XML_NAME).getroot()
    tr = root.find("COLLECTION").find("TRACK")
    assert tr.get("Name") == "A x B (Transition 97-126)"
    marks = [float(t.get("Bpm")) for t in tr.findall("TEMPO")]
    assert marks[0] == pytest.approx(97, abs=0.01) and marks[-1] == pytest.approx(126, abs=0.01)
    lists = {n.get("Name"): n for n in root.iter("NODE")}
    assert "TRANSITION" in lists and len(lists["TRANSITION"].findall("TRACK")) == 1
    hot = {int(c.get("Num")): c.get("Name") for c in tr.findall("POSITION_MARK")
           if int(c.get("Num")) >= 0}
    assert hot[0] == "A" and hot[1] == "Rampa" and hot[2] == "Entra B"
    # casi al mismo tempo: B = «Voz de B»
    assert [c[1] for c in near[2].cues][:3] == ["A", "Voz de B", "Entra B"]


def test_edges(ramp):
    ts, p, r = ramp
    edges = {e.id: e for e in PD.edges(r, p, ts[-1].analysis, ts[0].analysis)}
    assert {"a_bars", "b_bars", "final_end"} <= set(edges)
    ch = edges["a_bars"].apply(-8)
    r2 = M3.render(ts, replace(p, **ch), master=False)
    assert r2.plan.a_bars == r.plan.a_bars - 8
    ch = edges["b_bars"].apply(8)
    r3 = M3.render(ts, replace(p, **ch), master=False)
    assert r3.plan.b_bars == r.plan.b_bars + 8
    ch = edges["final_end"].apply(-8)
    assert ch == {"outro_bars": 0}
    r4 = M3.render(ts, replace(p, **ch), master=False)
    assert r4.sections[-1].kind == M3.MASH_B


def test_transition_in_the_list(ramp, tmp_path, monkeypatch):
    """«Transición a…» crea «A x B (Transition 97-126)» debajo de A; «Tipo» la pasa a
    mashup y vuelta (⌘Z); la sesión la guarda; la ventana carga sin avisos."""
    pytest.importorskip("PySide6")
    from PySide6.QtTest import QTest

    import test_ui_qml as U
    from test_mashup3 import _ctl
    app, C, c = _ctl(tmp_path, monkeypatch)
    monkeypatch.setattr(c, "_start_render", lambda: None)
    monkeypatch.setattr(c.render_timer, "start", lambda *a: None)
    monkeypatch.setattr(c, "select", lambda i: setattr(c, "idx", i))
    ts, p, r = ramp
    paths = []
    for n in ("A.mp3", "B.mp3"):
        f = tmp_path / n
        f.write_bytes(b"no es audio")
        paths.append(str(f))
    c.add_paths(paths, select=False)
    for it, t in zip(c.items, ts):
        it.status, it.analysis = "lista", t.analysis
    c.makeTransition(0, 1)
    assert c.idx == 1
    it = c.items[1]
    assert it.path == f"transition:{paths[0]}|{paths[1]}"
    assert it.mash["params"].kind == "transition"
    assert c.item_name(it) == "A x B (Transition 97-126)"
    assert c.cur["mash"]["mode"] == "transition"
    assert c.cur["mash"]["tempo"] == "97 → 126 BPM · rampa de 8 compases"
    sub = c.model.data(c.model.index(1), C.Qt.UserRole + c.model.ROLES.index("subtitle"))
    assert sub == "Transición · 97 → 126 BPM"
    assert c.thirdCandidates(1) == []            # una transición es de dos
    # también un mashup de las mismas dos: son cosas distintas en la lista
    c.makeMashup(0, 2)                           # (B ya está en la fila 2)
    assert sum(bool(x.mash) for x in c.items) == 2
    c.removeAt(next(i for i, x in enumerate(c.items) if x.path.startswith("mashup:")))
    c.idx = next(i for i, x in enumerate(c.items) if x.mash)
    it = c.items[c.idx]
    c.setMashKind("mashup")
    assert it.mash["params"].kind == "mashup" and it.path.startswith("mashup:")
    assert c.item_name(it) == "A x B (Mashup 97-126)"
    c.undo()
    assert it.mash["params"].kind == "transition" and it.path.startswith("transition:")
    c.result, c._result_params = r, (it.path, None, it.mash["params"])
    c.curChanged.emit()
    c.resultChanged.emit()
    eng, win, warns = U.load_main(c)
    QTest.qWait(300)
    c.setLanesView(True)
    QTest.qWait(200)
    assert {e["id"] for e in c.partEdges} >= {"a_bars", "b_bars"}
    assert c.dragPart("b_bars", -4)
    assert it.mash["params"].b_bars == r.plan.b_bars - 4
    c.setLanesView(False)
    QTest.qWait(100)
    assert not warns, warns
    win.close()
    c.save_session()
    c2 = C.Controller()
    c2.restore_session()
    m2 = next(x for x in c2.items if x.mash)
    assert m2.path == it.path and m2.mash["params"].kind == "transition"
    assert m2.mash["params"].b_bars == r.plan.b_bars - 4
    c2.level_timer.stop()
    c.level_timer.stop()
    assert app is not None
