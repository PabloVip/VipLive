"""Ventana de VipLive: arrastras canciones y salen sus versiones «live mashup»."""

from __future__ import annotations

import os
import sys
import tempfile
import traceback
from collections import OrderedDict
from dataclasses import dataclass, replace
from pathlib import Path

import numpy as np
from PySide6.QtCore import QRectF, QSettings, Qt, QThread, QTimer, QUrl, Signal
from PySide6.QtGui import QColor, QFont, QKeySequence, QPainter, QPen, QPolygonF, QShortcut
from PySide6.QtCore import QPointF
from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QDoubleSpinBox, QFileDialog, QFrame, QGridLayout,
    QHBoxLayout, QLabel, QListWidget, QListWidgetItem, QMainWindow, QMessageBox,
    QProgressBar, QPushButton, QSizePolicy, QSlider, QSpinBox, QSplitter, QVBoxLayout, QWidget,
)

from . import analysis as A
from . import arrange as R
from . import audio as AU
from . import export as X
from . import separation as S

AUDIO_EXT = {".mp3", ".wav", ".aiff", ".aif", ".flac", ".m4a", ".aac", ".ogg", ".opus"}
MODELS = [("Alta calidad", "htdemucs_ft"), ("Rápida", "htdemucs")]
LUFS = [("Volumen original", None), ("-8 LUFS (muy fuerte)", -8.0), ("-9 LUFS (club)", -9.0),
        ("-11 LUFS", -11.0), ("-14 LUFS (streaming)", -14.0)]

COLORS = {R.INTRO: QColor("#3aa0ff"), R.ACAPELLA: QColor("#b061ff"), R.FULL: QColor("#8b95a3"),
          R.OUTRO: QColor("#ff5fa2"), R.TAIL: QColor("#ff5fa2")}
CUE_QCOLORS = {k: QColor(*v) for k, v in
               {"intro": (40, 226, 20), "acapella": (180, 50, 255), "full": (48, 90, 255),
                "outro": (255, 18, 123)}.items()}

STYLE = """
QWidget { background: #15171c; color: #e8eaed; font-size: 13px; }
QLabel, QCheckBox { background: transparent; }
QLabel#title { font-size: 22px; font-weight: 700; }
QLabel#sub { color: #8b93a1; }
QLabel#info { color: #e8eaed; font-size: 15px; font-weight: 600; }
QLabel#warn { color: #ffb648; }
QLabel#h { color: #8b93a1; font-size: 11px; font-weight: 700; letter-spacing: 1px; }
QFrame#card { background: #1d2027; border-radius: 10px; }
QListWidget { background: #1a1d23; border: none; border-radius: 10px; padding: 4px; }
QListWidget::item { padding: 7px 6px; border-radius: 6px; }
QListWidget::item:selected { background: #2e2540; color: white; }
QPushButton { background: #2a2f39; border: none; border-radius: 6px; padding: 6px 12px; }
QPushButton:hover { background: #353b47; }
QPushButton:disabled { color: #5b6270; }
QPushButton#primary { background: #b061ff; color: white; font-weight: 600; padding: 8px 16px; }
QPushButton#primary:hover { background: #c07fff; }
QPushButton#primary:disabled { background: #3b2d52; color: #8a7aa3; }
QSpinBox, QDoubleSpinBox, QComboBox { background: #262a33; border: 1px solid #333a46;
    border-radius: 5px; padding: 3px 6px; }
QProgressBar { background: #262a33; border: none; border-radius: 4px; max-height: 6px; }
QProgressBar::chunk { background: #b061ff; border-radius: 4px; }
QSlider::groove:horizontal { height: 4px; background: #333a46; border-radius: 2px; }
QSlider::handle:horizontal { background: #b061ff; width: 14px; margin: -6px 0; border-radius: 7px; }
QSplitter::handle { background: #15171c; }
"""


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

class AnalyzeWorker(QThread):
    progress = Signal(str, str, float)       # ruta, mensaje, fracción
    done = Signal(str, object)               # ruta, análisis
    failed = Signal(str, str)

    def __init__(self, paths: list[str], model: str):
        super().__init__()
        self.paths, self.model = paths, model

    def run(self):
        for p in self.paths:
            try:
                cb = lambda m, f, p=p: self.progress.emit(p, m, f)
                cb("Leyendo el audio…", 0.0)
                mix = AU.decode(p)
                tags = AU.read_tags(p)
                stems = S.separate(p, mix, self.model,
                                   lambda m, f: cb(m, 0.05 + 0.75 * f))
                a = A.load_or_analyze(p, mix, stems, self.model, tags.key,
                                      lambda m, f: cb(m, 0.8 + 0.2 * f))
                self.done.emit(p, (a, tags, mix, stems))
            except Exception as e:
                traceback.print_exc()
                self.failed.emit(p, f"{type(e).__name__}: {e}")


class RenderWorker(QThread):
    done = Signal(int, object, object)       # generación, resultado, bandas

    def __init__(self, gen: int, track: R.Track, params: R.LiveParams):
        super().__init__()
        self.gen, self.track, self.params = gen, track, params

    def run(self):
        try:
            r = R.render(self.track, self.params)
            self.done.emit(self.gen, r, band_peaks(r.audio))
        except Exception:
            traceback.print_exc()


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
                t = self.cache.get(it, self.model)
                if params is None:
                    params = R.default_params(t, self.preset)
                    params.lufs = self.lufs
                out = X.export(t, params, self.opts)
                self.item_done.emit(it.path, str(out))
                ok += 1
            except Exception as e:
                traceback.print_exc()
                self.failed.emit(it.path, str(e))
        self.finished_all.emit(ok)


def band_peaks(audio: np.ndarray, n: int = 2400) -> np.ndarray:
    """Picos por banda (graves, medios, agudos) para pintar la onda como rekordbox."""
    from scipy.signal import butter, resample_poly, sosfilt
    y = resample_poly(audio.mean(0), 1, 4)          # 11 025 Hz basta para pintar
    sr = AU.SR / 4
    lo = sosfilt(butter(2, 180, "lowpass", fs=sr, output="sos"), y)
    mid = sosfilt(butter(2, [180, 2500], "bandpass", fs=sr, output="sos"), y)
    hi = sosfilt(butter(2, 2500, "highpass", fs=sr, output="sos"), y)
    L = len(y) // n * n
    if L == 0:
        return np.zeros((3, n))
    out = np.stack([np.abs(b[:L]).reshape(n, -1).max(1) for b in (lo, mid, hi)])
    # escala común (como rekordbox): los graves llenan, los agudos quedan dentro
    ref = np.percentile(out.max(0), 99.5) + 1e-9
    for i, w in enumerate((1.0, 0.85, 0.6)):
        out[i] = np.clip(out[i] / ref * w, 0, 1)
    return out


# --------------------------------------------------------------------------- forma de onda

class Waveform(QWidget):
    seek = Signal(float)

    def __init__(self):
        super().__init__()
        self.setMinimumHeight(190)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.bands: np.ndarray | None = None
        self.duration = 0.0
        self.sections: list[R.Section] = []
        self.cues: list = []
        self.bar_len = 0.0
        self.cursor = 0.0
        self.empty_text = "Arrastra aquí canciones (o una carpeta)"
        self.setCursor(Qt.PointingHandCursor)

    def set_result(self, r: R.Result, bands: np.ndarray):
        self.bands, self.sections, self.cues = bands, r.sections, r.cues
        self.duration = r.audio.shape[1] / AU.SR
        self.bar_len = r.bar_len
        self.update()

    def clear(self, text: str):
        self.bands, self.empty_text = None, text
        self.update()

    def set_cursor(self, t: float):
        self.cursor = t
        self.update()

    def mousePressEvent(self, ev):
        if self.duration:
            self.seek.emit(max(0.0, ev.position().x() / self.width() * self.duration))

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        w, h = self.width(), self.height()
        p.fillRect(self.rect(), QColor("#101216"))
        if self.bands is None or not self.duration:
            p.setPen(QColor("#5b6270"))
            p.drawText(self.rect(), Qt.AlignCenter, self.empty_text)
            return
        X_ = lambda t: t / self.duration * w
        top, bot = 24, h - 18
        mid = (top + bot) / 2
        amp = (bot - top) / 2 - 2

        f = QFont()
        f.setPointSize(10)
        f.setBold(True)
        p.setFont(f)
        blocks: list[list] = []
        for s in self.sections:
            x0, x1 = X_(s.out_start), X_(s.out_start + s.length)
            c = QColor(COLORS[s.kind])
            c.setAlpha(30)
            p.fillRect(QRectF(x0, top, x1 - x0, bot - top), c)
            if blocks and blocks[-1][0] == s.kind:
                blocks[-1][2] = s.out_start + s.length
                if s.note == "entra el bajo":
                    p.setPen(QPen(COLORS[s.kind], 1, Qt.DashLine))
                    p.drawLine(int(x0), top, int(x0), bot)
            else:
                blocks.append([s.kind, s.out_start, s.out_start + s.length])
        for kind, t0, t1 in blocks:
            x0, x1 = X_(t0), X_(t1)
            p.setPen(COLORS[kind])
            p.drawText(QRectF(x0 + 4, 3, max(x1 - x0 - 6, 0), 18), Qt.AlignLeft | Qt.AlignVCenter,
                       R.SECTION_NAMES[kind])
            p.setPen(QPen(COLORS[kind], 1))
            p.drawLine(int(x0), top, int(x0), bot)

        # marcas cada 8 compases
        if self.bar_len:
            p.setPen(QPen(QColor(255, 255, 255, 28), 1))
            k = 8
            while k * self.bar_len < self.duration:
                x = int(X_(k * self.bar_len))
                p.drawLine(x, top, x, bot)
                k += 8

        # onda por bandas: graves azul, medios ámbar, agudos blanco
        n = self.bands.shape[1]
        cols = [QColor(30, 110, 255), QColor(255, 168, 40), QColor(255, 255, 255)]
        for b in range(3):
            p.setPen(QPen(cols[b], 1))
            for i in range(w):
                v = self.bands[b, int(i / w * n)] * amp
                if v > 0.5:
                    p.drawLine(i, int(mid - v), i, int(mid + v))

        # hot cues
        for kind, name, t in self.cues:
            x = X_(t)
            c = CUE_QCOLORS.get(kind, QColor(48, 90, 255))
            p.setBrush(c)
            p.setPen(Qt.NoPen)
            p.drawPolygon(QPolygonF([QPointF(x, bot), QPointF(x - 5, bot + 8),
                                     QPointF(x + 5, bot + 8)]))
        p.setBrush(Qt.NoBrush)

        x = X_(self.cursor)
        p.setPen(QPen(QColor("white"), 2))
        p.drawLine(int(x), top, int(x), bot)


# --------------------------------------------------------------------------- ventana

class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("VipLive · Live Mashup")
        self.resize(1280, 800)
        self.setAcceptDrops(True)
        self.settings = QSettings("VipLive", "VipLive")
        self.items: dict[str, Item] = {}
        self.cache = TrackCache()
        self.current: Item | None = None
        self.track: R.Track | None = None
        self.result: R.Result | None = None
        self.analyzer: AnalyzeWorker | None = None
        self.pending: list[str] = []
        self.renderers: set[RenderWorker] = set()
        self.gen = 0
        self.exporter = None
        self._building = False
        self.tmpdir = tempfile.TemporaryDirectory(prefix="viplive-")
        self.preview_n = 0
        self._build_ui()
        self._load_settings()
        self.set_controls_enabled(False)

    # ------------------------------------------------------------------ interfaz
    def _build_ui(self):
        root = QWidget()
        self.setCentralWidget(root)
        outer = QVBoxLayout(root)
        outer.setContentsMargins(16, 12, 16, 12)
        outer.setSpacing(10)

        head = QHBoxLayout()
        t = QLabel("VipLive")
        t.setObjectName("title")
        head.addWidget(t)
        s = QLabel("Empieza con melodía y voz a capela, entra el tema y acaba a capela")
        s.setObjectName("sub")
        head.addWidget(s, 1)
        head.addWidget(QLabel("Separación:"))
        self.model_box = QComboBox()
        for name, _ in MODELS:
            self.model_box.addItem(name)
        head.addWidget(self.model_box)
        b = QPushButton("Abrir canciones…")
        b.clicked.connect(self.open_dialog)
        head.addWidget(b)
        outer.addLayout(head)

        split = QSplitter(Qt.Horizontal)
        outer.addWidget(split, 1)

        # lista de canciones
        left = QWidget()
        ll = QVBoxLayout(left)
        ll.setContentsMargins(0, 0, 0, 0)
        h = QLabel("CANCIONES")
        h.setObjectName("h")
        ll.addWidget(h)
        self.listw = QListWidget()
        self.listw.setTextElideMode(Qt.ElideMiddle)
        self.listw.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.listw.setWordWrap(False)
        self.listw.currentItemChanged.connect(self.on_select)
        ll.addWidget(self.listw, 1)
        left.setMinimumWidth(270)
        rm = QPushButton("Quitar de la lista")
        rm.clicked.connect(self.remove_selected)
        ll.addWidget(rm)
        split.addWidget(left)

        # editor
        right = QWidget()
        rl = QVBoxLayout(right)
        rl.setContentsMargins(8, 0, 0, 0)
        rl.setSpacing(8)
        self.info = QLabel("Arrastra canciones a la ventana")
        self.info.setObjectName("info")
        rl.addWidget(self.info)
        self.warn = QLabel("")
        self.warn.setObjectName("warn")
        self.warn.setWordWrap(True)
        self.warn.hide()
        rl.addWidget(self.warn)
        self.prog_label = QLabel("")
        self.prog_label.setObjectName("sub")
        self.prog_label.setMinimumHeight(16)
        rl.addWidget(self.prog_label)
        self.prog = QProgressBar()
        self.prog.setRange(0, 1000)
        self.prog.setTextVisible(False)
        self.prog.hide()
        rl.addWidget(self.prog)

        card = QFrame()
        card.setObjectName("card")
        cl = QVBoxLayout(card)
        self.wave = Waveform()
        self.wave.seek.connect(self.seek)
        cl.addWidget(self.wave)
        tr = QHBoxLayout()
        self.play_btn = QPushButton("▶  Escuchar")
        self.play_btn.clicked.connect(self.toggle_play)
        tr.addWidget(self.play_btn)
        for txt, fn in (("Ir a la voz", lambda: self.jump(R.ACAPELLA, -4)),
                        ("Ir a la entrada", lambda: self.jump(R.FULL, -6)),
                        ("Ir al final", lambda: self.jump(R.OUTRO, -6))):
            bb = QPushButton(txt)
            bb.clicked.connect(fn)
            tr.addWidget(bb)
        self.time_label = QLabel("0:00 / 0:00")
        tr.addWidget(self.time_label)
        tr.addStretch(1)
        self.mark_btn = QPushButton("Marcar el «1» aquí  (G)")
        self.mark_btn.setToolTip("Pon el cursor en un golpe que sea el 1 del compás y pulsa G")
        self.mark_btn.clicked.connect(self.mark_one)
        tr.addWidget(self.mark_btn)
        cl.addLayout(tr)
        rl.addWidget(card, 1)

        rl.addLayout(self._build_controls())
        rl.addWidget(self._build_export())
        split.addWidget(right)
        split.setSizes([330, 1000])

        self.player = QMediaPlayer()
        self.audio_out = QAudioOutput()
        self.player.setAudioOutput(self.audio_out)
        self.player.positionChanged.connect(self.on_pos)
        self.player.playbackStateChanged.connect(self.on_state)
        QShortcut(QKeySequence(Qt.Key_Space), self, self.toggle_play)
        QShortcut(QKeySequence(Qt.Key_G), self, self.mark_one)

        self.render_timer = QTimer(singleShot=True, interval=150)
        self.render_timer.timeout.connect(self.start_render)

    def _card(self, title: str) -> tuple[QFrame, QGridLayout]:
        c = QFrame()
        c.setObjectName("card")
        g = QGridLayout(c)
        g.setContentsMargins(14, 10, 14, 12)
        g.setHorizontalSpacing(10)
        g.setVerticalSpacing(7)
        h = QLabel(title.upper())
        h.setObjectName("h")
        g.addWidget(h, 0, 0, 1, 4)
        g.setRowStretch(20, 1)       # el contenido arriba, el hueco abajo
        return c, g

    def _spin(self, lo, hi, val):
        sp = QSpinBox()
        sp.setRange(lo, hi)
        sp.setValue(val)
        sp.valueChanged.connect(self.on_param)
        return sp

    def _combo(self, options: dict):
        c = QComboBox()
        for k, v in options.items():
            c.addItem(v, k)
        c.currentIndexChanged.connect(self.on_param)
        return c

    def _check(self, text, val):
        c = QCheckBox(text)
        c.setChecked(val)
        c.toggled.connect(self.on_param)
        return c

    def _build_controls(self) -> QHBoxLayout:
        row = QHBoxLayout()
        row.setSpacing(10)

        c, g = self._card("Estructura")
        self.preset_box = QComboBox()
        for name in R.PRESETS:
            self.preset_box.addItem(name)
        self.preset_box.currentIndexChanged.connect(self.on_preset)
        g.addWidget(QLabel("Plantilla"), 1, 0)
        g.addWidget(self.preset_box, 1, 1, 1, 3)

        def dot(kind, text):
            l = QLabel(f"<span style='color:{COLORS[kind].name()}'>●</span> {text}")
            return l
        self.intro_sp = self._spin(0, 32, 8)
        self.filter_cb = self._check("Entra filtrada", False)
        g.addWidget(dot(R.INTRO, "Intro melódica"), 2, 0)
        g.addWidget(self.intro_sp, 2, 1)
        g.addWidget(self.filter_cb, 2, 2, 1, 2)
        self.acap_sp = self._spin(0, 32, 8)
        self.bass_cb = self._check("Bajo en la 2.ª mitad", True)
        g.addWidget(dot(R.ACAPELLA, "Voz + melodía"), 3, 0)
        g.addWidget(self.acap_sp, 3, 1)
        g.addWidget(self.bass_cb, 3, 2, 1, 2)
        self.vstart_box = self._combo(R.VOCAL_START)
        self.start_sp = self._spin(1, 999, 1)
        g.addWidget(QLabel("   La voz empieza"), 4, 0)
        g.addWidget(self.vstart_box, 4, 1, 1, 2)
        g.addWidget(self.start_sp, 4, 3)
        self.outro_sp = self._spin(0, 32, 8)
        self.outro_mel_cb = self._check("Con melodía", False)
        g.addWidget(dot(R.OUTRO, "Final a capela"), 5, 0)
        g.addWidget(self.outro_sp, 5, 1)
        g.addWidget(self.outro_mel_cb, 5, 2, 1, 2)
        self.osrc_box = self._combo(R.OUTRO_SOURCE)
        self.end_sp = self._spin(1, 999, 1)
        g.addWidget(QLabel("   Con"), 6, 0)
        g.addWidget(self.osrc_box, 6, 1, 1, 2)
        g.addWidget(self.end_sp, 6, 3)
        self.start_sp.setToolTip("Compás donde empieza a cantar")
        self.end_sp.setToolTip("Compás donde termina de cantar")
        row.addWidget(c, 3)

        c, g = self._card("Efectos")
        self.drop_box = self._combo(R.DROP_FX)
        g.addWidget(QLabel("Al entrar el tema"), 1, 0)
        g.addWidget(self.drop_box, 1, 1)
        self.ending_box = self._combo(R.ENDINGS)
        g.addWidget(QLabel("Al terminar"), 2, 0)
        g.addWidget(self.ending_box, 2, 1)
        self.space_sl = QSlider(Qt.Horizontal)
        self.space_sl.setRange(0, 100)
        self.space_sl.valueChanged.connect(self.on_param)
        g.addWidget(QLabel("Ambiente en la voz"), 3, 0)
        g.addWidget(self.space_sl, 3, 1)
        self.clean_cb = self._check("Limpiar la voz a capela", True)
        self.clean_cb.setToolTip("Quita restos de batería y bajo que se cuelan en la voz")
        g.addWidget(self.clean_cb, 4, 0, 1, 2)
        row.addWidget(c, 2)

        c, g = self._card("Tempo y compás")
        self.bpm_sp = QDoubleSpinBox()
        self.bpm_sp.setRange(40, 250)
        self.bpm_sp.setDecimals(2)
        self.bpm_sp.setKeyboardTracking(False)
        self.bpm_sp.valueChanged.connect(self.on_bpm)
        g.addWidget(QLabel("BPM"), 1, 0)
        bh = QHBoxLayout()
        bh.addWidget(self.bpm_sp)
        for txt, f in (("×2", 2.0), ("÷2", 0.5)):
            bb = QPushButton(txt)
            bb.setFixedWidth(36)
            bb.clicked.connect(lambda _=False, f=f: self.bpm_sp.setValue(self.bpm_sp.value() * f))
            bh.addWidget(bb)
        g.addLayout(bh, 1, 1)
        g.addWidget(QLabel("Mover el «1»"), 2, 0)
        nh = QHBoxLayout()
        for txt, d in (("◀ 1 pulso", -1), ("1 pulso ▶", 1)):
            bb = QPushButton(txt)
            bb.clicked.connect(lambda _=False, d=d: self.nudge(d))
            nh.addWidget(bb)
        g.addLayout(nh, 2, 1)
        self.grid_box = QComboBox()
        self.grid_box.currentIndexChanged.connect(self.on_grid_source)
        g.addWidget(QLabel("Rejilla"), 3, 0)
        g.addWidget(self.grid_box, 3, 1)
        self.grid_info = QLabel("")
        self.grid_info.setObjectName("sub")
        self.grid_info.setWordWrap(True)
        g.addWidget(self.grid_info, 4, 0, 1, 2)
        row.addWidget(c, 2)
        return row

    def _build_export(self) -> QFrame:
        c = QFrame()
        c.setObjectName("card")
        h = QHBoxLayout(c)
        h.setContentsMargins(14, 8, 14, 8)
        h.addWidget(QLabel("Guardar en"))
        self.dir_btn = QPushButton("")
        self.dir_btn.clicked.connect(self.choose_dir)
        h.addWidget(self.dir_btn)
        self.fmt_box = QComboBox()
        for ext, name in AU.FORMATS.items():
            self.fmt_box.addItem(name, ext)
        h.addWidget(self.fmt_box)
        self.lufs_box = QComboBox()
        for name, v in LUFS:
            self.lufs_box.addItem(name, v)
        self.lufs_box.currentIndexChanged.connect(self.on_param)
        h.addWidget(self.lufs_box)
        self.bpm_name_cb = QCheckBox("BPM en el nombre")
        self.key_name_cb = QCheckBox("Tonalidad en el nombre")
        self.key_name_cb.setToolTip("La tonalidad se detecta de forma aproximada")
        self.xml_cb = QCheckBox("XML para rekordbox")
        self.xml_cb.setToolTip("Crea VipLive_rekordbox.xml en la carpeta, con rejilla y hot cues.\n"
                               "En rekordbox: Preferencias > Avanzado > Base de datos > "
                               "rekordbox xml, y luego arrastra las pistas desde «rekordbox xml».")
        for cb in (self.bpm_name_cb, self.key_name_cb, self.xml_cb):
            h.addWidget(cb)
        h.addStretch(1)
        self.export_btn = QPushButton("Exportar esta")
        self.export_btn.setObjectName("primary")
        self.export_btn.clicked.connect(self.export_current)
        h.addWidget(self.export_btn)
        self.export_all_btn = QPushButton("Exportar todas")
        self.export_all_btn.clicked.connect(self.export_all)
        h.addWidget(self.export_all_btn)
        return c

    # ------------------------------------------------------------------ preferencias
    def _load_settings(self):
        st = self.settings
        self.out_dir = st.value("out_dir", str(Path.home() / "Music" / "VipLive"))
        self.dir_btn.setText(self._short(self.out_dir))
        self.model_box.setCurrentIndex(int(st.value("model", 0)))
        self.fmt_box.setCurrentIndex(int(st.value("fmt", 0)))
        self.lufs_box.setCurrentIndex(int(st.value("lufs", 0)))
        self.bpm_name_cb.setChecked(st.value("bpm_name", "true") == "true")
        self.key_name_cb.setChecked(st.value("key_name", "false") == "true")
        self.xml_cb.setChecked(st.value("xml", "true") == "true")
        i = self.preset_box.findText(str(st.value("preset_name", "")))
        self.preset_box.setCurrentIndex(max(i, 0))      # por defecto, la primera: Hype

    def closeEvent(self, ev):
        st = self.settings
        st.setValue("out_dir", self.out_dir)
        st.setValue("model", self.model_box.currentIndex())
        st.setValue("fmt", self.fmt_box.currentIndex())
        st.setValue("lufs", self.lufs_box.currentIndex())
        st.setValue("bpm_name", "true" if self.bpm_name_cb.isChecked() else "false")
        st.setValue("key_name", "true" if self.key_name_cb.isChecked() else "false")
        st.setValue("xml", "true" if self.xml_cb.isChecked() else "false")
        st.setValue("preset_name", self.preset_box.currentText())
        self.player.stop()
        super().closeEvent(ev)

    @staticmethod
    def _short(p: str) -> str:
        return p.replace(str(Path.home()), "~")

    def choose_dir(self):
        d = QFileDialog.getExistingDirectory(self, "Carpeta de salida", self.out_dir)
        if d:
            self.out_dir = d
            self.dir_btn.setText(self._short(d))

    def model(self) -> str:
        return MODELS[self.model_box.currentIndex()][1]

    def set_controls_enabled(self, on: bool):
        for w in (self.intro_sp, self.filter_cb, self.acap_sp, self.bass_cb, self.vstart_box,
                  self.start_sp, self.outro_sp, self.outro_mel_cb, self.osrc_box, self.end_sp,
                  self.drop_box, self.ending_box, self.space_sl, self.clean_cb, self.bpm_sp,
                  self.grid_box, self.play_btn, self.export_btn, self.mark_btn):
            w.setEnabled(on)

    # ------------------------------------------------------------------ añadir canciones
    def dragEnterEvent(self, ev):
        if ev.mimeData().hasUrls():
            ev.acceptProposedAction()

    def dropEvent(self, ev):
        self.add_paths([u.toLocalFile() for u in ev.mimeData().urls()])

    def open_dialog(self):
        files, _ = QFileDialog.getOpenFileNames(
            self, "Elige canciones", str(Path.home() / "Downloads"),
            "Audio (" + " ".join(f"*{e}" for e in sorted(AUDIO_EXT)) + ")")
        self.add_paths(files)

    def add_paths(self, paths: list[str]):
        found = []
        for p in paths:
            if os.path.isdir(p):
                for root, _, files in os.walk(p):
                    found += [os.path.join(root, f) for f in sorted(files)
                              if Path(f).suffix.lower() in AUDIO_EXT]
            elif Path(p).suffix.lower() in AUDIO_EXT:
                found.append(p)
        new = [p for p in found if p not in self.items]
        for p in new:
            self.items[p] = Item(p)
            li = QListWidgetItem(self._item_text(self.items[p]))
            li.setData(Qt.UserRole, p)
            li.setToolTip(p)
            self.listw.addItem(li)
        if new and self.listw.currentRow() < 0:
            self.listw.setCurrentRow(self.listw.count() - len(new))
        self.pending += new
        self._next_analysis()

    def _item_text(self, it: Item) -> str:
        icon = {"pendiente": "·", "analizando": "◌", "lista": "●", "error": "✕",
                "exportada": "✓"}[it.status]
        extra = ""
        if it.analysis:
            extra = f"   {it.analysis.grid.bpm:.0f} BPM"
        return f"{icon}  {Path(it.path).stem}{extra}"

    def _refresh_item(self, path: str):
        for i in range(self.listw.count()):
            li = self.listw.item(i)
            if li.data(Qt.UserRole) == path:
                li.setText(self._item_text(self.items[path]))
                col = {"error": "#ff6b6b", "exportada": "#5fd38d",
                       "analizando": "#b9a3ff"}.get(self.items[path].status)
                li.setForeground(QColor(col) if col else QColor("#e8eaed"))

    def remove_selected(self):
        li = self.listw.currentItem()
        if not li:
            return
        p = li.data(Qt.UserRole)
        if self.items[p].status == "analizando":
            return
        self.items.pop(p, None)
        if p in self.pending:
            self.pending.remove(p)
        self.listw.takeItem(self.listw.row(li))

    def _next_analysis(self):
        if self.analyzer and self.analyzer.isRunning():
            return
        todo = [p for p in self.pending if p in self.items]
        self.pending = []
        if not todo:
            return
        for p in todo:
            self.items[p].status = "analizando"
            self._refresh_item(p)
        self.analyzer = AnalyzeWorker(todo, self.model())
        self.analyzer.progress.connect(self.on_an_progress)
        self.analyzer.done.connect(self.on_an_done)
        self.analyzer.failed.connect(self.on_an_failed)
        self.analyzer.finished.connect(self._next_analysis)
        self.analyzer.start()

    def on_an_progress(self, path: str, msg: str, frac: float):
        if path in self.items:
            self.items[path].message = msg
        if self.current and self.current.path == path:
            self.prog.show()
            self.prog_label.setText(msg)
            self.prog.setValue(int(frac * 1000))
        elif not (self.current and self.current.status == "lista"):
            self.prog_label.setText(f"{Path(path).stem}: {msg}")

    def on_an_done(self, path: str, payload):
        a, tags, mix, stems = payload
        it = self.items.get(path)
        if not it:
            return
        it.analysis, it.title, it.artist, it.status = a, tags.title, tags.artist, "lista"
        self.cache.put(R.Track(path, mix, stems, a, tags.title, tags.artist))
        self._refresh_item(path)
        if self.current and self.current.path == path:
            self.show_item(it)

    def on_an_failed(self, path: str, msg: str):
        it = self.items.get(path)
        if it:
            it.status, it.message = "error", msg
            self._refresh_item(path)
            if self.current and self.current.path == path:
                self.show_item(it)

    # ------------------------------------------------------------------ canción actual
    def on_select(self, cur, _prev):
        self._store_params()
        if not cur:
            return
        it = self.items.get(cur.data(Qt.UserRole))
        if it:
            self.show_item(it)

    def show_item(self, it: Item):
        self.player.stop()
        self.player.setSource(QUrl())
        self.current = it
        self.result = None
        self.prog.hide()
        self.prog_label.setText("")
        self.warn.setText("")
        name = Path(it.path).stem
        if it.status in ("pendiente", "analizando"):
            self.info.setText(name)
            self.wave.clear("Analizando… (separar voz e instrumentos tarda ~30–60 s la primera vez)")
            self.set_controls_enabled(False)
            return
        if it.status == "error":
            self.info.setText(name)
            self.wave.clear("No se pudo procesar: " + it.message)
            self.set_controls_enabled(False)
            return
        try:
            self.track = self.cache.get(it, self.model())
        except Exception as e:
            self.wave.clear(f"No se pudo cargar: {e}")
            return
        self.track.title, self.track.artist = it.title, it.artist
        self.load_params(it)
        self.set_controls_enabled(True)
        self.update_info()
        self.start_render()

    def update_info(self):
        it, a = self.current, self.current.analysis
        key = ""
        if a.camelot:
            key = f"   ·   {a.camelot} ({a.key}{'' if a.key_from_tags else ', aprox.'})"
        self.info.setText(f"{Path(it.path).stem}   ·   {a.grid.bpm:.2f} BPM{key}"
                          f"   ·   {fmt(a.duration)}")
        warns = []
        if a.tempo_variable:
            rng = f" ({a.tempo_range[0]:.0f}–{a.tempo_range[1]:.0f} BPM)" if a.tempo_range else ""
            warns.append(f"⚠ El tempo cambia a lo largo de la canción{rng}: revisa que los "
                         "cortes caigan a tiempo.")
        if self.result and self.result.warnings:
            warns += ["⚠ " + w for w in self.result.warnings]
        self.warn.setText("\n".join(warns))
        self.warn.setVisible(bool(warns))
        # rejilla
        self._building = True
        self.grid_box.clear()
        self.grid_box.addItem("VipLive (al bombo)", "auto")
        if a.rb_grid:
            self.grid_box.addItem("rekordbox", "rekordbox")
        if a.grid.source == "manual":
            self.grid_box.addItem("Corregida a mano", "manual")
        self.grid_box.setCurrentIndex(max(0, self.grid_box.findData(a.grid.source)))
        self.bpm_sp.setValue(round(a.grid.bpm, 2))
        self._building = False
        info = ""
        if a.rb_grid:
            rb, g = a.rb_grid, a.auto_grid
            if abs(rb.bpm / g.bpm - 1) < 0.01:
                d = (rb.t0 - g.t0) / g.beat
                beats = round(d) % 4
                ms = (d - round(d)) * g.beat * 1000
                info = ("rekordbox coincide" if beats == 0 else
                        f"rekordbox pone el «1» {beats} pulso(s) más tarde") + \
                    f" (±{abs(ms):.0f} ms)"
            else:
                info = f"rekordbox: {rb.bpm:.2f} BPM"
            if a.rb_dynamic:
                info += " · en rekordbox la rejilla es variable"
        self.grid_info.setText(info)

    # ------------------------------------------------------------------ parámetros
    def load_params(self, it: Item):
        p = it.params or R.default_params(self.track, self.preset_box.currentText())
        a = it.analysis
        nb = len(a.bar_times) - 1
        self._building = True
        self.intro_sp.setValue(p.intro_bars)
        self.filter_cb.setChecked(p.intro_filter)
        self.acap_sp.setValue(p.acapella_bars)
        self.bass_cb.setChecked(p.bass_second_half)
        self.vstart_box.setCurrentIndex(self.vstart_box.findData(p.vocal_start))
        self.start_sp.setRange(1, nb)
        self.start_sp.setValue(p.start_bar + 1)
        self.outro_sp.setValue(p.outro_bars)
        self.outro_mel_cb.setChecked(p.outro_melody)
        self.osrc_box.setCurrentIndex(self.osrc_box.findData(p.outro_source))
        self.end_sp.setRange(1, nb)
        self.end_sp.setValue(p.end_bar)
        self.drop_box.setCurrentIndex(self.drop_box.findData(p.drop_fx))
        self.ending_box.setCurrentIndex(self.ending_box.findData(p.ending))
        self.space_sl.setValue(int(p.vocal_space * 100))
        self.clean_cb.setChecked(p.clean_vocals)
        self._building = False

    def params(self) -> R.LiveParams:
        return R.LiveParams(
            start_bar=self.start_sp.value() - 1, end_bar=self.end_sp.value(),
            vocal_start=self.vstart_box.currentData(), intro_bars=self.intro_sp.value(),
            intro_filter=self.filter_cb.isChecked(), acapella_bars=self.acap_sp.value(),
            bass_second_half=self.bass_cb.isChecked(), drop_fx=self.drop_box.currentData(),
            outro_bars=self.outro_sp.value(), outro_source=self.osrc_box.currentData(),
            outro_melody=self.outro_mel_cb.isChecked(), ending=self.ending_box.currentData(),
            clean_vocals=self.clean_cb.isChecked(), vocal_space=self.space_sl.value() / 100,
            lufs=self.lufs_box.currentData())

    def _store_params(self):
        if self.current and self.current.status in ("lista", "exportada") and self.track:
            self.current.params = self.params()

    def on_param(self, *_):
        if self._building or not self.current or not self.track:
            return
        self.current.params = self.params()
        self.render_timer.start()

    def on_preset(self, *_):
        if self._building or not self.track:
            return
        p = R.default_params(self.track, self.preset_box.currentText())
        p.lufs = self.lufs_box.currentData()
        self.current.params = p
        self.load_params(self.current)
        self.render_timer.start()

    # ------------------------------------------------------------------ rejilla
    def _apply_analysis(self, a: A.Analysis):
        self.current.analysis = a
        self.track.analysis = a
        A.save_grid(self.current.path, self.model(), a)
        # los compases cambian: recoloca la voz con la rejilla nueva
        old = self.params()
        p = R.default_params(self.track, None)
        old.start_bar, old.end_bar = p.start_bar, p.end_bar
        self.current.params = old
        self.load_params(self.current)
        self.update_info()
        self._refresh_item(self.current.path)
        self.render_timer.start()

    def on_bpm(self, v: float):
        if self._building or not self.track:
            return
        a = self.current.analysis
        if abs(v - a.grid.bpm) > 1e-3:
            self._apply_analysis(a.set_bpm(v))

    def nudge(self, d: int):
        if self.track:
            self._apply_analysis(self.current.analysis.shift_downbeat(d))

    def on_grid_source(self, *_):
        if self._building or not self.track:
            return
        a = self.current.analysis
        src = self.grid_box.currentData()
        g = {"auto": a.auto_grid, "rekordbox": a.rb_grid}.get(src)
        if g:
            self._apply_analysis(a.with_grid(g))

    def mark_one(self):
        """Hace «1» del compás el golpe más cercano al cursor."""
        if not self.track or not self.result:
            return
        t_out = self.player.position() / 1000
        s = next((s for s in self.result.sections
                  if s.out_start <= t_out < s.out_start + s.length), None)
        if not s:
            return
        t_src = s.src_start + (t_out - s.out_start)
        t_src = snap_to_kick(self.track.stems["drums"], t_src, 0.07)
        a = self.current.analysis
        self._apply_analysis(a.with_grid(A.Grid(a.grid.bpm, t_src, "manual")))
        self.prog_label.setText(f"«1» marcado en {fmt(t_src)} del original")

    # ------------------------------------------------------------------ escucha previa
    def start_render(self):
        if not self.track:
            return
        self.gen += 1
        w = RenderWorker(self.gen, self.track, self.params())
        w.done.connect(self.on_rendered)
        self.renderers.add(w)
        w.finished.connect(lambda w=w: self.renderers.discard(w))
        w.start()

    def on_rendered(self, gen: int, r: R.Result, bands):
        if gen != self.gen:
            return
        import soundfile as sf
        self.result = r
        self.wave.set_result(r, bands)
        self.update_info()
        was = self.player.playbackState() == QMediaPlayer.PlayingState
        pos = self.player.position()
        self.preview_n += 1
        f = Path(self.tmpdir.name) / f"preview{self.preview_n % 2}.wav"
        self.player.stop()
        self.player.setSource(QUrl())
        sf.write(f, r.audio.T, AU.SR, subtype="PCM_16")
        self.player.setSource(QUrl.fromLocalFile(str(f)))
        self.player.setPosition(min(pos, int(r.audio.shape[1] / AU.SR * 1000)))
        if was:
            self.player.play()
        self.update_time(pos)

    def toggle_play(self):
        if not self.result:
            return
        if self.player.playbackState() == QMediaPlayer.PlayingState:
            self.player.pause()
        else:
            self.player.play()

    def seek(self, t: float):
        self.player.setPosition(int(t * 1000))
        self.wave.set_cursor(t)
        if self.player.playbackState() != QMediaPlayer.PlayingState:
            self.player.play()

    def jump(self, kind: str, offset: float):
        if not self.result:
            return
        s = next((s for s in self.result.sections if s.kind == kind), None)
        if s:
            self.seek(max(s.out_start + offset, 0))

    def on_pos(self, ms: int):
        self.wave.set_cursor(ms / 1000)
        self.update_time(ms)

    def update_time(self, ms: int):
        total = self.result.audio.shape[1] / AU.SR if self.result else 0
        self.time_label.setText(f"{fmt(ms / 1000)} / {fmt(total)}")

    def on_state(self, st):
        self.play_btn.setText("⏸  Pausa" if st == QMediaPlayer.PlayingState else "▶  Escuchar")

    # ------------------------------------------------------------------ exportar
    def export_opts(self) -> X.ExportOptions:
        return X.ExportOptions(out_dir=self.out_dir, ext=self.fmt_box.currentData(),
                               bpm_in_name=self.bpm_name_cb.isChecked(),
                               key_in_name=self.key_name_cb.isChecked(),
                               write_xml=self.xml_cb.isChecked())

    def _confirm_overwrite(self, jobs) -> bool | None:
        o = self.export_opts()
        exist = [it for it, _ in jobs
                 if (Path(o.out_dir) / X.out_name(self.cache_get_track_stub(it), o)).exists()]
        if not exist:
            return False
        r = QMessageBox.question(
            self, "Ya existen",
            f"{len(exist)} archivo(s) ya existen en la carpeta. ¿Reemplazarlos?\n"
            "(«No» los guarda como «nombre (1)»)",
            QMessageBox.Yes | QMessageBox.No | QMessageBox.Cancel)
        if r == QMessageBox.Cancel:
            return None
        return r == QMessageBox.Yes

    def cache_get_track_stub(self, it: Item) -> R.Track:
        return R.Track(it.path, np.zeros((2, 1), np.float32), {}, it.analysis)

    def export_current(self):
        if not self.current or not self.track:
            return
        self._store_params()
        self._run_export([(self.current, self.current.params or self.params())])

    def export_all(self):
        self._store_params()
        jobs = []
        for p, it in self.items.items():
            if it.status in ("lista", "exportada") and it.analysis:
                jobs.append((it, it.params))
        if not jobs:
            QMessageBox.information(self, "Nada que exportar",
                                    "Todavía no hay canciones analizadas.")
            return
        self._run_export(jobs)

    def _run_export(self, jobs):
        if self.exporter and self.exporter.isRunning():
            return
        ow = self._confirm_overwrite(jobs)
        if ow is None:
            return
        opts = self.export_opts()
        opts.overwrite = ow
        self.export_btn.setEnabled(False)
        self.export_all_btn.setEnabled(False)
        self.exporter = ExportWorker(jobs, self.cache, self.model(), opts,
                                     self.preset_box.currentText(), self.lufs_box.currentData())
        self.exporter.progress.connect(lambda p, m: self.prog_label.setText(
            f"{Path(p).stem}: {m}"))
        self.exporter.item_done.connect(self.on_exported)
        self.exporter.failed.connect(lambda p, m: self.prog_label.setText(
            f"Error con {Path(p).stem}: {m}"))
        self.exporter.finished_all.connect(self.on_export_finished)
        self.exporter.start()

    def on_exported(self, path: str, out: str):
        it = self.items.get(path)
        if it:
            it.status = "exportada"
            self._refresh_item(path)
        self.prog_label.setText(f"Guardado: {self._short(out)}")

    def on_export_finished(self, n: int):
        self.export_btn.setEnabled(bool(self.track))
        self.export_all_btn.setEnabled(True)
        if n > 1:
            self.prog_label.setText(f"{n} versiones guardadas en {self._short(self.out_dir)}")


def snap_to_kick(drums: np.ndarray, t: float, window: float) -> float:
    """El ataque de bombo más cercano a t (±window s), para marcar el «1» con precisión."""
    from scipy.signal import butter, sosfiltfilt
    c = int(t * AU.SR)
    w = int(window * AU.SR)
    a, b = max(c - w, 0), min(c + w, drums.shape[1])
    if b - a < 64:
        return t
    x = np.abs(sosfiltfilt(butter(4, 200, "lowpass", fs=AU.SR, output="sos"),
                           drums[:, max(a - 2048, 0):b + 2048].mean(0)))
    off = a - max(a - 2048, 0)
    seg = x[off:off + (b - a)]
    if seg.max() < 1e-4:
        return t
    hop = 16
    n = len(seg) // hop
    env = np.convolve(seg[:n * hop].reshape(n, hop).max(1), np.ones(3) / 3, mode="same")
    i = int(np.argmax(np.diff(env)))
    return (a + (i + 1) * hop) / AU.SR


class App(QApplication):
    """Recibe las canciones soltadas sobre el icono del Dock o «Abrir con»."""

    def __init__(self, argv):
        super().__init__(argv)
        self.window: MainWindow | None = None
        self.early: list[str] = []

    def event(self, ev):
        from PySide6.QtCore import QEvent
        if ev.type() == QEvent.FileOpen:
            f = ev.file()
            if self.window:
                self.window.add_paths([f])
                self.window.raise_()
                self.window.activateWindow()
            else:
                self.early.append(f)
            return True
        return super().event(ev)


def main():
    from PySide6.QtGui import QIcon
    app = App(sys.argv)
    app.setApplicationName("VipLive")
    app.setApplicationDisplayName("VipLive")
    app.setOrganizationName("VipLive")
    icon = Path(__file__).parent / "assets" / "icon.png"
    if icon.exists():
        app.setWindowIcon(QIcon(str(icon)))
    app.setStyleSheet(STYLE)
    w = MainWindow()
    app.window = w
    w.show()
    if app.early:
        w.add_paths(app.early)
    if len(sys.argv) > 1:
        w.add_paths(sys.argv[1:])
    sys.exit(app.exec())
