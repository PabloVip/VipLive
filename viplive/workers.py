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
from . import mashup3 as M3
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
    # mashup de canciones de la lista: {"a": Item (voz), "b": Item (base),
    # "params": mashup.MashParams} y, con tres canciones, "c"; None en una canción normal
    mash: dict | None = None

    def mash_items(self) -> list["Item"]:
        """Las canciones del mashup en orden (A, B y, si la hay, C)."""
        return [self.mash[k] for k in ("a", "b", "c") if self.mash.get(k) is not None]

    def mash_tracks(self, cache: "TrackCache", model: str) -> list[R.Track]:
        return [cache.get(x, model) for x in self.mash_items()]


def params_from(d: dict) -> R.LiveParams | None:
    known = {f.name for f in fields(R.LiveParams)}
    d = dict(d)
    if d.get("kind") == "openshow":
        return None                     # el Open Show se quitó: vuelve a su estilo de serie
    if d.get("kind") == "short" and "short_style" not in d:
        d["short_style"] = "jump"       # una corta de una sesión de antes: era la del salto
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

    def cached(self, it: Item) -> R.Track | None:
        """La pista si ya está en memoria (sin leer nada del disco); si no, None."""
        with self.lock:
            if it.path in self.d:
                t = self.d.pop(it.path)
                t.analysis = it.analysis
                self.d[it.path] = t
                return t
        return None

    def get(self, it: Item, model: str) -> R.Track:
        t = self.cached(it)
        if t is not None:
            return t
        mix = AU.decode(it.path)
        stems = S.separate(it.path, mix, model)
        t = R.Track(it.path, mix, stems, it.analysis, it.title, it.artist)
        self.put(t)
        return t


def last_result(t: R.Track, p: R.LiveParams) -> R.Result | None:
    """La última versión montada de esta canción, si es con estos mismos ajustes (y la
    misma rejilla): volver a una canción o exportarla no la monta otra vez. Se guarda
    sin recortar: el Inicio y el Fin se aplican aquí (mover el Inicio no vuelve a montar)."""
    last = getattr(t, "_last_result", None)
    if last is not None and last[0] is t.analysis and last[1] == R.untrimmed(p):
        return R.trim_result(last[2], p)
    return None


def render_cached(t: R.Track, p: R.LiveParams) -> R.Result:
    r = last_result(t, p)
    if r is None:
        full = R.untrimmed(p)
        r = R.render(t, full)
        # solo la última (cada una ocupa lo que la canción: ~40 MB por minuto)
        t._last_result = (t.analysis, full, r)
        r = R.trim_result(r, p)
    return r


# --------------------------------------------------------------------------- hilos

MIN_BARS = 16          # menos que esto no da para intro, voz, tema y final
# El modelo de voz no se ha podido descargar en esta sesión (sin red…): las canciones ya
# separadas con Demucs se usan tal cual en vez de intentarlo con cada una.
VOICE_UNAVAILABLE = False


def cached_analysis(path: str, model: str, hints) -> A.Analysis | None:
    """El análisis de una canción ya preparada (pistas y análisis en la caché, rejilla
    al día), sin leer el audio: lo mismo que daría A.load_or_analyze en ese caso. Si
    falta algo, None (y se prepara como siempre)."""
    cdir = S.cache_dir(path, model)
    f = cdir / "analysis.json"
    if not (S.has_stems(cdir) and f.exists()):
        return None
    if not S.vocals_ok(cdir) and not VOICE_UNAVAILABLE:
        return None              # separada antes del modelo de voz: se rehace la voz
    try:
        a = A.Analysis.from_json(f.read_text())
    except Exception:
        return None
    if not a.var_checked or a.grid_rev < A.GRID_REV:
        return None
    if a.vocal_rev < A.VOCAL_REV:
        # el nivel de la voz (dónde empieza a cantar): basta con leer la voz, una vez
        try:
            import soundfile as sf
            v, _ = sf.read(cdir / "vocals.flac", dtype="float32", always_2d=True)
            A.refresh_vocal_levels(a, {"vocals": v.T})
            A._write_json(f, a)
        except Exception:
            return None
    try:
        (cdir / "last_used").touch()          # como al leer las pistas: «usada ahora»
    except OSError:
        pass
    return A.apply_file_hints(a, hints)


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
        global VOICE_UNAVAILABLE
        cdir = S.cache_dir(p, self.model)
        need = M.missing(M.files(self.model, separation=not S.has_stems(cdir),
                                 analysis=not (cdir / "analysis.json").exists(),
                                 voice=not S.vocals_ok(cdir) and not VOICE_UNAVAILABLE))
        if not need:
            return
        if not self.warned:
            self.warned = True
            only_voice = all(f.label == "voz" for f in need)
            self.notice.emit(
                f"Descargando el modelo de voz limpia (unos {M.total_mb(need)} MB). Solo "
                "hace falta una vez" if only_voice else
                f"Primera vez: descargando los modelos de IA (unos {M.total_mb(need)} MB). "
                "Solo hace falta una vez")
        failed = M.download(need, cb)
        if any(f.label == "voz" for f in failed):
            VOICE_UNAVAILABLE = True

    def run(self):
        for p in self.paths:
            try:
                cb = lambda m, f, p=p: self.progress.emit(p, m, f)
                tags = AU.read_tags(p)
                # ya preparada: basta el análisis (el audio y las pistas se leen al
                # abrirla). Con una lista larga, abrir la sesión ya no lee todo el audio.
                a = cached_analysis(p, self.model, FH.from_file(p, tags))
                if a is not None and len(a.bar_times) - 1 >= MIN_BARS:
                    self.done.emit(p, (a, tags, None, None))
                    continue
                self.get_models(p, cb)
                cb("Leyendo el audio…", 0.0)
                mix = AU.decode(p)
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


def envelope(audio: np.ndarray) -> np.ndarray:
    """Nivel cada 50 ms (para el brillo que sigue a la música)."""
    hop = int(0.05 * AU.SR)
    m = audio.mean(0)
    n = len(m) // hop
    env = np.sqrt((m[:n * hop].reshape(n, hop) ** 2).mean(1))
    return env / (np.percentile(env, 98) + 1e-9)


def write_wav(audio: np.ndarray, path: str) -> None:
    """El WAV temporal que escucha el reproductor (16 bits)."""
    import soundfile as sf
    sf.write(path, audio.T, AU.SR, subtype="PCM_16")


def listen(audio: np.ndarray, wav: str | None):
    """Lo que necesita la interfaz para escuchar y ver un audio: (bandas, envolvente,
    WAV). Se prepara en el hilo de trabajo para no parar la ventana (~100–250 ms)."""
    bands = band_peaks(audio)
    if wav is None:          # sin archivo: solo las bandas (como antes)
        return bands
    env = envelope(audio)
    write_wav(audio, wav)
    return bands, env, wav


class LoadWorker(QThread):
    """Carga en memoria una canción ya preparada (audio y pistas, ~0,7–1,5 s)."""
    done = Signal(str, object)               # ruta, Track
    failed = Signal(str, str)

    def __init__(self, item: Item, cache: TrackCache, model: str):
        super().__init__()
        self.item, self.path, self.cache, self.model = item, item.path, cache, model

    def run(self):
        try:
            self.done.emit(self.path, self.cache.get(self.item, self.model))
        except Exception as e:
            traceback.print_exc()
            self.failed.emit(self.path, failure_text(e, self.path))
        finally:
            self.item = None


class ListenWorker(QThread):
    """Prepara para escuchar un audio ya hecho (p. ej. el original para el A/B)."""
    done = Signal(str, object)               # clave, listen() o None si falla

    def __init__(self, key: str, audio: np.ndarray, wav: str):
        super().__init__()
        self.key, self.audio, self.wav = key, audio, wav

    def run(self):
        try:
            self.done.emit(self.key, listen(self.audio, self.wav))
        except Exception:
            traceback.print_exc()
            self.done.emit(self.key, None)
        finally:
            self.audio = None


class FnWorker(QThread):
    """Una cuenta cualquiera en un hilo (p. ej. la onda fina o el clic de Editar rejilla)."""
    done = Signal(object, object)            # clave, resultado (None si falla)

    def __init__(self, key, fn, *args):
        super().__init__()
        self.key, self.fn, self.args = key, fn, args

    def run(self):
        try:
            self.done.emit(self.key, self.fn(*self.args))
        except Exception:
            traceback.print_exc()
            self.done.emit(self.key, None)
        finally:
            self.args = None


class RenderWorker(QThread):
    done = Signal(int, object, object)       # generación, resultado, listen()
    failed = Signal(int, str)

    def __init__(self, gen: int, track: R.Track, params: R.LiveParams, wav: str | None = None):
        super().__init__()
        self.gen, self.track, self.params, self.wav = gen, track, params, wav

    def run(self):
        try:
            r = render_cached(self.track, self.params)
            self.done.emit(self.gen, r, listen(r.audio, self.wav))
        except Exception as e:
            traceback.print_exc()
            self.failed.emit(self.gen, str(e) or type(e).__name__)
        finally:
            self.track = None          # que el hilo ya acabado no retenga la canción (~500 MB)


class MixWorker(QThread):
    """«Escuchar la mezcla»: monta (si hace falta) las versiones de dos canciones seguidas
    y la prueba de cómo pasa una a la otra."""
    done = Signal(int, object)               # generación, (MixPreview, montajes usados)
    failed = Signal(int, str)

    def __init__(self, gen: int, items: list[Item], cache: TrackCache, model: str,
                 preset: str, lufs, known: dict, wav: str | None = None):
        super().__init__()
        self.gen, self.items, self.cache, self.model = gen, items, cache, model
        self.preset, self.lufs = preset, lufs
        self.known = known                  # ruta -> (análisis, ajustes, Result) ya montados
        self.wav = wav                      # dónde dejar el WAV de la prueba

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
                used[it.path] = (it.analysis, p, render_cached(t, p))
            ra, rb = (used[it.path][2] for it in self.items)
            mp = MP.build(ra.audio, ra.sections, ra.bar_len, rb.audio, rb.sections, rb.bar_len)
            if self.wav:
                write_wav(mp.audio, self.wav)
            self.done.emit(self.gen, (mp, used, envelope(mp.audio), self.wav))
        except Exception as e:
            traceback.print_exc()
            self.failed.emit(self.gen, str(e) or type(e).__name__)
        finally:
            self.known = None


class MashWorker(QThread):
    """Monta un mashup (carga las dos canciones si no están en memoria)."""
    done = Signal(int, object, object)       # generación, resultado, bandas
    failed = Signal(int, str)

    def __init__(self, gen: int, item: Item, cache: TrackCache, model: str,
                 wav: str | None = None):
        super().__init__()
        self.gen, self.item, self.cache, self.model = gen, item, cache, model
        self.params = R.untrimmed(item.mash["params"])   # la onda se ve entera (Inicio y Fin aparte)
        self.wav = wav

    def run(self):
        try:
            ts = self.item.mash_tracks(self.cache, self.model)
            r = M3.render_any(ts, self.params,
                              names=[X.song_name(t.title, t.path) for t in ts])
            self.done.emit(self.gen, r, listen(r.audio, self.wav))
        except Exception as e:
            traceback.print_exc()
            self.failed.emit(self.gen, str(e) or type(e).__name__)
        finally:
            self.item = None


class ExportWorker(QThread):
    progress = Signal(str, str)               # ruta, mensaje
    item_done = Signal(str, str)              # ruta, archivo exportado
    stems_done = Signal(str, str)             # ruta, carpeta con sus pistas separadas
    failed = Signal(str, str)
    finished_all = Signal(int)

    def __init__(self, jobs, cache: TrackCache, model: str, opts: X.ExportOptions,
                 preset: str, lufs):
        super().__init__()
        self.jobs, self.cache, self.model, self.opts = jobs, cache, model, opts
        self.preset, self.lufs = preset, lufs
        self.n_stems = 0                      # de ellas, solo stems
        self.stems_dir = ""
        self.skipped = 0                      # las que no se exportaron por cancelar

    def run(self):
        ok = 0
        for k, (it, params, *mode) in enumerate(self.jobs):
            # cancelar (requestInterruption) para la cola entre una y otra: la que se
            # está guardando termina (cada archivo se escribe aparte y se mueve a su
            # sitio al acabar: nunca queda uno a medias) y las demás no empiezan
            if self.isInterruptionRequested():
                self.skipped = len(self.jobs) - k
                break
            try:
                self.progress.emit(it.path, "Exportando…")
                if mode == ["stems"]:
                    t = self.cache.get(it, self.model)
                    outs = X.export_stems(t, params, self.opts)
                    self.stems_dir = str(outs[0].parent)
                    self.stems_done.emit(it.path, self.stems_dir)
                    ok += 1
                    self.n_stems += 1
                    continue
                if it.mash:
                    out = X.export_mash(it.mash_tracks(self.cache, self.model),
                                        params or it.mash["params"], self.opts)
                    self.item_done.emit(it.path, str(out))
                    ok += 1
                    continue
                t = self.cache.get(it, self.model)
                if params is None:
                    params = resolve_params(it, t, self.preset, self.lufs)
                out = X.export(t, params, self.opts, last_result(t, params))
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
# Editar rejilla: la onda del original aún más fina (~0,7 ms por columna), para ver dónde
# empieza cada golpe al acercarse mucho (unos 4 MB una canción de 4 min)
FINE_HOP = 8
FINE_RATE = AU.SR / 4 / FINE_HOP


def band_peaks(audio: np.ndarray, hop: int = PEAK_HOP) -> np.ndarray:
    """Picos por banda (graves, medios, agudos) para pintar la onda como rekordbox:
    float32 (3, n) con AU.SR / 4 / hop columnas por segundo (PEAK_RATE), en 0..1."""
    from scipy.signal import butter, resample_poly, sosfilt
    y = resample_poly(audio.mean(0), 1, 4)          # 11 025 Hz basta para pintar
    sr = AU.SR / 4
    lo = sosfilt(butter(2, 180, "lowpass", fs=sr, output="sos"), y)
    mid = sosfilt(butter(2, [180, 2500], "bandpass", fs=sr, output="sos"), y)
    hi = sosfilt(butter(2, 2500, "highpass", fs=sr, output="sos"), y)
    n = len(y) // hop
    if n == 0:
        return np.zeros((3, 1), np.float32)
    L = n * hop
    out = np.stack([np.abs(b[:L]).reshape(n, -1).max(1) for b in (lo, mid, hi)]).astype(np.float32)
    # escala común (como rekordbox): los graves llenan, los agudos quedan dentro. La
    # referencia sale de la onda vista entera (~2400 columnas), como antes del zoom.
    k = max(n // 2400, 1)          # (con otro hop, la misma escala)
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
