"""Ventana de VipLive: arrastras una canción y sale su versión «live mashup»."""

from __future__ import annotations

import sys
import tempfile
import traceback
from pathlib import Path

import numpy as np
from PySide6.QtCore import Qt, QThread, QTimer, QUrl, Signal, QRectF
from PySide6.QtGui import QColor, QPainter, QPen, QFont, QPainterPath
from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QFileDialog, QFrame, QGridLayout, QHBoxLayout,
    QLabel, QMainWindow, QMessageBox, QProgressBar, QPushButton, QSpinBox, QDoubleSpinBox,
    QVBoxLayout, QWidget, QSizePolicy,
)

from . import engine as E

AUDIO_EXT = {".mp3", ".wav", ".aiff", ".aif", ".flac", ".m4a", ".aac", ".ogg", ".opus", ".alac"}
MODELS = [("Alta calidad (recomendado)", "htdemucs_ft"), ("Rápida", "htdemucs")]
FORMATS = [("MP3 320 kbps", ".mp3"), ("WAV 24 bits", ".wav"), ("AIFF 24 bits", ".aiff"),
           ("FLAC", ".flac")]

COLORS = {
    E.INTRO: QColor("#3aa0ff"),
    E.ACAPELLA: QColor("#b061ff"),
    E.FULL: QColor("#9aa3ad"),
    E.OUTRO: QColor("#ff5fa2"),
    E.TAIL: QColor("#ff5fa2"),
}

STYLE = """
QWidget { background: #15171c; color: #e8eaed; font-size: 13px; }
QLabel, QCheckBox { background: transparent; }
QLabel#title { font-size: 22px; font-weight: 700; }
QLabel#sub { color: #8b93a1; }
QLabel#info { color: #c9ced6; font-size: 14px; }
QFrame#card { background: #1d2027; border-radius: 10px; }
QPushButton { background: #2a2f39; border: none; border-radius: 6px; padding: 7px 14px; }
QPushButton:hover { background: #353b47; }
QPushButton:disabled { color: #5b6270; }
QPushButton#primary { background: #b061ff; color: white; font-weight: 600; }
QPushButton#primary:hover { background: #c07fff; }
QPushButton#primary:disabled { background: #3b2d52; color: #8a7aa3; }
QSpinBox, QDoubleSpinBox, QComboBox { background: #262a33; border: 1px solid #333a46;
    border-radius: 5px; padding: 3px 6px; min-width: 64px; }
QProgressBar { background: #262a33; border: none; border-radius: 4px; height: 8px;
    text-align: center; }
QProgressBar::chunk { background: #b061ff; border-radius: 4px; }
QCheckBox::indicator { width: 16px; height: 16px; }
"""


def fmt(t: float) -> str:
    t = max(t, 0)
    return f"{int(t // 60)}:{int(t % 60):02d}"


# --------------------------------------------------------------------------- trabajo en 2º plano

class LoadWorker(QThread):
    progress = Signal(str, float)
    done = Signal(object, object, object)      # stems, analysis, path
    failed = Signal(str)

    def __init__(self, path: str, model: str):
        super().__init__()
        self.path, self.model = path, model

    def run(self):
        try:
            self.progress.emit("Leyendo el audio…", 0.0)
            audio = E.decode(self.path)
            stems = E.separate(self.path, audio, self.model, self.progress.emit)
            a = E.load_or_analyze(self.path, stems, self.model, self.progress.emit)
            self.done.emit(stems, a, self.path)
        except Exception as e:
            traceback.print_exc()
            self.failed.emit(f"{type(e).__name__}: {e}")


class ExportWorker(QThread):
    done = Signal(str)
    failed = Signal(str)

    def __init__(self, audio, out_path, source, bpm):
        super().__init__()
        self.args = (audio, out_path, source, bpm)

    def run(self):
        audio, out_path, source, bpm = self.args
        try:
            E.encode(audio, out_path, source=source, title_suffix=" (Live Mashup)", bpm=bpm)
            self.done.emit(out_path)
        except Exception as e:
            self.failed.emit(str(e))


# --------------------------------------------------------------------------- forma de onda

class Waveform(QWidget):
    seek = Signal(float)

    def __init__(self):
        super().__init__()
        self.setMinimumHeight(170)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.peaks: np.ndarray | None = None     # (n,) 0..1
        self.duration = 0.0
        self.sections: list[E.Section] = []
        self.cursor = 0.0
        self.bpm = 0.0
        self.setCursor(Qt.PointingHandCursor)

    def set_audio(self, audio: np.ndarray, sections):
        mono = np.abs(audio).max(0)
        n = 1600
        L = len(mono) // n * n
        self.peaks = mono[:L].reshape(n, -1).max(1) if L else np.zeros(n)
        self.peaks = self.peaks / (self.peaks.max() + 1e-9)
        self.duration = audio.shape[1] / E.SR
        self.sections = sections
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
        if self.peaks is None or not self.duration:
            p.setPen(QColor("#5b6270"))
            p.drawText(self.rect(), Qt.AlignCenter, "Arrastra aquí una canción")
            return
        x_of = lambda t: t / self.duration * w
        top = 22
        mid = top + (h - top) / 2
        amp = (h - top) / 2 - 4

        blocks: list[list] = []   # [kind, inicio, fin, notas]
        for s in self.sections:
            c = QColor(COLORS[s.kind])
            c.setAlpha(28)
            x0, x1 = x_of(s.out_start), x_of(s.out_start + s.length)
            p.fillRect(QRectF(x0, top, x1 - x0, h - top), c)
            if blocks and blocks[-1][0] == s.kind:
                blocks[-1][2] = s.out_start + s.length
                if s.note == "entra el bajo":
                    p.setPen(QPen(COLORS[s.kind], 1, Qt.DashLine))
                    p.drawLine(int(x0), top, int(x0), h)
            elif s.kind != E.TAIL:
                blocks.append([s.kind, s.out_start, s.out_start + s.length])
        f = QFont()
        f.setPointSize(10)
        f.setBold(True)
        p.setFont(f)
        for kind, t0, t1 in blocks:
            x0, x1 = x_of(t0), x_of(t1)
            p.setPen(COLORS[kind])
            p.drawText(QRectF(x0 + 4, 2, max(x1 - x0 - 6, 0), 18),
                       Qt.AlignLeft | Qt.AlignVCenter, E.SECTION_NAMES[kind])
            p.setPen(QPen(COLORS[kind], 1))
            p.drawLine(int(x0), top, int(x0), h)

        n = len(self.peaks)
        for i in range(w):
            j = int(i / w * n)
            t = i / w * self.duration
            sec = next((s for s in self.sections if s.out_start <= t < s.out_start + s.length),
                       None)
            p.setPen(COLORS[sec.kind] if sec else QColor("#9aa3ad"))
            v = self.peaks[j] * amp
            p.drawLine(i, int(mid - v), i, int(mid + v))

        x = x_of(self.cursor)
        p.setPen(QPen(QColor("white"), 2))
        p.drawLine(int(x), top, int(x), h)


# --------------------------------------------------------------------------- ventana

class DropFrame(QFrame):
    dropped = Signal(str)

    def __init__(self):
        super().__init__()
        self.setAcceptDrops(True)

    def dragEnterEvent(self, ev):
        if ev.mimeData().hasUrls() and any(
                Path(u.toLocalFile()).suffix.lower() in AUDIO_EXT for u in ev.mimeData().urls()):
            ev.acceptProposedAction()

    def dropEvent(self, ev):
        for u in ev.mimeData().urls():
            f = u.toLocalFile()
            if Path(f).suffix.lower() in AUDIO_EXT:
                self.dropped.emit(f)
                break


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("VipLive · Live Mashup")
        self.resize(1000, 640)
        self.path: str | None = None
        self.stems = None
        self.analysis: E.Analysis | None = None
        self.auto_analysis: E.Analysis | None = None
        self.audio: np.ndarray | None = None
        self.sections: list[E.Section] = []
        self.worker = None
        self.tmpdir = tempfile.TemporaryDirectory(prefix="viplive-")
        self.preview_n = 0
        self._building = False

        root = DropFrame()
        root.dropped.connect(self.load)
        self.setCentralWidget(root)
        lay = QVBoxLayout(root)
        lay.setContentsMargins(20, 16, 20, 16)
        lay.setSpacing(12)

        # Cabecera
        head = QHBoxLayout()
        tl = QVBoxLayout()
        t = QLabel("VipLive")
        t.setObjectName("title")
        s = QLabel("Arrastra una canción: empieza con melodía y voz a capela, entra el tema, "
                   "y acaba a capela.")
        s.setObjectName("sub")
        tl.addWidget(t)
        tl.addWidget(s)
        head.addLayout(tl, 1)
        self.model_box = QComboBox()
        for name, _ in MODELS:
            self.model_box.addItem(name)
        head.addWidget(QLabel("Separación:"))
        head.addWidget(self.model_box)
        b = QPushButton("Abrir canción…")
        b.clicked.connect(self.open_dialog)
        head.addWidget(b)
        lay.addLayout(head)

        # Info + progreso
        self.info = QLabel("Ninguna canción cargada")
        self.info.setObjectName("info")
        lay.addWidget(self.info)
        self.prog = QProgressBar()
        self.prog.setRange(0, 1000)
        self.prog.setTextVisible(False)
        self.prog.hide()
        self.prog_label = QLabel("")
        self.prog_label.setObjectName("sub")
        lay.addWidget(self.prog_label)
        lay.addWidget(self.prog)

        # Forma de onda + transporte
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
        for txt, fn in (("Ir a la entrada", lambda: self.jump(E.FULL, -6)),
                        ("Ir al final", lambda: self.jump(E.OUTRO, -6))):
            bb = QPushButton(txt)
            bb.clicked.connect(fn)
            tr.addWidget(bb)
        self.time_label = QLabel("0:00 / 0:00")
        tr.addWidget(self.time_label)
        tr.addStretch(1)
        cl.addLayout(tr)
        lay.addWidget(card, 1)

        # Controles
        ctl = QFrame()
        ctl.setObjectName("card")
        g = QGridLayout(ctl)
        g.setContentsMargins(16, 12, 16, 12)
        g.setHorizontalSpacing(14)
        g.setVerticalSpacing(8)

        def spin(lo, hi, val, step=1):
            sp = QSpinBox()
            sp.setRange(lo, hi)
            sp.setValue(val)
            sp.setSingleStep(step)
            sp.valueChanged.connect(self.schedule_render)
            return sp

        def dot(kind):
            l = QLabel("●")
            l.setStyleSheet(f"color: {COLORS[kind].name()}; font-size: 16px;")
            return l

        self.intro_sp = spin(0, 32, 8)
        self.acap_sp = spin(0, 32, 8)
        self.outro_sp = spin(0, 32, 8)
        self.bass_cb = QCheckBox("El bajo entra en la 2.ª mitad")
        self.bass_cb.setChecked(True)
        self.bass_cb.toggled.connect(self.schedule_render)
        self.outro_mel_cb = QCheckBox("Con melodía")
        self.outro_mel_cb.toggled.connect(self.schedule_render)
        self.start_sp = spin(1, 999, 1)
        self.end_sp = spin(1, 999, 1)
        self.start_lbl, self.end_lbl = QLabel(), QLabel()
        for l in (self.start_lbl, self.end_lbl):
            l.setObjectName("sub")

        r = 0
        g.addWidget(dot(E.INTRO), r, 0)
        g.addWidget(QLabel("Intro melódica"), r, 1)
        g.addWidget(self.intro_sp, r, 2)
        g.addWidget(QLabel("compases"), r, 3)
        g.addWidget(QLabel("La voz empieza en el compás"), r, 5)
        g.addWidget(self.start_sp, r, 6)
        g.addWidget(self.start_lbl, r, 7)
        r += 1
        g.addWidget(dot(E.ACAPELLA), r, 0)
        g.addWidget(QLabel("Voz + melodía"), r, 1)
        g.addWidget(self.acap_sp, r, 2)
        g.addWidget(QLabel("compases"), r, 3)
        g.addWidget(self.bass_cb, r, 4)
        g.addWidget(QLabel("La voz acaba en el compás"), r, 5)
        g.addWidget(self.end_sp, r, 6)
        g.addWidget(self.end_lbl, r, 7)
        r += 1
        g.addWidget(dot(E.OUTRO), r, 0)
        g.addWidget(QLabel("Final a capela"), r, 1)
        g.addWidget(self.outro_sp, r, 2)
        g.addWidget(QLabel("compases"), r, 3)
        g.addWidget(self.outro_mel_cb, r, 4)

        # Tempo y compás
        self.bpm_sp = QDoubleSpinBox()
        self.bpm_sp.setRange(40, 250)
        self.bpm_sp.setDecimals(2)
        self.bpm_sp.setKeyboardTracking(False)
        self.bpm_sp.valueChanged.connect(self.bpm_changed)
        g.addWidget(QLabel("BPM"), r, 5)
        bh = QHBoxLayout()
        bh.addWidget(self.bpm_sp)
        for txt, f in (("×2", 2.0), ("÷2", 0.5)):
            bb = QPushButton(txt)
            bb.setFixedWidth(40)
            bb.clicked.connect(lambda _=False, f=f: self.bpm_sp.setValue(self.bpm_sp.value() * f))
            bh.addWidget(bb)
        g.addLayout(bh, r, 6, 1, 2)
        r += 1
        g.addWidget(QLabel("¿El «1» del compás no cae bien?"), r, 5)
        nh = QHBoxLayout()
        for txt, d in (("◀ 1 pulso", -1), ("1 pulso ▶", 1)):
            bb = QPushButton(txt)
            bb.clicked.connect(lambda _=False, d=d: self.nudge(d))
            nh.addWidget(bb)
        rs = QPushButton("Restablecer")
        rs.clicked.connect(self.reset_auto)
        nh.addWidget(rs)
        g.addLayout(nh, r, 6, 1, 2)
        g.setColumnStretch(4, 1)
        lay.addWidget(ctl)

        # Exportar
        ex = QHBoxLayout()
        ex.addStretch(1)
        self.fmt_box = QComboBox()
        for name, _ in FORMATS:
            self.fmt_box.addItem(name)
        ex.addWidget(self.fmt_box)
        self.export_btn = QPushButton("Exportar versión live")
        self.export_btn.setObjectName("primary")
        self.export_btn.clicked.connect(self.export)
        ex.addWidget(self.export_btn)
        lay.addLayout(ex)

        # Reproductor
        self.player = QMediaPlayer()
        self.audio_out = QAudioOutput()
        self.player.setAudioOutput(self.audio_out)
        self.player.positionChanged.connect(self.on_pos)
        self.player.playbackStateChanged.connect(self.on_state)

        self.render_timer = QTimer(singleShot=True, interval=180)
        self.render_timer.timeout.connect(self.do_render)
        self.set_enabled(False)

    # ------------------------------------------------------------------ carga
    def set_enabled(self, on: bool):
        for w in (self.intro_sp, self.acap_sp, self.outro_sp, self.bass_cb, self.outro_mel_cb,
                  self.start_sp, self.end_sp, self.bpm_sp, self.play_btn, self.export_btn):
            w.setEnabled(on)

    def open_dialog(self):
        f, _ = QFileDialog.getOpenFileName(
            self, "Elige una canción", str(Path.home() / "Downloads"),
            "Audio (" + " ".join(f"*{e}" for e in sorted(AUDIO_EXT)) + ")")
        if f:
            self.load(f)

    def load(self, path: str):
        if self.worker and self.worker.isRunning():
            return
        self.player.stop()
        self.set_enabled(False)
        self.path = path
        self.info.setText(Path(path).name)
        self.prog.show()
        self.prog.setValue(0)
        model = MODELS[self.model_box.currentIndex()][1]
        self.worker = LoadWorker(path, model)
        self.worker.progress.connect(self.on_progress)
        self.worker.done.connect(self.on_loaded)
        self.worker.failed.connect(self.on_failed)
        self.worker.start()

    def on_progress(self, msg: str, frac: float):
        self.prog_label.setText(msg)
        self.prog.setValue(int(frac * 1000))

    def on_failed(self, msg: str):
        self.prog.hide()
        self.prog_label.setText("")
        QMessageBox.critical(self, "No se pudo procesar", msg)

    def on_loaded(self, stems, a: E.Analysis, path: str):
        self.prog.hide()
        self.prog_label.setText("")
        self.stems = stems
        self.auto_analysis = a
        self.apply_analysis(a, reset=True)
        self.set_enabled(True)

    def apply_analysis(self, a: E.Analysis, reset: bool):
        self.analysis = a
        nb = len(a.bar_times) - 1
        self._building = True
        self.bpm_sp.setValue(round(a.bpm, 2))
        self.start_sp.setRange(1, nb)
        self.end_sp.setRange(1, nb)
        prm = E.default_params(a, self.stems)
        self.start_sp.setValue(prm.start_bar + 1)
        self.end_sp.setValue(prm.end_bar)
        if reset:
            self.acap_sp.setValue(prm.acapella_bars)
        self._building = False
        self.info.setText(f"{Path(self.path).name}   ·   {a.bpm:.1f} BPM   ·   {fmt(a.duration)}")
        self.do_render()

    def bpm_changed(self, v: float):
        if self._building or not self.analysis or abs(v - self.analysis.bpm) < 1e-3:
            return
        self.apply_analysis(E.set_bpm(self.analysis, self.stems["vocals"], v), reset=False)

    def nudge(self, d: int):
        if self.analysis:
            self.apply_analysis(E.shift_downbeat(self.analysis, self.stems["vocals"], d),
                                reset=False)

    def reset_auto(self):
        if self.auto_analysis:
            self.apply_analysis(self.auto_analysis, reset=True)

    # ------------------------------------------------------------------ montaje
    def params(self) -> E.LiveParams:
        return E.LiveParams(
            start_bar=self.start_sp.value() - 1, end_bar=self.end_sp.value(),
            intro_bars=self.intro_sp.value(), acapella_bars=self.acap_sp.value(),
            bass_second_half=self.bass_cb.isChecked(), outro_bars=self.outro_sp.value(),
            outro_melody=self.outro_mel_cb.isChecked())

    def schedule_render(self):
        if not self._building and self.analysis:
            self.render_timer.start()

    def do_render(self):
        if not self.analysis:
            return
        a = self.analysis
        bt = a.bar_times
        self.start_lbl.setText(fmt(bt[min(self.start_sp.value() - 1, len(bt) - 1)]))
        self.end_lbl.setText(fmt(bt[min(self.end_sp.value(), len(bt) - 1)]))
        self.audio, self.sections = E.render(self.stems, a, self.params())
        self.wave.set_audio(self.audio, self.sections)

        # Recarga la escucha previa en el mismo punto.
        import soundfile as sf
        was_playing = self.player.playbackState() == QMediaPlayer.PlayingState
        pos = self.player.position()
        self.preview_n += 1
        f = Path(self.tmpdir.name) / f"preview{self.preview_n % 2}.wav"
        self.player.stop()
        self.player.setSource(QUrl())
        sf.write(f, self.audio.T, E.SR, subtype="PCM_16")
        self.player.setSource(QUrl.fromLocalFile(str(f)))
        self.player.setPosition(min(pos, int(self.audio.shape[1] / E.SR * 1000)))
        if was_playing:
            self.player.play()
        self.update_time(pos)

    # ------------------------------------------------------------------ escucha
    def toggle_play(self):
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
        s = next((s for s in self.sections if s.kind == kind), None)
        if s:
            self.seek(max(s.out_start + offset, 0))

    def on_pos(self, ms: int):
        self.wave.set_cursor(ms / 1000)
        self.update_time(ms)

    def update_time(self, ms: int):
        total = self.audio.shape[1] / E.SR if self.audio is not None else 0
        self.time_label.setText(f"{fmt(ms / 1000)} / {fmt(total)}")

    def on_state(self, st):
        self.play_btn.setText("⏸  Pausa" if st == QMediaPlayer.PlayingState else "▶  Escuchar")

    # ------------------------------------------------------------------ exportar
    def export(self):
        if self.audio is None:
            return
        ext = FORMATS[self.fmt_box.currentIndex()][1]
        src = Path(self.path)
        name = f"{src.stem} (Live Mashup) [{round(self.analysis.bpm)}]{ext}"
        out, _ = QFileDialog.getSaveFileName(self, "Guardar versión live", str(src.parent / name))
        if not out:
            return
        if Path(out).suffix.lower() != ext:
            out += ext
        self.export_btn.setEnabled(False)
        self.export_btn.setText("Exportando…")
        self.exporter = ExportWorker(self.audio.copy(), out, self.path, self.analysis.bpm)
        self.exporter.done.connect(self.on_exported)
        self.exporter.failed.connect(lambda m: (self.on_exported(None),
                                                QMessageBox.critical(self, "Error", m)))
        self.exporter.start()

    def on_exported(self, out):
        self.export_btn.setEnabled(True)
        self.export_btn.setText("Exportar versión live")
        if out:
            self.prog_label.setText(f"Guardado: {out}")


def main():
    app = QApplication(sys.argv)
    app.setApplicationName("VipLive")
    app.setStyleSheet(STYLE)
    w = MainWindow()
    w.show()
    if len(sys.argv) > 1:
        w.load(sys.argv[1])
    sys.exit(app.exec())
