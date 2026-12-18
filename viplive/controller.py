"""Controlador de la interfaz QML: lista de canciones, canción abierta, escucha,
ajustes y exportación. La interfaz (qml/) solo lee sus propiedades y llama a sus
métodos."""

from __future__ import annotations

import json
import os
import subprocess
import tempfile
import time
import weakref
from dataclasses import asdict, replace
from pathlib import Path

import numpy as np
from PySide6.QtCore import (Property, QAbstractListModel, QByteArray, QModelIndex, QObject,
                            QSettings, Qt, QTimer, QUrl, Signal, Slot)
from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer
from PySide6.QtWidgets import QFileDialog

from . import analysis as A
from . import arrange as R
from . import audio as AU
from . import covers
from . import export as X
from . import mashup as MX
from . import mashup3 as M3
from . import mashup3base as MB
from . import mixpreview as MP
from . import separation as _sep
from . import stretch as ST
from . import tmpfiles
from . import lanes as LN
from . import partdrag as PD
from . import waveitem
from .watch import FolderWatcher
from .models import DOWNLOAD_PREFIX
from .workers import (FINE_HOP, FINE_RATE, PEAK_RATE, AnalyzeWorker, ExportWorker, FnWorker,
                      Item, ListenWorker, LoadWorker, MashWorker, MixWorker, RenderWorker,
                      TrackCache, band_peaks, bar_grid, failure_text, fmt, resolve_params,
                      snap_to_kick, write_wav)
from . import gridedit as GE
from .workers import envelope as _envelope

READY = ("lista", "exportada")
AUDIO_EXT = {".mp3", ".wav", ".aiff", ".aif", ".flac", ".m4a", ".aac", ".ogg", ".opus"}
MODEL = "htdemucs_ft"

PRESET_UI = [
    ("Hype (con efectos)", "Hype", "Ritmo que se apaga y redoble", "bolt"),
    ("Live Mashup (como tus ejemplos)", "Clásico", "Intro, tema recortado y final a capela",
     "wave"),
    ("Hype Intro", "Hype Intro", "Ritmo del estribillo y la canción entera", "bolt"),
    ("Extended", "Extended", "Intro con ritmo y el tema entero hasta su final", "music"),
    ("Short Edit", "Corta", "Un bloque seguido del tema, con intro y final de batería y bajo",
     "music"),
    ("Short Edit con salto", "Corta con salto", "Estrofa, estribillo y salto al último",
     "music"),
    ("Live Mashup desde el estribillo", "Estribillo", "Entra y acaba en el estribillo",
     "star"),
    ("Solo final a capela", "Solo final", "El tema y un final a capela", "end"),
    ("Solo entrada a capela", "Solo entrada", "Entrada a capela y el tema", "start"),
]
# Variantes de un estilo (arrange.VARIANTS): nombre para el aviso de la carpeta vigilada y
# texto corto del selector que sale junto al de tipo (y en Ajustes).
VARIANT_UI = {
    R.CLASICO_SHORT: ("Clásico corto", "Corto"),
    R.CLASICO: ("Clásico", "Normal"),
    R.CLASICO_LONG: ("Clásico largo", "Largo"),
    R.HYPE_INTRO: ("Hype Intro", "Normal"),
    R.HYPE_4: ("Hype Intro de 4 compases", "Intro de 4"),
    R.HYPE_ACAP: ("Hype Intro + final a capela", "Final a capela"),
    R.HYPE_EXT: ("Hype Intro extendida", "Extendida"),
}
# tecla D: la variante siguiente del estilo (la Corta: seguida ↔ con salto)
CYCLE = {v: fam for fam in [*R.VARIANTS.values(), ["Short Edit", "Short Edit con salto"]]
         for v in fam}
SECTION_COLORS = {R.BEAT_INTRO: "#34d1bf", R.BEAT_OUTRO: "#f5a524", R.INTRO: "#4aa8ff", R.ACAPELLA: "#c084fc", R.FULL: "#e5e7eb",
                  R.OUTRO: "#ff6fae", R.TAIL: "#ff6fae", R.LAST_HOOK: "#facc15",
                  R.REPEAT: "#facc15"}
SECTION_SHORT = {R.BEAT_INTRO: "Intro", R.BEAT_OUTRO: "Final", R.INTRO: "Intro", R.ACAPELLA: "Voz", R.FULL: "Tema", R.OUTRO: "Final",
                 R.TAIL: "Cola", R.LAST_HOOK: "Estribillo",
                 R.REPEAT: "Otra vez"}
SECTION_COLORS.update({MX.MASH: "#c084fc", MX.MASH_B: "#e5e7eb", MX.MASH_A: "#5fd3c6",
                       MX.MASH_X: "#ffb340", M3.MASH_M: "#7dd87d", M3.MASH_X2: "#ffb340",
                       M3.MASH2: "#c084fc", M3.MASH_C: "#e5e7eb",
                       MB.MASH_V1: "#c084fc", MB.MASH_V2: "#5fd3c6", MB.MASH_VB: "#c084fc",
                       MB.BASE_UNDER: "#7c8796"})
MASH_PREFIX = "mashup:"              # «ruta» de un mashup: mashup:<voz>|<base>[|<C>]
TRANS_PREFIX = "transition:"         # y de una transición: transition:<A>|<B>


def mash_path(items, kind: str = "mashup") -> str:
    """La «ruta» de un mashup de la lista (sus canciones en orden y si es transición)."""
    pre = TRANS_PREFIX if kind == "transition" else MASH_PREFIX
    return pre + "|".join(x.path for x in items)
CUE_COLORS = {"beat_intro": "#28e214", "beat_outro": "#ff8c00", "intro": "#28e214", "acapella": "#b432ff", "full": "#305aff", "outro": "#ff127b",
              "last_hook": "#e0c800"}
KINDS = ["live", "extended", "short"]      # orden del selector (y de la tecla X)
KIND_PRESET = {"extended": "Extended", "short": "Short Edit"}
FORMATS = [(".mp3", "MP3"), (".wav", "WAV"), (".aiff", "AIFF"), (".flac", "FLAC")]
# Volumen al exportar. Los packs de las pools suenan a −8,3 LUFS (lives) y −8,0 (Hype
# Intro): −8 es lo de serie en una instalación nueva (el limitador sigue a −1 dBTP). Se
# guarda el valor («lufs_value»), no la posición: la lista de antes no tenía −8.
LUFS = [(None, "Original"), (-8.0, "−8 LUFS"), (-9.0, "−9"), (-11.0, "−11"), (-14.0, "−14")]
DEFAULT_LUFS = -8.0
_OLD_LUFS = (None, -9.0, -11.0, -14.0)     # «lufs_i» de versiones anteriores


def lufs_index(st) -> int:
    """La posición en LUFS del volumen guardado: el valor (versión nueva), la posición
    en la lista antigua (se respeta lo que eligió el usuario) o, en una instalación
    nueva, DEFAULT_LUFS."""
    vals = [v for v, _ in LUFS]
    if st.contains("lufs_value"):
        raw = str(st.value("lufs_value"))
        try:
            v = None if raw in ("", "orig", "None") else float(raw)
        except ValueError:
            v = DEFAULT_LUFS
        if v in vals:
            return vals.index(v)
    elif st.contains("lufs_i"):
        try:
            old = int(st.value("lufs_i"))
        except (TypeError, ValueError):
            old = 0
        if 0 <= old < len(_OLD_LUFS):
            return vals.index(_OLD_LUFS[old])
    return vals.index(DEFAULT_LUFS)
TRIM_KEYS = ("trim_start", "trim_end")     # Inicio y Fin (arrange.LiveParams)
SESSION = Path(os.environ.get("VIPLIVE_SESSION") or
               Path.home() / "Library" / "Application Support" / "VipLive" / "sesion.json")


# --------------------------------------------------------------------------- tempo y tono

def bpm_text(v: float) -> str:
    """BPM para enseñar, con coma decimal como el resto de la interfaz (88,03)."""
    return f"{v:.2f}".rstrip("0").rstrip(".").replace(".", ",")


def tk_of(it: Item) -> tuple[float | None, int]:
    """(BPM de la versión, semitonos) de una canción, aunque aún no se haya abierto."""
    if it.params is not None:
        return it.params.target_bpm, it.params.semitones
    d = {**(it.saved or {}), **(it.overrides or {})}
    return d.get("target_bpm"), int(d.get("semitones") or 0)


def trim_of(it: Item) -> dict:
    """El Inicio y el Fin de una canción (los que tenga), aunque aún no se haya abierto."""
    if it.params is not None:
        d = asdict(it.params)
    else:
        d = {**(it.saved or {}), **(it.overrides or {})}
    return {k: d[k] for k in TRIM_KEYS if d.get(k) is not None}


def tk_params(it: Item) -> R.LiveParams:
    if it.params is not None:
        return it.params
    tb, st = tk_of(it)
    return R.LiveParams(target_bpm=tb, semitones=st)


# BPM habituales de un set (reguetón, hip hop, house, techno…) para los botones rápidos
COMMON_BPM = (85, 90, 95, 100, 105, 110, 115, 120, 124, 126, 128, 130, 135, 140, 150, 160,
              170, 174)


def tempo_key_info(a: A.Analysis, p: R.LiveParams) -> dict:
    num = lambda v: (f"{v:.2f}".rstrip("0").rstrip(".")).replace(".", ",")
    orig = a.grid.bpm
    rate = R.tempo_rate(a, p)
    ver = orig * rate
    pct = (rate - 1) * 100
    lo, hi = orig * (1 - R.MAX_TEMPO), orig * (1 + R.MAX_TEMPO)
    # atajos: el entero más cercano y los tempos de set más cercanos (hasta ±8 %)
    near = [round(orig)] if abs(orig - round(orig)) > 0.05 else []
    near += sorted((b for b in COMMON_BPM if abs(b / orig - 1) <= R.WARN_TEMPO and
                    abs(b - orig) > 0.05), key=lambda b: abs(b - orig))[:3]
    quick = sorted(set(near))
    semis = R.key_shift(p)
    key, cam = R.version_key(a, p)
    keys = []
    if a.camelot and a.key:
        for st in sorted(range(-R.MAX_SEMITONES, R.MAX_SEMITONES + 1), key=lambda x: (abs(x), -x)):
            k, c = A.transpose_key(a.key, st)
            if st == R.MAX_SEMITONES * -1:
                continue                        # ±6 es la misma tonalidad: una sola vez
            keys.append({"camelot": c, "name": k, "semitones": st,
                         "label": f"{c} · {k}", "shift": "Original" if st == 0 else f"{st:+d}".replace("-", "−")})
    return {
        "origBpm": orig, "origBpmText": num(orig), "bpm": ver, "bpmText": num(ver),
        "tempoChanged": rate != 1.0, "pct": pct,
        "pctText": ("+" if pct > 0 else "−") + num(round(abs(pct), 1)) + " %" if rate != 1.0 else "",
        "tempoWarn": abs(rate - 1) > R.WARN_TEMPO,
        "canUp": bool(np.floor(ver + 1e-6) + 1 <= hi + 1e-6),
        "canDown": bool(np.ceil(ver - 1e-6) - 1 >= lo - 1e-6),
        "range": f"{num(lo)}–{num(hi)}", "quick": quick,
        "semitones": semis, "semiText": "0" if not semis else f"{semis:+d}".replace("-", "−"),
        "origKey": f"{a.camelot} · {a.key}" if a.camelot else "",
        "key": f"{cam} · {key}" if cam else "", "keyChanged": bool(semis),
        "keyWarn": abs(semis) >= 4, "keys": keys,
    }


# --------------------------------------------------------------------------- lista

class SongModel(QAbstractListModel):
    ROLES = ["path", "title", "artist", "subtitle", "status", "progress", "cover", "outFile", "mix",
             "mashup", "cover2", "mixTo", "exporting"]

    def __init__(self, ctl: "Controller"):
        super().__init__()
        self.ctl = ctl

    def roleNames(self):
        return {Qt.UserRole + i: QByteArray(r.encode()) for i, r in enumerate(self.ROLES)}

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.ctl.items)

    def data(self, index, role):
        if not index.isValid() or index.row() >= len(self.ctl.items):
            return None
        it = self.ctl.items[index.row()]
        r = self.ROLES[role - Qt.UserRole]
        if r == "path":
            return it.path
        if r == "title":   # sin «[102 Bpm] [1A]» y similares del nombre del archivo
            return self.ctl.item_name(it)
        if r == "mashup":
            return bool(it.mash)
        if r == "cover2":    # mashup: la carátula de la base
            return f"image://cover/{covers.cover_id(it.mash['b'].path)}" if it.mash else ""
        if r == "artist":
            return it.artist
        if r == "status":
            return it.status
        if r == "progress":
            return float(it.progress)
        if r == "cover":
            return f"image://cover/{covers.cover_id(self.ctl.cover_path(it))}"
        if r in ("mix", "mixTo"):
            # mix: 0 = no tiene siguiente, 1 = la mezcla con la siguiente aún no, 2 = sí.
            # La siguiente es la siguiente canción: los mashups de en medio (salen justo
            # debajo de su canción) no cortan la mezcla. mixTo: su nombre si no es la de
            # justo debajo («» si lo es)
            items = self.ctl.items
            j = None if it.mash else self.ctl._next_song_row(index.row())
            if r == "mixTo":
                return "" if j is None or j == index.row() + 1 else self.ctl.item_name(items[j])
            if j is None:
                return 0
            return 2 if all(x.status in READY and x.analysis for x in (it, items[j])) else 1
        if r == "outFile":   # URL de la versión exportada, si aún existe
            return QUrl.fromLocalFile(it.out_file).toString() \
                if it.out_file and os.path.exists(it.out_file) else ""
        if r == "exporting":     # se está exportando ahora (ruedita en su fila)
            return bool(it.path and it.path == self.ctl.export_path)
        if r == "subtitle":
            if it.path and it.path == self.ctl.export_path:
                ex = self.ctl.exporter
                job = next((j for j in (ex.jobs if ex else []) if j[0] is it), None)
                return "Separando en stems…" if job and len(job) > 2 and job[2] == "stems" \
                    else "Exportando…"
            if it.status == "analizando":
                if it.message.startswith(DOWNLOAD_PREFIX):     # la fila es estrecha
                    return f"Descargando · {int(it.progress * 100)} %"
                return it.message or "Analizando…"
            if it.status == "pendiente":
                return "En cola"
            if it.status == "error":
                return "No se pudo procesar"
            if it.mash:
                if it.status == "pendiente":
                    return "Mashup · esperando a las dos canciones"
                return self.ctl.mash_subtitle(it) + \
                    ("  ·  Exportado" if it.status == "exportada" else "")
            bpm = ""
            if it.analysis:
                p = tk_params(it)
                vb = R.version_bpm(it.analysis, p)
                bpm = f"{it.analysis.grid.bpm:.0f} → {vb:.0f} BPM" \
                    if round(vb) != round(it.analysis.grid.bpm) else f"{vb:.0f} BPM"
                if R.key_shift(p):
                    bpm += f"  ·  {R.key_shift(p):+d} st".replace("-", "−")
            return bpm + ("  ·  Exportada" if it.status == "exportada" else "")
        return None

    def changed(self, row: int):
        # la canción de antes también: su botón de mezcla depende de esta (puede haber
        # mashups en medio)
        i = self.index(row)
        prev = row - 1
        items = self.ctl.items
        while prev > 0 and prev < len(items) and items[prev].mash:
            prev -= 1
        self.dataChanged.emit(self.index(max(min(prev, row - 1), 0)), i)

    def changed_all(self):
        if self.rowCount():
            self.dataChanged.emit(self.index(0), self.index(self.rowCount() - 1))

    def reset(self):
        self.beginResetModel()
        self.endResetModel()


# --------------------------------------------------------------------------- controlador

def _click_wav(mix: np.ndarray, beats, nums, wav: str) -> str:
    """Editar rejilla, «Clic»: el original con el metrónomo encima, en un WAV."""
    write_wav(GE.with_click(mix, beats, nums, AU.SR), wav)
    return wav


class Controller(QObject):
    curChanged = Signal()
    countChanged = Signal()
    paramsChanged = Signal()
    resultChanged = Signal()
    positionChanged = Signal()
    playingChanged = Signal()
    levelChanged = Signal()
    rhythmChanged = Signal()
    outputChanged = Signal()
    busyChanged = Signal()
    watchChanged = Signal()
    toast = Signal(str)
    askOverwrite = Signal(int)
    mixChanged = Signal()
    mixPositionChanged = Signal()
    trimChanged = Signal()             # Inicio y Fin (también cuando cambia la versión)
    timeChanged = Signal()             # el tiempo de abajo (posición, Inicio y Fin)

    def __init__(self):
        super().__init__()
        self.items: list[Item] = []
        # la caché de pistas no borra nunca una canción de la lista
        _sep.IN_USE = lambda: [it.path for it in list(self.items) if not it.mash]
        self.model = SongModel(self)
        self.cache = TrackCache()
        self.idx = -1
        self.track: R.Track | None = None
        self.result: R.Result | None = None
        self.env: np.ndarray | None = None
        self._level = 0.0
        self.gen = 0
        self.renderers: set = set()
        self._busy = None                   # (generación, ruta) del montaje en marcha
        self._again = False                 # volver a montar en cuanto acabe
        self._loading: set[str] = set()     # canciones que se están leyendo del disco
        self.analyzer: AnalyzeWorker | None = None
        self.exporter: ExportWorker | None = None
        self.export_step = 0                  # cuál va de la exportación en curso (1, 2…)
        self.export_path = ""                 # la canción que se está exportando (lista)
        self.pending_jobs = None
        self.pending: list[str] = []
        self._models_warned = False
        self.export_wait: list = []        # exportaciones a la espera de la que está en marcha
        self.auto: set[str] = set()        # llegadas de la carpeta vigilada, sin exportar aún
        self.tmp = tmpfiles.session_dir()   # y borra las de sesiones cerradas de golpe
        self.preview_n = 0
        self._last_wav = None              # el WAV de la última versión montada
        self.wave_version = 0
        self.render_error = ""             # por qué no se pudo montar la versión abierta

        st = QSettings("VipLive", "VipLive")
        self.st = st
        self.default_preset = str(st.value("preset_name", PRESET_UI[0][0]))
        if self.default_preset not in R.PRESETS:
            self.default_preset = PRESET_UI[0][0]
        self.last_live = str(st.value("live_preset", PRESET_UI[0][0]))
        if R.PRESETS.get(self.last_live, {}).get("kind", "live") != "live":
            self.last_live = PRESET_UI[0][0]
        self.out_dir = str(st.value("out_dir", str(Path.home() / "Music" / "VipLive")))
        if self.out_dir.startswith(("/private/tmp", "/tmp", "/var/folders")) or not self.out_dir:
            self.out_dir = str(Path.home() / "Music" / "VipLive")   # nunca una carpeta temporal
        self.fmt_i = int(st.value("fmt", 0))
        self.lufs_i = lufs_index(st)
        self.bpm_name = st.value("bpm_name", "true") == "true"
        self.key_name = st.value("key_name", "false") == "true"
        self.xml = st.value("xml", "true") == "true"
        self.extras = st.value("extras", "false") == "true"
        self.last_kind_preset: dict[str, str] = {}   # Corta: «Short Edit» o «… con salto»
        self.also_ext = st.value("also_extended", "false") == "true"
        self.stems = st.value("stems", "false") == "true"
        # carpeta vigilada: lo nuevo que llegue se prepara y se exporta solo
        self.watch_dir = str(st.value("watch_dir", "") or "")
        self.watch_on = st.value("watch_on", "false") == "true" and bool(self.watch_dir)
        self.watcher = FolderWatcher(self)
        self.watcher.found.connect(self._watch_found)
        if self.watch_on:
            self.watcher.start(self.watch_dir, self.out_dir)

        self._orig_on = False          # A/B: escuchando la canción original
        self._ab_anchor = None         # (tiempo en la versión, tiempo en el original) al saltar
        self._orig = {}                # ruta -> (bandas, envolvente, wav) del original
        self._orig_busy: set[str] = set()  # originales preparándose
        self._orig_want = None         # el original que se ha pedido escuchar
        self._ver = None               # (bandas, envolvente, wav) de la versión
        self.player = QMediaPlayer()
        self.audio_out = QAudioOutput()
        self.player.setAudioOutput(self.audio_out)
        # setPosition se pierde si el audio aún se está cargando: se guarda y se aplica
        # en cuanto está listo
        self._pending_pos = None
        self.player.mediaStatusChanged.connect(self._media_status)
        self.player.positionChanged.connect(self._player_pos)
        self.resultChanged.connect(self.trimChanged)
        self.positionChanged.connect(self.timeChanged)
        self.trimChanged.connect(self.timeChanged)
        # con Fin, la escucha se para ahí (con precisión: el reproductor avisa cada ~50 ms)
        self._prev_ms = 0
        self.trim_timer = QTimer(singleShot=True)
        self.trim_timer.setTimerType(Qt.PreciseTimer)
        self.trim_timer.timeout.connect(self._trim_stop)
        self.player.playbackStateChanged.connect(lambda _: self.playingChanged.emit())
        # «Escuchar la mezcla»: un reproductor aparte, para no tocar el de la canción
        self._mix = {"state": "idle"}
        self.mix_gen = 0
        self.mix_n = 0
        self._mix_wav = None
        self.mix_worker: MixWorker | None = None
        self._mix_env = None
        self._mix_renders: dict = {}          # ruta -> (análisis, ajustes, Result) de la última
        self._result_params = None            # ajustes con los que se montó self.result
        self.mix_player = QMediaPlayer()
        self.mix_out = QAudioOutput()
        self.mix_player.setAudioOutput(self.mix_out)
        self.mix_player.positionChanged.connect(lambda _: self.mixPositionChanged.emit())
        self.mix_player.playbackStateChanged.connect(lambda _: self.mixChanged.emit())
        self.mix_player.mediaStatusChanged.connect(self._mix_status)
        self.level_timer = QTimer(interval=33)
        self.level_timer.timeout.connect(self._tick_level)
        self.level_timer.start()
        self.render_timer = QTimer(singleShot=True, interval=120)
        self.render_timer.timeout.connect(self._start_render)
        self.session_timer = QTimer(singleShot=True, interval=800)
        self.session_timer.timeout.connect(self.save_session)
        self.restoring = False
        self._last_change, self._last_time = None, 0.0
        # Editar rejilla (sobre la onda del original)
        self._grid_edit = False
        self._grid_dirty = False             # ha cambiado: se monta la versión al acabar
        self._grid_anchor = None             # (ruta, s): el pulso que se ha colocado el último
        self._grid_click = False
        self._taps: list[float] = []
        self._fine: dict = {}                # ruta -> onda fina del original
        self._click_gen = 0
        self._click_wav = None
        self.click_timer = QTimer(singleShot=True, interval=250)
        self.click_timer.timeout.connect(self._make_click)
        self.rhythmChanged.connect(self._grid_changed)

    # ------------------------------------------------------------------ sesión
    # La lista de canciones y lo que se ha tocado en cada una se guarda al momento, para
    # seguir preparando la sesión otro día. La rejilla corregida va con el análisis.
    def _touch(self):
        if not self.restoring:
            self.session_timer.start()

    def save_session(self):
        items = []
        for it in self.items:
            if it.mash:
                m = {"a": it.mash["a"].path, "b": it.mash["b"].path,
                     "params": asdict(it.mash["params"])}
                if it.mash.get("c") is not None:
                    m["c"] = it.mash["c"].path
                items.append({"path": it.path, "exported": it.status == "exportada",
                              "out_file": it.out_file, "mash": m})
                continue
            d = {"path": it.path, "preset": it.preset, "custom": it.custom,
                 "exported": it.status == "exportada", "out_file": it.out_file}
            if it.params is not None:
                d["params"] = asdict(it.params)
            elif it.saved:
                d["params"] = it.saved          # aún no se ha abierto: se conserva tal cual
            if it.params is None and it.overrides:
                d["overrides"] = it.overrides
            items.append(d)
        try:
            SESSION.parent.mkdir(parents=True, exist_ok=True)
            tmp = SESSION.with_suffix(".tmp")
            tmp.write_text(json.dumps({"version": 1, "selected": self.idx, "items": items},
                                      ensure_ascii=False, indent=1))
            tmp.replace(SESSION)
        except OSError:
            pass

    def restore_session(self):
        try:
            data = json.loads(SESSION.read_text())
        except (OSError, ValueError):
            return
        # también las que no están ahora (un disco externo sin conectar): salen con el
        # aviso y «Reintentar»; si se quitasen, al guardar la sesión se perderían
        songs = [e for e in data.get("items", []) if not e.get("mash") and e.get("path")]
        known = {e["path"] for e in songs}
        mashes = [e for e in data.get("items", []) if e.get("mash")
                  and e["mash"].get("a") in known and e["mash"].get("b") in known
                  and (not e["mash"].get("c") or e["mash"]["c"] in known)]
        entries = songs + mashes
        if not entries:
            return
        self.restoring = True
        try:
            self.add_paths([e["path"] for e in songs], select=False)
            for e in mashes:       # en su sitio de la lista (después de lo que tenía delante)
                order = [x["path"] for x in data["items"]]
                before = [x for x in order[:order.index(e["path"])] if self._row(x) >= 0]
                at = self._row(before[-1]) + 1 if before else 0
                saved = e["mash"].get("params") or {}
                params = MX.MashParams(**{k: v for k, v in saved.items()
                                          if k in MX.MashParams.__dataclass_fields__})
                if saved and "structure" not in saved:
                    # de una sesión de antes de «Primero A, luego B»: como sonaba entonces
                    # (voz de A sobre B, sin compases sin graves y B hasta el final)
                    params = replace(params, structure="over", drop_bars=0, max_len=0)
                params.lufs = LUFS[self.lufs_i][0]   # el volumen es el de los ajustes de ahora
                ic = self.items[self._row(e["mash"]["c"])] if e["mash"].get("c") else None
                it = self._insert_mash(self.items[self._row(e["mash"]["a"])],
                                       self.items[self._row(e["mash"]["b"])], params, at, ic)
                it.was_exported = bool(e.get("exported"))
                it.out_file = str(e.get("out_file") or "")
                if it.was_exported and it.status == "lista":
                    it.status = "exportada"
            for e in songs:
                r = self._row(e["path"])
                if r < 0:
                    continue
                it = self.items[r]
                if e.get("preset") in R.PRESETS:
                    it.preset = e["preset"]
                it.custom = bool(e.get("custom"))
                it.saved = e.get("params") if it.custom else None
                tk = {k: v for k, v in (e.get("params") or {}).items()
                      if (k in ("target_bpm", "semitones") and v) or
                      (k in TRIM_KEYS and v is not None)}
                it.was_exported = bool(e.get("exported"))
                it.out_file = str(e.get("out_file") or "")
                it.overrides = e.get("overrides") or None
                if tk and not it.custom:     # tempo, tono y recorte, aunque el estilo esté sin tocar
                    it.overrides = {**(it.overrides or {}), **tk}
            sel = data.get("selected", 0)
            self.select(sel if 0 <= sel < len(self.items) else 0)
        finally:
            self.restoring = False

    def save_settings(self):
        st = self.st
        st.setValue("preset_name", self.default_preset)
        st.setValue("live_preset", self.last_live)
        st.setValue("out_dir", self.out_dir)
        st.setValue("fmt", self.fmt_i)
        v = LUFS[self.lufs_i][0]
        st.setValue("lufs_value", "orig" if v is None else f"{v:g}")
        st.setValue("bpm_name", "true" if self.bpm_name else "false")
        st.setValue("key_name", "true" if self.key_name else "false")
        st.setValue("xml", "true" if self.xml else "false")
        st.setValue("extras", "true" if self.extras else "false")
        st.setValue("also_extended", "true" if self.also_ext else "false")
        st.setValue("stems", "true" if self.stems else "false")
        st.setValue("watch_dir", self.watch_dir)
        st.setValue("watch_on", "true" if self.watch_on else "false")
        st.sync()                             # al disco ya (al salir puede no destruirse)

    def shutdown(self, wait_ms: int = 3000) -> bool:
        """Al cerrar la app: para la escucha y espera un poco a lo que esté en marcha
        (análisis, montajes, exportación). Devuelve False si algo sigue: entonces no se
        puede dejar que Python destruya esos hilos (Qt aborta y macOS dice que la app
        «se cerró inesperadamente»)."""
        for t in (self.level_timer, self.render_timer, self.session_timer, self.click_timer):
            t.stop()
        self.watcher.stop()
        self.player.stop()
        self.mix_player.stop()
        threads = [t for t in (self.analyzer, self.exporter, self.mix_worker, *self.renderers)
                   if t is not None and t.isRunning()]
        end = time.monotonic() + wait_ms / 1000
        for t in threads:
            t.requestInterruption()
            t.wait(max(0, int((end - time.monotonic()) * 1000)))
        return not any(t.isRunning() for t in threads)

    # ------------------------------------------------------------------ propiedades
    def _cur_item(self) -> Item | None:
        return self.items[self.idx] if 0 <= self.idx < len(self.items) else None

    @Property(QObject, constant=True)
    def songs(self):
        return self.model

    @Property(int, notify=countChanged)
    def count(self):
        return len(self.items)

    @Property(int, notify=curChanged)
    def currentIndex(self):
        return self.idx

    def item_name(self, it: Item) -> str:
        """Nombre en la lista: el título sin etiquetas de BPM ni tono; en un mashup,
        «Voz x Base (Mashup)» («(Mashup 97-126)» si cambia de tempo)."""
        if it.mash:
            xs, p = it.mash_items(), it.mash["params"]
            if len(xs) > 2 or p.kind == "transition":
                sfx = " (Transition)" if p.kind == "transition" else X.MASHUP_SUFFIX
                if all(x.analysis for x in xs):
                    sfx = M3.name_suffix([x.analysis.grid.bpm for x in xs], p)
                return " x ".join(X.track_name(x) for x in xs) + sfx
            a, b = it.mash["a"], it.mash["b"]
            tc = None
            if a.analysis and b.analysis:
                tc = MX.tempo_change(a.analysis.grid.bpm, b.analysis.grid.bpm, it.mash["params"])
            return f"{X.track_name(a)} x {X.track_name(b)}" + \
                X.mashup_suffix(*(tc or (None, None)))
        return X.clean_stem(it.title or Path(it.path).stem)

    def cover_path(self, it: Item) -> str:
        """De dónde sale la carátula (en un mashup, la de la canción de la voz)."""
        return it.mash["a"].path if it.mash else it.path

    def mash_subtitle(self, it: Item) -> str:
        """«Mashup · 96 BPM», «Mashup · 88 → 104 BPM» (tres canciones) o «Transición ·
        97 → 126 BPM» (debajo del nombre, en la lista)."""
        xs, p = it.mash_items(), it.mash["params"]
        if not all(x.analysis for x in xs):
            return "Mashup"
        if len(xs) == 2 and p.kind != "transition":
            bpm = MX.mash_bpm(xs[0].analysis, xs[1].analysis, p)
            return f"Mashup · {bpm:.0f} BPM"
        t = M3.heard_tempos([x.analysis.grid.bpm for x in xs], p)
        word = "Transición" if p.kind == "transition" else "Mashup"
        return f"{word} · " + " → ".join(f"{b:.0f}" for b in t) + " BPM"

    def _chain_cur(self, it: Item, d: dict) -> dict:
        """Lo de arriba de un mashup de tres canciones o de una transición."""
        xs, p = it.mash_items(), it.mash["params"]
        name = lambda x: X.track_name(x)
        tr = p.kind == "transition"
        an = [x.analysis for x in xs]
        bpms = [a.grid.bpm for a in an]
        tm = M3.chain_tempos(bpms, tr)
        parts = []
        for i, mode in enumerate(tm.modes):
            a, b = f"{tm.play[i]:.0f}", f"{tm.play[i + 1]:.0f}"
            if mode == "same":
                continue
            elif mode == "overlay":
                parts.append(f"{a} → {b} BPM · voz de B encima 4 compases")
            elif mode == "ramp":
                parts.append(f"{a} → {b} BPM · rampa de {tm.ramps[i]} compases")
            else:
                parts.append(f"{a} → {b} BPM · parón")
        d["bpm"] = bpm_text(M3.chain_bpm(bpms, p))
        last = an[-1]
        d["key"] = (f"{last.camelot} · {last.key}" + ("" if last.key_from_tags else " (aprox.)")
                    if last.camelot else "")
        d["keyTip"] = "La tonalidad de la última canción"
        # «Una base, dos voces»: qué canción es la base y cuánto se estira cada voz
        three = "base" if MB.wanted(p) and len(xs) == 3 else "seq"
        bi = MB.base_index(bpms, p) if len(xs) == 3 else -1
        ok, why = MB.check(bpms, p, [name(x) for x in xs]) if three == "base" else (False, "")
        base_on = three == "base" and ok
        roles = ["voz" if i != bi else "base" for i in range(len(xs))] if base_on else \
            ["" for _ in xs]
        key_text, shifts = "", [p.shift, p.shift2]
        if base_on:
            num = lambda v: f"{v:.1f}".replace(".", ",")
            bits = [f"Base {MB.letter(bi)} · {bpms[bi]:.0f} BPM"]
            clash = []
            for k, i in enumerate(MB.voices_of(3, bi)):
                tp = MX.tempo_plan(bpms[i], bpms[bi])
                pct = (tp.rate - 1) * 100
                bits.append(f"voz {MB.letter(i)} " + ("igual" if abs(pct) < 0.2 else
                            f"{'+' if pct > 0 else '−'}{num(abs(pct))} %")
                            + (" (a doble tempo)" if tp.m != 1 else ""))
                st = shifts[k]
                cam = MX.shift_camelot(an[i].camelot, int(st)) if st else an[i].camelot
                if MP.key_match(cam, an[bi].camelot) == "clash":
                    clash.append(MB.letter(i))
            parts = ["  ·  ".join(bits)]
            if clash:
                key_text = "Tonos que chocan (voz " + " y ".join(clash) + ")"
            b = an[bi]
            d["bpm"] = bpm_text(bpms[bi])
            d["key"] = (f"{b.camelot} · {b.key}" + ("" if b.key_from_tags else " (aprox.)")
                        if b.camelot else "")
            d["keyTip"] = "La tonalidad de la base"
        d["mash"] = {"mode": "transition" if tr else "mashup", "count": len(xs),
                     "voice": name(xs[0]), "base": name(xs[1]),
                     "third": name(xs[2]) if len(xs) > 2 else "",
                     "coverA": f"image://cover/{covers.cover_id(xs[0].path)}",
                     "coverB": f"image://cover/{covers.cover_id(xs[1].path)}",
                     "coverC": f"image://cover/{covers.cover_id(xs[2].path)}" if len(xs) > 2 else "",
                     "bpmA": f"{bpms[0]:.0f}", "bpmB": f"{bpms[1]:.0f}",
                     "bpmC": f"{bpms[2]:.0f}" if len(xs) > 2 else "",
                     "keyA": an[0].camelot or "", "keyB": an[1].camelot or "",
                     "keyC": (an[2].camelot or "") if len(xs) > 2 else "",
                     "tempo": "  ·  ".join(parts) or f"{tm.play[-1]:.0f} BPM",
                     "tempoFar": False, "keyText": key_text,
                     "structure": "base" if base_on else "seq",
                     "threeMode": three, "baseOk": bool(ok), "baseWhy": why,
                     "baseSong": bi, "baseAuto": not (0 <= p.base_song < len(xs)),
                     "roles": roles, "shift2": int(p.shift2 or 0),
                     "drop1Bars": p.drop1_bars,
                     "structureAuto": False, "seqMode": tm.modes[0],
                     "seqModes": list(tm.modes),
                     "bridgeBars": p.bridge_bars,
                     "bridge2Bars": p.bridge_bars if p.bridge2_bars < 0 else p.bridge2_bars,
                     "dropBars": p.drop_bars, "shift": int(p.shift or 0) if base_on else 0,
                     "keyClash": bool(key_text),
                     "ending": "b", "tempoFrom": "b", "vocalStart": p.vocal_start,
                     "introBars": p.intro_bars}
        return d

    def _mash_cur(self, it: Item) -> dict:
        ia, ib = it.mash["a"], it.mash["b"]
        p = it.mash["params"]
        name = lambda x: X.track_name(x)
        artist = ", ".join(dict.fromkeys(x.artist for x in (ia, ib) if x.artist))
        d = {"status": it.status, "path": it.path, "title": self.item_name(it),
             "artist": artist, "cover": f"image://cover/{covers.cover_id(ia.path)}",
             "message": it.message or "Esperando a que estén listas las dos canciones",
             "progress": float(min(ia.progress, ib.progress)), "downloading": False,
             "palette": covers.palette(ia.path), "veil": covers.veil(ia.path),
             "warnings": [], "kind": "mashup",
             "preset": "", "custom": False}
        a, b = ia.analysis, ib.analysis
        xs = it.mash_items()
        if (len(xs) > 2 or p.kind == "transition") and all(x.analysis for x in xs):
            d["progress"] = float(min(x.progress for x in xs))
            d["artist"] = ", ".join(dict.fromkeys(x.artist for x in xs if x.artist))
            self._chain_cur(it, d)
        elif a and b:
            bpm = MX.mash_bpm(a, b, p)
            d["bpm"] = bpm_text(bpm)
            d["key"] = (f"{b.camelot} · {b.key}" + ("" if b.key_from_tags else " (aprox.)")
                        if b.camelot else "")
            d["keyTip"] = "La tonalidad de la base"
            tp = MX.tempo_plan(a.grid.bpm, b.grid.bpm)
            kp = MX.key_plan(a.camelot, b.camelot)
            if p.shift is not None:
                kp = MX.KeyPlan(int(p.shift), None, MP.key_match(
                    MX.shift_camelot(a.camelot, int(p.shift)), b.camelot))
            num = lambda v: f"{v:.1f}".replace(".", ",")
            pct = (tp.rate - 1) * 100
            if p.tempo == "a":
                # la base va al tempo de la voz: su cambio es 1/rate (no −pct: con
                # 128 → 88 a doble tempo, la base sube un 37,5 %, no un 27,3 %)
                pb = (1 / tp.rate - 1) * 100
                tempo = ("Mismo tempo" if abs(pb) < 0.2 else
                         f"Base {'+' if pb > 0 else '−'}{num(abs(pb))} %")
            else:
                tempo = ("Mismo tempo" if abs(pct) < 0.2 else
                         f"Voz {'+' if pct > 0 else '−'}{num(abs(pct))} %")
            if tp.m != 1:
                tempo += " (a doble tempo)"
            structure = MX.structure_for(p, tp)
            mode = MX.seq_mode(tp) if structure == "seq" else ""
            if mode == "ramp":
                tempo = (f"{a.grid.bpm:.0f} → {b.grid.bpm:.0f} BPM · rampa de "
                         f"{MX.ramp_bars(a.grid.bpm, b.grid.bpm)} compases")
            elif mode == "break":
                tempo = f"{a.grid.bpm:.0f} → {b.grid.bpm:.0f} BPM · parón"
            st = kp.semitones
            key = ("Mismo tono" if st == 0 and kp.level in ("same", "") else
                   "Tonos compatibles" if st == 0 and kp.level == "good" else
                   "Tonos que chocan" if kp.level == "clash" else
                   f"Voz {'+' if st > 0 else '−'}{abs(st)} semitono{'s' if abs(st) != 1 else ''}")
            d["mash"] = {"voice": name(ia), "base": name(ib),
                         "coverA": f"image://cover/{covers.cover_id(ia.path)}",
                         "coverB": f"image://cover/{covers.cover_id(ib.path)}",
                         "bpmA": f"{a.grid.bpm:.0f}", "bpmB": f"{b.grid.bpm:.0f}",
                         "keyA": a.camelot or "", "keyB": b.camelot or "",
                         "tempo": tempo, "tempoFar": tp.far and structure == "over",
                         "keyText": key, "structure": structure,
                         "structureAuto": p.structure not in MX.STRUCTURES,
                         "seqMode": mode, "bridgeBars": p.bridge_bars,
                         "dropBars": p.drop_bars, "shift": int(p.shift or 0),
                         "keyClash": kp.level == "clash" and structure == "over",
                         "ending": p.ending,
                         "tempoFrom": p.tempo, "vocalStart": p.vocal_start,
                         "introBars": p.intro_bars, "mode": "mashup", "count": 2,
                         "third": "", "coverC": ""}
        if self.result is not None and isinstance(self.result, MX.MashResult) and \
                self._result_params and self._result_params[0] == it.path:
            d["warnings"] += self.result.warnings
            d["bpm"] = bpm_text(self.result.bpm)
        return d

    @Property("QVariantMap", notify=curChanged)
    def cur(self):
        it = self._cur_item()
        if not it:
            return {"status": "none"}
        d = self._mash_cur(it) if it.mash else self._song_cur(it)
        d["versionLabel"] = self.version_label(it)
        if self.render_error:
            d["renderError"] = self.render_error
            if self.result is not None:      # se queda la de antes: que se sepa
                d["warnings"] = d["warnings"] + [
                    f"No se pudo montar con estos ajustes: {self.render_error}"]
        return d

    def version_label(self, it: Item) -> str:
        """El tipo de versión para el chip de la duración («Hype Intro: 3:32»): el de sus
        ajustes (una Hype Intro es un live por dentro) o, sin abrir, el de su estilo."""
        if it.mash:
            p = it.mash["params"]
            return "Transición" if getattr(p, "kind", "") == "transition" else "Mashup"
        p = it.params
        if p is None:
            pr = R.PRESETS.get(it.preset or self.default_preset, {})
            p = R.LiveParams(**{k: v for k, v in pr.items() if k in ("kind", "hype_intro")})
        if p.kind == "live" and p.hype_intro:
            return "Hype Intro"
        return {"extended": "Extended", "short": "Corta"}.get(
            p.kind, "Live")

    def _song_cur(self, it: Item) -> dict:
        d = {"status": it.status, "path": it.path, "title": X.clean_stem(it.title or Path(it.path).stem),
             "artist": it.artist, "cover": f"image://cover/{covers.cover_id(it.path)}",
             "message": it.message, "progress": float(it.progress),
             "downloading": it.status == "analizando" and it.message.startswith(DOWNLOAD_PREFIX),
             "palette": covers.palette(it.path), "veil": covers.veil(it.path), "warnings": []}
        a = it.analysis
        if a:
            d["bpm"] = bpm_text(a.grid.bpm)
            d["key"] = (f"{a.camelot} · {a.key}" + ("" if a.key_from_tags else " (aprox.)")
                        if a.camelot else "")
            d["keyFromFile"] = bool(a.key_from_tags)
            d["keyTip"] = ("Del nombre del archivo" if a.key_source == "nombre" else
                           "De la etiqueta del archivo" if a.key_from_tags else
                           "Detectada por VipLive: puede fallar")
            d["duration"] = fmt(a.duration)
            if a.variable:
                lo, hi = a.tempo_range or (a.grid.bpm, a.grid.bpm)
                rng = f" ({lo:.0f}–{hi:.0f} BPM)" if round(hi) - round(lo) >= 1 else ""
                d["warnings"].append(f"El tempo cambia{rng}: la rejilla sigue el ritmo real "
                                     "compás a compás")
            elif a.tempo_variable:
                lo, hi = a.tempo_range or (a.grid.bpm, a.grid.bpm)
                if round(hi) - round(lo) >= 1:
                    d["warnings"].append(
                        f"El tempo cambia a lo largo de la canción ({lo:.0f}–{hi:.0f} BPM)")
                else:
                    d["warnings"].append("El ritmo se desvía un poco en algunas partes: "
                                         "escucha que los cortes cuadren")
        if self.result and self.result.warnings:
            d["warnings"] += self.result.warnings
        d["preset"] = it.preset or self.default_preset
        d["custom"] = it.custom
        d["kind"] = R.PRESETS.get(d["preset"], {}).get("kind", "live")
        d["base"] = R.base_preset(d["preset"])        # la tarjeta de una variante
        d["variant"] = self._variant_index(it, d["preset"])
        return d

    @staticmethod
    def _variant_index(it: Item, preset: str) -> int:
        """La variante que se ve marcada en su selector, por lo que dicen los ajustes (los
        de Ajustes, la tecla D y los bordes arrastrados van a la par). En el Clásico,
        cuánto tema queda (−1 con el tema entero); en la Hype Intro, la que tiene esa
        intro y ese final (−1 si no es ninguna: 4 compases y final a capela…)."""
        base = R.base_preset(preset)
        vs = R.VARIANTS.get(base)
        if not vs:
            return -1
        p = it.params
        if p is None:                       # aún sin abrir: la elegida
            return vs.index(preset) if preset in vs else 0
        if base == R.CLASICO:
            return list(R.BODY_LEN).index(p.body_len) if p.body_cut and p.body_len in R.BODY_LEN \
                else -1
        sig = lambda d: (d.get("intro_bars", 8), d.get("outro_bars", 8) > 0,
                         bool(d.get("hype_extend", False)))
        mine = (p.intro_bars, p.outro_bars > 0, bool(p.hype_extend))
        return next((i for i, v in enumerate(vs) if sig(R.PRESETS[v]) == mine), -1)

    @Property("QVariantList", constant=True)
    def presets(self):
        return [{"name": n, "label": l, "desc": d, "icon": i,
                 "kind": R.PRESETS[n].get("kind", "live")} for n, l, d, i in PRESET_UI]

    @Property("QVariantMap", constant=True)
    def variants(self):
        """Estilo → sus variantes ({name, label}) en el orden del selector."""
        return {base: [{"name": v, "label": VARIANT_UI[v][1]} for v in vs]
                for base, vs in R.VARIANTS.items()}

    @Property("QVariantMap", constant=True)
    def choices(self):
        opt = lambda d: [{"key": k, "label": v} for k, v in d.items()]
        return {"build": opt(R.BUILDS), "ending": opt(R.ENDINGS),
                "vocal_start": opt(R.VOCAL_START),
                # sin tema recortado no hay «lo que sigue tras el corte»
                "outro_source": opt({k: v for k, v in R.OUTRO_SOURCE.items() if k != "next"}),
                "outro_source_cut": opt(R.OUTRO_SOURCE_CUT),
                "body_len": opt(R.BODY_LEN)}

    @Property("QVariantMap", notify=paramsChanged)
    def params(self):
        it = self._cur_item()
        if not it or not it.params or it.mash:
            return {}
        d = asdict(it.params)
        d["start_bar"] += 1            # para la interfaz, los compases empiezan en 1
        d["max_bar"] = len(it.analysis.bar_times) - 1 if it.analysis else 999
        return d

    @Property("QVariantMap", notify=paramsChanged)
    def tempoKey(self):
        """Tempo y tono de la versión (los chips de BPM y tonalidad y su panel)."""
        it = self._cur_item()
        a = it.analysis if it else None
        if not it or not it.params or not a:
            return {}
        return tempo_key_info(a, it.params)

    @Property("QVariantList", notify=resultChanged)
    def sections(self):
        if not self.result or self._orig_on:
            return []
        if isinstance(self.result, MX.MashResult):
            return [dict(x, color=SECTION_COLORS.get(x["kind"], "#e5e7eb"))
                    for x in self.result.display_sections()]
        out, last = [], None
        for s in self.result.sections:
            if last and last["kind"] == s.kind:
                last["length"] += s.length
                last["bars"] += s.b1 - s.b0
                continue
            label = R.SECTION_NAMES[s.kind]
            if s.kind == R.FULL and any(x.kind == R.LAST_HOOK for x in self.result.sections):
                label = "Estrofa y estribillo"      # la corta: hasta el salto al último
            last = {"kind": s.kind, "label": label,
                    "short": SECTION_SHORT[s.kind], "start": s.out_start,
                    "length": s.length, "bars": s.b1 - s.b0, "color": SECTION_COLORS[s.kind]}
            out.append(last)
        return out

    @Property("QVariantList", notify=resultChanged)
    def cues(self):
        if not self.result or self._orig_on:
            return []
        return [{"kind": k, "name": n, "t": t, "color": CUE_COLORS.get(k, "#305aff")}
                for k, n, t in self.result.cues]

    # ---- vista de pistas (estilo FL Studio): filas de partes y de stems
    @Property("QVariantMap", notify=resultChanged)
    def lanes(self):
        if not self.result or self._orig_on:
            return {}
        # (versión, ajustes, pistas); la versión con weakref: no retiene su audio
        c = getattr(self, "_lanes_cache", None)
        if c is None or c[0]() is not self.result or c[1] is not self._result_params:
            p = self._result_params[2] if self._result_params else None
            c = (weakref.ref(self.result), self._result_params,
                 LN.lanes_for(self.result, p, SECTION_COLORS))
            self._lanes_cache = c
        return c[2]

    @Property(str, notify=resultChanged)
    def repeatInfo(self):
        """Hype extendida: qué compases de la canción suenan dos veces (para Ajustes)."""
        it = self._cur_item()
        if not self.result or self._orig_on or not it or it.mash or not self._result_params \
                or self._result_params[0] != it.path:
            return ""
        rep = [s for s in self.result.sections if s.kind == R.REPEAT]
        if not rep:
            return ""
        b0, b1 = rep[0].b0, rep[-1].b1
        return f"Los compases {b0 + 1}–{b1} de la canción ({b1 - b0}) suenan dos veces"

    # ---- alargar y acortar las partes arrastrando sus bordes (partdrag)
    def _edges(self) -> list:
        """Los bordes que se pueden arrastrar en la versión que se ve (con los ajustes y
        el análisis con que se montó: lo que se ve en pantalla)."""
        it = self._cur_item()
        if not self.result or self._orig_on or not it or not self._result_params \
                or self._result_params[0] != it.path:
            return []
        c = getattr(self, "_edges_cache", None)
        if c is not None and c[0]() is self.result and c[1] is self._result_params:
            return c[2]
        _, an, p = self._result_params
        if it.mash:
            xs = it.mash_items()
            e = PD.edges(self.result, p, xs[-1].analysis, xs[0].analysis)
        else:
            e = PD.edges(self.result, p, an or it.analysis)
        self._edges_cache = (weakref.ref(self.result), self._result_params, e)
        return e

    @Property("QVariantList", notify=resultChanged)
    def partEdges(self):
        """Los bordes de las partes que se arrastran (vista de pistas y cinta de la onda)."""
        return [e.to_dict() for e in self._edges()]

    @Slot(str, int, result=bool)
    def dragPart(self, edge: str, delta: int) -> bool:
        """Mueve el borde `edge` delta compases de la versión (se cuadra a sus límites) y
        vuelve a montar. Cada arrastre se deshace con ⌘Z. Devuelve si ha cambiado algo."""
        it = self._cur_item()
        e = PD.find(self._edges(), edge)
        if not it or e is None:
            return False
        if it.mash:
            cur = it.mash["params"]
        elif it.params is not None:
            cur = it.params
        else:
            return False
        ch = {k: v for k, v in e.apply(int(delta)).items() if getattr(cur, k, None) != v}
        if not ch:
            return False
        if it.mash:
            self._snapshot_mash(it)
            it.mash["params"] = replace(cur, **ch)
            self.model.changed(self.idx)
        else:
            self._snapshot(it)
            it.params = replace(cur, **ch)
            it.custom = True
            self.paramsChanged.emit()
        self._touch()
        self.curChanged.emit()
        self.render_timer.start()
        return True

    viewChanged = Signal()

    def _view_flag(self, name: str, default: bool) -> bool:
        v = getattr(self, "_" + name, None)
        if v is None:
            v = str(self.st.value(name, "true" if default else "false")) == "true"
            setattr(self, "_" + name, v)
        return v

    def _set_view_flag(self, name: str, on: bool, default: bool):
        if self._view_flag(name, default) != bool(on):
            setattr(self, "_" + name, bool(on))
            self.st.setValue(name, "true" if on else "false")
            self.viewChanged.emit()

    @Property(bool, notify=viewChanged)
    def lanesView(self):
        """Se ve la versión como pistas (si no, la onda)."""
        return self._view_flag("lanes_view", False)

    @Slot(bool)
    def setLanesView(self, on: bool):
        self._set_view_flag("lanes_view", on, False)

    @Slot()
    def toggleLanesView(self):
        self.setLanesView(not self.lanesView)

    @Property(bool, notify=viewChanged)
    def lanesStems(self):
        """En la vista de pistas, también las filas de voz, batería, bajo y melodía."""
        return self._view_flag("lanes_stems", True)

    @Slot(bool)
    def setLanesStems(self, on: bool):
        self._set_view_flag("lanes_stems", on, True)

    @Property(int, notify=resultChanged)
    def waveVersion(self):
        return self.wave_version

    @Property(float, notify=resultChanged)
    def duration(self):
        if self._orig_on and self.track is not None:
            return self.track.mix.shape[1] / AU.SR
        return self.result.audio.shape[1] / AU.SR if self.result else 0.0

    @Property(float, notify=trimChanged)
    def versionDuration(self):
        """Lo que dura la versión que se exporta (con Inicio y Fin)."""
        if not self.result:
            return 0.0
        t0, t1 = self._trim_span()
        return t1 - t0

    @Property(bool, notify=resultChanged)
    def original(self):
        return self._orig_on

    def _v2s(self, t: float) -> float:
        """Tiempo en la versión -> tiempo en la canción original."""
        for s in self.result.sections:
            if s.out_start <= t < s.out_start + s.length:
                return s.to_src(t)
        if not self.result.sections:
            return min(t, self.track.mix.shape[1] / AU.SR)
        # la cola del final (eco, fundido): el original sigue tras la última parte
        return float(np.clip(self.result.sections[-1].to_src(t), 0,
                             self.track.mix.shape[1] / AU.SR))

    def _s2v(self, t: float) -> float:
        return self._s2v_with(self.result, t, self._ab_hint(t))

    def _ab_hint(self, t: float) -> float | None:
        """Dónde «debería» caer en la versión: el punto del que se saltó al original más
        lo que se ha avanzado desde entonces."""
        if self._ab_anchor is None:
            return None
        v0, s0 = self._ab_anchor
        rate = self.result.sections[0].rate if self.result and self.result.sections else 1.0
        return v0 + (t - s0) / rate

    @staticmethod
    def _s2v_with(r: R.Result, t: float, hint: float | None = None) -> float:
        """Tiempo en el original -> el mismo momento en la versión (o el más cercano).
        Un mismo trozo del original puede sonar varias veces (la intro reutiliza
        compases de la parte cantada): se elige el más cercano a `hint`."""
        secs = r.sections
        cands = [s.to_out(t) for s in secs if s.src_start <= t < s.src_end]
        if cands:
            return min(cands, key=lambda v: abs(v - hint)) if hint is not None else cands[0]
        if not secs:
            return 0.0
        s = min(secs, key=lambda s: min(abs(t - s.src_start), abs(t - s.src_end)))
        return s.out_start if t < s.src_start else s.out_start + s.length - 0.05

    def _set_wave(self, bands):
        """La onda que se ve (versión u original) con su rejilla de compases."""
        if self._grid_edit and self._orig_on and self.track is not None:
            # Editar rejilla: la onda fina (si ya está) y sin líneas: las pinta la
            # interfaz encima, para moverlas al arrastrar
            fine = self._fine.get(self._cur_path())
            waveitem.set_wave(bands if fine is None else fine,
                              PEAK_RATE if fine is None else FINE_RATE, None)
            self.wave_version += 1
            return
        bars = None
        if isinstance(self.result, MX.MashResult) and not self._orig_on:
            bars = np.asarray(self.result.bar_times[:-1], float)
        elif self.track is not None:
            bt = self.track.analysis.bar_times
            bars = bar_grid(bt, None if self._orig_on or self.result is None else self.result.sections)
        waveitem.set_wave(bands, PEAK_RATE, bars)
        self.wave_version += 1

    @Property(float, notify=resultChanged)
    def barLen(self):
        """Duración de un compás en lo que se ve (para el zoom de la onda)."""
        if self._orig_on and self.track is not None:
            return self.track.analysis.grid.bar
        return self.result.bar_len if self.result else 2.0

    def _load_audio(self, bands, env, wav: str, pos: float):
        was = self.playing
        self._set_wave(bands)
        self.env = env
        # mientras se cambia el audio, la posición es ya la nueva (si no, el cursor y la
        # vista con zoom saltan un momento al principio)
        self._pending_pos = int(max(pos, 0) * 1000)
        self.player.stop()
        self.player.setSource(QUrl())
        self.player.setSource(QUrl.fromLocalFile(wav))
        self._set_pos(int(max(pos, 0) * 1000))
        if was:
            self.player.play()

    _READY = (QMediaPlayer.LoadedMedia, QMediaPlayer.BufferedMedia, QMediaPlayer.BufferingMedia)

    def _set_pos(self, ms: int):
        if self.player.mediaStatus() in self._READY:
            self._pending_pos = None
            self.player.setPosition(ms)
        else:
            self._pending_pos = ms
        self.positionChanged.emit()

    def _media_status(self, st):
        if self._pending_pos is not None and st in self._READY:
            ms, self._pending_pos = self._pending_pos, None
            self.player.setPosition(ms)
            self.positionChanged.emit()

    @Slot(bool)
    def setOriginal(self, on: bool):
        """Escuchar la canción original en el mismo punto, para comparar (A/B)."""
        if not on:
            self._orig_want = None
            self._end_grid_edit()            # (O o «Versión»: se acaba de editar la rejilla)
        if on == self._orig_on or not self.result or self.track is None or self._ver is None:
            return
        pos = self._pos_ms() / 1000
        if on:
            it = self._cur_item()
            if it.path not in self._orig:
                # la onda y el WAV del original, en un hilo (~150–250 ms): al llegar,
                # se pasa al original si se sigue queriendo
                self._orig_want = it.path
                if it.path not in self._orig_busy:
                    self._orig_busy.add(it.path)
                    w = ListenWorker(it.path, self.track.mix, self._wav_name("original"))
                    w.done.connect(self._orig_ready)
                    self.renderers.add(w)
                    w.finished.connect(self._reap)
                    w.start()
                return
            bands, env, wav = self._orig[it.path]
            self._orig_on = True
            self._ab_anchor = (pos, self._v2s(pos))
            self._load_audio(bands, env, wav, self._ab_anchor[1])
        else:
            self._orig_on = False
            self._load_audio(*self._ver, self._s2v(pos))
        self.resultChanged.emit()
        self.curChanged.emit()
        self.positionChanged.emit()

    def _orig_ready(self, path, ready):
        self._orig_busy.discard(path)
        if ready is None:
            return
        self._orig[path] = ready
        while len(self._orig) > 3:           # los WAV del original de las últimas 3
            old = next(iter(self._orig))
            if old == path or (self._orig_on and old == self._cur_path()):
                break
            self._drop_wav(self._orig.pop(old)[2])
        it = self._cur_item()
        if self._orig_want == path and it is not None and it.path == path:
            self._orig_want = None
            self.setOriginal(True)

    def _cur_path(self):
        it = self._cur_item()
        return it.path if it else None

    @Slot()
    def toggleOriginal(self):
        self.setOriginal(not self._orig_on)

    def _pos_ms(self) -> int:
        return self._pending_pos if self._pending_pos is not None else self.player.position()

    @Property(float, notify=positionChanged)
    def position(self):
        return self._pos_ms() / 1000

    @Property(str, notify=timeChanged)
    def timeText(self):
        """El tiempo de abajo. Recortada (con Inicio o Fin), el de lo que se exporta:
        desde el Inicio («−0:04» antes de él) y sobre lo que dura recortada, como el chip
        de duración; la onda y las pistas siguen en tiempo de la versión entera."""
        pos = self._pos_ms() / 1000
        if not self._orig_on and self.trimmed:
            t0, t1 = self._trim_span()
            rel = pos - t0
            now = "−" + fmt(-rel + 0.999) if rel <= -1 else fmt(rel)
            return f"{now} / {fmt(t1 - t0)}"
        return f"{fmt(pos)} / {fmt(self.duration)}"

    @Property(bool, notify=playingChanged)
    def playing(self):
        return self.player.playbackState() == QMediaPlayer.PlayingState

    @Property(float, notify=levelChanged)
    def level(self):
        return self._level

    @Property(str, notify=resultChanged)
    def summary(self):
        s = self.sections
        if not s:
            return ""
        return "  ·  ".join(f"{x['label']} {x['bars']}" for x in s if x["kind"] != R.TAIL) + \
            "  compases"

    @Property("QVariantMap", notify=rhythmChanged)
    def rhythm(self):
        it = self._cur_item()
        if not it or not it.analysis or it.mash:
            return {}
        a = it.analysis
        opts = [{"key": "auto", "label": "VipLive"}]
        if a.rb_grid:
            opts.append({"key": "rekordbox", "label": "rekordbox"})
        if a.grid.source == "manual":
            opts.append({"key": "manual", "label": "A mano"})
        info = "Ajustada al golpe del bombo." + \
            (" Sigue el tempo real (cambia a lo largo de la canción)." if a.variable else "")
        if a.rb_grid:
            rb, g = a.rb_grid, a.auto_grid
            if abs(rb.bpm / g.bpm - 1) < 0.01:
                d = (rb.t0 - g.t0) / g.beat
                beats = round(d) % 4
                ms = abs(d - round(d)) * g.beat * 1000
                info = ("rekordbox coincide" if beats == 0 else
                        f"rekordbox pone el «1» {beats} pulso(s) más tarde") + f" (±{ms:.0f} ms)."
            else:
                info = f"rekordbox la analizó a {rb.bpm:.2f} BPM."
        if a.file_bpm:
            src = "el nombre del archivo" if a.file_bpm_source == "nombre" else "la etiqueta"
            fb = f"{a.file_bpm:g}"
            if a.bpm_fix == 2:
                info += f" Tempo doblado: {src} dice {fb} BPM."
            elif a.bpm_fix == 0.5:
                info += f" Tempo a la mitad: {src} dice {fb} BPM."
            elif A.octave_factor(a.auto_grid.bpm, a.file_bpm) is None:
                if A.octave_factor(a.auto_grid.bpm, a.file_bpm, fold=False):
                    info += (f" {src[0].upper()}{src[1:]} dice {fb} BPM (contado a "
                             f"{'doble' if a.file_bpm > a.auto_grid.bpm else 'medio'} "
                             f"tempo): se deja en {a.auto_grid.bpm:.0f}.")
                else:
                    info += f" Ojo: {src} dice {fb} BPM y aquí se miden {a.auto_grid.bpm:.0f}."
        return {"bpm": round(a.grid.bpm, 2), "source": a.grid.source, "options": opts,
                "info": info}

    @Property("QVariantMap", notify=outputChanged)
    def output(self):
        return {"dir": self.out_dir, "dirShort": self.out_dir.replace(str(Path.home()), "~"),
                "fmt": self.fmt_i, "formats": [f[1] for f in FORMATS],
                "lufs": self.lufs_i, "lufsOptions": [l[1] for l in LUFS],
                "bpmName": self.bpm_name, "keyName": self.key_name, "xml": self.xml,
                "extras": self.extras, "alsoExt": self.also_ext, "stems": self.stems}

    def _preset_label(self, name: str) -> str:
        if name in VARIANT_UI:
            return VARIANT_UI[name][0]
        if name == "Short Edit con salto":
            return "Corta con salto"
        return next((l for n, l, *_ in PRESET_UI if n == name), name)

    @Property("QVariantMap", notify=watchChanged)
    def watch(self):
        d = self.watch_dir
        return {"on": self.watch_on, "dir": d, "dirShort": d.replace(str(Path.home()), "~"),
                "name": Path(d).name if d else "", "style": self._preset_label(self.default_preset),
                "fmt": FORMATS[self.fmt_i][1], "outShort": self.out_dir.replace(str(Path.home()), "~"),
                "waiting": len(self.auto)}

    @Property(bool, notify=busyChanged)
    def busy(self):
        return bool(self.exporter and self.exporter.isRunning())

    @Property(str, notify=busyChanged)
    def busyText(self):
        """Lo que se ve junto a «Exportar» mientras se exporta: con varias, cuál va."""
        ex = self.exporter
        if not ex or not ex.isRunning():
            return ""
        if ex.isInterruptionRequested():
            return "Cancelando: termina la que se está guardando…"
        n = len(ex.jobs)
        stems = all(len(j) > 2 and j[2] == "stems" for j in ex.jobs)
        what = "Separando en stems" if stems else "Exportando"
        if n <= 1:
            return what + "…"
        return f"{what} {max(1, min(self.export_step, n))} de {n}…"

    @Property(int, notify=countChanged)
    def readyCount(self):
        return sum(1 for it in self.items if it.status in ("lista", "exportada"))

    # ------------------------------------------------------------------ añadir
    @Slot("QVariantList")
    def addUrls(self, urls):
        paths = []
        for u in urls:
            u = u.toLocalFile() if isinstance(u, QUrl) else str(u)
            if u.startswith("file://"):
                u = QUrl(u).toLocalFile()
            paths.append(u)
        self.add_paths(paths)

    def add_paths(self, paths: list[str], select: bool = True):
        found = []
        for p in paths:
            if os.path.isdir(p):
                for root, _, files in os.walk(p):
                    found += [os.path.join(root, f) for f in sorted(files)
                              if Path(f).suffix.lower() in AUDIO_EXT]
            elif Path(p).suffix.lower() in AUDIO_EXT:
                found.append(p)
        known = {it.path for it in self.items}
        new = [p for p in dict.fromkeys(found) if p not in known]
        if not new:
            return
        self.model.beginInsertRows(QModelIndex(), len(self.items), len(self.items) + len(new) - 1)
        for p in new:
            it = Item(p)
            it.title = AU.read_tags(p).title
            self.items.append(it)
        self.model.endInsertRows()
        if len(self.items) > len(new):
            self.model.changed(len(self.items) - len(new) - 1)   # ya tiene siguiente
        self.countChanged.emit()
        if self.idx < 0 and select:
            self.select(len(self.items) - len(new))
        self.pending += new
        self._next_analysis()
        self._touch()

    @Slot()
    def openFiles(self):
        files, _ = QFileDialog.getOpenFileNames(
            None, "Elige canciones", str(Path.home() / "Downloads"),
            "Audio (" + " ".join(f"*{e}" for e in sorted(AUDIO_EXT)) + ")")
        self.add_paths(files)

    def _uses(self, mash: Item, it: Item) -> bool:
        return bool(mash.mash) and any(x is it for x in mash.mash_items())

    def _row_of(self, it: Item) -> int:
        return next((i for i, x in enumerate(self.items) if x is it), -1)

    @Slot(int)
    def removeAt(self, i: int, tell: bool = True):
        """Quita una canción de la lista y, con ella, los mashups hechos con ella (sin
        sus dos canciones no se pueden montar ni volver a abrir en otra sesión)."""
        if not (0 <= i < len(self.items)):
            return
        it = self.items[i]
        deps = [x for x in self.items if self._uses(x, it)]
        self._remove_row(i)
        for x in deps:
            self._remove_row(self._row_of(x))
        if not tell:
            pass
        elif len(deps) == 1:
            self.toast.emit(f"También se ha quitado el mashup {self.item_name(deps[0])}")
        elif deps:
            self.toast.emit(f"También se han quitado {len(deps)} mashups hechos con ella")

    def _remove_row(self, i: int):
        if not (0 <= i < len(self.items)):
            return
        # también la que se está preparando: su análisis acaba sin nadie que lo espere
        p = self.items[i].path
        if self._mix["state"] != "idle" and p in (self._mix.get("pathA"), self._mix.get("pathB")):
            self.stopMix()
        self.model.beginRemoveRows(QModelIndex(), i, i)
        self.items.pop(i)
        self.model.endRemoveRows()
        if i > 0:
            self.model.changed(i - 1)
        if p in self.pending:
            self.pending.remove(p)
        if p in self.auto:
            self.auto.discard(p)
            self.watchChanged.emit()
        self.countChanged.emit()
        if self._mix["state"] != "idle":
            self.mixChanged.emit()            # su fila puede haberse movido
        if i == self.idx:
            self.idx = -1
            self._unload()
            if self.items:
                self.select(min(i, len(self.items) - 1))
            else:
                self.curChanged.emit()
                self.resultChanged.emit()
        elif i < self.idx:
            self.idx -= 1
            self.curChanged.emit()
        self._touch()

    # ------------------------------------------------------------------ mashups
    # La voz de una canción de la lista sobre la base de otra (mashup.py). Sale como un
    # elemento más de la lista: se escucha, se ve y se exporta como las demás versiones.
    def _next_song_row(self, row: int) -> int | None:
        """La fila de la canción siguiente a `row` para «Escuchar la mezcla»: se salta
        los mashups (cada uno sale justo debajo de la canción de su voz)."""
        for j in range(row + 1, len(self.items)):
            if not self.items[j].mash:
                return j
        return None

    def _ready_song(self, i: int) -> Item | None:
        if 0 <= i < len(self.items):
            it = self.items[i]
            if not it.mash and it.status in READY and it.analysis:
                return it
        return None

    @Slot(int, result="QVariantList")
    def mashCandidates(self, row: int):
        """Canciones con las que hacer un mashup con la de la fila `row` (su voz)."""
        if self._ready_song(row) is None:
            return []
        out = []
        for i, it in enumerate(self.items):
            if i != row and self._ready_song(i) is not None:
                a = it.analysis
                info = f"{a.grid.bpm:.0f} BPM" + (f" · {a.camelot}" if a.camelot else "")
                out.append({"row": i, "title": f"{self.item_name(it)}  ·  {info}"})
        return out

    def _insert_mash(self, ia: Item, ib: Item, params, at: int, ic: Item | None = None) -> Item:
        xs = [ia, ib] + ([ic] if ic is not None else [])
        it = Item(mash_path(xs, getattr(params, "kind", "mashup")))
        it.mash = {"a": ia, "b": ib, "params": params}
        if ic is not None:
            it.mash["c"] = ic
        it.analysis = xs[-1].analysis
        it.status = "lista" if all(x.status in READY and x.analysis for x in xs) \
            else "pendiente"
        at = int(np.clip(at, 0, len(self.items)))
        self.model.beginInsertRows(QModelIndex(), at, at)
        self.items.insert(at, it)
        self.model.endInsertRows()
        if at > 0:
            self.model.changed(at - 1)
        if self.idx >= at:
            self.idx += 1
        self.countChanged.emit()
        if self._mix["state"] != "idle":
            self.mixChanged.emit()
        return it

    @Slot(int, int)
    def makeMashup(self, voice: int, base: int):
        """Mashup con la voz de la fila `voice` sobre la base de la fila `base`. Aparece
        justo debajo de la canción de la voz y se abre."""
        self._make_pair(voice, base, "mashup")

    @Slot(int, int)
    def makeTransition(self, a: int, b: int):
        """Transición de la fila `a` a la fila `b` (para cambiar de tempo en la sesión):
        sale justo debajo de A y se abre."""
        self._make_pair(a, b, "transition")

    def _make_pair(self, voice: int, base: int, kind: str):
        ia, ib = self._ready_song(voice), self._ready_song(base)
        if ia is None or ib is None or ia is ib:
            self.toast.emit("Espera a que estén listas las dos canciones")
            return
        path = mash_path([ia, ib], kind)
        r = self._row(path)
        if r < 0:
            p = MX.MashParams(lufs=LUFS[self.lufs_i][0], kind=kind)
            self._insert_mash(ia, ib, p, voice + 1)
            r = self._row(path)
            self._touch()
        self.select(r)

    @Slot(int, result="QVariantList")
    def thirdCandidates(self, row: int):
        """Canciones con las que hacer de tres el mashup de la fila `row` (la tercera, C)."""
        if not (0 <= row < len(self.items)):
            return []
        it = self.items[row]
        if not it.mash or it.mash.get("c") is not None or it.mash["params"].kind == "transition":
            return []
        out = []
        for i, x in enumerate(self.items):
            if self._ready_song(i) is not None and all(x is not y for y in it.mash_items()):
                a = x.analysis
                info = f"{a.grid.bpm:.0f} BPM" + (f" · {a.camelot}" if a.camelot else "")
                out.append({"row": i, "title": f"{self.item_name(x)}  ·  {info}"})
        return out

    @Slot(int, int)
    def addThirdSong(self, row: int, song: int):
        """Añade una tercera canción (C) al mashup de la fila `row`: A → B → C en fila,
        cada paso como «Primero A, luego B» (puentes de 6 compases). Se deshace con ⌘Z."""
        if not (0 <= row < len(self.items)):
            return
        it, ic = self.items[row], self._ready_song(song)
        if not it.mash or ic is None or any(ic is y for y in it.mash_items()) or \
                it.mash.get("c") is not None or it.mash["params"].kind == "transition":
            return
        if row != self.idx:
            self.select(row)
        p = it.mash["params"]
        p3 = replace(p, structure="seq", ending="b", shift=None, trim_start=None, trim_end=None,
                     bridge_bars=M3.BRIDGE3_BARS if p.bridge_bars == MX.BRIDGE_BARS else p.bridge_bars,
                     max_len=M3.MAX_LEN3 if p.max_len == MX.MAX_LEN else p.max_len)
        self._snapshot_mash(it)
        if not self._set_mash(it, (it.mash["a"], it.mash["b"], p3, "",
                                   "lista" if it.status in READY else it.status, ic)):
            it.undo.pop()
            self.toast.emit("Ese mashup de tres ya está en la lista")

    @Slot()
    def removeThirdSong(self):
        """Vuelve a dos canciones (quita C)."""
        it = self._cur_item()
        if not it or not it.mash or it.mash.get("c") is None or self.busy:
            return
        p = it.mash["params"]
        p2 = replace(p, trim_start=None, trim_end=None, b_bars=0, bridge2_bars=-1,
                     structure="over" if p.structure == MB.STRUCTURE else p.structure,
                     base_song=-1, v1_bars=0, v2_bars=0, back_bars=0, shift2=None,
                     drop1_bars=0, shift=None if p.structure == MB.STRUCTURE else p.shift,
                     bridge_bars=MX.BRIDGE_BARS if p.bridge_bars == M3.BRIDGE3_BARS else p.bridge_bars,
                     max_len=MX.MAX_LEN if p.max_len == M3.MAX_LEN3 else p.max_len)
        self._snapshot_mash(it)
        if not self._set_mash(it, (it.mash["a"], it.mash["b"], p2, "",
                                   "lista" if it.status in READY else it.status, None)):
            it.undo.pop()
            self.toast.emit("Ese mashup ya está en la lista")

    @Slot(str)
    def setMashKind(self, kind: str):
        """«Mashup» o «Transición» con las mismas dos canciones (si ya está la otra en la
        lista, se va a esa)."""
        it = self._cur_item()
        if not it or not it.mash or kind not in ("mashup", "transition") or \
                it.mash["params"].kind == kind or it.mash.get("c") is not None or self.busy:
            return
        other = self._row(mash_path(it.mash_items(), kind))
        if other >= 0:
            self.select(other)
            return
        self._snapshot_mash(it)
        p = replace(it.mash["params"], kind=kind, trim_start=None, trim_end=None, a_bars=0,
                    b_bars=0)
        self._set_mash(it, (it.mash["a"], it.mash["b"], p, "",
                            "lista" if it.status in READY else it.status, None))

    @Slot()
    def swapMashup(self):
        """La voz pasa a ser la base y al revés (en una transición, B primero)."""
        it = self._cur_item()
        if not it or not it.mash or self.busy or it.mash.get("c") is not None:
            return
        ia, ib = it.mash["a"], it.mash["b"]
        other = self._row(mash_path([ib, ia], it.mash["params"].kind))
        if other >= 0:                 # ya estaba hecho al revés: se va a ese
            self.select(other)
            return
        self._snapshot_mash(it)
        # (el Inicio y el Fin eran de la otra versión: se quitan)
        self._set_mash(it, (ib, ia, replace(it.mash["params"], shift=None, trim_start=None,
                                            trim_end=None), "",
                            "lista" if it.status in READY else it.status, None))

    # ⌘Z en un mashup: cada estado es (voz, base, ajustes, exportado, estado, tercera)
    def _mash_state(self, it: Item) -> tuple:
        return (it.mash["a"], it.mash["b"], it.mash["params"], it.out_file, it.status,
                it.mash.get("c"))

    def _snapshot_mash(self, it: Item):
        it.undo.append(self._mash_state(it))
        del it.undo[:-60]
        it.redo.clear()

    def _set_mash(self, it: Item, state: tuple) -> bool:
        ia, ib, params, out_file, status, *rest = state
        ic = rest[0] if rest else None
        xs = [ia, ib] + ([ic] if ic is not None else [])
        path = mash_path(xs, getattr(params, "kind", "mashup"))
        if path != it.path and (self._row(path) >= 0 or self.busy):
            return False      # ese mashup ya está en la lista, o se exporta con estas dos
        only_trim = path == it.path and R.untrimmed(params) == R.untrimmed(it.mash["params"])
        it.mash["a"], it.mash["b"], it.mash["params"] = ia, ib, params
        if ic is not None:
            it.mash["c"] = ic
        else:
            it.mash.pop("c", None)
        if only_trim:                        # solo el Inicio o el Fin: no se vuelve a montar
            it.out_file, it.status = out_file, status
            self.model.changed(self.idx)
            self._touch()
            self.curChanged.emit()
            self.trimChanged.emit()
            return True
        it.path, it.analysis = path, xs[-1].analysis
        it.out_file, it.status = out_file, status
        self.model.changed(self.idx)
        self._touch()
        self.curChanged.emit()
        self.render_timer.start()
        return True

    @Slot(str, "QVariant")
    def setMashParam(self, key: str, value):
        it = self._cur_item()
        if not it or not it.mash:
            return
        if key in ("intro_bars", "a_bars", "outro_bars", "bridge_bars", "drop_bars", "b_bars",
                   "bridge2_bars", "base_song", "v1_bars", "v2_bars", "back_bars", "drop1_bars"):
            value = int(value)
        elif key in ("shift", "shift2"):
            value = None if value is None else int(value)
        elif key == "vocal_db":
            value = float(value)
        if getattr(it.mash["params"], key, None) == value:
            return
        ch = {key: value}
        if key == "structure" and value == "seq":
            ch["ending"] = "b"          # «primero A, luego B» acaba siempre con B
        if key in ("structure", "base_song") and len(it.mash_items()) == 3:
            # tres canciones: otra forma (u otra base) es otra versión: el Inicio y el
            # Fin, las voces arrastradas y sus tonos eran de la de antes
            ch.update(trim_start=None, trim_end=None, v1_bars=0, v2_bars=0, back_bars=0)
            if key == "base_song" or value == MB.STRUCTURE:
                ch.update(shift=None, shift2=None)
        self._snapshot_mash(it)
        it.mash["params"] = replace(it.mash["params"], **ch)
        self._touch()
        self.curChanged.emit()
        self.model.changed(self.idx)
        self.render_timer.start()

    def _check_mashups(self):
        """Mashups que esperaban a sus canciones (al abrir la sesión): ya se pueden montar."""
        for r, it in enumerate(self.items):
            if it.mash and it.status == "pendiente" and all(
                    x.status in READY and x.analysis for x in it.mash_items()):
                it.analysis = it.mash_items()[-1].analysis
                it.status = "exportada" if it.was_exported else "lista"
                self.model.changed(r)
                self.countChanged.emit()
                if r == self.idx:
                    self._open(it)

    @Slot(int)
    def revealSong(self, i: int):
        if 0 <= i < len(self.items):
            subprocess.run(["open", "-R", self.cover_path(self.items[i])])

    @Slot(int)
    def revealExported(self, i: int):
        if 0 <= i < len(self.items) and os.path.exists(self.items[i].out_file):
            subprocess.run(["open", "-R", self.items[i].out_file])

    @Slot(int)
    def step(self, d: int):
        """Canción anterior / siguiente (flechas)."""
        if self.items:
            self.select(max(0, min(len(self.items) - 1, self.idx + d)))

    @Slot(int)
    def presetAt(self, i: int):
        """Teclas 1–6: estilos de live mashup en el orden de las tarjetas."""
        live = [n for n, *_ in PRESET_UI if R.PRESETS[n].get("kind", "live") == "live"]
        if self._cur_item() and self._cur_item().mash:
            return
        if 0 <= i < len(live):
            self.setPreset(live[i])

    @Slot()
    def cycleVariant(self):
        """Tecla D: la variante siguiente del estilo (Clásico corto → normal → largo, Hype
        Intro → de 4 compases → con final a capela, Corta seguida ↔ con salto)."""
        it = self._cur_item()
        if not it or it.mash:
            return
        name = it.preset or self.default_preset
        vs = CYCLE.get(name)
        if not vs:
            self.toast.emit("Este estilo no tiene variantes")
            return
        nxt = vs[(vs.index(name) + 1) % len(vs)]
        self.setVariant(nxt)
        self.toast.emit(self._preset_label(nxt))

    @Slot(str)
    def setVariant(self, name: str):
        """Otra variante del mismo estilo. Sin tocar nada, como elegir el estilo. Si los
        ajustes están personalizados, se quedan: solo cambia lo que distingue a las
        variantes entre sí (cuánto tema queda; la intro y el final de la Hype Intro)."""
        it = self._cur_item()
        if name not in R.PRESETS or not it or it.mash:
            return
        if not it.custom or it.params is None or not self.track:
            self.setPreset(name)
            return
        fam = CYCLE.get(name, [name])
        full = lambda n: {**asdict(R.LiveParams()), **R.PRESETS[n]}
        mine = full(name)
        keys = {k for o in fam for k, v in full(o).items() if v != mine[k]}
        ch = {k: mine[k] for k in keys if getattr(it.params, k) != mine[k]}
        if "body_len" in ch:
            ch.update(body_cut=True, body_end=None)     # el corte arrastrado ya no vale
        if "short_style" in ch:
            ch["body_end"] = None
        self._snapshot(it)
        self.default_preset = name
        if R.PRESETS[name].get("kind", "live") == "live":
            self.last_live = name
        else:
            self.last_kind_preset[R.PRESETS[name]["kind"]] = name
        self.watchChanged.emit()
        it.preset = name
        if ch:
            it.params = replace(it.params, **ch)
        self._touch()
        self.curChanged.emit()
        self.paramsChanged.emit()
        if ch:
            self.render_timer.start()

    @Slot(int)
    def pickVariant(self, i: int):
        """El selector de variantes junto al de tipo (Clásico: corto, normal o largo; Hype
        Intro: normal, intro de 4 o final a capela)."""
        it = self._cur_item()
        if not it or it.mash:
            return
        base = R.base_preset(it.preset or self.default_preset)
        vs = R.VARIANTS.get(base, [])
        if not 0 <= i < len(vs):
            return
        if base == R.CLASICO:
            self.setBodyLen(list(R.BODY_LEN)[i])
        else:
            self.setVariant(vs[i])

    @Slot(str)
    def setBodyLen(self, key: str):
        """«Cortar el tema»: "" (no, el tema entero) o cuánto tema queda (BODY_LEN). En el
        Clásico es elegir su variante; en los demás live, un ajuste más."""
        it = self._cur_item()
        if not it or not it.params or it.mash:
            return
        if not key:
            self.setParams({"body_cut": False, "body_end": None})
            return
        if key not in R.BODY_LEN:
            return
        name = it.preset or self.default_preset
        if R.base_preset(name) == R.CLASICO:
            v = {"short": R.CLASICO_SHORT, "long": R.CLASICO_LONG}.get(key, R.CLASICO)
            if v != name:
                self.setVariant(v)               # (vuelve a cortar si estaba apagado)
            elif not it.params.body_cut or it.params.body_end is not None:
                # la misma variante, con el corte apagado o arrastrado: que lo busque solo
                self.setParams({"body_cut": True, "body_end": None})
            return
        self.setParams({"body_cut": True, "body_len": key, "body_end": None})

    @Slot()
    def toggleKind(self):
        """Tecla X: Live Mashup → Extended → Corta → Live Mashup…"""
        it = self._cur_item()
        if it and it.mash:
            return
        cur = R.PRESETS.get((it.preset if it else None) or self.default_preset, {}).get("kind", "live")
        self.setKind(KINDS[(KINDS.index(cur) + 1) % len(KINDS)] if cur in KINDS else "live")

    def _remove_where(self, cond):
        if self.exporter is not None and self.exporter.isRunning():
            self.toast.emit("Espera a que termine de exportar")
            return
        for it in [x for x in self.items if cond(x)]:
            if self._row_of(it) >= 0:          # (un mashup ya se fue con su canción)
                self.removeAt(self._row_of(it), tell=False)

    @Slot()
    def removeExported(self):
        # las canciones de un mashup que aún no se ha exportado se quedan
        keep = [x for x in self.items if x.mash and x.status != "exportada"]
        self._remove_where(lambda it: it.status == "exportada" and
                           not any(self._uses(m, it) for m in keep))

    @Slot()
    def clearList(self):
        self._remove_where(lambda it: True)

    def _row(self, path: str) -> int:
        return next((i for i, it in enumerate(self.items) if it.path == path), -1)

    def _next_analysis(self):
        if self.analyzer and self.analyzer.isRunning():
            return
        # de una en una: las que esperan siguen «En cola» (y se pueden quitar de la lista)
        self.pending = [p for p in self.pending if self._row(p) >= 0]
        if not self.pending:
            return
        p = self.pending.pop(0)
        r = self._row(p)
        self.items[r].status = "analizando"
        self.model.changed(r)
        if r == self.idx:
            self.curChanged.emit()
        self.analyzer = AnalyzeWorker([p], MODEL)
        # el aviso de «descargando los modelos» una sola vez, no una por canción
        self.analyzer.warned = self._models_warned
        self.analyzer.progress.connect(self._an_progress)
        self.analyzer.done.connect(self._an_done)
        self.analyzer.failed.connect(self._an_failed)
        self.analyzer.notice.connect(self._an_notice)
        self.analyzer.finished.connect(self._next_analysis)
        self.analyzer.start()

    def _an_notice(self, msg):
        self._models_warned = True
        self.toast.emit(msg)

    def _an_progress(self, path, msg, frac):
        r = self._row(path)
        if r < 0:
            return
        it = self.items[r]
        it.message, it.progress = msg, frac
        self.model.changed(r)
        if r == self.idx:
            self.curChanged.emit()

    def _an_done(self, path, payload):
        a, tags, mix, stems = payload
        r = self._row(path)
        if r < 0:
            return
        it = self.items[r]
        it.analysis, it.title, it.artist, it.status = a, tags.title, tags.artist, "lista"
        if it.was_exported:
            it.status = "exportada"
        it.progress = 1.0
        if mix is not None:          # ya preparada: el audio se lee al abrirla
            self.cache.put(R.Track(path, mix, stems, a, tags.title, tags.artist))
        self.model.changed(r)
        self.countChanged.emit()
        if r == self.idx:
            self._open(it)
        if path in self.auto:
            self._auto_export(it)
        self._check_mashups()

    @Slot()
    def retryCurrent(self):
        """Vuelve a poner en cola la canción que falló (p. ej. sin internet)."""
        it = self._cur_item()
        if not it or it.status != "error":
            return
        it.status, it.message, it.progress = "pendiente", "", 0.0
        self.model.changed(self.idx)
        self.curChanged.emit()
        self.pending.append(it.path)
        self._next_analysis()

    def _an_failed(self, path, msg):
        r = self._row(path)
        if r < 0:
            return
        it = self.items[r]
        it.status, it.message = "error", msg
        if path in self.auto:
            self.auto.discard(path)
            self.watchChanged.emit()
        self.model.changed(r)
        if r == self.idx:
            self.curChanged.emit()

    # ------------------------------------------------------------------ canción abierta
    def _unload(self):
        """Cierra la canción abierta. Los montajes que aún estén en marcha se descartan:
        si no, la versión de la canción anterior acabaría en la que se abre (si esta aún
        no está lista) y sonaría con el espacio."""
        self.player.stop()
        self.player.setSource(QUrl())
        self.gen += 1
        self.render_timer.stop()
        self.track, self.result, self.env = None, None, None
        self._end_grid_edit(render=False)
        self._orig_on, self._ver, self._ab_anchor = False, None, None
        self._orig_want = None
        self._result_params = None
        self.render_error = ""

    @Slot(int)
    def select(self, i: int):
        if not (0 <= i < len(self.items)) or i == self.idx:
            return
        self._unload()
        self.idx = i
        it = self.items[i]
        self.curChanged.emit()
        self.resultChanged.emit()
        if it.status in ("lista", "exportada"):
            self._open(it)

    def _open(self, it: Item):
        if it.mash:
            self.curChanged.emit()
            self.paramsChanged.emit()
            self.rhythmChanged.emit()
            self._start_render()
            return
        self.track = self.cache.cached(it)
        if self.track is None:
            if not os.path.exists(it.path):       # se dice ya, sin esperar al hilo
                self._load_failed(it.path, failure_text(FileNotFoundError(), it.path))
            else:
                self._load(it)      # leer audio y pistas del disco, fuera del hilo principal
            return
        if it.params is None:
            it.params = resolve_params(it, self.track, self.default_preset, LUFS[self.lufs_i][0])
            it.preset = it.preset or self.default_preset
            it.saved, it.overrides = None, None
        self.curChanged.emit()
        self.paramsChanged.emit()
        self.rhythmChanged.emit()
        self._start_render()

    def _load(self, it: Item):
        if it.path in self._loading:
            return
        self._loading.add(it.path)
        w = LoadWorker(it, self.cache, MODEL)
        w.done.connect(self._loaded)
        w.failed.connect(self._load_failed)
        self.renderers.add(w)
        w.finished.connect(self._reap)
        w.start()

    def _loaded(self, path, _track):
        self._loading.discard(path)
        it = self._cur_item()
        if it is not None and it.path == path and self.track is None and it.status in READY:
            self._open(it)

    def _load_failed(self, path, msg):
        self._loading.discard(path)
        r = self._row(path)
        if r < 0:
            return
        it = self.items[r]
        it.status, it.message = "error", msg
        self.model.changed(r)
        self.countChanged.emit()          # ya no cuenta para «Exportar todas»
        if r == self.idx:
            self.curChanged.emit()

    @Slot(str)
    def setKind(self, kind: str):
        """Live Mashup, Extended o Corta: al volver a live se recupera el último estilo live."""
        if kind in KIND_PRESET:
            # (la Corta recuerda si era la seguida o la de salto)
            self.setPreset(self.last_kind_preset.get(kind, KIND_PRESET[kind]))
        else:
            self.setPreset(self.last_live)

    @Slot(str)
    def setPreset(self, name: str):
        it = self._cur_item()
        if it and it.mash:
            return
        self.default_preset = name
        if R.PRESETS.get(name, {}).get("kind", "live") == "live":
            self.last_live = name
        else:
            self.last_kind_preset[R.PRESETS[name]["kind"]] = name
        self.watchChanged.emit()          # el estilo con el que se hacen las que lleguen
        if not it or not self.track:
            self.curChanged.emit()
            return
        self._snapshot(it)
        it.preset, it.custom = name, False
        keep = it.params
        it.params = R.default_params(self.track, name)
        it.params.lufs = LUFS[self.lufs_i][0]
        if keep:                       # el tempo y el tono no son del estilo: se quedan
            it.params.target_bpm, it.params.semitones = keep.target_bpm, keep.semitones
        if keep and it.analysis and it.analysis.grid.source == "manual":
            it.params.start_bar, it.params.end_bar = keep.start_bar, keep.end_bar
        self._touch()
        self.curChanged.emit()
        self.paramsChanged.emit()
        self.render_timer.start()

    # ------------------------------------------------------------------ deshacer
    def _snapshot(self, it: Item, key: str | None = None):
        """Guarda el estado antes de un cambio. Los cambios seguidos del mismo ajuste
        (arrastrar un deslizador) cuentan como uno solo."""
        now = time.monotonic()
        if key and self._last_change == (it.path, key) and now - self._last_time < 1.5:
            self._last_time = now
            return
        self._last_change, self._last_time = (it.path, key), now
        it.undo.append((it.params, it.preset, it.custom, it.analysis))
        del it.undo[:-60]
        it.redo.clear()

    def _restore(self, it: Item, state):
        params, preset, custom, analysis = state
        only_trim = analysis is it.analysis and it.params is not None and params is not None \
            and R.untrimmed(params) == R.untrimmed(it.params)
        it.params, it.preset, it.custom = params, preset, custom
        if only_trim:                        # ⌘Z del Inicio o el Fin: no se vuelve a montar
            self._last_change = None
            self._touch()
            self.curChanged.emit()
            self.paramsChanged.emit()
            self.trimChanged.emit()
            return
        if analysis is not it.analysis:
            it.analysis = analysis
            if self.track:
                self.track.analysis = analysis
            A.save_grid(it.path, MODEL, analysis)
            self.rhythmChanged.emit()
        self.model.changed(self.idx)        # el tempo y el tono salen en la lista
        self._last_change = None
        self._touch()
        self.curChanged.emit()
        self.paramsChanged.emit()
        self._rerender()

    @Slot()
    def undo(self):
        it = self._cur_item()
        if it and it.mash and it.undo:
            now = self._mash_state(it)
            if self._set_mash(it, it.undo[-1]):
                it.undo.pop()
                it.redo.append(now)
                self.toast.emit("Deshecho")
            return
        if it and it.undo and self.track:
            it.redo.append((it.params, it.preset, it.custom, it.analysis))
            self._restore(it, it.undo.pop())
            self.toast.emit("Deshecho")

    @Slot()
    def redo(self):
        it = self._cur_item()
        if it and it.mash and it.redo:
            now = self._mash_state(it)
            if self._set_mash(it, it.redo[-1]):
                it.redo.pop()
                it.undo.append(now)
                self.toast.emit("Rehecho")
            return
        if it and it.redo and self.track:
            it.undo.append((it.params, it.preset, it.custom, it.analysis))
            self._restore(it, it.redo.pop())
            self.toast.emit("Rehecho")

    # Lo que es de cada canción (dónde canta, dónde entra la batería, su tono) no se copia.
    # El tempo sí: «todas a 100» (las que estén lejos de 100 se quedan como están).
    SONG_SPECIFIC = ("start_bar", "end_bar", "acapella_bars", "body_end", "lufs", "semitones",
                     "repeat_bars", "repeat_at", *TRIM_KEYS)

    @Slot()
    def applyToAll(self):
        """El estilo y los ajustes de esta canción pasan a todas las demás."""
        cur = self._cur_item()
        if not cur or not cur.params:
            return
        extra = {k: v for k, v in asdict(cur.params).items() if k not in self.SONG_SPECIFIC}
        n = 0
        for it in self.items:
            if it is cur or it.status == "error" or it.mash:
                continue
            semis = tk_of(it)[1]
            trims = trim_of(it)               # su Inicio y Fin se quedan
            # (con otro estilo, lo de cada canción, como sus compases a capela, no vale:
            # se rehace con el estilo nuevo al abrirla y encima van los ajustes)
            same = (it.preset or self.default_preset) == (cur.preset or self.default_preset)
            it.preset, it.custom, it.saved = cur.preset, cur.custom, None
            if cur.custom and it.params is not None and same:
                it.params = replace(it.params, **extra)
            else:
                it.params = None
                it.overrides = dict(extra) if cur.custom else \
                    {"target_bpm": cur.params.target_bpm}
                if semis:
                    it.overrides["semitones"] = semis
                it.overrides.update(trims)
            n += 1
        self.model.changed_all()            # el tempo nuevo sale en la lista
        self._touch()
        self.toast.emit(f"Aplicado a {n} canción" if n == 1 else f"Aplicado a {n} canciones")

    @staticmethod
    def _cast(key: str, value):
        """Un ajuste como llega de la interfaz, al tipo de LiveParams."""
        if key == "start_bar":
            return int(value) - 1
        if key in ("body_end", "repeat_bars", "repeat_at"):
            return None if value is None or value == "" else int(value)
        if key in ("end_bar", "intro_bars", "acapella_bars", "outro_bars", "build_bars",
                   "drums_out", "choruses", "voice_alone"):
            return int(value)
        if key in ("vocal_space", "fx_level"):
            return float(value)
        if key in ("intro_filter", "bass_second_half", "outro_melody", "clean_vocals",
                   "impact", "gap", "balance", "intro_bass", "body_cut", "beat_stop",
                   "pool_levels", "hype_extend"):
            return bool(value)
        return value

    @staticmethod
    def _linked(p: R.LiveParams, ch: dict) -> dict:
        """Lo que cambia con un ajuste para que los demás sigan valiendo."""
        extra = {}
        if "choruses" in ch and p.body_end is not None:
            extra["body_end"] = None    # otros estribillos: el final arrastrado ya no vale
        if ("body_len" in ch or "body_cut" in ch) and "body_end" not in ch:
            extra["body_end"] = None    # otro corte: el arrastrado ya no vale
        cut = ch.get("body_cut", p.body_cut)
        if not cut and ch.get("outro_source", p.outro_source) == "next":
            extra["outro_source"] = "last"     # sin corte no hay «lo que sigue»
        return extra

    @Slot(str, "QVariant")
    def setParam(self, key: str, value):
        self._apply_params({key: value}, key)

    @Slot("QVariantMap")
    def setParams(self, values):
        """Varios ajustes de una vez (un solo ⌘Z): p. ej. el final de la Hype Intro."""
        self._apply_params(dict(values or {}))

    def _apply_params(self, values: dict, key: str | None = None):
        it = self._cur_item()
        if not it or not it.params or it.mash or not values:
            return
        known = R.LiveParams.__dataclass_fields__
        ch = {k: self._cast(k, v) for k, v in values.items() if k in known}
        if not ch:
            return
        ch.update(self._linked(it.params, ch))
        self._snapshot(it, key)
        it.params = replace(it.params, **ch)
        it.custom = True
        self._touch()
        self.paramsChanged.emit()
        self.curChanged.emit()
        self.render_timer.start()

    # ------------------------------------------------------------------ tempo y tono
    # No cuentan como «personalizar el estilo»: van aparte y se quedan al cambiar de estilo.
    def _set_tk(self, key: str, value):
        it = self._cur_item()
        if not it or not it.params or getattr(it.params, key) == value:
            return
        self._snapshot(it, key)
        it.params = replace(it.params, **{key: value})
        self._touch()
        self.model.changed(self.idx)
        self.paramsChanged.emit()
        self.curChanged.emit()
        self.render_timer.start()

    @Slot(float)
    def setTempo(self, bpm: float):
        """BPM de la versión (0 = el original). Se queda dentro de ±12 %."""
        it = self._cur_item()
        if not it or not it.params or not it.analysis:
            return
        orig = it.analysis.grid.bpm
        if not bpm or bpm <= 0 or abs(bpm - orig) < 0.005:
            self._set_tk("target_bpm", None)
            return
        lo, hi = orig * (1 - R.MAX_TEMPO), orig * (1 + R.MAX_TEMPO)
        self._set_tk("target_bpm", round(float(np.clip(bpm, lo, hi)), 2))

    @Slot(int)
    def nudgeTempo(self, d: int):
        """± 1 BPM, a números redondos (94,37 → 95 o 94)."""
        it = self._cur_item()
        if not it or not it.params or not it.analysis:
            return
        cur = R.version_bpm(it.analysis, it.params)
        new = np.floor(cur + 1e-6) + 1 if d > 0 else np.ceil(cur - 1e-6) - 1
        orig = it.analysis.grid.bpm
        if abs(new / orig - 1) > R.MAX_TEMPO + 1e-6:
            return
        self.setTempo(float(new))

    @Slot(int)
    def setSemitones(self, n: int):
        self._set_tk("semitones", int(np.clip(int(n), -R.MAX_SEMITONES, R.MAX_SEMITONES)))

    @Slot(str)
    def setTargetKey(self, cam: str):
        """Llevar la versión a una tonalidad de la rueda de Camelot."""
        it = self._cur_item()
        if not it or not it.params or not it.analysis or not it.analysis.camelot:
            return
        st = ST.semitones_between(it.analysis.camelot, cam)
        if st is not None:
            self.setSemitones(st)

    # ------------------------------------------------------------------ Inicio y Fin
    # Dónde empieza y acaba la versión que se exporta. Se marcan sobre la versión entera
    # (lo de fuera se ve apagado), en líneas de compás; se guardan en compases (el Inicio
    # desde el principio, el Fin desde el final: ver arrange.trim). Como el tempo y el
    # tono, no son del estilo: no lo marcan como tocado, ni se copian con «Aplicar a
    # todas»; al cambiar de estilo se quitan (la versión es otra).
    def _trim_params(self):
        it = self._cur_item()
        if not it:
            return None
        return it.mash["params"] if it.mash else it.params

    def _trim_span(self) -> tuple[float, float]:
        """(Inicio, Fin) en segundos de la versión entera que se ve."""
        r, p = self.result, self._trim_params()
        if r is None:
            return 0.0, 0.0
        dur = r.audio.shape[1] / AU.SR
        if p is None:
            return 0.0, dur
        return R.trim_span(r.bar_times, dur, p.trim_start, p.trim_end)

    @Property(bool, notify=trimChanged)
    def trimmed(self):
        p = self._trim_params()
        return bool(self.result is not None and p is not None and
                    R.trim_bars(self.result.bar_times, p.trim_start, p.trim_end) is not None)

    @Property(float, notify=trimChanged)
    def trimStart(self):
        """Inicio, en segundos de la versión entera (0 sin recorte)."""
        return self._trim_span()[0]

    @Property(float, notify=trimChanged)
    def trimEnd(self):
        """Fin, en segundos de la versión entera (su duración sin recorte)."""
        return self._trim_span()[1]

    @Property("QVariantList", notify=resultChanged)
    def trimBars(self):
        """Líneas de compás de la versión (donde pueden ir el Inicio y el Fin), con el
        final de la última parte."""
        return R.version_bars(self.result.bar_times) if self.result else []

    def _set_trim(self, start: int | None, end: int | None):
        it, p = self._cur_item(), self._trim_params()
        if p is None or (p.trim_start, p.trim_end) == (start, end):
            return
        if it.mash:
            self._snapshot_mash(it)
            it.mash["params"] = replace(p, trim_start=start, trim_end=end)
        else:
            self._snapshot(it)
            it.params = replace(p, trim_start=start, trim_end=end)
        self._touch()
        self.paramsChanged.emit()
        self.trimChanged.emit()
        self._arm_trim_stop()

    def _trim_bars_now(self) -> tuple[list[float], int, int, int | None] | None:
        """(compases, cuántos hay, Inicio, Fin) de la versión abierta."""
        p = self._trim_params()
        if self.result is None or p is None or self._orig_on:
            return None
        bt = R.version_bars(self.result.bar_times)
        n = len(bt) - 1
        if n < 1:
            return None
        tb = R.trim_bars(self.result.bar_times, p.trim_start, p.trim_end) or (0, None)
        return bt, n, tb[0], tb[1]

    @Slot(float)
    def setTrimStart(self, t: float):
        """El Inicio en la línea de compás más cercana a t (s de la versión entera)."""
        now = self._trim_bars_now()
        if now is None:
            return
        bt, n, i0, i1 = now
        i = int(np.argmin(np.abs(np.asarray(bt[:n]) - t)))
        if i1 is not None and i >= i1:
            i = i1 - 1                       # siempre antes del Fin
        self._set_trim(i or None, self._trim_params().trim_end if i1 is not None else None)

    @Slot(float)
    def setTrimEnd(self, t: float):
        """El Fin en la línea de compás más cercana a t (o al final de todo, con la cola
        del final)."""
        now = self._trim_bars_now()
        if now is None:
            return
        bt, n, i0, i1 = now
        dur = self.result.audio.shape[1] / AU.SR
        cands = list(bt[i0 + 1:n + 1])
        tail = dur - bt[n] > 0.05            # hay cola (eco, fundido…) tras el último compás
        if tail:
            cands.append(dur)
        k = int(np.argmin(np.abs(np.asarray(cands) - t)))
        if tail and k == len(cands) - 1 or not tail and i0 + 1 + k == n:
            end = None                       # hasta el final: sin Fin
        else:
            end = n - (i0 + 1 + k)
        self._set_trim(self._trim_params().trim_start if i0 else None, end)

    @Slot(str)
    def trimHere(self, which: str):
        """Inicio («start») o Fin («end») donde está el cursor (teclas I y F)."""
        if self.result is None or self._orig_on:
            return
        t = self._pos_ms() / 1000
        if which == "start":
            self.setTrimStart(t)
        else:
            self.setTrimEnd(t)

    @Slot()
    def clearTrim(self):
        if self._trim_params() is not None:
            self._set_trim(None, None)

    def _player_pos(self, ms: int):
        self.positionChanged.emit()
        prev, self._prev_ms = self._prev_ms, ms
        if not self.playing or not self.trimmed or self._orig_on:
            return
        t1 = int(self._trim_span()[1] * 1000)
        if prev < t1 <= ms:
            self._trim_stop()                # se ha pasado (el temporizador no llegó)
        elif ms < t1 and t1 - ms < 400 and not self.trim_timer.isActive():
            self.trim_timer.start(t1 - ms)

    def _arm_trim_stop(self):
        self.trim_timer.stop()
        self._prev_ms = self.player.position()

    def _trim_stop(self):
        """La escucha llega al Fin: se para ahí (lo de después no sale en la versión)."""
        if not self.playing or not self.trimmed or self._orig_on:
            return
        t1 = self._trim_span()[1]
        ms = self.player.position()
        if ms > t1 * 1000 + 400 or ms < t1 * 1000 - 450:
            return                           # se ha movido a otro sitio entretanto
        self.player.pause()
        self._set_pos(int(t1 * 1000))
        self._prev_ms = int(t1 * 1000)

    # ------------------------------------------------------------------ escucha
    def _start_render(self):
        if self._grid_edit:                  # editando la rejilla: se monta al acabar
            self._grid_dirty = True
            return
        it = self._cur_item()
        if self.render_error:
            self.render_error = ""
            self.curChanged.emit()
        # Un montaje cada vez por canción: si ya hay uno en marcha (p. ej. al pulsar
        # varias veces + BPM), el siguiente sale cuando acabe, con los ajustes de ese
        # momento, en vez de amontonar montajes que compiten por el procesador.
        if it is not None and self._busy is not None and self._busy[1] == it.path:
            self._again = True
            return
        self._again = False
        if it and it.mash:
            if it.status not in READY:
                return
            self.gen += 1
            self._gen_params = (self.gen, it.path, None, it.mash["params"])
            w = MashWorker(self.gen, it, self.cache, MODEL, self._wav_name("preview"))
            w.done.connect(self._rendered)
            w.failed.connect(self._render_failed)
            self.renderers.add(w)
            w.finished.connect(self._reap)
            w.start()
            self._busy = (self.gen, it.path)
            return
        if not self.track or not it or not it.params:
            return
        self.gen += 1
        # se monta entera: el Inicio y el Fin se ven sobre ella (y no hace falta volver
        # a montar al moverlos)
        full = R.untrimmed(it.params)
        self._gen_params = (self.gen, it.path, it.analysis, full)
        w = RenderWorker(self.gen, self.track, full, self._wav_name("preview"))
        w.done.connect(self._rendered)
        w.failed.connect(self._render_failed)
        self.renderers.add(w)
        w.finished.connect(self._reap)
        w.start()
        self._busy = (self.gen, it.path)

    def _reap(self):
        # sin lambda que capture el hilo: así Python puede liberarlo al acabar
        w = self.sender()
        self.renderers.discard(w)
        if isinstance(w, (RenderWorker, MashWorker)) and self._busy and self._busy[0] == w.gen:
            self._busy = None
            if self._again:                 # se cambió algo mientras montaba
                self._start_render()

    def _superseded(self, gen) -> bool:
        """El montaje en marcha ya no vale: se ha tocado algo y viene otro detrás."""
        return self._again and self._busy is not None and self._busy[0] == gen

    def _render_failed(self, gen, msg):
        if gen == self.gen and not self._superseded(gen):
            # sin esto, la ventana se quedaba para siempre en «Montando la versión…»
            self.render_error = msg
            self.curChanged.emit()
            self.toast.emit(f"No se pudo montar la versión: {msg}")

    def _wav_name(self, kind: str) -> str:
        """Un WAV temporal nuevo para cada montaje (lo escribe el hilo de trabajo)."""
        self.preview_n += 1
        return str(Path(self.tmp.name) / f"{kind}{self.preview_n}.wav")

    @staticmethod
    def _drop_wav(path: str | None):
        if path:
            try:
                os.remove(path)
            except OSError:
                pass

    def _rendered(self, gen, r: R.Result, ready):
        if gen != self.gen or self._superseded(gen) or self._grid_edit:
            # un montaje que ya no vale (o se está editando la rejilla sobre el original:
            # se vuelve a montar al acabar)
            self._grid_dirty = self._grid_dirty or self._grid_edit
            self._drop_wav(ready[2] if isinstance(ready, tuple) else None)
            return
        bands, env, wav = ready
        was = self.playing
        pos = self._pos_ms()
        opened = self.result is None
        if self._orig_on and self.result is not None:   # se estaba escuchando el original
            pos = int(1000 * self._s2v_with(r, pos / 1000, self._ab_hint(pos / 1000)))
            self._orig_on = False
        self.result = r
        if opened and pos == 0:              # recién abierta: se escucha desde el Inicio
            pos = int(self._trim_span()[0] * 1000)
        g = getattr(self, "_gen_params", None)
        self._result_params = g[1:] if g and g[0] == gen else None
        self._set_wave(bands)
        self.env = env
        self._pending_pos = min(pos, int(r.audio.shape[1] / AU.SR * 1000))
        self.player.stop()
        self.player.setSource(QUrl())
        old = self._last_wav
        self._ver = (bands, self.env, wav)
        self._last_wav = wav
        self.player.setSource(QUrl.fromLocalFile(wav))
        if old != wav:
            self._drop_wav(old)
        self._set_pos(min(pos, int(r.audio.shape[1] / AU.SR * 1000)))
        if was:
            self.player.play()
        self.resultChanged.emit()
        self.curChanged.emit()
        self.positionChanged.emit()

    def _tick_level(self):
        target = 0.0
        if self.mix_player.playbackState() == QMediaPlayer.PlayingState and self._mix_env is not None:
            env, pos = self._mix_env, self.mix_player.position()
        else:
            env, pos = (self.env, self.player.position()) if self.playing else (None, 0)
        if env is not None:
            i = int(pos / 50)
            if 0 <= i < len(env):
                target = float(min(env[i], 1.4))
        lv = self._level + (target - self._level) * (0.5 if target > self._level else 0.12)
        if abs(lv - self._level) > 1e-3:
            self._level = lv
            self.levelChanged.emit()

    @Slot()
    def togglePlay(self):
        if self._mix["state"] != "idle":
            self.toggleMix()
            return
        if not self.result:
            return
        if self.playing:
            self.player.pause()
        else:
            t0, t1 = self._trim_span()
            pos = self._pos_ms() / 1000
            if not self._orig_on and self.trimmed and (pos >= t1 - 0.05 or pos < 0.01):
                self._set_pos(int(t0 * 1000))   # en el Fin (o al principio): desde el Inicio
            self.player.play()

    @Slot(float)
    def seek(self, t: float):
        if not self.result:
            return
        self.stopMix()                       # se vuelve a la canción
        self._arm_trim_stop()
        self._set_pos(int(max(t, 0) * 1000))
        self._prev_ms = int(max(t, 0) * 1000)
        if not self.playing:
            self.player.play()

    @Slot(str)
    def jump(self, kind: str):
        if not self.result:
            return
        if isinstance(self.result, MX.MashResult):
            s = next((x for x in self.result.display_sections() if x["kind"] == kind), None)
            if s:
                self.seek(max(s["start"] - (4 if kind == MX.MASH else 6), 0))
            return
        s = next((s for s in self.result.sections if s.kind == kind), None)
        if s:
            self.seek(max(s.out_start - (4 if kind == R.ACAPELLA else 6), 0))

    @Slot(str)
    def preview(self, where: str):
        """Escuchar un efecto: «drop» (la preparación y la entrada del tema) o «end»."""
        it = self._cur_item()
        if it and it.mash and isinstance(self.result, MX.MashResult):
            ds = {x["kind"]: x for x in self.result.display_sections()}
            bar = self.result.bar_len
            if where == "voice" and MX.MASH in ds:
                self.seek(max(ds[MX.MASH]["start"] - 2 * bar, 0))
            elif where == "take" and MX.MASH_B in ds:
                self.seek(max(ds[MX.MASH_B]["start"] - 4 * bar, 0))
            return
        if not self.result or not it or not it.params:
            return
        self.setOriginal(False)          # los botones de escuchar son de la versión
        secs = self.result.sections
        bar = self.result.bar_len
        if where == "drop":
            full = next((s for s in secs if s.kind == R.FULL), None)
            if full:
                back = (max(it.params.build_bars, 1) if it.params.build != "none" else 0) + 2
                self.seek(max(full.out_start - back * bar, 0))
        elif where == "intro":
            self.seek(0)
        elif where == "cut":
            # versión corta: 4 compases antes del salto al último estribillo
            hook = next((s for s in secs if s.kind == R.LAST_HOOK), None)
            if hook:
                self.seek(max(hook.out_start - 4 * bar, 0))
        else:
            outs = [s for s in secs if s.kind in (R.OUTRO, R.BEAT_OUTRO)]
            if outs:
                # 3 compases antes de que acabe; en el extended, donde se va la voz
                t = outs[0].out_start - 2 * bar if outs[0].kind == R.BEAT_OUTRO else \
                    outs[-1].out_start + outs[-1].length - 3 * bar
                self.seek(max(t, 0))

    # ------------------------------------------------------------------ escuchar la mezcla
    # El final de una versión y la intro de la siguiente a la vez, cuadradas a compás y
    # frase, con el cambio de graves en la mitad (mixpreview). Suena en un reproductor
    # aparte: al cerrarla, la canción sigue donde estaba.
    @Property("QVariantMap", notify=mixChanged)
    def mix(self):
        d = dict(self._mix)
        if "pathA" in d:              # la fila de ahora (la lista puede haber cambiado)
            d["row"] = self._row(d["pathA"])
        d["playing"] = self.mix_player.playbackState() == QMediaPlayer.PlayingState
        return d

    @Property(float, notify=mixPositionChanged)
    def mixPosition(self):
        return self.mix_player.position() / 1000

    @staticmethod
    def mix_info(a: A.Analysis, b: A.Analysis, pa=None, pb=None) -> dict:
        """Lo que se enseña de una pareja: tempos, si casan los tonos y avisos (con el
        tempo y el tono de cada versión: pa, pb)."""
        ba, bb = R.version_bpm(a, pa), R.version_bpm(b, pb)
        ca, cb = R.version_key(a, pa)[1], R.version_key(b, pb)[1]
        tm = MP.tempo_match(ba, bb)
        d = {"bpm": f"{ba:.0f} → {bb:.0f} BPM", "tempoNote": MP.tempo_note(ba, bb),
             "tempoFar": tm.far, "keyLevel": MP.key_match(ca, cb)}
        d["key"] = MP.KEY_LABELS.get(d["keyLevel"], "")
        d["keyText"] = f"{ca} → {cb}" if d["key"] else ""
        st = tm.semitones
        mode, n = MP.far_plan(ba, bb)
        if mode == "ramp":
            tip = (f"Tempos lejanos: cada una a su tempo. Los últimos {n} compases de la 1.ª "
                   "aceleran o frenan hasta el de la 2.ª, con los graves bajados, y entra la 2.ª.")
        elif mode == "break":
            tip = ("Tempos muy lejanos: la 1.ª se queda 2 compases sin graves y la 2.ª entra "
                   "a su tempo en el «1».")
        elif tm.octave != 1:
            tip = "Una va al doble de tempo que la otra: se cuadran contando el doble."
        elif abs(tm.rate - 1) < 0.002:
            tip = "Mismo tempo: suena tal cual."
        else:
            num = lambda v: f"{v:.1f}".replace(".", ",")
            tip = (f"Para igualar el tempo, la 2.ª suena un {num(abs(tm.rate - 1) * 100)} % más "
                   f"{'rápida' if tm.rate > 1 else 'lenta'}")
            if ST.available():
                tip += ", sin cambiar de tono (como con Master Tempo)."
            else:
                tip += (f" y su tono {'sube' if st > 0 else 'baja'} {num(abs(st))} semitonos "
                        "(en rekordbox, con Master Tempo, no cambia)." if abs(st) >= 0.3 else ".")
        d["bpmTip"] = tip
        return d

    @Slot(int)
    def mixWithNext(self, row: int):
        """Escuchar cómo pasa la canción de la fila `row` (−1: la abierta) a la siguiente."""
        row = self.idx if row < 0 else row
        if not (0 <= row < len(self.items) - 1):
            if self.items:
                self.toast.emit("Es la última de la lista: no tiene siguiente")
            return
        a = self.items[row]
        nxt = self._next_song_row(row)
        if a.mash:
            self.toast.emit("Escuchar la mezcla es entre canciones, no con un mashup")
            return
        if nxt is None:
            self.toast.emit("Es la última canción de la lista: no tiene siguiente")
            return
        b = self.items[nxt]
        if not all(x.status in READY and x.analysis for x in (a, b)):
            self.toast.emit("Espera a que estén listas las dos canciones")
            return
        if self._mix["state"] != "idle" and self._row(self._mix.get("pathA", "")) == row and \
                self._mix.get("pathA") == a.path and self._mix.get("pathB") == b.path:
            self.toggleMix()
            return
        self.stopMix()
        if self.playing:
            self.player.pause()
        name = lambda it: X.clean_stem(it.title or Path(it.path).stem)
        self._mix = {"state": "loading", "row": row, "pathA": a.path, "pathB": b.path,
                     "from": name(a), "to": name(b),
                     "coverA": f"image://cover/{covers.cover_id(a.path)}",
                     "coverB": f"image://cover/{covers.cover_id(b.path)}",
                     **self.mix_info(a.analysis, b.analysis, tk_params(a), tk_params(b))}
        self.mixChanged.emit()
        known = {p: v for p, v in self._mix_renders.items() if p in (a.path, b.path)}
        cur = self._cur_item()
        if cur is not None and self.result is not None and self._result_params and \
                self._result_params[0] == cur.path and not self._orig_on:
            known[cur.path] = (self._result_params[1], self._result_params[2], self.result)
        self.mix_gen += 1
        w = MixWorker(self.mix_gen, [a, b], self.cache, MODEL, self.default_preset,
                      LUFS[self.lufs_i][0], known, self._wav_name("mezcla"))
        w.done.connect(self._mix_done)
        w.failed.connect(self._mix_failed)
        self.renderers.add(w)
        w.finished.connect(self._reap)
        self.mix_worker = w
        w.start()

    def _mix_done(self, gen, payload):
        mp, used, env, f = payload
        if gen != self.mix_gen or self._mix["state"] != "loading":
            self._drop_wav(f)
            return
        self._mix_renders = used
        self.mix_n += 1
        self.mix_player.setSource(QUrl())
        self._drop_wav(self._mix_wav)
        self._mix_wav = f
        self._mix_env = env
        dur = max(mp.duration, 1e-6)
        self._mix.update(state="ready", duration=dur, inFrac=mp.overlap_start / dur,
                         swapFrac=mp.swap / dur, outFrac=mp.overlap_end / dur, bars=mp.bars)
        self.mix_player.setSource(QUrl.fromLocalFile(str(f)))
        if self.playing:
            self.player.pause()
        self.mix_player.play()
        self.mixChanged.emit()

    def _mix_failed(self, gen, msg):
        if gen == self.mix_gen:
            self.stopMix()
            self.toast.emit(f"No se pudo preparar la mezcla: {msg}")

    def _mix_status(self, st):
        if st == QMediaPlayer.EndOfMedia:
            self.stopMix()                     # al acabar, todo como estaba

    @Slot()
    def stopMix(self):
        if self._mix["state"] == "idle":
            return
        self.mix_gen += 1                      # si se estaba preparando, se descarta
        self._mix = {"state": "idle"}
        self._mix_env = None
        self.mix_player.stop()
        self.mix_player.setSource(QUrl())
        self.mixChanged.emit()
        self.mixPositionChanged.emit()

    @Slot()
    def toggleMix(self):
        if self._mix["state"] != "ready":
            return
        if self.mix_player.playbackState() == QMediaPlayer.PlayingState:
            self.mix_player.pause()
        else:
            if self.playing:
                self.player.pause()
            self.mix_player.play()

    @Slot(float)
    def seekMix(self, frac: float):
        if self._mix["state"] != "ready":
            return
        self.mix_player.setPosition(int(np.clip(frac, 0, 1) * self._mix["duration"] * 1000))
        if self.mix_player.playbackState() != QMediaPlayer.PlayingState:
            self.mix_player.play()

    # ------------------------------------------------------------------ ritmo
    def _apply_analysis(self, a: A.Analysis, key: str | None = None):
        it = self._cur_item()
        if it is None or it.mash:
            return
        self._snapshot(it, key)
        it.analysis = a
        self.track.analysis = a
        A.save_grid(it.path, MODEL, a)
        p = R.default_params(self.track, None)
        it.params = replace(it.params, start_bar=p.start_bar, end_bar=p.end_bar)
        self.model.changed(self.idx)
        self.curChanged.emit()
        self.paramsChanged.emit()
        self.rhythmChanged.emit()
        self._rerender()

    def _rerender(self):
        """Volver a montar la versión (editando la rejilla, al acabar)."""
        if self._grid_edit:
            self._grid_dirty = True
        else:
            self.render_timer.start()

    @Slot(int)
    def nudge(self, d: int):
        if self.track:
            self._apply_analysis(self._cur_item().analysis.shift_downbeat(d))

    @Slot(float)
    def setBpm(self, v: float):
        it = self._cur_item()
        if self.track and v > 30 and abs(v - it.analysis.grid.bpm) > 1e-3:
            self._apply_analysis(it.analysis.set_bpm(v))

    @Slot(float)
    def scaleBpm(self, f: float):
        it = self._cur_item()
        if self.track:
            self.setBpm(it.analysis.grid.bpm * f)

    @Slot(str)
    def setGridSource(self, key: str):
        it = self._cur_item()
        if not self.track:
            return
        a = it.analysis
        g = {"auto": a.auto_grid, "rekordbox": a.rb_grid}.get(key)
        if g:
            self._apply_analysis(a.with_grid(g))

    @Slot()
    def markOne(self):
        """El golpe de bombo más cercano al cursor pasa a ser el «1» del compás."""
        it = self._cur_item()
        if it and it.mash:
            self.toast.emit("En un mashup, el ritmo se corrige en cada canción")
            return
        if not self.track or not self.result:
            return
        t_out = self._pos_ms() / 1000
        if self._orig_on:
            t_src = snap_to_kick(self.track.stems["drums"], t_out, 0.07)
        else:
            s = next((s for s in self.result.sections
                      if s.out_start <= t_out < s.out_start + s.length), None)
            if not s:
                return
            t_src = snap_to_kick(self.track.stems["drums"], s.to_src(t_out), 0.07)
        a = self._cur_item().analysis
        self._grid_anchor = (self._cur_item().path, t_src)
        self._apply_analysis(a.with_grid(replace(a.grid, t0=t_src, source="manual")))
        self.toast.emit(f"«1» marcado en {fmt(t_src)} de la canción original")

    # ------------------------------------------------------------------ editar rejilla
    # Sobre la onda del original: las líneas de la rejilla se arrastran (mover), doble
    # clic pone el «1», ⌥ + arrastrar estira el tempo con el ancla quieta (el último pulso
    # colocado), ← → mueven 1 ms (⇧: 10 ms) y el BPM se escribe, se sube o baja o se
    # marca con Tap. Cada cambio es un ⌘Z, deja la rejilla «A mano» y se guarda con el
    # análisis; la versión se vuelve a montar al acabar (Listo, Esc, R u O).
    gridEditChanged = Signal()

    @Property(bool, notify=gridEditChanged)
    def gridEdit(self):
        return self._grid_edit

    @Property(bool, notify=gridEditChanged)
    def gridClick(self):
        return self._grid_click

    def _grid_ok(self) -> bool:
        it = self._cur_item()
        return bool(it and not it.mash and it.analysis is not None and self.track is not None)

    @Slot(bool)
    def setGridEdit(self, on: bool):
        if bool(on) == self._grid_edit:
            return
        if not on:
            self._end_grid_edit()
            self.setOriginal(False)          # a escuchar cómo queda la versión
            return
        it = self._cur_item()
        if it and it.mash:
            self.toast.emit("En un mashup, la rejilla se corrige en cada canción")
            return
        if not self._grid_ok() or not self.result or self._ver is None:
            return
        self._grid_edit = True
        self._grid_dirty = False
        self._taps = []
        if it.path not in self._fine:
            w = FnWorker(it.path, band_peaks, self.track.mix, FINE_HOP)
            w.done.connect(self._fine_ready)
            self.renderers.add(w)
            w.finished.connect(self._reap)
            w.start()
        self.gridEditChanged.emit()
        if self._orig_on:
            self._show_orig()
        else:
            self.setOriginal(True)
        self.rhythmChanged.emit()

    @Slot()
    def toggleGridEdit(self):
        self.setGridEdit(not self._grid_edit)

    def _end_grid_edit(self, render: bool = True):
        if not self._grid_edit:
            return
        self._grid_edit = False
        self.click_timer.stop()
        self._click_gen += 1
        # (quien acaba vuelve a la versión o cierra la canción: ya no suena el clic)
        self._drop_wav(self._click_wav)
        self._click_wav = None
        self.gridEditChanged.emit()
        if self._grid_dirty and render:
            self.render_timer.start()
        self._grid_dirty = False

    def _show_orig(self, wav: str | None = None):
        """Vuelve a cargar el original que se ve (con otra onda o con el clic) en el
        mismo punto."""
        o = self._orig.get(self._cur_path())
        if not self._orig_on or o is None:
            return
        bands, env, plain = o
        self._load_audio(bands, env, wav or plain, self._pos_ms() / 1000)
        self.resultChanged.emit()

    def _fine_ready(self, path, bands):
        if bands is None:
            return
        self._fine = {path: bands}           # solo la de la que se edita
        if self._grid_edit and path == self._cur_path() and self._orig_on:
            self._set_wave(None)
            self.resultChanged.emit()

    @Property("QVariantMap", notify=rhythmChanged)
    def gridInfo(self):
        """La rejilla para editarla: pulsos (s), número de compás de cada «1» (0 en los
        demás), el ancla (el pulso que no se mueve al cambiar el tempo) y su pulso."""
        if not self._grid_ok():
            return {}
        a = self._cur_item().analysis
        beats, nums = GE.beat_times(a)
        anchor, phase = self._anchor(beats, nums)
        return {"beats": [round(float(b), 6) for b in beats], "nums": [int(n) for n in nums],
                "bpm": round(a.grid.bpm, 2), "var": a.variable, "source": a.grid.source,
                "anchor": anchor, "phase": phase, "hasRb": a.rb_grid is not None}

    def _anchor(self, beats=None, nums=None) -> tuple[float, int]:
        """El ancla: el último pulso colocado a mano en esta canción o, si no, el «1» de
        la rejilla. (s, en qué pulso del compás cae)"""
        a = self._cur_item().analysis
        if beats is None:
            beats, nums = GE.beat_times(a)
        ga = self._grid_anchor
        ref = ga[1] if ga and ga[0] == self._cur_path() else a.grid.t0
        i = GE.nearest(beats, ref)
        return float(beats[i]), GE.phase_at(nums, i)

    def _grid_set(self, g: A.Grid | None, key: str | None = None, anchor: float | None = None):
        if g is None or not self._grid_ok():
            return
        it = self._cur_item()
        if anchor is not None:
            self._grid_anchor = (it.path, float(anchor))
        self._apply_analysis(it.analysis.with_grid(g), key)

    @Slot(float, float)
    def gridShift(self, dt: float, grabbed: float = -1.0):
        """Mueve toda la rejilla dt s (arrastrando la línea que estaba en grabbed)."""
        if not self._grid_ok() or abs(dt) < 1e-6:
            return
        g = self._cur_item().analysis.grid
        ref = grabbed if grabbed >= 0 else self._anchor()[0]
        self._grid_set(GE.shifted(g, dt), anchor=ref + dt)

    @Slot(float)
    def gridNudgeMs(self, ms: float):
        if not self._grid_ok():
            return
        g = self._cur_item().analysis.grid
        anc = self._anchor()[0]
        self._grid_set(GE.shifted(g, ms / 1000), "grid_nudge", anc + ms / 1000)

    @Slot(float)
    def gridSetDownbeat(self, t: float):
        """El pulso más cercano a t pasa a ser el «1» del compás."""
        if not self._grid_ok():
            return
        a = self._cur_item().analysis
        beats, _ = GE.beat_times(a)
        tb = float(beats[GE.nearest(beats, t)])
        self._grid_set(GE.with_downbeat(a.grid, tb), anchor=tb)

    @Slot()
    def gridDownbeatHere(self):
        """«Poner el 1 aquí»: en el pulso más cercano a donde está sonando."""
        if self._orig_on:
            self.gridSetDownbeat(self._pos_ms() / 1000)

    @Slot(float, float)
    def gridStretch(self, t_from: float, t_to: float):
        """⌥ + arrastrar: el pulso de t_from va a t_to y el ancla se queda quieta."""
        if not self._grid_ok():
            return
        a = self._cur_item().analysis
        beats, nums = GE.beat_times(a)
        anchor, phase = self._anchor(beats, nums)
        n = GE.nearest(beats, t_from) - GE.nearest(beats, anchor)
        g = GE.stretched(anchor, phase, n, t_to)
        if g is None:
            if n == 0:                       # el ancla misma: se mueve todo
                self.gridShift(t_to - t_from, anchor)
            return
        self._grid_set(g, anchor=anchor)

    @Slot(float)
    def gridSetBpm(self, bpm: float):
        """BPM escrito: el ancla se queda en su sitio."""
        if not self._grid_ok() or not bpm or abs(bpm - self._cur_item().analysis.grid.bpm) < 1e-4:
            return
        anchor, phase = self._anchor()
        self._grid_set(GE.rebpm(float(bpm), anchor, phase), "grid_bpm")

    @Slot(float)
    def gridStepBpm(self, d: float):
        """± 0,01 o ± 1 BPM, desde lo que hay (a 2 decimales)."""
        if self._grid_ok():
            self.gridSetBpm(round(self._cur_item().analysis.grid.bpm + d, 2))

    @Slot(float)
    def gridScale(self, f: float):
        """×2 / ÷2: el mismo «1», el doble o la mitad de pulsos (sigue variable si lo era)."""
        it = self._cur_item()
        if self._grid_ok():
            g = it.analysis.grid
            self._apply_analysis(it.analysis.set_bpm(g.bpm * f))

    @Slot()
    def gridTap(self):
        now = time.monotonic()
        self._taps = (self._taps + [now])[-GE.TAP_KEEP - 1:]
        bpm = GE.tap_bpm(self._taps)
        if bpm is not None and self._grid_ok():
            self.gridSetBpm(bpm)             # (los golpes seguidos: un solo ⌘Z)
        elif len(self._taps) == 1 or now - self._taps[-2] > GE.TAP_GAP:
            self.toast.emit("Sigue pulsando Tap (T) al ritmo: el tempo sale al tercer golpe")

    @Slot()
    def gridFixed(self):
        """Tempo fijo: una rejilla variable pasa a ser la recta que mejor va con sus pulsos."""
        if not self._grid_ok():
            return
        a = self._cur_item().analysis
        beats, nums = GE.beat_times(a)
        self._grid_set(GE.to_fixed(beats, nums, self._anchor(beats, nums)[0]))

    @Slot(bool)
    def setGridClick(self, on: bool):
        if bool(on) == self._grid_click:
            return
        self._grid_click = bool(on)
        self.gridEditChanged.emit()
        if not self._grid_edit:
            return
        if on:
            self._make_click()
        else:
            self._click_gen += 1
            self._show_orig()
            self._drop_wav(self._click_wav)
            self._click_wav = None

    def _grid_changed(self):
        if self._grid_edit and self._grid_click:
            self.click_timer.start()

    def _make_click(self):
        """El original con el clic en cada pulso, en un hilo; al llegar, suena en su lugar."""
        if not (self._grid_edit and self._grid_click and self._grid_ok()):
            return
        self._click_gen += 1
        beats, nums = GE.beat_times(self._cur_item().analysis)
        w = FnWorker((self._click_gen, self._cur_path()), _click_wav, self.track.mix,
                     beats, nums, self._wav_name("clic"))
        w.done.connect(self._click_ready)
        self.renderers.add(w)
        w.finished.connect(self._reap)
        w.start()

    def _click_ready(self, key, wav):
        gen, path = key
        if wav is None:
            return
        if gen != self._click_gen or not (self._grid_edit and self._grid_click) \
                or path != self._cur_path() or not self._orig_on:
            self._drop_wav(wav)
            return
        old, self._click_wav = self._click_wav, wav
        self._show_orig(wav)
        self._drop_wav(old)

    # ------------------------------------------------------------------ salida
    @Slot()
    def chooseFolder(self):
        d = QFileDialog.getExistingDirectory(None, "Carpeta de salida", self.out_dir)
        if d:
            self.out_dir = d
            self.watcher.set_out_dir(d)
            self.outputChanged.emit()
            self.watchChanged.emit()

    @Slot(str, "QVariant")
    def setOutput(self, key: str, value):
        if key == "fmt":
            self.fmt_i = int(value)
        elif key == "lufs":
            self.lufs_i = int(value)
            for it in self.items:
                if it.params:
                    it.params = replace(it.params, lufs=LUFS[self.lufs_i][0])
                if it.mash:                  # los mashups también se exportan así
                    it.mash["params"] = replace(it.mash["params"], lufs=LUFS[self.lufs_i][0])
            self.render_timer.start()
        elif key == "bpmName":
            self.bpm_name = bool(value)
        elif key == "keyName":
            self.key_name = bool(value)
        elif key == "xml":
            self.xml = bool(value)
        elif key == "extras":
            self.extras = bool(value)
        elif key == "alsoExt":
            self.also_ext = bool(value)
        elif key == "stems":
            self.stems = bool(value)
        self.outputChanged.emit()
        self.watchChanged.emit()

    @Slot()
    def revealOutput(self):
        try:
            AU.ensure_dir(self.out_dir)
        except AU.ExportError as e:
            self.toast.emit(str(e))
            return
        subprocess.run(["open", self.out_dir])

    def _opts(self) -> X.ExportOptions:
        return X.ExportOptions(out_dir=self.out_dir, ext=FORMATS[self.fmt_i][0],
                               bpm_in_name=self.bpm_name, key_in_name=self.key_name,
                               write_xml=self.xml, extras=self.extras,
                               also_extended=self.also_ext, stems=self.stems)

    def _queue_export(self, jobs):
        # con otra exportación en marcha (Ctrl+E no se desactiva) no se pierde: espera
        # su turno en _start_export. Un trabajo es (item, params) o, para exportar solo
        # sus pistas separadas, (item, params, "stems").
        if not jobs:
            return
        o = self._opts()
        stub = lambda it: R.Track(it.path, np.zeros((2, 1), np.float32), {}, it.analysis,
                                  it.title, it.artist)

        def name(it, p):
            if it.mash:
                return X.mash_out_name([stub(x) for x in it.mash_items()],
                                       p or it.mash["params"], o)
            sfx = X.suffix_for(p) if p else X.preset_suffix(it.preset or self.default_preset)
            return X.out_name(stub(it), o, sfx, p or tk_params(it))
        def exists(it, p, *mode):
            if mode == ("stems",):
                return any(q.exists() for q in X.stems_names(stub(it), o, p))
            return (Path(o.out_dir) / name(it, p)).exists()
        exist = sum(1 for job in jobs if exists(*job))
        self.pending_jobs = jobs
        if exist:
            self.askOverwrite.emit(exist)
        else:
            self.confirmOverwrite(2)

    @Slot(int)
    def confirmOverwrite(self, choice: int):
        """0 = cancelar, 1 = reemplazar, 2 = guardar como copia (o no había conflicto)."""
        jobs, self.pending_jobs = self.pending_jobs, None
        if not jobs or choice == 0:
            return
        self._start_export(jobs, overwrite=choice == 1)

    def _start_export(self, jobs, overwrite: bool = False, quiet: bool = False):
        """Una exportación cada vez: si ya hay una en marcha, esta espera su turno."""
        if self.busy:
            self.export_wait.append((jobs, overwrite))
            if not quiet:
                self.toast.emit("Se exportará en cuanto termine la exportación en curso")
            return
        o = self._opts()
        o.overwrite = overwrite
        self.exporter = ExportWorker(jobs, self.cache, MODEL, o, self.default_preset,
                                     LUFS[self.lufs_i][0])
        self.export_step = 0
        self.exporter.progress.connect(self._export_progress)
        self.exporter.item_done.connect(self._exported)
        self.exporter.failed.connect(self._export_failed)
        self.exporter.finished_all.connect(self._export_finished)
        self.exporter.start()
        self.busyChanged.emit()

    def _export_progress(self, path, msg):
        self.export_step += 1                 # el trabajo siguiente empieza
        self._set_export_path(path)
        self.busyChanged.emit()

    def _set_export_path(self, path: str):
        """La canción que se está exportando (con su ruedita en la lista)."""
        old, self.export_path = self.export_path, path
        for p in {old, path} - {""}:
            r = self._row(p)
            if r >= 0:
                self.model.changed(r)

    @Slot()
    def cancelExport(self):
        """Para la cola de exportar: la que se está guardando termina (sus archivos se
        escriben aparte y se mueven a su sitio al acabar: no queda ninguno a medias) y
        las demás, también las que esperaban turno, no se exportan."""
        self.export_wait.clear()
        ex = self.exporter
        if ex is not None and ex.isRunning() and not ex.isInterruptionRequested():
            ex.requestInterruption()
            self.busyChanged.emit()

    def _export_failed(self, path, msg):
        self.auto.discard(path)
        self.toast.emit(f"Error: {msg}")

    @Slot()
    def exportCurrent(self):
        it = self._cur_item()
        if not it or it.status not in READY:
            return          # aún se está preparando (Ctrl+E funciona siempre)
        if it.mash:
            self._queue_export([(it, it.mash["params"])])
        elif it.params and it.analysis:
            self._queue_export([(it, it.params)])

    @Slot(int)
    def separateAt(self, row: int):
        """Clic derecho → «Separar en stems»: solo los cuatro stems de la canción
        (voz, batería, bajo y melodía), sin hacer la versión. Con el tempo y el tono que
        tenga puestos y el volumen de Ajustes (o el del original si el tipo elegido se
        queda a su volumen: extended y corta; export.stems_audio)."""
        it = self._ready_song(row)
        if it is None:
            self.toast.emit("Espera a que la canción esté lista")
            return
        p = replace(tk_params(it), lufs=LUFS[self.lufs_i][0])
        self._queue_export([(it, p, "stems")])

    @Slot()
    def exportAll(self):
        self._queue_export([(it, it.mash["params"] if it.mash else it.params)
                            for it in self.items
                            if it.status in ("lista", "exportada") and it.analysis])

    def _exported(self, path, out):
        r = self._row(path)
        if r >= 0:
            self.items[r].status = "exportada"
            self.items[r].out_file = out
            self.model.changed(r)
            self._touch()
        if path in self.auto:
            self.auto.discard(path)
            self.watchChanged.emit()

    def _export_finished(self, n):
        if self.exporter is not None:
            self.exporter.wait()          # que isRunning() ya sea falso al seguir
        self._set_export_path("")
        self.busyChanged.emit()
        self.curChanged.emit()
        self.watchChanged.emit()
        if self.export_wait:
            jobs, overwrite = self.export_wait.pop(0)
            jobs = [job for job in jobs if self._row(job[0].path) >= 0]
            if jobs:
                QTimer.singleShot(0, lambda: self._start_export(jobs, overwrite))
        skipped = getattr(self.exporter, "skipped", 0) if self.exporter is not None else 0
        if skipped:
            self.toast.emit("Exportación cancelada" + (f": {n} guardada" + ("s" if n != 1 else "")
                                                       + f" y {skipped} sin exportar" if n else ""))
        elif n:
            # la carpeta de esa exportación (se puede haber cambiado mientras tanto)
            d = self.exporter.opts.out_dir if self.exporter is not None else self.out_dir
            where = d.replace(str(Path.home()), "~")
            ns = getattr(self.exporter, "n_stems", 0) if self.exporter is not None else 0
            if ns and ns == n:            # solo «Separar en stems»
                sd = getattr(self.exporter, "stems_dir", "") or d
                self.toast.emit(f"Stems guardados en «{Path(sd).name}», en {where}"
                                if n == 1 else f"{n} canciones separadas en stems en {where}")
            else:
                n -= ns
                self.toast.emit(f"{n} versión guardada en {where}" if n == 1 else
                                f"{n} versiones guardadas en {where}")
            # si la app está detrás, el icono del Dock salta para avisar
            from PySide6.QtGui import QGuiApplication
            app = QGuiApplication.instance()
            if app and app.applicationState() != Qt.ApplicationActive:
                for w in app.topLevelWindows():
                    w.alert(0)

    # ------------------------------------------------------------------ carpeta vigilada
    @Slot(bool)
    def setWatch(self, on: bool):
        if on and not self.watch_dir:
            self.chooseWatchFolder()          # sin carpeta aún: se elige y se enciende
            return
        self.watch_on = bool(on)
        if self.watch_on:
            self.watcher.start(self.watch_dir, self.out_dir)
        else:
            self.watcher.stop()
        self.st.setValue("watch_dir", self.watch_dir)
        self.st.setValue("watch_on", "true" if self.watch_on else "false")
        self.watchChanged.emit()

    @Slot()
    def chooseWatchFolder(self):
        start = self.watch_dir or str(Path.home() / "Downloads")
        d = QFileDialog.getExistingDirectory(None, "Carpeta que vigilar", start)
        if d:
            self.set_watch_dir(d)
        else:
            self.watchChanged.emit()          # el interruptor vuelve a como estaba

    def set_watch_dir(self, d: str, on: bool = True):
        self.watch_dir = d
        self.setWatch(on)
        if on:
            self.toast.emit(f"Vigilando {Path(d).name}: las canciones nuevas se exportan solas")

    def _watch_found(self, paths: list[str]):
        """Llegan canciones nuevas a la carpeta vigilada: a la lista, con el estilo de
        ahora, y en cuanto estén preparadas, a exportar."""
        new = [p for p in paths if self._row(p) < 0]
        if not new:
            return
        self.auto.update(new)
        self.add_paths(new)
        for p in new:
            r = self._row(p)
            if r >= 0 and self.items[r].preset is None:
                self.items[r].preset = self.default_preset
        self.watchChanged.emit()
        name = Path(self.watch_dir).name
        self.toast.emit(f"Nueva en {name}: {Path(new[0]).stem}" if len(new) == 1 else
                        f"{len(new)} canciones nuevas en {name}")

    def _auto_export(self, it: Item):
        if it.status == "lista":
            self._start_export([(it, it.params)], quiet=True)
        else:
            self.auto.discard(it.path)
            self.watchChanged.emit()
