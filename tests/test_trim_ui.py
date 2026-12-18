"""Inicio y Fin en el controlador: marcar en la onda (con imán a compás), ⌘Z, sesión,
«Aplicar a todas» y cambio de estilo. Necesitan PySide6; en CI se saltan."""

import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

pytest.importorskip("PySide6")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QObject, QSettings, Signal  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from viplive import arrange as R  # noqa: E402

from test_core import make_track, synth_song  # noqa: E402

SR = 44100


@pytest.fixture(scope="module")
def song():
    t = make_track(synth_song())
    p = R.default_params(t, "Hype (con efectos)")
    return t, p, R.render(t, p)


class FakeAnalyzer(QObject):
    """En lugar de AnalyzeWorker: no analiza nada (las canciones son de mentira)."""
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
def ctl(tmp_path, monkeypatch, song):
    app = QApplication.instance() or QApplication([])
    from viplive import controller as C
    monkeypatch.setattr(C, "QSettings",
                        lambda *a: QSettings(str(tmp_path / "ajustes.ini"), QSettings.IniFormat))
    monkeypatch.setattr(C, "SESSION", tmp_path / "sesion.json")
    monkeypatch.setattr(C, "AnalyzeWorker", FakeAnalyzer)
    c = C.Controller()
    c.audio_out.setVolume(0)
    monkeypatch.setattr(c, "select", lambda i: None)
    monkeypatch.setattr(c, "_start_render", lambda: None)
    renders = []
    monkeypatch.setattr(c.render_timer, "start", lambda *a: renders.append(1))
    c.renders = renders
    t, p, r = song
    paths = []
    for n in ("a.mp3", "b.mp3"):
        f = tmp_path / n
        f.write_bytes(b"no es audio")
        paths.append(str(f))
    c.add_paths(paths, select=False)
    for it in c.items:
        it.status, it.analysis = "lista", t.analysis
    c.idx = 0
    c.items[0].params = p
    c.items[0].preset = "Hype (con efectos)"
    c.track, c.result = t, r
    yield c
    c.level_timer.stop()
    assert app is not None


def bars(r):
    return R.version_bars(r.bar_times)


def test_click_snaps_to_bars(ctl, song):
    t, p, r = song
    bt = bars(r)
    n = len(bt) - 1
    dur = r.audio.shape[1] / SR
    assert not ctl.trimmed and ctl.trimStart == 0 and ctl.trimEnd == pytest.approx(dur)
    assert ctl.versionDuration == pytest.approx(dur)
    ctl.setTrimStart(bt[3] + 0.4 * (bt[4] - bt[3]))         # cerca del compás 3
    it = ctl.items[0]
    assert it.params.trim_start == 3 and ctl.trimStart == pytest.approx(bt[3])
    assert ctl.trimmed and not it.custom                      # no es «estilo tocado»
    ctl.setTrimEnd(bt[n - 2] - 0.3)
    assert it.params.trim_end == 2 and ctl.trimEnd == pytest.approx(bt[n - 2])
    assert ctl.versionDuration == pytest.approx(bt[n - 2] - bt[3])
    ctl.setTrimEnd(dur)                                       # hasta el final: con la cola
    assert it.params.trim_end is None
    ctl.setTrimEnd(bt[n] + 0.2)                               # justo sin la cola
    assert it.params.trim_end == 0
    ctl.setTrimEnd(bt[10])
    ctl.setTrimStart(bt[20])                                  # nunca después del Fin
    assert it.params.trim_start == 9
    ctl.setTrimEnd(bt[2])                                     # ni el Fin antes del Inicio
    assert R.trim_bars(r.bar_times, it.params.trim_start, it.params.trim_end) == (9, 10)
    assert not ctl.renders                                    # nada de esto vuelve a montar
    ctl.clearTrim()
    assert it.params.trim_start is None and it.params.trim_end is None and not ctl.trimmed


def test_trim_at_playhead_and_undo(ctl, song):
    t, p, r = song
    bt = bars(r)
    ctl._pending_pos = int(bt[5] * 1000) + 30
    ctl.trimHere("start")
    assert ctl.items[0].params.trim_start == 5
    ctl._pending_pos = int(bt[-3] * 1000)
    ctl.trimHere("end")
    assert ctl.items[0].params.trim_end == 2
    ctl.undo()
    assert ctl.items[0].params.trim_end is None and ctl.items[0].params.trim_start == 5
    ctl.undo()
    assert not ctl.trimmed
    ctl.redo()
    assert ctl.items[0].params.trim_start == 5
    assert not ctl.renders                                    # ⌘Z del recorte: sin montar


def test_trim_is_song_specific_and_saved(ctl, song, tmp_path):
    from viplive import controller as C
    t, p, r = song
    a, b = ctl.items
    b.params = R.replace(p, trim_start=2)
    ctl.setTrimStart(bars(r)[4])
    ctl.setParam("intro_bars", 4)                             # estilo tocado: se copia
    ctl.applyToAll()
    assert b.params.intro_bars == 4 and b.params.trim_start == 2
    # sin estilo tocado, «Aplicar a todas» deja el recorte de cada una
    a.custom = False
    b.params, b.overrides = None, {"trim_end": 3}
    ctl.applyToAll()
    assert b.overrides.get("trim_end") == 3 and "trim_start" not in b.overrides
    # la sesión guarda el recorte aunque el estilo esté sin tocar
    ctl.save_session()
    c2 = C.Controller()
    c2.restore_session()
    a2 = next(it for it in c2.items if it.path == a.path)
    assert not a2.custom and a2.overrides.get("trim_start") == 4
    c2.level_timer.stop()


def test_style_change_resets_trim(ctl, song):
    t, p, r = song
    ctl.setTrimStart(bars(r)[4])
    assert ctl.trimmed
    ctl.setPreset("Extended")
    assert ctl.items[0].params.trim_start is None
    ctl.undo()
    assert ctl.items[0].params.trim_start == 4


def test_time_text_counts_the_trimmed_version(ctl, song):
    """Con Inicio y Fin, el tiempo de abajo es el de la versión recortada (la que se
    exporta): desde el Inicio («−» antes de él) y sobre lo que dura recortada, como el chip;
    sin recorte, el de la versión entera."""
    from viplive.workers import fmt
    t, p, r = song
    bt = bars(r)
    seen = []
    ctl.timeChanged.connect(lambda: seen.append(ctl.timeText))
    ctl._pending_pos = int(bt[10] * 1000)
    assert ctl.timeText == f"{fmt(bt[10])} / {fmt(ctl.duration)}"
    ctl.setTrimStart(bt[4])
    ctl.setTrimEnd(bt[len(bt) - 5])
    t0, t1 = ctl.trimStart, ctl.trimEnd
    assert seen and seen[-1] == ctl.timeText               # avisa al cambiar el recorte
    assert ctl.timeText == f"{fmt(bt[10] - t0)} / {fmt(t1 - t0)}"
    assert ctl.timeText.endswith(" / " + fmt(ctl.versionDuration))
    ctl._pending_pos = int((t0 - 3.5) * 1000)               # antes del Inicio: cuenta atrás
    assert ctl.timeText.startswith("−0:04 / ")
    ctl._pending_pos = int((t0 - 0.4) * 1000)
    assert ctl.timeText.startswith("0:00 / ")
    ctl._orig_on = True                                      # el original: entero
    assert ctl.timeText.endswith(" / " + fmt(ctl.duration))
    ctl._orig_on = False
    ctl.clearTrim()
    ctl._pending_pos = int(bt[10] * 1000)
    assert ctl.timeText == f"{fmt(bt[10])} / {fmt(ctl.duration)}"
