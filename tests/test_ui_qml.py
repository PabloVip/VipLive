"""La ventana entera (Main.qml) con el controlador de verdad: carga sin avisos de QML en
el tamaño mínimo y en grande, vacía y con una canción lista (onda, pistas, Ajustes,
atajos), las filas de Ajustes ponen el control debajo cuando el nombre no cabe y el
texto de «Exportando…» dice cuál va. Necesitan PySide6; en CI se saltan."""

import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

pytest.importorskip("PySide6")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QObject, QSettings, QUrl, Signal  # noqa: E402
from PySide6.QtQml import QQmlApplicationEngine  # noqa: E402
from PySide6.QtQuick import QQuickItem, QQuickView  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from viplive import arrange as R  # noqa: E402

from test_core import make_track, synth_song  # noqa: E402

QML_DIR = ROOT / "viplive" / "qml"


@pytest.fixture(scope="module")
def song():
    t = make_track(synth_song())
    p = R.default_params(t, "Hype (con efectos)")
    return t, p, R.render(t, p)


class FakeAnalyzer(QObject):
    progress = Signal(str, str, float)
    done = Signal(str, object)
    failed = Signal(str, str)
    notice = Signal(str)
    finished = Signal()

    def __init__(self, paths, model):
        super().__init__()

    def isRunning(self):
        return False

    def start(self):
        pass


@pytest.fixture
def ctl(tmp_path, monkeypatch):
    app = QApplication.instance() or QApplication([])
    from viplive import controller as C
    monkeypatch.setattr(C, "QSettings",
                        lambda *a: QSettings(str(tmp_path / "ajustes.ini"), QSettings.IniFormat))
    monkeypatch.setattr(C, "SESSION", tmp_path / "sesion.json")
    monkeypatch.setattr(C, "AnalyzeWorker", FakeAnalyzer)
    c = C.Controller()
    c.out_dir = str(tmp_path / "out")
    c.audio_out.setMuted(True)
    c.mix_out.setMuted(True)
    yield c
    c.level_timer.stop()
    c.player.stop()
    assert app is not None


def with_song(c, song, tmp_path, monkeypatch):
    """Una canción «lista» sin analizar nada (como en test_trim_ui)."""
    monkeypatch.setattr(c, "_start_render", lambda: None)
    monkeypatch.setattr(c.render_timer, "start", lambda *a: None)
    t, p, r = song
    paths = []
    for n in ("Una canción con un título bastante largo para la lista.mp3", "b.mp3"):
        f = tmp_path / n
        f.write_bytes(b"no es audio")
        paths.append(str(f))
    c.add_paths(paths, select=False)
    for it in c.items:
        it.status, it.analysis = "lista", t.analysis
        it.params = p
        it.preset = "Hype (con efectos)"
    c.idx = 0
    c.track, c.result = t, r
    c.curChanged.emit()
    c.resultChanged.emit()
    c.paramsChanged.emit()


def load_main(c):
    from viplive import covers
    eng = QQmlApplicationEngine()
    warns = []
    eng.warnings.connect(lambda ws: warns.extend(w.toString() for w in ws))
    eng.addImageProvider("cover", covers.CoverProvider())
    eng.rootContext().setContextProperty("vl", c)
    eng.load(str(QML_DIR / "Main.qml"))
    assert eng.rootObjects(), warns
    win = eng.rootObjects()[0]
    return eng, win, warns


def find(win, name):
    def walk(it):
        yield it
        for ch in it.childItems():
            yield from walk(ch)
    for it in walk(win.contentItem()):
        if it.objectName() == name:
            return it
    return win.findChild(QObject, name)


@pytest.mark.parametrize("w,h", [(1040, 680), (1920, 1200)])
def test_main_empty_no_warnings(ctl, w, h):
    eng, win, warns = load_main(ctl)
    win.setProperty("width", w)
    win.setProperty("height", h)
    QTest.qWait(200)
    help_ = find(win, "help")
    help_.setProperty("shown", True)                 # «?»: atajos y gestos
    QTest.qWait(250)
    assert not warns, warns
    win.close()


@pytest.mark.parametrize("w,h", [(1040, 680), (1920, 1200)])
def test_main_with_song_no_warnings(ctl, song, tmp_path, monkeypatch, w, h):
    with_song(ctl, song, tmp_path, monkeypatch)
    eng, win, warns = load_main(ctl)
    win.setProperty("width", w)
    win.setProperty("height", h)
    QTest.qWait(250)
    ctl.setLanesView(True)                            # pistas
    QTest.qWait(150)
    ctl.setLanesView(False)
    sheet = find(win, "sheet")
    sheet.setProperty("open", True)                   # Ajustes, de arriba abajo
    QTest.qWait(400)
    find(win, "help").setProperty("shown", True)
    QTest.qWait(250)
    for k in ("extended", "short", "live"):
        ctl.items[0].preset = {"extended": "Extended", "short": "Corta"}.get(k, "Hype (con efectos)")
        ctl.curChanged.emit()
        ctl.paramsChanged.emit()
        QTest.qWait(100)
    assert not warns, warns
    win.close()


ROW = """
import QtQuick
import QtQuick.Layouts
import "%s"
Item {
    width: %d; height: 200
    ColumnLayout {
        anchors.fill: parent
        SettingRow {
            objectName: "long"
            label: "Al entrar la voz, la batería"
            hint: "Como en las Hype Intro: sigue y se apaga con un filtro"
            Segmented { model: ["Se corta", "1 comp.", "2 comp."] }
        }
        SettingRow {
            objectName: "short"
            label: "Volumen"
            Segmented { model: ["Original", "−9 LUFS", "−11", "−14"] }
        }
        SettingRow {
            objectName: "toggle"
            label: "Golpe al entrar"
            Toggle { objectName: "tg" }
        }
    }
}
"""


@pytest.mark.parametrize("width,long_stacked", [(322, True), (700, False)])
def test_setting_row_stacks_wide_controls(ctl, tmp_path, width, long_stacked):
    view = QQuickView()
    warns = []
    view.engine().warnings.connect(lambda ws: warns.extend(w.toString() for w in ws))
    f = tmp_path / f"row{width}.qml"
    f.write_text(ROW % (QML_DIR.as_uri(), width), encoding="utf-8")
    view.setSource(QUrl.fromLocalFile(str(f)))
    assert not view.errors(), [e.toString() for e in view.errors()]
    view.show()
    QTest.qWait(100)
    root = view.rootObject()
    rows = {n: root.findChild(QQuickItem, n) for n in ("long", "short", "toggle")}
    # un nombre largo al lado de un selector ancho: el selector baja
    assert rows["long"].property("stacked") is long_stacked
    # un nombre corto sí cabe al lado, y un interruptor siempre
    assert rows["short"].property("stacked") is False
    assert rows["toggle"].property("stacked") is False
    # el interruptor se llama como su fila (VoiceOver)
    assert root.findChild(QQuickItem, "tg").property("accessibleName") == "Golpe al entrar"
    assert not warns, warns
    view.close()


class FakeExporter:
    def __init__(self, jobs):
        self.jobs = jobs

    def isRunning(self):
        return True

    def isInterruptionRequested(self):
        return False


def test_busy_text_says_which_one(ctl):
    assert ctl.busyText == ""
    it = object()
    ctl.exporter = FakeExporter([(it, None)])
    ctl._export_progress("a", "")
    assert ctl.busyText == "Exportando…"
    ctl.exporter = FakeExporter([(it, None), (it, None), (it, None)])
    ctl.export_step = 0
    ctl._export_progress("a", "")
    assert ctl.busyText == "Exportando 1 de 3…"
    ctl._export_progress("b", "")
    assert ctl.busyText == "Exportando 2 de 3…"
    ctl.exporter = FakeExporter([(it, None, "stems")])
    assert ctl.busyText == "Separando en stems…"
    ctl.exporter = None


def test_help_key_and_error_state(ctl, song, tmp_path, monkeypatch):
    """«?» abre los atajos (Esc los cierra) y una canción que no se pudo procesar no
    enseña los estilos, solo el aviso con «Reintentar»."""
    from PySide6.QtCore import Qt
    with_song(ctl, song, tmp_path, monkeypatch)
    eng, win, warns = load_main(ctl)
    win.requestActivate()
    QTest.qWait(200)
    help_ = find(win, "help")
    assert help_.property("shown") is False
    QTest.keyClick(win, Qt.Key_Question, Qt.ShiftModifier)
    QTest.qWait(50)
    assert help_.property("shown") is True
    QTest.keyClick(win, Qt.Key_Escape)
    QTest.qWait(50)
    assert help_.property("shown") is False
    styles = find(win, "styles")
    assert styles.property("visible") is True
    ctl.items[0].status, ctl.items[0].message = "error", "No se puede leer el audio"
    ctl.curChanged.emit()
    QTest.qWait(50)
    assert styles.property("visible") is False
    assert not warns, warns
    win.close()
