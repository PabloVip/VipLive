"""La vista de pistas en QML (sin la app): carga sin avisos, en grande y en pequeño, con
y sin stems, y pulsar un clip lo escucha desde su inicio. Necesita PySide6."""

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

from PySide6.QtCore import QPoint, Qt, QUrl  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402
from PySide6.QtQuick import QQuickView  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402

from test_lanes import LIVE, fake_result  # noqa: E402
from viplive import arrange as R  # noqa: E402
from viplive import lanes as LN  # noqa: E402
from viplive import waveitem  # noqa: E402

QML = """
import QtQuick
import "%s"
Item {
    id: root
    width: 1000; height: %d
    property real seeked: -1
    property bool stemsOn: %s
    Item {
        id: fakeWv
        property real viewStart: 0; property real viewLen: %f; property real shownPos: 20
        property real tileStart: 0; property real tileEnd: viewLen; property real duration: viewLen
        property bool zoomed: false; property bool playing: false; property bool follow: true
        width: 900
        function inView(t) { return t >= viewStart && t <= viewStart + viewLen }
        // Inicio y Fin como en WaveView: imán a los compases de 2 s
        property real trimStart: 4; property real trimEnd: 100; property bool trimmed: true
        property bool canTrim: true
        property real startedAt: -1; property real endedAt: -1
        function snapTrim(t, which, phrase) {
            var k = Math.round(t / 2)
            return { t: Math.max(0, Math.min(k * 2, duration)), bar: k + 1 }
        }
        function startAt(t) { startedAt = t }
        function endAt(t) { endedAt = t }
        function clearTrim() { }
    }
    LanesView {
        objectName: "lanes"
        anchors.fill: parent; wv: fakeWv; lanes: lanesData; version: 1
        stems: root.stemsOn
        onSeek: (t) => root.seeked = t
    }
}
"""


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


def show(app, tmp_path, height, stems=True):
    d = LN.lanes_for(fake_result(LIVE, tail=3.0),
                     R.LiveParams(intro_drums="half", drums_out=2, build="roll"))
    waveitem.set_wave(np.random.default_rng(0).random((3, int(d["duration"] * 150)))
                      .astype(np.float32), 150.0, d["bars"][:-1])
    view = QQuickView()
    warns = []
    view.engine().warnings.connect(lambda ws: warns.extend(w.toString() for w in ws))
    view.rootContext().setContextProperty("lanesData", d)
    f = tmp_path / f"main{height}{stems}.qml"
    f.write_text(QML % ((ROOT / "viplive" / "qml").as_uri(), height,
                        "true" if stems else "false", d["duration"]), encoding="utf-8")
    view.setSource(QUrl.fromLocalFile(str(f)))
    assert not view.errors(), [e.toString() for e in view.errors()]
    view.show()
    QTest.qWait(150)
    return view, d, warns


@pytest.mark.parametrize("height,stems", [(320, True), (170, True), (170, False)])
def test_loads_without_warnings(app, tmp_path, height, stems):
    view, d, warns = show(app, tmp_path, height, stems)
    lv = view.rootObject().findChild(type(view.rootObject()), "lanes")
    assert lv is not None
    # todo cabe: las filas no se salen de la vista
    assert lv.property("usedH") <= height + 0.5
    assert lv.property("laneH") >= 16
    assert not warns, warns
    view.close()


def test_click_clip_plays_from_its_start(app, tmp_path):
    view, d, warns = show(app, tmp_path, 320)
    root = view.rootObject()
    lv = root.findChild(type(root), "lanes")
    head, tl_w = lv.property("headW"), 1000 - lv.property("headW")
    clip = next(ln for ln in d["lanes"] if ln["key"] == "tema")["clips"][0]
    row = [ln["key"] for ln in d["lanes"]].index("tema")
    y = lv.property("lanesTop") + row * (lv.property("laneH") + lv.property("gap")) + 10
    # a mitad del clip del tema: se va a su inicio
    t = clip["start"] + clip["length"] / 2
    x = head + t / d["duration"] * tl_w
    QTest.mouseClick(view, Qt.LeftButton, Qt.NoModifier, QPoint(int(x), int(y)))
    QTest.qWait(50)
    assert root.property("seeked") == pytest.approx(clip["start"])
    # en la regla: al punto pulsado
    x = head + 0.5 * tl_w
    QTest.mouseClick(view, Qt.LeftButton, Qt.NoModifier, QPoint(int(x), 8))
    QTest.qWait(50)
    assert root.property("seeked") == pytest.approx(0.5 * d["duration"], abs=0.5)
    assert not warns, warns
    view.close()


def test_drag_trim_marks(app, tmp_path):
    """El Inicio y el Fin se arrastran también en las pistas, con el imán de la onda."""
    view, d, warns = show(app, tmp_path, 320)
    root = view.rootObject()
    lv = root.findChild(type(root), "lanes")
    wv = root.childItems()[0]
    head, tl_w = lv.property("headW"), 1000 - lv.property("headW")
    px = lambda t: int(head + t / d["duration"] * tl_w)
    y = int(lv.property("rulerH") + 30)          # en la línea, debajo de la regla
    # el Inicio (en 4 s) hasta ~21 s: se queda en la línea de compás de 22 s
    QTest.mousePress(view, Qt.LeftButton, Qt.NoModifier, QPoint(px(4) + 1, y))
    for t in (8, 14, 21.2):
        QTest.mouseMove(view, QPoint(px(t) + 1, y))
        QTest.qWait(10)
    QTest.mouseRelease(view, Qt.LeftButton, Qt.NoModifier, QPoint(px(21.2) + 1, y))
    QTest.qWait(30)
    assert wv.property("startedAt") == pytest.approx(22)
    # el Fin, por su etiqueta en la regla
    QTest.mousePress(view, Qt.LeftButton, Qt.NoModifier, QPoint(px(100) - 10, 10))
    for t in (95, 90.3):
        QTest.mouseMove(view, QPoint(px(t) - 10, 10))
        QTest.qWait(10)
    QTest.mouseRelease(view, Qt.LeftButton, Qt.NoModifier, QPoint(px(90.3) - 10, 10))
    QTest.qWait(30)
    assert wv.property("endedAt") == pytest.approx(90)
    # ⌥ + clic: Inicio ahí
    QTest.mouseClick(view, Qt.LeftButton, Qt.AltModifier, QPoint(px(40), y + 20))
    QTest.qWait(30)
    assert wv.property("startedAt") == pytest.approx(40, abs=0.5)
    assert not warns, warns
    view.close()


def test_controller_lanes_and_view_is_remembered(app, tmp_path, monkeypatch):
    """vl.lanes sale de la versión abierta (vacío con el original) y la vista elegida y
    las filas de stems se recuerdan entre sesiones."""
    from PySide6.QtCore import QSettings
    from viplive import controller as C
    monkeypatch.setattr(C, "QSettings",
                        lambda *a: QSettings(str(tmp_path / "ajustes.ini"), QSettings.IniFormat))
    monkeypatch.setattr(C, "SESSION", tmp_path / "sesion.json")
    c = C.Controller()
    c.audio_out.setVolume(0)
    try:
        assert c.lanesView is False and c.lanesStems is True and c.lanes == {}
        c.result = fake_result(LIVE)
        d = c.lanes
        assert [x["key"] for x in d["lanes"]] == ["intro", "voz", "tema", "final"]
        assert d["lanes"][0]["clips"][0]["color"] == C.SECTION_COLORS[R.INTRO]
        assert c.lanes is d                       # no se recalcula con la misma versión
        c._orig_on = True
        assert c.lanes == {}
        c._orig_on = False
        seen = []
        c.viewChanged.connect(lambda: seen.append(1))
        c.toggleLanesView()
        c.setLanesStems(False)
        c.setLanesStems(False)                    # sin cambio: sin aviso
        assert c.lanesView is True and c.lanesStems is False and len(seen) == 2
    finally:
        c.level_timer.stop()
    c2 = C.Controller()
    c2.level_timer.stop()
    assert c2.lanesView is True and c2.lanesStems is False
