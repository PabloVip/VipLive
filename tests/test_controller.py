"""Flujos de la interfaz sin ventana: el controlador con canciones de mentira (sin
separar ni analizar de verdad). Necesitan PySide6; en CI (sin PySide6) se saltan."""

import os
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

pytest.importorskip("PySide6")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QObject, QSettings, Qt, Signal  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from viplive import workers as W  # noqa: E402


class FakeAnalyzer(QObject):
    """Ocupa el sitio de AnalyzeWorker: no hace nada hasta que la prueba lo termina."""
    progress = Signal(str, str, float)
    done = Signal(str, object)
    failed = Signal(str, str)
    notice = Signal(str)
    finished = Signal()
    made: list = []

    def __init__(self, paths, model):
        super().__init__()
        self.paths, self.running = list(paths), False
        FakeAnalyzer.made.append(self)

    def isRunning(self):
        return self.running

    def start(self):
        self.running = True

    def end(self):
        self.running = False
        self.finished.emit()


@pytest.fixture
def ctl(tmp_path, monkeypatch):
    app = QApplication.instance() or QApplication([])
    from viplive import controller as C
    # nunca los ajustes ni la sesión de verdad
    monkeypatch.setattr(C, "QSettings",
                        lambda *a: QSettings(str(tmp_path / "ajustes.ini"), QSettings.IniFormat))
    monkeypatch.setattr(C, "SESSION", tmp_path / "sesion.json")
    monkeypatch.setattr(C, "AnalyzeWorker", FakeAnalyzer)
    FakeAnalyzer.made = []
    c = C.Controller()
    c.audio_out.setVolume(0)
    yield c
    c.level_timer.stop()
    assert app is not None


def songs(tmp_path, *names):
    out = []
    for n in names:
        p = tmp_path / n
        p.write_bytes(b"no es audio")
        out.append(str(p))
    return out


def subtitle(c, i):
    m = c.model
    return m.data(m.index(i), Qt.UserRole + m.ROLES.index("subtitle"))


def test_failure_text_is_friendly():
    """Un archivo dañado no enseña el comando de ffmpeg, sino qué le pasa."""
    e = subprocess.CalledProcessError(69, ["ffmpeg", "-i", "x.mp3"])
    msg = W.failure_text(e)
    assert "ffmpeg" not in msg and "dañado" in msg
    assert W.failure_text(ValueError("Es demasiado corta (0:12)")) == "Es demasiado corta (0:12)"
    assert W.failure_text(KeyError("x")).startswith("KeyError")
