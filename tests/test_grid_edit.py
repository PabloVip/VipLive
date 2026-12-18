"""Editar la rejilla a mano: las cuentas (mover, el «1», estirar con ancla, Tap, tempo
fijo, clic), que la rejilla a mano no se pierda (caché, revisiones del análisis, BPM del
archivo, «Aplicar a todas»), ⌘Z en el controlador y la interfaz (arrastrar las líneas,
⌥ para estirar, doble clic para el «1»). Las de Qt se saltan sin PySide6."""

import json
import os
import sys
import time
from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

from viplive import analysis as A  # noqa: E402
from viplive import gridedit as GE  # noqa: E402
from viplive.filehints import FileHints  # noqa: E402

from test_core import make_track, synth_song  # noqa: E402

SR = 44100


@pytest.fixture(scope="module")
def track():
    return make_track(synth_song())


def fixed_analysis(bpm=100.0, t0=0.3, dur=60.0):
    g = A.Grid(bpm, t0)
    a = A.Analysis(version=A.ANALYSIS_VERSION, duration=dur, grid=g, auto_grid=g, rb_grid=None,
                   rb_dynamic=False, key=None, camelot=None, key_from_tags=False,
                   tempo_variable=False, tempo_range=None, segments=[], hooks=[],
                   vocal_env=[0.0] * int(dur / A.ENV_STEP), var_checked=True)
    a.rebuild_bars()
    return a


def var_analysis(dur=60.0):
    """Rejilla variable: el tempo sube poco a poco desde 100 BPM."""
    a = fixed_analysis(dur=dur)
    beats, t, p = [], 0.3, 0.6
    while t < dur + 1:
        beats.append(round(t, 5))
        t += p
        p *= 0.9998
    a.var_beats = beats
    a.auto_grid = replace(a.auto_grid, var=True)
    a.grid = a.auto_grid
    a.rebuild_bars()
    assert a.variable
    return a


# --------------------------------------------------------------------------- cuentas

def test_beat_times_fixed():
    a = fixed_analysis()
    beats, nums = GE.beat_times(a)
    assert np.allclose(np.diff(beats), 0.6)
    i = GE.nearest(beats, 0.3)
    assert beats[i] == pytest.approx(0.3) and nums[i] > 0
    # un «1» cada 4 pulsos y con el número de su compás en bar_times
    downs = np.flatnonzero(nums > 0)
    assert np.all(np.diff(downs) == 4)
    for d in downs:
        assert a.bar_times[nums[d] - 1] == pytest.approx(beats[d], abs=1e-6)
    assert beats[0] >= -a.grid.bar and beats[-1] <= a.duration + a.grid.bar


def test_shift_fixed_and_variable():
    a = fixed_analysis()
    g = GE.shifted(a.grid, 0.0123)
    assert g.t0 == pytest.approx(0.3123) and g.bpm == 100 and g.source == "manual"
    b = a.with_grid(g)
    assert np.allclose(np.array(b.bar_times[1:]) - np.array(a.bar_times[1:]), 0.0123)
    v = var_analysis()
    before = GE.beat_times(v)[0]
    g = GE.shifted(GE.shifted(v.grid, 0.004), -0.001)
    assert g.var and g.shift == pytest.approx(0.003) and g.source == "manual"
    w = v.with_grid(g)
    after = GE.beat_times(w)[0]
    assert after[GE.nearest(after, 30.0)] - before[GE.nearest(before, 30.0)] == \
        pytest.approx(0.003, abs=1e-6)
    assert w.bar_times[5] - v.bar_times[5] == pytest.approx(0.003, abs=1e-6)


def test_set_downbeat_keeps_lines():
    a = fixed_analysis()
    beats, nums = GE.beat_times(a)
    k = next(i for i in range(GE.nearest(beats, 10.0), len(beats)) if nums[i] == 0)
    b = a.with_grid(GE.with_downbeat(a.grid, beats[k]))
    b_beats, b_nums = GE.beat_times(b)
    assert b.grid.bpm == a.grid.bpm and b.grid.source == "manual"
    j = GE.nearest(b_beats, beats[k])
    assert b_beats[j] == pytest.approx(beats[k]) and b_nums[j] > 0
    # las líneas son las mismas
    ph = (b_beats - beats[0]) / 0.6
    assert np.allclose(ph, np.round(ph), atol=1e-6)


def test_set_downbeat_variable():
    v = var_analysis()
    beats, nums = GE.beat_times(v)
    k = next(i for i in range(GE.nearest(beats, 20), len(beats)) if nums[i] == 0)
    w = v.with_grid(GE.with_downbeat(v.grid, beats[k]))
    assert w.variable
    assert any(abs(b - beats[k]) < 1e-6 for b in w.bar_times)


def test_rebpm_and_stretch_keep_anchor():
    a = fixed_analysis()
    beats, nums = GE.beat_times(a)
    ia = GE.nearest(beats, 5.0) + 2               # un pulso que no es el «1»
    anchor, phase = beats[ia], GE.phase_at(nums, ia)
    assert phase != 0
    # el pulso 64 después del ancla, 30 ms más tarde: el tempo baja y el ancla se queda
    n = 64
    g = GE.stretched(anchor, phase, n, beats[ia + n] + 0.030)
    assert g.source == "manual" and not g.var
    assert g.bpm == pytest.approx(60 * n / (beats[ia + n] + 0.03 - anchor))
    b = a.with_grid(g)
    nb, nn = GE.beat_times(b)
    j = GE.nearest(nb, anchor)
    assert nb[j] == pytest.approx(anchor, abs=1e-9)
    assert nb[j + n] == pytest.approx(beats[ia + n] + 0.030, abs=1e-9)
    assert GE.phase_at(nn, j) == phase           # el ancla, en el mismo pulso del compás
    # hacia atrás también
    assert GE.stretched(anchor, phase, -8, beats[ia - 8] - 0.01).bpm < a.grid.bpm
    # el ancla misma o un tempo absurdo: nada
    assert GE.stretched(anchor, phase, 0, anchor + 1) is None
    assert GE.stretched(anchor, phase, 4, anchor - 1) is None
    assert GE.rebpm(300, anchor, 0) is None
    # BPM escrito: el ancla se queda
    c = a.with_grid(GE.rebpm(101.37, anchor, phase))
    cb, cn = GE.beat_times(c)
    k = GE.nearest(cb, anchor)
    assert cb[k] == pytest.approx(anchor, abs=1e-9) and GE.phase_at(cn, k) == phase


def test_to_fixed_from_variable():
    v = var_analysis()
    beats, nums = GE.beat_times(v)
    g = GE.to_fixed(beats, nums, 30.0)
    assert not g.var and g.source == "manual"
    assert 100 < g.bpm < 104
    downs = beats[nums > 0]
    assert np.min(np.abs(downs - g.t0)) < 1e-9          # clavada en un «1» de la variable
    assert abs(g.t0 - 30.0) < v.grid.bar


def test_tap_bpm():
    assert GE.tap_bpm([]) is None
    assert GE.tap_bpm([0.0, 0.5]) is None
    assert GE.tap_bpm([0.0, 0.5, 1.0]) == pytest.approx(120.0)
    rng = np.random.default_rng(1)
    taps = list(np.arange(10) * 0.625 + rng.normal(0, 0.008, 10))
    assert GE.tap_bpm(taps) == pytest.approx(96.0, abs=1.0)
    # tras una pausa larga, cuentan solo los nuevos
    assert GE.tap_bpm([0.0, 0.5, 1.0, 1.5, 10.0, 10.6, 11.2]) == pytest.approx(100.0)
    assert GE.tap_bpm([0.0, 0.5, 1.0, 9.0, 9.6]) is None


def test_click_track_on_the_sample():
    beats = np.array([0.1, 0.6, 1.1])
    nums = np.array([1, 0, 0])
    c = GE.click_track(SR * 2, SR, beats, nums)
    for b in beats:
        s = int(round(b * SR))
        assert c[s - 1] == 0 and np.abs(c[s:s + 40]).max() > 0.05
    s0, s1 = int(0.1 * SR), int(0.6 * SR)            # el «1», más fuerte
    assert np.abs(c[s0:s0 + 400]).max() > np.abs(c[s1:s1 + 400]).max()
    mix = np.ones((2, SR * 2), np.float32)
    out = GE.with_click(mix, beats, nums, SR)
    assert out.shape == mix.shape and out.max() <= 1.0


# --------------------------------------------------------------------------- no se pierde

@pytest.fixture
def cache(tmp_path, monkeypatch):
    """La caché de análisis en una carpeta temporal."""
    monkeypatch.setattr(A, "cache_dir", lambda path, model: tmp_path / "cache" / Path(path).stem)
    return tmp_path


def manual(a, dt=0.0071):
    return a.with_grid(GE.shifted(a.grid, dt))


def test_manual_grid_survives_reopen_and_file_hints(cache):
    a = manual(fixed_analysis())
    A.save_grid("x/cancion.mp3", "m", a)
    # el archivo dice el doble del tempo: la rejilla a mano no se toca
    b = A.load_or_analyze("x/cancion.mp3", None, None, "m",
                          hints=FileHints(bpms=[(200.0, "nombre")]))
    assert b.grid == a.grid and b.grid.source == "manual"
    assert b.bar_times == pytest.approx(a.bar_times)
    # con tempo variable y su desplazamiento, igual
    v = manual(var_analysis(), 0.002)
    A.save_grid("x/var.mp3", "m", v)
    w = A.load_or_analyze("x/var.mp3", None, None, "m", hints=FileHints())
    assert w.grid.shift == pytest.approx(0.002) and w.grid.var and w.variable
    assert w.bar_times == pytest.approx(v.bar_times)


def test_old_json_without_shift_loads():
    d = json.loads(fixed_analysis().to_json())
    for k in ("grid", "auto_grid"):
        d[k].pop("shift")
    assert A.Analysis.from_json(json.dumps(d)).grid.shift == 0.0


def test_manual_grid_survives_migrations(cache, monkeypatch):
    a = manual(fixed_analysis())
    g = a.grid
    # revisión antigua de la rejilla automática: se recalcula la automática, no la elegida
    a.grid_rev, a.var_checked = 0, False
    monkeypatch.setattr(A, "run_beat_this", lambda audio: (np.arange(0.3, 60, 0.6), None))
    monkeypatch.setattr(A, "fixed_grid", lambda *a_, **k: (0.6, 0.31, 10, 0.002))
    monkeypatch.setattr(A, "variable_grid", lambda *a_, **k: {})
    assert A.update_grid(a, np.zeros((2, 10), np.float32), {"drums": None})
    assert a.grid == g and a.auto_grid.t0 != g.t0
    # rekordbox vuelto a leer
    import viplive.rekordbox as rb

    class G:
        bpm, first_downbeat, dynamic = 100.0, 0.29, False
    monkeypatch.setattr(rb, "find_grid", lambda path, dur: G())
    a.rb_rev = 0
    assert A.refresh_rb_grid(a, "x.mp3")
    assert a.grid == g and a.rb_grid.t0 == 0.29
    # nivel de la voz
    a.vocal_rev = 0
    assert A.refresh_vocal_levels(a, {"vocals": np.zeros((2, SR * 2), np.float32)})
    assert a.grid == g
    # y todo junto al cargar de la caché
    a.grid_rev, a.rb_rev, a.vocal_rev, a.var_checked = 0, 0, 0, False
    A.save_grid("x/m.mp3", "m", a)
    b = A.load_or_analyze("x/m.mp3", np.zeros((2, 10), np.float32),
                          {"vocals": np.zeros((2, SR), np.float32), "drums": None}, "m",
                          hints=FileHints(bpms=[(50.0, "etiqueta")]))
    assert b.grid == g


# --------------------------------------------------------------------------- controlador

@pytest.fixture
def ctl(tmp_path, monkeypatch, track):
    pytest.importorskip("PySide6")
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtCore import QSettings
    from PySide6.QtWidgets import QApplication
    from test_trim_ui import FakeAnalyzer
    from viplive import arrange as R
    from viplive import controller as C
    app = QApplication.instance() or QApplication([])
    monkeypatch.setattr(C, "QSettings",
                        lambda *a: QSettings(str(tmp_path / "ajustes.ini"), QSettings.IniFormat))
    monkeypatch.setattr(C, "SESSION", tmp_path / "sesion.json")
    monkeypatch.setattr(C, "AnalyzeWorker", FakeAnalyzer)
    monkeypatch.setattr(A, "cache_dir", lambda path, model: tmp_path / "cache" / Path(path).stem)
    c = C.Controller()
    c.audio_out.setMuted(True)
    c.mix_out.setMuted(True)
    monkeypatch.setattr(c, "select", lambda i: None)
    renders = []
    monkeypatch.setattr(c.render_timer, "start", lambda *a: renders.append(1))
    c.renders = renders
    # (una copia: los cambios de rejilla no pasan a otras pruebas)
    track = R.Track(track.path, track.mix, track.stems,
                    A.Analysis.from_json(track.analysis.to_json()))
    p = R.default_params(track, "Hype (con efectos)")
    paths = []
    for n in ("a.mp3", "b.mp3"):
        f = tmp_path / n
        f.write_bytes(b"no es audio")
        paths.append(str(f))
    c.add_paths(paths, select=False)
    for it in c.items:
        it.status, it.analysis = "lista", A.Analysis.from_json(track.analysis.to_json())
        it.params, it.preset = p, "Hype (con efectos)"
    track.analysis = c.items[0].analysis
    c.idx = 0
    c.track, c.result = track, R.render(track, p)
    yield c
    c.level_timer.stop()
    c.click_timer.stop()
    c.player.stop()
    for w in list(c.renderers):
        w.wait(5000)
    assert app is not None


def ready_to_edit(c, tmp_path):
    """El original y la versión ya preparados (sin hilos): Editar rejilla se abre al
    momento."""
    from viplive.workers import band_peaks, envelope, write_wav
    mix = c.track.mix
    wav = str(tmp_path / "orig.wav")
    write_wav(mix[:, :SR], wav)
    ready = (band_peaks(mix), envelope(mix), wav)
    c._orig[c.items[0].path] = ready
    c._ver = ready


def test_controller_edits_are_manual_saved_and_undoable(ctl, tmp_path):
    ready_to_edit(ctl, tmp_path)
    it = ctl.items[0]
    a0 = it.analysis
    ctl.setGridEdit(True)
    assert ctl.gridEdit and ctl.original
    info = ctl.gridInfo
    assert info["bpm"] == pytest.approx(a0.grid.bpm, abs=0.01) and len(info["beats"]) > 100
    n = len(ctl.renders)
    # mover arrastrando una línea: un ⌘Z; la línea cogida es el ancla
    ctl.gridShift(0.012, info["beats"][40])
    assert it.analysis.grid.t0 == pytest.approx(a0.grid.t0 + 0.012)
    assert it.analysis.grid.source == "manual"
    assert ctl.gridInfo["anchor"] == pytest.approx(info["beats"][40] + 0.012, abs=1e-6)
    saved = A.Analysis.from_json((tmp_path / "cache" / "a" / "analysis.json").read_text())
    assert saved.grid == it.analysis.grid
    # ← → de 1 ms: todos seguidos, un solo ⌘Z
    for _ in range(5):
        ctl.gridNudgeMs(1)
    assert it.analysis.grid.t0 == pytest.approx(a0.grid.t0 + 0.017)
    ctl.undo()
    assert it.analysis.grid.t0 == pytest.approx(a0.grid.t0 + 0.012)
    ctl.undo()
    assert it.analysis is a0
    ctl.redo()
    assert it.analysis.grid.t0 == pytest.approx(a0.grid.t0 + 0.012)
    # BPM: el ancla se queda
    anc = ctl.gridInfo["anchor"]
    ctl.gridStepBpm(0.01)
    assert it.analysis.grid.bpm == pytest.approx(round(a0.grid.bpm + 0.01, 2))
    assert ctl.gridInfo["anchor"] == pytest.approx(anc, abs=1e-6)
    beats = np.array(ctl.gridInfo["beats"])
    # estirar con ⌥: el pulso 16 después del ancla va 20 ms más tarde
    i = GE.nearest(beats, anc)
    ctl.gridStretch(beats[i + 16], beats[i + 16] + 0.02)
    nb = np.array(ctl.gridInfo["beats"])
    j = GE.nearest(nb, anc)
    assert nb[j] == pytest.approx(anc, abs=1e-6)
    assert nb[j + 16] == pytest.approx(beats[i + 16] + 0.02, abs=1e-6)
    # el «1» en el pulso más cercano
    ctl.gridSetDownbeat(nb[j + 1] + 0.01)
    b2 = np.array(ctl.gridInfo["beats"])
    assert ctl.gridInfo["nums"][GE.nearest(b2, nb[j + 1])] > 0
    # ×2 / ÷2 y Tap
    bpm = it.analysis.grid.bpm
    ctl.gridScale(2.0)
    assert it.analysis.grid.bpm == pytest.approx(bpm * 2)
    ctl.gridScale(0.5)
    ctl._taps = [time.monotonic() - 1.0, time.monotonic() - 0.5]
    ctl.gridTap()
    assert it.analysis.grid.bpm == pytest.approx(120, abs=3)
    assert len(ctl.renders) == n                # mientras se edita, no se monta
    # volver a la automática (y ⌘Z)
    ctl.setGridSource("auto")
    assert it.analysis.grid == a0.auto_grid
    ctl.undo()
    assert it.analysis.grid.source == "manual"
    # acabar: a la versión, que se monta con la rejilla nueva
    ctl.setGridEdit(False)
    assert not ctl.gridEdit and not ctl.original
    assert len(ctl.renders) > n


def test_apply_to_all_does_not_copy_the_grid(ctl, tmp_path):
    ready_to_edit(ctl, tmp_path)
    ctl.setGridEdit(True)
    ctl.gridShift(0.02, -1)
    ctl.setGridEdit(False)
    other = ctl.items[1]
    before = other.analysis
    ctl.applyToAll()
    assert other.analysis is before and other.analysis.grid.source != "manual"


def test_not_ready_does_not_open(ctl):
    ctl._ver = None                          # la versión aún no está
    ctl.setGridEdit(True)
    assert not ctl.gridEdit


# --------------------------------------------------------------------------- interfaz

WAVE = """
import QtQuick
import "%s"
Item {
    width: 1000; height: 300
    property var shifts: []
    property var stretches: []
    property var downs: []
    property var seeks: []
    WaveView {
        id: wv
        objectName: "wv"
        anchors.fill: parent
        duration: %f
        barLen: 2.4
        original: true
        gridEdit: true
        gridInfo: info
        onGridShift: (dt, g) => shifts = shifts.concat([[dt, g]])
        onGridStretch: (f, t) => stretches = stretches.concat([[f, t]])
        onGridDownbeat: (t) => downs = downs.concat([t])
        onSeek: (t) => seeks = seeks.concat([t])
    }
}
"""


def test_grid_edit_view(tmp_path, track):
    pytest.importorskip("PySide6")
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtCore import QPoint, QPointF, Qt, QUrl
    from PySide6.QtQuick import QQuickItem, QQuickView
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication
    from viplive import waveitem
    from viplive.workers import PEAK_RATE, band_peaks
    app = QApplication.instance() or QApplication([])
    a = track.analysis
    beats, nums = GE.beat_times(a)
    info = {"beats": [float(b) for b in beats], "nums": [int(n) for n in nums],
            "bpm": a.grid.bpm, "var": False, "source": "auto", "anchor": float(a.grid.t0),
            "phase": 0, "hasRb": False}
    waveitem.set_wave(band_peaks(track.mix), PEAK_RATE, None)
    view = QQuickView()
    warns = []
    view.engine().warnings.connect(lambda ws: warns.extend(w.toString() for w in ws))
    view.rootContext().setContextProperty("info", info)
    f = tmp_path / "grid.qml"
    f.write_text(WAVE % ((ROOT / "viplive" / "qml").as_uri(), a.duration), encoding="utf-8")
    view.setSource(QUrl.fromLocalFile(str(f)))
    assert not view.errors(), [e.toString() for e in view.errors()]
    view.show()
    QTest.qWait(100)
    root = view.rootObject()
    wv = root.findChild(QQuickItem, "wv")
    ge = root.findChild(QQuickItem, "gridEdit")
    assert ge.property("visible")
    assert wv.property("minLen") == pytest.approx(0.3)   # se acerca más que de normal
    i = next(k for k in range(GE.nearest(beats, 10.0), len(beats)) if nums[k] > 0)
    wv.setProperty("zoomed", True)
    wv.setProperty("viewLen", 4.8)
    wv.setProperty("viewStart", float(beats[i] - 1.2))
    QTest.qWait(80)
    assert ge.property("count") > 8 and ge.property("showBeats")
    o = ge.mapToScene(QPointF(0, 0))

    def px(t):
        return int(round(o.x() + (t - wv.property("viewStart")) / wv.property("viewLen")
                         * ge.property("width")))
    y = int(o.y() + ge.property("height") / 2)
    sec_px = wv.property("viewLen") / ge.property("width")
    # arrastrar una línea: mover (dt ≈ lo arrastrado, sin imán)
    x0 = px(beats[i + 1])
    QTest.mouseMove(view, QPoint(x0, y))
    QTest.qWait(30)
    QTest.mousePress(view, Qt.LeftButton, Qt.NoModifier, QPoint(x0, y))
    for k in range(1, 6):
        QTest.mouseMove(view, QPoint(x0 + 4 * k, y))
        QTest.qWait(15)
    assert ge.property("mode") == 1
    QTest.mouseRelease(view, Qt.LeftButton, Qt.NoModifier, QPoint(x0 + 20, y))
    QTest.qWait(30)
    sh = root.property("shifts").toVariant()
    assert len(sh) == 1
    assert sh[0][0] == pytest.approx(20 * sec_px, abs=2 * sec_px)
    assert sh[0][1] == pytest.approx(beats[i + 1], abs=1e-6)
    assert ge.property("mode") == 0
    # ⌥ + arrastrar otra línea: estirar desde el ancla
    x1 = px(beats[i + 4])
    QTest.mouseMove(view, QPoint(x1, y))
    QTest.qWait(30)
    QTest.mousePress(view, Qt.LeftButton, Qt.AltModifier, QPoint(x1, y))
    for k in range(1, 4):
        QTest.mouseMove(view, QPoint(x1 + 3 * k, y))
        QTest.qWait(15)
    assert ge.property("mode") == 2
    QTest.mouseRelease(view, Qt.LeftButton, Qt.AltModifier, QPoint(x1 + 9, y))
    QTest.qWait(30)
    st = root.property("stretches").toVariant()
    assert len(st) == 1 and st[0][0] == pytest.approx(beats[i + 4], abs=1e-6)
    assert st[0][1] == pytest.approx(beats[i + 4] + 9 * sec_px, abs=2 * sec_px)
    # doble clic en una línea: el «1» ahí (y el clic, escuchar desde la línea)
    x2 = px(beats[i + 2])
    QTest.mouseMove(view, QPoint(x2, y))
    QTest.qWait(30)
    QTest.mouseDClick(view, Qt.LeftButton, Qt.NoModifier, QPoint(x2, y))
    QTest.qWait(30)
    downs = root.property("downs").toVariant()
    assert len(downs) == 1 and downs[0] == pytest.approx(beats[i + 2], abs=1e-6)
    assert root.property("seeks").toVariant()[0] == pytest.approx(beats[i + 2], abs=1e-6)
    assert not warns, warns
    view.close()
    assert app is not None


def test_main_grid_edit_opens_without_warnings(ctl, tmp_path):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from test_ui_qml import find, load_main
    ready_to_edit(ctl, tmp_path)
    eng, win, warns = load_main(ctl)
    win.setProperty("width", 1040)
    win.setProperty("height", 680)
    win.requestActivate()
    QTest.qWait(200)
    assert find(win, "gridBtn").property("visible")
    QTest.keyClick(win, Qt.Key_R)                    # R: Editar rejilla
    QTest.qWait(200)
    assert ctl.gridEdit and ctl.original
    assert find(win, "gridBar").property("visible")
    assert find(win, "gridEdit").property("visible")
    t0 = ctl.items[0].analysis.grid.t0
    QTest.keyClick(win, Qt.Key_Right)                 # → 1 ms
    QTest.keyClick(win, Qt.Key_Right, Qt.ShiftModifier)   # ⇧→ 10 ms
    QTest.qWait(50)
    assert ctl.items[0].analysis.grid.t0 == pytest.approx(t0 + 0.011)
    ctl.setGridClick(True)
    win.setProperty("width", 1920)
    win.setProperty("height", 1200)
    QTest.qWait(300)
    QTest.keyClick(win, Qt.Key_Escape)                # Esc: acabar
    QTest.qWait(100)
    assert not ctl.gridEdit and not ctl.original
    assert not warns, warns
    win.close()
