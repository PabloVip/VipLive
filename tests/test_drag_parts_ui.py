"""Arrastrar los bordes de las partes en el controlador: los bordes que ve la interfaz,
qué ajuste cambia, ⌘Z, la sesión y «Aplicar a todas». Necesitan PySide6."""

import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

pytest.importorskip("PySide6")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from viplive import arrange as R  # noqa: E402

from test_trim_ui import FakeAnalyzer, ctl, song  # noqa: E402,F401


@pytest.fixture
def ready(ctl, song):  # noqa: F811
    """La versión que se ve, montada con los ajustes de la canción abierta."""
    t, p, r = song
    it = ctl.items[0]
    ctl._result_params = (it.path, it.analysis, p)
    return ctl


def edge(c, id_):
    return next(e for e in c.partEdges if e["id"] == id_)


def test_edges_for_the_interface(ready, song):
    t, p, r = song
    es = ready.partEdges
    assert [e["id"] for e in es] == ["intro_end", "voz_start", "voz_end", "final_start",
                                     "final_end"]
    bt = R.version_bars(r.bar_times)
    for e in es:
        assert e["t"] == pytest.approx(bt[e["bar"]], abs=1e-3)
        assert e["handles"] and all(h["side"] in ("start", "end") for h in e["handles"])
    assert edge(ready, "intro_end")["value"] == p.intro_bars
    # el original no se arrastra
    ready._orig_on = True
    assert ready.partEdges == []
    ready._orig_on = False


def test_drag_changes_params_and_renders(ready, song):
    t, p, r = song
    it = ready.items[0]
    assert ready.dragPart("intro_end", 8)
    assert it.params.intro_bars == p.intro_bars + 8 and it.custom
    assert ready.params["intro_bars"] == p.intro_bars + 8       # el paso de Ajustes también
    assert ready.renders                                          # vuelve a montar
    # lo de fuera de los límites se cuadra: la intro, hasta 32
    assert ready.dragPart("intro_end", 100)
    assert it.params.intro_bars == 32
    # sin cambio, nada (ni ⌘Z de más)
    n = len(it.undo)
    assert not ready.dragPart("intro_end", 0)
    assert not ready.dragPart("no_existe", 4)
    assert len(it.undo) == n


def test_drag_final_and_undo(ready, song):
    t, p, r = song
    it = ready.items[0]
    eb = next(s for s in reversed(r.sections) if s.kind == R.OUTRO).b1
    assert ready.dragPart("final_end", -4)
    assert it.params.outro_bars == p.outro_bars - 4 and it.params.end_bar == eb - 4
    assert ready.dragPart("voz_end", 2)
    assert it.params.acapella_bars == p.acapella_bars + 2
    ready.undo()
    assert it.params.acapella_bars == p.acapella_bars and it.params.outro_bars == p.outro_bars - 4
    ready.undo()
    assert it.params.outro_bars == p.outro_bars and it.params.end_bar == p.end_bar
    ready.redo()
    assert it.params.outro_bars == p.outro_bars - 4


def test_apply_to_all_and_session(ready, song):
    """Los compases de cada parte son del estilo (se copian); dónde canta (inicio y fin de
    la voz, compases a capela) es de cada canción."""
    from viplive import controller as C
    t, p, r = song
    a, b = ready.items
    b.params = R.replace(p)
    assert ready.dragPart("intro_end", 4)
    assert ready.dragPart("final_end", -2)                     # outro_bars y end_bar
    assert ready.dragPart("voz_end", 1)                        # acapella_bars
    ready.applyToAll()
    assert b.params.intro_bars == p.intro_bars + 4
    assert b.params.outro_bars == p.outro_bars - 2
    assert b.params.end_bar == p.end_bar and b.params.acapella_bars == p.acapella_bars
    assert "body_end" in ready.SONG_SPECIFIC
    ready.save_session()
    c2 = C.Controller()
    c2.restore_session()
    a2 = next(it for it in c2.items if it.path == a.path)
    d = {**(a2.saved or {}), **(a2.overrides or {})}
    assert d["intro_bars"] == p.intro_bars + 4 and d["acapella_bars"] == p.acapella_bars + 1
    c2.level_timer.stop()


def test_style_change_forgets_dragged_parts(ready, song):
    t, p, r = song
    it = ready.items[0]
    assert ready.dragPart("final_end", -3)
    ready.setPreset("Hype (con efectos)")
    assert it.params.outro_bars == p.outro_bars and it.params.end_bar == p.end_bar


# --------------------------------------------------------------------------- QML

QML = """
import QtQuick
import "%s"
import "%s/PartDrag.js" as PD
Item {
    id: root
    width: 1000; height: 320
    property var dragged: []
    property real seeked: -1
    // el imán: al compás más cercano; con ⇧, la parte en múltiplos de 4
    readonly property var snaps: [PD.snap(edgesData[0], lanesData.bars, 24.9, false, 8, 1),
                                  PD.snap(edgesData[0], lanesData.bars, 24.9, true, 8, 1),
                                  PD.snap(edgesData[0], lanesData.bars, 500, false, 8, 1),
                                  PD.barT(lanesData.bars, lanesData.bars.length + 1)]
    Item {
        id: fakeWv
        property real viewStart: 0; property real viewLen: %f; property real shownPos: 0
        property real tileStart: 0; property real tileEnd: viewLen; property real duration: viewLen
        property bool zoomed: false; property bool playing: false; property bool follow: true
        property real trimStart: 0; property real trimEnd: viewLen; property bool trimmed: false
        property bool canTrim: false
        width: 900
        function inView(t) { return true }
        function snapTrim(t, which, phrase) { return { t: t, bar: 1 } }
    }
    LanesView {
        objectName: "lanes"
        anchors.fill: parent; wv: fakeWv; lanes: lanesData; version: 1; stems: false
        edges: edgesData
        onSeek: (t) => root.seeked = t
        onDragPart: (id, d) => root.dragged = root.dragged.concat([id + ":" + d])
    }
}
"""


def test_lanes_grip_drag_emits_bars(tmp_path):
    from PySide6.QtCore import QPoint, Qt, QUrl
    from PySide6.QtQuick import QQuickView
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication
    import numpy as np
    from test_lanes import LIVE, fake_result
    from viplive import lanes as LN, partdrag as PD, waveitem
    app = QApplication.instance() or QApplication([])
    r = fake_result(LIVE, tail=3.0)
    p = R.LiveParams(intro_bars=8, acapella_bars=8, outro_bars=8, start_bar=8, end_bar=56)
    d = LN.lanes_for(r, p)
    es = [e.to_dict() for e in PD.edges(r, p)]
    assert es[0]["id"] == "intro_end" and es[0]["t"] == pytest.approx(16)
    waveitem.set_wave(np.random.default_rng(0).random((3, int(d["duration"] * 150)))
                      .astype(np.float32), 150.0, d["bars"][:-1])
    view = QQuickView()
    warns = []
    view.engine().warnings.connect(lambda ws: warns.extend(w.toString() for w in ws))
    view.rootContext().setContextProperty("lanesData", d)
    view.rootContext().setContextProperty("edgesData", es)
    qml = (Path(__file__).resolve().parents[1] / "viplive" / "qml").as_uri()
    f = tmp_path / "drag.qml"
    f.write_text(QML % (qml, qml, d["duration"]), encoding="utf-8")
    view.setSource(QUrl.fromLocalFile(str(f)))
    assert not view.errors(), [e.toString() for e in view.errors()]
    view.show()
    QTest.qWait(150)
    root = view.rootObject()
    # 24,9 s → la línea de 24 s (4 compases más); con ⇧, 12 compases de intro; pasado el
    # final, hasta el límite (32 compases); y las líneas siguen tras el final
    snaps = root.property("snaps").toVariant()
    assert snaps[:3] == [4, 4, 24]
    assert snaps[3] == pytest.approx(d["bars"][-1] + 2 * 2.0)
    lv = root.findChild(type(root), "lanes")
    head, tl_w = lv.property("headW"), 1000 - lv.property("headW")
    px = lambda t: int(head + t / d["duration"] * tl_w)  # noqa: E731
    y = int(lv.property("lanesTop") + lv.property("laneH") / 2)        # fila de la intro
    QTest.mouseMove(view, QPoint(px(16) - 3, y))
    QTest.qWait(50)
    QTest.mousePress(view, Qt.LeftButton, Qt.NoModifier, QPoint(px(16) - 3, y))
    for t in (17, 19, 22, 24.4):
        QTest.mouseMove(view, QPoint(px(t) - 3, y))
        QTest.qWait(15)
    assert lv.property("dragEdge") is not None and lv.property("dragD") == 4
    QTest.mouseRelease(view, Qt.LeftButton, Qt.NoModifier, QPoint(px(24.4) - 3, y))
    QTest.qWait(30)
    assert root.property("dragged").toVariant() == ["intro_end:4"]
    assert lv.property("dragPending")                 # se ve hasta que llega la versión nueva
    view.rootContext().setContextProperty("lanesData", dict(d))
    QTest.qWait(30)
    assert not lv.property("dragPending") and lv.property("dragEdge") is None
    # un clic en el borde (sin arrastrar) escucha desde ahí, como en el clip
    QTest.mouseClick(view, Qt.LeftButton, Qt.NoModifier, QPoint(px(16) - 3, y))
    QTest.qWait(30)
    assert root.property("seeked") == pytest.approx(16, abs=1)
    assert root.property("dragged").toVariant() == ["intro_end:4"]
    assert not warns, warns
    view.close()
    assert app is not None


def test_lanes_zero_final_grip_at_the_end(tmp_path):
    """El final de una transición arrastrado a 0 compases: su agarre está al final de la
    versión; se ve justo antes (después no cabía y no se veía) y se arrastra a la
    derecha para sacarlo otra vez."""
    pytest.importorskip("python_stretch")
    from PySide6.QtCore import QPoint, Qt, QUrl
    from PySide6.QtQuick import QQuickView
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication
    from test_drag_ripple import version
    from test_mashup3 import song as song3
    import numpy as np
    from viplive import lanes as LN, mashup as MX, partdrag as PD, waveitem
    app = QApplication.instance() or QApplication([])
    ts = [song3(96, "A", seed=0, hz=330), song3(120, "R", seed=3, hz=450, bars=160)]
    p = MX.MashParams(kind="transition", clean_vocals=False, outro_bars=0)
    r = version(ts, p)
    d = LN.lanes_for(r, p)
    es = [e.to_dict() for e in PD.edges(r, p, ts[-1].analysis, ts[0].analysis)]
    fin = next(e for e in es if e["id"] == "final_end")
    assert fin["zero"] and fin["t"] == pytest.approx(d["duration"], abs=0.05)
    es = [fin] + [e for e in es if e is not fin]       # (el QML mira edgesData[0])
    waveitem.set_wave(np.random.default_rng(0).random((3, int(d["duration"] * 150)))
                      .astype(np.float32), 150.0, d["bars"][:-1])
    view = QQuickView()
    warns = []
    view.engine().warnings.connect(lambda ws: warns.extend(w.toString() for w in ws))
    view.rootContext().setContextProperty("lanesData", d)
    view.rootContext().setContextProperty("edgesData", es)
    qml = (Path(__file__).resolve().parents[1] / "viplive" / "qml").as_uri()
    f = tmp_path / "drag.qml"
    f.write_text(QML % (qml, qml, d["duration"]), encoding="utf-8")
    view.setSource(QUrl.fromLocalFile(str(f)))
    assert not view.errors(), [e.toString() for e in view.errors()]
    view.show()
    QTest.qWait(150)
    root = view.rootObject()
    lv = root.findChild(type(root), "lanes")
    head = lv.property("headW")
    keys = [ln["key"] for ln in d["lanes"]]
    row = keys.index("final")
    y = int(lv.property("lanesTop") + row * (lv.property("laneH") + lv.property("gap"))
            + lv.property("laneH") / 2)
    x = int(1000 - 7)                                   # el agarre, dentro de la vista
    QTest.mouseMove(view, QPoint(x, y))
    QTest.qWait(50)
    QTest.mousePress(view, Qt.LeftButton, Qt.NoModifier, QPoint(x, y))
    bar_px = (1000 - head) * (d["bars"][-1] - d["bars"][-2]) / d["duration"]
    for k in range(1, 6):
        QTest.mouseMove(view, QPoint(int(x + k * bar_px), y))
        QTest.qWait(15)
    assert lv.property("dragEdge") is not None and lv.property("dragD") > 0
    QTest.mouseRelease(view, Qt.LeftButton, Qt.NoModifier, QPoint(int(x + 5 * bar_px), y))
    QTest.qWait(30)
    got = root.property("dragged").toVariant()
    assert len(got) == 1 and got[0].startswith("final_end:") and int(got[0].split(":")[1]) > 0
    assert not warns, warns
    view.close()
    assert app is not None


def test_choruses_reset_dragged_short_end(ready, song):
    t, p, r = song
    it = ready.items[0]
    it.params = R.replace(p, kind="short", body_end=30)
    ready.setParam("choruses", 1)
    assert it.params.choruses == 1 and it.params.body_end is None
    ready.undo()
    assert it.params.body_end == 30


WAVE_QML = """
import QtQuick
import "%s"
Item {
    width: 1000; height: 300
    property var dragged: []
    WaveView {
        objectName: "wave"
        anchors.fill: parent
        sections: sectionsData; duration: %f; trimBars: barsData; trimEnd: %f
        edges: edgesData
        onDragPart: (id, d) => parent.dragged = parent.dragged.concat([id + ":" + d])
    }
}
"""


def test_wave_strip_drag(tmp_path):
    """En la cinta de partes de la onda: un agarre por borde, el contorno de cómo quedan
    y, al soltar, los compases que se ha movido."""
    from PySide6.QtCore import QPoint, Qt, QUrl
    from PySide6.QtQuick import QQuickView
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication
    import numpy as np
    from test_lanes import LIVE, fake_result
    from viplive import lanes as LN, partdrag as PD, waveitem
    app = QApplication.instance() or QApplication([])
    r = fake_result(LIVE, tail=3.0)
    p = R.LiveParams(intro_bars=8, acapella_bars=8, outro_bars=8, start_bar=8, end_bar=56)
    d = LN.lanes_for(r, p)
    secs = [dict(c, color="#4aa8ff") for ln in d["lanes"] for c in ln["clips"]]
    secs.sort(key=lambda c: c["start"])
    es = [e.to_dict() for e in PD.edges(r, p)]
    waveitem.set_wave(np.random.default_rng(0).random((3, int(d["duration"] * 150)))
                      .astype(np.float32), 150.0, d["bars"][:-1])
    view = QQuickView()
    warns = []
    view.engine().warnings.connect(lambda ws: warns.extend(w.toString() for w in ws))
    for k, v in (("sectionsData", secs), ("barsData", d["bars"]), ("edgesData", es)):
        view.rootContext().setContextProperty(k, v)
    f = tmp_path / "wave.qml"
    qml = (Path(__file__).resolve().parents[1] / "viplive" / "qml").as_uri()
    f.write_text(WAVE_QML % (qml, d["duration"], d["duration"]), encoding="utf-8")
    view.setSource(QUrl.fromLocalFile(str(f)))
    assert not view.errors(), [e.toString() for e in view.errors()]
    view.show()
    QTest.qWait(150)
    root = view.rootObject()
    wv = root.findChild(type(root), "wave")
    assert len(wv.property("waveEdges").toVariant()) == 4       # uno por borde
    px = lambda t: int(t / d["duration"] * 1000)  # noqa: E731
    # el final a capela (empieza en 96 s) hacia la izquierda 4 compases
    QTest.mouseMove(view, QPoint(px(96) - 2, 13))
    QTest.mousePress(view, Qt.LeftButton, Qt.NoModifier, QPoint(px(96) - 2, 13))
    for t in (94, 91, 88.3):
        QTest.mouseMove(view, QPoint(px(t) - 2, 13))
        QTest.qWait(15)
    assert wv.property("dragD") == -4
    QTest.mouseRelease(view, Qt.LeftButton, Qt.NoModifier, QPoint(px(88.3) - 2, 13))
    QTest.qWait(30)
    assert root.property("dragged").toVariant() == ["final_start:-4"]
    assert wv.property("dragPending")
    assert not warns, warns
    view.close()
    assert app is not None
