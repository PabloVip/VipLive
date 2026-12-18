"""Arreglos de la interfaz tras la revisión: la vista de pistas oculta no se recalcula
(cambiar de vista era lento), la onda tapada no se repinta, las marcas de Inicio y Fin
sin recorte no tapan el «1», una parte a 0 compases se puede sacar otra vez arrastrando
(en las pistas y en la cinta de la onda) y el fondo con carátulas claras deja leer los
textos. Necesitan PySide6."""

import os
import sys
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

pytest.importorskip("PySide6")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QObject, QPoint, Qt, QUrl  # noqa: E402
from PySide6.QtGui import QColor, QImage  # noqa: E402
from PySide6.QtQuick import QQuickView  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from test_lanes import LIVE, fake_result  # noqa: E402
from viplive import arrange as R  # noqa: E402
from viplive import covers  # noqa: E402
from viplive import lanes as LN  # noqa: E402
from viplive import partdrag as PD  # noqa: E402
from viplive import waveitem  # noqa: E402

QML_DIR = (ROOT / "viplive" / "qml").as_uri()


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


def load(tmp_path, name, qml, **ctx):
    view = QQuickView()
    warns = []
    view.engine().warnings.connect(lambda ws: warns.extend(w.toString() for w in ws))
    for k, v in ctx.items():
        view.rootContext().setContextProperty(k, v)
    f = tmp_path / name
    f.write_text(qml, encoding="utf-8")
    view.setSource(QUrl.fromLocalFile(str(f)))
    assert not view.errors(), [e.toString() for e in view.errors()]
    view.show()
    QTest.qWait(120)
    return view, view.rootObject(), warns


def child(root, name):
    return root.findChild(QObject, name)


def set_wave(d):
    waveitem.set_wave(np.random.default_rng(0).random((3, int(d["duration"] * 150)))
                      .astype(np.float32), 150.0, d["bars"][:-1])


# --------------------------------------------------------------------------- vista de pistas

LANES_QML = """
import QtQuick
import "%s"
Item {
    id: root
    width: 1000; height: 320
    property bool showLanes: true
    property var dragged: []
    Item {
        id: fakeWv
        objectName: "fakeWv"
        property real viewStart: 0; property real viewLen: %f; property real shownPos: 0
        property real tileStart: 0; property real tileEnd: viewLen; property real duration: %f
        property bool zoomed: false; property bool playing: false; property bool follow: true
        property real trimStart: 0; property real trimEnd: duration; property bool trimmed: false
        property bool canTrim: true
        width: 900
        function inView(t) { return true }
        function snapTrim(t, which, phrase) { return { t: Math.round(t / 2) * 2, bar: 1 } }
        function startAt(t) { } function endAt(t) { } function clearTrim() { }
    }
    LanesView {
        objectName: "lanes"
        visible: root.showLanes
        anchors.fill: parent; wv: fakeWv; lanes: lanesData; version: 1; stems: false
        edges: edgesData
        onDragPart: (id, d) => root.dragged = root.dragged.concat([id + ":" + d])
    }
}
"""


def test_hidden_lanes_keep_still_and_catch_up(app, tmp_path):
    """Oculta, la vista de pistas no sigue a la onda (no se recalcula nada mientras suena
    ni al cambiar de vista si nada se ha movido); al volver a verse, se pone al día."""
    r = fake_result(LIVE, tail=3.0)
    d = LN.lanes_for(r, R.LiveParams())
    set_wave(d)
    view, root, warns = load(tmp_path, "lanes.qml", LANES_QML % (QML_DIR, d["duration"], d["duration"]),
                             lanesData=d, edgesData=[])
    lv, wv = child(root, "lanes"), child(root, "fakeWv")
    wv.setProperty("viewLen", 40.0)
    wv.setProperty("viewStart", 10.0)
    wv.setProperty("shownPos", 12.0)
    QTest.qWait(20)
    assert lv.property("viewStart") == pytest.approx(10) and lv.property("viewLen") == pytest.approx(40)
    root.setProperty("showLanes", False)
    wv.setProperty("viewStart", 30.0)
    wv.setProperty("shownPos", 31.0)
    QTest.qWait(20)
    assert lv.property("viewStart") == pytest.approx(10)          # quieta
    assert lv.property("shownPos") == pytest.approx(12)
    root.setProperty("showLanes", True)
    QTest.qWait(20)
    assert lv.property("viewStart") == pytest.approx(30)          # al día
    assert lv.property("shownPos") == pytest.approx(31)
    assert not warns, warns
    view.close()


def test_trim_label_folds_without_trim(app, tmp_path):
    """Sin recorte, la etiqueta «Inicio» es una pestañita (no tapa el «1» de la regla);
    al pasar el ratón, o recortada, se ve entera."""
    r = fake_result(LIVE, tail=3.0)
    d = LN.lanes_for(r, R.LiveParams())
    set_wave(d)
    view, root, warns = load(tmp_path, "trim.qml", LANES_QML % (QML_DIR, d["duration"], d["duration"]),
                             lanesData=d, edgesData=[])
    pill = child(root, "trimPill_start")
    QTest.qWait(200)
    assert pill.property("width") <= 6
    p = pill.mapToScene(pill.boundingRect().center())
    QTest.mouseMove(view, QPoint(int(p.x()), int(p.y())))
    QTest.qWait(250)
    assert pill.property("width") > 20                             # «Inicio» entera
    QTest.mouseMove(view, QPoint(600, 300))
    QTest.qWait(250)
    assert pill.property("width") <= 6
    child(root, "fakeWv").setProperty("trimStart", 8.0)            # recortada: entera
    QTest.qWait(250)
    assert pill.property("width") > 20
    assert not warns, warns
    view.close()


NO_INTRO = [(R.ACAPELLA, 8, ("vocals", "other")), (R.FULL, 32, ("mix",)), (R.OUTRO, 8, ("vocals",))]


def no_intro():
    r = fake_result(NO_INTRO, tail=3.0)
    p = R.LiveParams(intro_bars=0, acapella_bars=8, outro_bars=8, start_bar=0, end_bar=48)
    es = [e.to_dict() for e in PD.edges(r, p)]
    zero = next(e for e in es if e["id"] == "intro_end")
    assert zero["zero"] and zero["t"] == pytest.approx(0) and zero["wave"]
    return r, p, es


def test_zero_intro_grip_in_lanes(app, tmp_path):
    """La intro arrastrada a 0 compases deja un clip plegado al principio de su fila (por
    encima del agarre del Inicio, que está en el mismo sitio): arrastrarlo la saca."""
    r, p, es = no_intro()
    d = LN.lanes_for(r, p)
    set_wave(d)
    view, root, warns = load(tmp_path, "zero.qml", LANES_QML % (QML_DIR, d["duration"], d["duration"]),
                             lanesData=d, edgesData=es)
    lv = child(root, "lanes")
    head, tl_w = lv.property("headW"), 1000 - lv.property("headW")
    px = lambda t: int(head + t / d["duration"] * tl_w)  # noqa: E731
    y = int(lv.property("lanesTop") + lv.property("laneH") / 2)        # fila de la intro
    x0 = px(0) + 8                                                       # el clip plegado
    QTest.mouseMove(view, QPoint(x0, y))
    QTest.qWait(30)
    QTest.mousePress(view, Qt.LeftButton, Qt.NoModifier, QPoint(x0, y))
    for t in (1.5, 4, 6.5, 8.3):
        QTest.mouseMove(view, QPoint(px(t) + 8, y))
        QTest.qWait(15)
    assert lv.property("dragD") == 4
    QTest.mouseRelease(view, Qt.LeftButton, Qt.NoModifier, QPoint(px(8.3) + 8, y))
    QTest.qWait(30)
    assert root.property("dragged").toVariant() == ["intro_end:4"]
    assert not warns, warns
    view.close()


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


def test_zero_intro_grip_in_wave_strip(app, tmp_path):
    r, p, es = no_intro()
    d = LN.lanes_for(r, p)
    secs = sorted((dict(c, color="#4aa8ff") for ln in d["lanes"] for c in ln["clips"]),
                  key=lambda c: c["start"])
    set_wave(d)
    view, root, warns = load(tmp_path, "zw.qml", WAVE_QML % (QML_DIR, d["duration"], d["duration"]),
                             sectionsData=secs, barsData=d["bars"], edgesData=es)
    wv = child(root, "wave")
    px = lambda t: int(t / d["duration"] * 1000)  # noqa: E731
    QTest.mouseMove(view, QPoint(6, 13))
    QTest.mousePress(view, Qt.LeftButton, Qt.NoModifier, QPoint(6, 13))
    for t in (2, 5, 8.2):
        QTest.mouseMove(view, QPoint(px(t) + 6, 13))
        QTest.qWait(15)
    assert wv.property("dragD") == 4
    QTest.mouseRelease(view, Qt.LeftButton, Qt.NoModifier, QPoint(px(8.2) + 6, 13))
    QTest.qWait(30)
    assert root.property("dragged").toVariant() == ["intro_end:4"]
    assert not warns, warns
    view.close()


# --------------------------------------------------------------------------- onda oculta

HIDDEN_QML = """
import QtQuick
import VipLive
Item {
    width: 600; height: 200
    property bool show: false
    property real t1: 10
    WaveImage { objectName: "img"; visible: parent.show; anchors.fill: parent; t0: 0; t1: parent.t1; version: 1 }
}
"""


def test_hidden_wave_is_not_painted(app, tmp_path, monkeypatch):
    """Oculta (tapada por las pistas), la onda no se repinta aunque cambie el zoom; al
    volver a verse, sí."""
    set_wave({"duration": 60.0, "bars": [0.0, 2.0, 4.0]})
    calls = []
    real = waveitem.render_rgba
    monkeypatch.setattr(waveitem, "render_rgba", lambda *a, **k: (calls.append(a), real(*a, **k))[1])
    view, root, warns = load(tmp_path, "hid.qml", HIDDEN_QML)
    for t in (12.0, 14.0, 16.0):
        root.setProperty("t1", t)
        QTest.qWait(40)
    assert calls == []
    root.setProperty("show", True)
    QTest.qWait(80)
    assert calls and calls[-1][1] == pytest.approx(16.0)
    assert not warns, warns
    view.close()


# --------------------------------------------------------------------------- carátulas claras

def solid(c, size=64):
    img = QImage(size, size, QImage.Format_ARGB32_Premultiplied)
    img.fill(QColor(c))
    return img


@pytest.mark.parametrize("c,light", [("#fbfaf5", True), ("#fff27a", True), ("#bdf5c8", True),
                                     ("#2a1846", False), ("#7c3aed", False)])
def test_light_covers_get_darker_background(app, c, light):
    """Con carátulas claras, los colores del fondo no pasan de LUM_MAX y hay velo oscuro;
    con las oscuras o normales (morado…), nada cambia."""
    path = f"/no/existe/{c}.mp3"
    covers._cache[path] = solid(c)
    covers._palettes.pop(path, None)
    covers._veils.pop(path, None)
    pal = covers.palette(path)
    assert all(covers.rel_lum(QColor(x)) <= covers.LUM_MAX + 1e-3 for x in pal)
    v = covers.veil(path)
    assert (v >= 0.4) if light else (v == 0)


def test_capped_keeps_hue_and_dark_colors():
    purple = QColor("#8b5cf6")
    h, s, v, _ = purple.getHsvF()
    assert covers._capped(h, s, v).name() == purple.name()           # ya es oscuro: igual
    y = QColor("#fff27a")
    h, s, v, _ = y.getHsvF()
    c = covers._capped(h, s, v)
    assert covers.rel_lum(c) <= covers.LUM_MAX + 1e-3 and abs(c.hsvHueF() - h) < 0.02
