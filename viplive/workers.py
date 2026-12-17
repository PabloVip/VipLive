"""Trabajo en segundo plano compartido por la interfaz: canciones en cola,
caché de pistas en memoria, análisis, montaje para la escucha y exportación."""

from __future__ import annotations

import traceback
from collections import OrderedDict
from dataclasses import dataclass, field, fields, replace

import numpy as np
from PySide6.QtCore import QThread, Signal

from . import analysis as A
from . import arrange as R
from . import audio as AU
from . import export as X
from . import models as M
from . import filehints as FH
from . import mashup as MX
from . import mixpreview as MP
from . import separation as S


def fmt(t: float) -> str:
    t = max(t, 0)
    return f"{int(t // 60)}:{int(t % 60):02d}"


# --------------------------------------------------------------------------- canciones

@dataclass
class Item:
    path: str
    status: str = "pendiente"         # pendiente | analizando | lista | error | exportada
    message: str = ""
    analysis: A.Analysis | None = None
    params: R.LiveParams | None = None   # None = la plantilla actual
    title: str = ""
    artist: str = ""
    progress: float = 0.0
    preset: str | None = None            # plantilla elegida para esta canción
    custom: bool = False                 # se ha tocado algún ajuste a mano
    saved: dict | None = None            # ajustes guardados de otra sesión (sin abrir aún)
    was_exported: bool = False
    out_file: str = ""                # última versión exportada (para arrastrarla)
    overrides: dict | None = None        # ajustes aplicados desde otra canción
    undo: list = field(default_factory=list)     # estados anteriores (⌘Z)
    redo: list = field(default_factory=list)
    # mashup de dos canciones de la lista: {"a": Item (voz), "b": Item (base),
    # "params": mashup.MashParams}; None en una canción normal
    mash: dict | None = None

    def mash_tracks(self, cache: "TrackCache", model: str) -> tuple[R.Track, R.Track]:
        ia, ib = self.mash["a"], self.mash["b"]
        return cache.get(ia, model), cache.get(ib, model)


def params_from(d: dict) -> R.LiveParams | None:
    known = {f.name for f in fields(R.LiveParams)}
    try:
        return R.LiveParams(**{k: v for k, v in d.items() if k in known})
    except TypeError:
        return None


def resolve_params(it: Item, t: R.Track, default_preset: str, lufs) -> R.LiveParams:
    """Los ajustes de una canción: los suyos, los guardados de otra sesión o los de su
    estilo (más lo que se le haya aplicado desde otra canción)."""
    if it.params is not None:
        return it.params
    p = params_from(it.saved) if it.saved else None
    if p is None:
        p = R.default_params(t, it.preset or default_preset)
    if it.overrides:
        p = replace(p, **it.overrides)
    p.lufs = lufs
    return p


class TrackCache:
    """Pistas en memoria: solo las 3 últimas (cada canción ocupa ~400 MB)."""

    def __init__(self, n: int = 3):
        import threading
        self.n = n
        self.d: OrderedDict[str, R.Track] = OrderedDict()
        self.lock = threading.RLock()

    def put(self, t: R.Track):
        with self.lock:
            self.d.pop(t.path, None)
            self.d[t.path] = t
            while len(self.d) > self.n:
                self.d.popitem(last=False)

    def get(self, it: Item, model: str) -> R.Track:
        with self.lock:
            if it.path in self.d:
                t = self.d.pop(it.path)
                t.analysis = it.analysis
                self.d[it.path] = t
                return t
        mix = AU.decode(it.path)
        stems = S.separate(it.path, mix, model)
        t = R.Track(it.path, mix, stems, it.analysis, it.title, it.artist)
        self.put(t)
        return t


# --------------------------------------------------------------------------- hilos

MIN_BARS = 16          # menos que esto no da para intro, voz, tema y final


MISSING = "No encuentro el archivo: se ha movido o borrado, o está en un disco desconectado"


def failure_text(e: Exception, path: str | None = None) -> str:
    """El porqué de un fallo al preparar una canción, para enseñarlo en la ventana."""
    import os
    import subprocess
    if path is not None and not os.path.exists(path):
        return MISSING
    if isinstance(e, subprocess.CalledProcessError):
        # ffmpeg no puede leerlo (archivo dañado, a medio descargar o que no es audio)
        return "No se puede leer el audio: el archivo está dañado o no es de audio"
    # los avisos propios (ffmpeg, canción corta…) ya vienen explicados
    if isinstance(e, (ValueError, RuntimeError)) and str(e):
        return str(e)
    return f"{type(e).__name__}: {e}"


class AnalyzeWorker(QThread):
    progress = Signal(str, str, float)       # ruta, mensaje, fracción
    done = Signal(str, object)               # ruta, análisis
    failed = Signal(str, str)
    notice = Signal(str)                     # aviso suelto (p. ej. «se descargan los modelos»)

    def __init__(self, paths: list[str], model: str):
        super().__init__()
        self.paths, self.model = paths, model
        self.warned = False

    def get_models(self, p: str, cb) -> None:
        """La primera vez faltan los modelos de IA: se descargan aquí, con su porcentaje
        en la barra de la canción, antes de separar y analizar."""
        cdir = S.cache_dir(p, self.model)
        need = M.missing(M.files(self.model, separation=not S.has_stems(cdir),
                                 analysis=not (cdir / "analysis.json").exists()))
        if not need:
            return
        if not self.warned:
            self.warned = True
            self.notice.emit(f"Primera vez: descargando los modelos de IA (unos "
                             f"{M.total_mb(need)} MB). Solo hace falta una vez")
        M.download(need, cb)

    def run(self):
        for p in self.paths:
            try:
                cb = lambda m, f, p=p: self.progress.emit(p, m, f)
                self.get_models(p, cb)
                cb("Leyendo el audio…", 0.0)
                mix = AU.decode(p)
                tags = AU.read_tags(p)
                stems = S.separate(p, mix, self.model,
                                   lambda m, f: cb(m, 0.05 + 0.75 * f))
                a = A.load_or_analyze(p, mix, stems, self.model, FH.from_file(p, tags),
                                      lambda m, f: cb(m, 0.8 + 0.2 * f))
                if len(a.bar_times) - 1 < MIN_BARS:
                    raise ValueError(f"Es demasiado corta ({fmt(a.duration)}) para hacer una "
                                     "versión live")
                self.done.emit(p, (a, tags, mix, stems))
            except Exception as e:
                traceback.print_exc()
                self.failed.emit(p, failure_text(e, p))


class RenderWorker(QThread):
    done = Signal(int, object, object)       # generación, resultado, bandas
    failed = Signal(int, str)

    def __init__(self, gen: int, track: R.Track, params: R.LiveParams):
        super().__init__()
        self.gen, self.track, self.params = gen, track, params

    def run(self):
        try:
            r = R.render(self.track, self.params)
            self.done.emit(self.gen, r, band_peaks(r.audio))
        except Exception as e:
            traceback.print_exc()
            self.failed.emit(self.gen, str(e) or type(e).__name__)


class MixWorker(QThread):
    """«Escuchar la mezcla»: monta (si hace falta) las versiones de dos canciones seguidas
    y la prueba de cómo pasa una a la otra."""
    done = Signal(int, object)               # generación, (MixPreview, montajes usados)
    failed = Signal(int, str)

    def __init__(self, gen: int, items: list[Item], cache: TrackCache, model: str,
                 preset: str, lufs, known: dict):
        super().__init__()
        self.gen, self.items, self.cache, self.model = gen, items, cache, model
        self.preset, self.lufs = preset, lufs
        self.known = known                  # ruta -> (análisis, ajustes, Result) ya montados

    def run(self):
        try:
            used = {}
            for it in self.items:
                k = self.known.get(it.path)
                if k and k[0] is it.analysis and it.params is not None and k[1] == it.params:
                    used[it.path] = k                   # ya montada con estos ajustes
                    continue
                t = self.cache.get(it, self.model)
                p = resolve_params(it, t, self.preset, self.lufs)
                if k and k[0] is it.analysis and k[1] == p:
                    used[it.path] = k
                    continue
                used[it.path] = (it.analysis, p, R.render(t, p))
            ra, rb = (used[it.path][2] for it in self.items)
            mp = MP.build(ra.audio, ra.sections, ra.bar_len, rb.audio, rb.sections, rb.bar_len)
            self.done.emit(self.gen, (mp, used))
        except Exception as e:
            traceback.print_exc()
            self.failed.emit(self.gen, str(e) or type(e).__name__)


class MashWorker(QThread):
    """Monta un mashup (carga las dos canciones si no están en memoria)."""
    done = Signal(int, object, object)       # generación, resultado, bandas
    failed = Signal(int, str)

    def __init__(self, gen: int, item: Item, cache: TrackCache, model: str):
        super().__init__()
        self.gen, self.item, self.cache, self.model = gen, item, cache, model
        self.params = item.mash["params"]

    def run(self):
        try:
            ta, tb = self.item.mash_tracks(self.cache, self.model)
            r = MX.render(ta, tb, self.params,
                          names=(X.song_name(ta.title, ta.path), X.song_name(tb.title, tb.path)))
            self.done.emit(self.gen, r, band_peaks(r.audio))
        except Exception as e:
            traceback.print_exc()
            self.failed.emit(self.gen, str(e) or type(e).__name__)


class ExportWorker(QThread):
    progress = Signal(str, str)               # ruta, mensaje
    item_done = Signal(str, str)              # ruta, archivo exportado
    failed = Signal(str, str)
    finished_all = Signal(int)

    def __init__(self, jobs, cache: TrackCache, model: str, opts: X.ExportOptions,
                 preset: str, lufs):
        super().__init__()
        self.jobs, self.cache, self.model, self.opts = jobs, cache, model, opts
        self.preset, self.lufs = preset, lufs

    def run(self):
        ok = 0
        for it, params in self.jobs:
            try:
                self.progress.emit(it.path, "Exportando…")
                if it.mash:
                    ta, tb = it.mash_tracks(self.cache, self.model)
                    out = X.export_mashup(ta, tb, params or it.mash["params"], self.opts)
                    self.item_done.emit(it.path, str(out))
                    ok += 1
                    continue
                t = self.cache.get(it, self.model)
                if params is None:
                    params = resolve_params(it, t, self.preset, self.lufs)
                out = X.export(t, params, self.opts)
                self.item_done.emit(it.path, str(out))
                ok += 1
            except AU.FolderError as e:
                # la carpeta no vale: las demás fallarían igual, un solo aviso
                self.failed.emit(it.path, str(e))
                break
            except Exception as e:
                traceback.print_exc()
                self.failed.emit(it.path, str(e))
        self.finished_all.emit(ok)


# La onda se guarda a resolución fina (un pico cada PEAK_HOP muestras a 11 025 Hz, unas
# 345 columnas por segundo) para poder hacer zoom hasta pocos compases; la vista
# junta columnas (máximo) según el zoom. Una canción de 6 min ocupa ~1,5 MB.
PEAK_HOP = 32
PEAK_RATE = AU.SR / 4 / PEAK_HOP          # columnas por segundo


def band_peaks(audio: np.ndarray) -> np.ndarray:
    """Picos por banda (graves, medios, agudos) para pintar la onda como rekordbox:
    float32 (3, n) con PEAK_RATE columnas por segundo, en 0..1."""
    from scipy.signal import butter, resample_poly, sosfilt
    y = resample_poly(audio.mean(0), 1, 4)          # 11 025 Hz basta para pintar
    sr = AU.SR / 4
    lo = sosfilt(butter(2, 180, "lowpass", fs=sr, output="sos"), y)
    mid = sosfilt(butter(2, [180, 2500], "bandpass", fs=sr, output="sos"), y)
    hi = sosfilt(butter(2, 2500, "highpass", fs=sr, output="sos"), y)
    n = len(y) // PEAK_HOP
    if n == 0:
        return np.zeros((3, 1), np.float32)
    L = n * PEAK_HOP
    out = np.stack([np.abs(b[:L]).reshape(n, -1).max(1) for b in (lo, mid, hi)]).astype(np.float32)
    # escala común (como rekordbox): los graves llenan, los agudos quedan dentro. La
    # referencia sale de la onda vista entera (~2400 columnas), como antes del zoom.
    k = max(n // 2400, 1)
    coarse = out[:, :n // k * k].reshape(3, -1, k).max(2).max(0)
    ref = np.float32(np.percentile(coarse, 99.5) + 1e-9)
    for i, w in enumerate((1.0, 0.85, 0.6)):
        out[i] = np.clip(out[i] / ref * w, 0, 1)
    return out


def bar_grid(bar_times, sections=None) -> np.ndarray:
    """Inicios de compás (segundos) en el audio que se ve: el original tal cual o,
    en la versión, cada compás del original llevado a donde suena en la salida."""
    if sections is None:
        return np.asarray(bar_times, float)
    return R.output_bars(bar_times, sections)


# el «1» marcado a mano: donde empieza el golpe de bombo más cercano (ver analysis)
snap_to_kick = A.snap_to_kick
