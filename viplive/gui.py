"""Ventana de VipLive (Qt Quick, estilo cristal de Apple)."""

from __future__ import annotations

import os
import sys
from pathlib import Path

from PySide6.QtCore import QEvent
from PySide6.QtGui import QIcon
from PySide6.QtQml import QQmlApplicationEngine
from PySide6.QtQuickControls2 import QQuickStyle
from PySide6.QtWidgets import QApplication

from . import covers
from .controller import Controller

HERE = Path(__file__).parent


class App(QApplication):
    """Recibe las canciones soltadas sobre el icono del Dock o con «Abrir con»."""

    def __init__(self, argv):
        super().__init__(argv)
        self.ctl: Controller | None = None
        self.early: list[str] = []

    def event(self, ev):
        if ev.type() == QEvent.FileOpen:
            if self.ctl:
                self.ctl.add_paths([ev.file()])
            else:
                self.early.append(ev.file())
            return True
        return super().event(ev)


def main():
    QQuickStyle.setStyle("Basic")
    app = App(sys.argv)
    app.setApplicationName("VipLive")
    app.setApplicationDisplayName("VipLive")
    app.setOrganizationName("VipLive")
    icon = HERE / "assets" / "icon.png"
    if icon.exists():
        app.setWindowIcon(QIcon(str(icon)))

    ctl = Controller()
    app.ctl = ctl
    engine = QQmlApplicationEngine()
    provider = covers.CoverProvider()       # guardar la referencia: si no, Python lo borra
    engine.addImageProvider("cover", provider)
    engine.rootContext().setContextProperty("vl", ctl)
    engine.load(str(HERE / "qml" / "Main.qml"))
    if not engine.rootObjects():
        sys.exit(1)
    app.aboutToQuit.connect(ctl.save_settings)
    app.aboutToQuit.connect(ctl.save_session)
    ctl.restore_session()
    files = [a for a in sys.argv[1:] if os.path.exists(a)] + app.early
    if files:
        ctl.add_paths(files)
    rc = app.exec()
    del engine          # la interfaz se cierra antes que el controlador
    if not ctl.shutdown():
        # algo sigue en marcha (p. ej. separando una canción): la sesión y los ajustes
        # ya están guardados; se sale sin destruir los hilos, que haría abortar a Qt
        sys.stdout.flush()
        sys.stderr.flush()
        os._exit(rc)
    sys.exit(rc)
