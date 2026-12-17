"""La carpeta temporal de la sesión (los WAV que escucha el reproductor). Si la app se
cierra de golpe (se cuelga, se fuerza la salida), la suya se quedaba para siempre con
uno o dos WAV de 30–100 MB: al abrir se borran las de sesiones que ya no existen."""

from __future__ import annotations

import os
import shutil
import tempfile
import time
from pathlib import Path

PREFIX = "viplive-"
OLD_S = 24 * 3600          # sin dueño conocido (versiones anteriores): pasado un día


def _alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def clean_stale(base: str | os.PathLike | None = None) -> int:
    """Borra las carpetas temporales de sesiones que ya no están abiertas. Devuelve
    cuántas se han borrado."""
    base = Path(base or tempfile.gettempdir())
    n = 0
    try:
        dirs = [d for d in base.iterdir() if d.name.startswith(PREFIX) and d.is_dir()]
    except OSError:
        return 0
    for d in dirs:
        try:
            pid_file = d / "pid"
            if pid_file.exists():
                stale = not _alive(int(pid_file.read_text().strip() or 0))
            else:
                stale = time.time() - d.stat().st_mtime > OLD_S
        except (OSError, ValueError):
            continue
        if stale:
            shutil.rmtree(d, ignore_errors=True)
            n += 1
    return n


def session_dir() -> tempfile.TemporaryDirectory:
    """Carpeta temporal nueva para esta sesión (se borra sola al salir)."""
    try:
        clean_stale()
    except Exception:
        pass
    tmp = tempfile.TemporaryDirectory(prefix=PREFIX)
    try:
        (Path(tmp.name) / "pid").write_text(str(os.getpid()))
    except OSError:
        pass
    return tmp
