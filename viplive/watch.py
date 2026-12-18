"""Carpeta vigilada: las canciones nuevas que llegan a una carpeta (p. ej. donde se
descargan las de la DJ pool) se añaden solas a la lista, se preparan y se exportan.

La lógica es pura y se prueba sin Qt (qué archivos valen, cuándo han terminado de
copiarse); `FolderWatcher` solo la mueve con QFileSystemWatcher y un sondeo de
respaldo (en discos de red o externos los avisos del sistema a veces no llegan)."""

from __future__ import annotations

import os
import re
import time
from pathlib import Path

from .export import EXTRAS, MASHUP_SUFFIX, STEMS, SUFFIXES, XML_NAME

WATCH_EXT = {".mp3", ".wav", ".aiff", ".aif", ".flac", ".m4a"}
SETTLE = 2.0           # segundos con el mismo tamaño para dar el archivo por terminado
DEPTH = 1              # la carpeta y sus subcarpetas directas (packs descomprimidos)
MAX_DIRS = 200         # tope de carpetas a vigilar con avisos del sistema

# Los nombres que pone VipLive al exportar: «Tema (Live Mashup) [128] [8A] (1).mp3»
# (también los mashups, «(Mashup)» o «(Mashup 97-126)», y las pistas separadas)
_TAGS = sorted({*SUFFIXES.values(), *EXTRAS.values(), MASHUP_SUFFIX, *STEMS.values()})
EXPORT_RE = re.compile("(" + "|".join(re.escape(s) for s in _TAGS) + r"| \(Mashup \d+-\d+\))"
                       r"( \[[^\[\]]*\])*( \(\d+\))?$")


def is_export_name(path: str) -> bool:
    """¿Es una versión que ha exportado VipLive? (no se vuelve a procesar)"""
    return bool(EXPORT_RE.search(Path(path).stem))


def _norm(p: str) -> str:
    return os.path.normcase(os.path.normpath(os.path.abspath(p)))


def is_inside(path: str, folder: str) -> bool:
    """`path` está dentro de `folder` (o es la misma)."""
    path, folder = _norm(path), _norm(folder)
    return path == folder or path.startswith(folder.rstrip(os.sep) + os.sep)


def is_candidate(path: str, watch_dir: str, out_dir: str | None = None) -> bool:
    """Un archivo nuevo de la carpeta vigilada que hay que procesar: audio, no oculto,
    no una versión de VipLive y no dentro de la carpeta de salida (si esta está dentro
    de la vigilada; si son la misma, basta con el nombre)."""
    p = Path(path)
    if p.suffix.lower() not in WATCH_EXT or p.name.startswith("."):
        return False
    # «(Extended)», «(Acapella)»… también los usan las pools: solo se descartan si están
    # donde exporta VipLive (la carpeta de salida o junto a su XML de rekordbox)
    if is_export_name(path) and ((out_dir and is_inside(path, out_dir))
                                 or (p.parent / XML_NAME).exists()):
        return False
    if out_dir and is_inside(path, out_dir) and not is_inside(watch_dir, out_dir):
        return False
    return True


def scan(folder: str, depth: int = DEPTH) -> tuple[dict[str, tuple[int, float]], list[str]]:
    """Archivos de la carpeta (y subcarpetas hasta `depth`) con su (tamaño, fecha), y
    las carpetas recorridas. Lanza OSError si la carpeta no está (disco desconectado)."""
    files: dict[str, tuple[int, float]] = {}
    dirs: list[str] = []

    def walk(d: str, level: int, top: bool):
        try:
            entries = list(os.scandir(d))
        except OSError:
            if top:
                raise
            return
        dirs.append(d)
        for e in entries:
            if e.name.startswith("."):
                continue
            try:
                if e.is_file():
                    st = e.stat()
                    files[e.path] = (st.st_size, st.st_mtime)
                elif e.is_dir() and level < depth and len(dirs) < MAX_DIRS:
                    walk(e.path, level + 1, False)
            except OSError:
                continue

    walk(folder, 0, True)
    return files, dirs


def settle(pending: dict[str, tuple[tuple, float]], snapshot: dict[str, tuple],
           now: float, wait: float = SETTLE) -> tuple[dict[str, tuple[tuple, float]], list[str]]:
    """Archivos que han dejado de crecer. `pending` guarda por ruta (firma, desde cuándo
    no cambia); se devuelve el nuevo `pending` y los que llevan `wait` s quietos (y no
    están vacíos). Los que desaparecen (descarga cancelada, renombrado) se olvidan."""
    out, ready = {}, []
    for path, sig in snapshot.items():
        old = pending.get(path)
        if old is None or old[0] != sig:
            out[path] = (sig, now)
        elif now - old[1] >= wait and sig[0] > 0:
            ready.append(path)
        else:
            out[path] = old
    return out, sorted(ready)


class WatchState:
    """Lo que se sabe de la carpeta vigilada, sin Qt: lo que ya estaba al empezar, lo
    que se está copiando y lo ya entregado. `seen` puede compartirse entre carpetas
    para no procesar nunca el mismo archivo dos veces en la sesión."""

    def __init__(self, folder: str, out_dir: str | None = None, seen: set | None = None,
                 clock=time.monotonic, wait: float = SETTLE):
        self.folder = os.path.realpath(folder)
        self.out_dir = os.path.realpath(out_dir) if out_dir else None
        self.seen = seen if seen is not None else set()
        self.clock, self.wait = clock, wait
        self.pending: dict[str, tuple[tuple, float]] = {}
        self.dirs: list[str] = []
        self.lost = True               # aún sin mirar (o la carpeta no está)
        self.baseline()

    def set_out_dir(self, out_dir: str | None):
        self.out_dir = os.path.realpath(out_dir) if out_dir else None

    def baseline(self) -> bool:
        """Lo que ya hay en la carpeta no se toca: solo lo que llegue después."""
        try:
            files, self.dirs = scan(self.folder)
        except OSError:
            self.lost, self.dirs = True, []
            return False
        self.seen.update(files)
        self.pending = {}
        self.lost = False
        return True

    def poll(self) -> list[str]:
        """Las canciones nuevas que ya han terminado de llegar (cada una, una vez)."""
        if self.lost:
            # la carpeta vuelve (disco reconectado): lo que trae no es nuevo
            self.baseline()
            return []
        try:
            files, self.dirs = scan(self.folder)
        except OSError:
            self.lost, self.dirs, self.pending = True, [], {}
            return []
        snap = {p: s for p, s in files.items()
                if p not in self.seen and is_candidate(p, self.folder, self.out_dir)}
        self.pending, ready = settle(self.pending, snap, self.clock(), self.wait)
        self.seen.update(ready)
        return ready


# --------------------------------------------------------------------------- Qt

try:
    from PySide6.QtCore import QFileSystemWatcher, QObject, QTimer, Signal
except ImportError:          # pruebas sin Qt: solo la parte pura
    QObject = None

if QObject is not None:
    class FolderWatcher(QObject):
        """Avisa (`found`) de las canciones nuevas de una carpeta, ya terminadas."""
        found = Signal(list)
        POLL_IDLE = 4000            # ms: sondeo de respaldo
        POLL_BUSY = 700             # ms: mientras algo se está copiando

        def __init__(self, parent=None):
            super().__init__(parent)
            self.seen: set[str] = set()      # de toda la sesión
            self.state: WatchState | None = None
            self.fs = QFileSystemWatcher(self)
            self.fs.directoryChanged.connect(lambda _: self.soon.start())
            self.soon = QTimer(self, singleShot=True, interval=250)
            self.soon.timeout.connect(self.poll)
            self.timer = QTimer(self, interval=self.POLL_IDLE)
            self.timer.timeout.connect(self.poll)

        @property
        def active(self) -> bool:
            return self.state is not None

        def start(self, folder: str, out_dir: str | None = None):
            self.stop()
            self.state = WatchState(folder, out_dir, self.seen)
            self._watch_dirs()
            self.timer.start(self.POLL_IDLE)

        def stop(self):
            self.timer.stop()
            self.soon.stop()
            if self.fs.directories():
                self.fs.removePaths(self.fs.directories())
            self.state = None

        def set_out_dir(self, out_dir: str | None):
            if self.state:
                self.state.set_out_dir(out_dir)

        def _watch_dirs(self):
            want = set(self.state.dirs) if self.state else set()
            have = set(self.fs.directories())
            if have - want:
                self.fs.removePaths(list(have - want))
            if want - have:
                self.fs.addPaths(sorted(want - have))

        def poll(self):
            if not self.state:
                return
            ready = self.state.poll()
            self._watch_dirs()
            # mientras algo se copia, se mira más a menudo para no esperar de más
            iv = self.POLL_BUSY if self.state.pending else self.POLL_IDLE
            if self.timer.interval() != iv:
                self.timer.start(iv)
            if ready:
                self.found.emit(ready)
