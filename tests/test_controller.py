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


def test_queue_one_at_a_time(ctl, tmp_path):
    """Las canciones soltadas se preparan de una en una: las demás salen «En cola» y se
    pueden quitar antes de que les toque."""
    a, b, c = songs(tmp_path, "a.mp3", "b.mp3", "c.mp3")
    ctl.add_paths([a, b, c])
    assert [w.paths for w in FakeAnalyzer.made] == [[a]]
    assert [it.status for it in ctl.items] == ["analizando", "pendiente", "pendiente"]
    assert ctl.cur["status"] == "analizando"
    assert subtitle(ctl, 1) == "En cola"
    ctl.removeAt(1)                       # una que espera: se quita y no se prepara
    assert [Path(it.path).name for it in ctl.items] == ["a.mp3", "c.mp3"]
    FakeAnalyzer.made[0].end()
    assert [w.paths for w in FakeAnalyzer.made] == [[a], [c]]
    assert ctl.items[1].status == "analizando"


def test_render_of_previous_song_is_dropped(ctl, tmp_path):
    """Si se cambia de canción mientras se monta la versión de la anterior, ese montaje
    no acaba en la nueva (aún sin preparar): el espacio no debe hacer sonar la otra."""
    ctl.add_paths(songs(tmp_path, "a.mp3", "b.mp3"))
    gen = ctl.gen                         # el montaje que estaba en marcha
    ctl.select(1)
    ctl._rendered(gen, object(), None)
    assert ctl.result is None
    gen = ctl.gen
    ctl.removeAt(1)                       # quitar la abierta también lo descarta
    ctl._rendered(gen, object(), None)
    assert ctl.result is None and ctl.cur["path"].endswith("a.mp3")


def test_remove_song_being_analysed(ctl, tmp_path):
    """La canción que se está preparando también se puede quitar (con la ✕, el menú o
    «Vaciar la lista»); su análisis acaba sin volver a la lista y sigue la siguiente."""
    a, b = songs(tmp_path, "a.mp3", "b.mp3")
    ctl.add_paths([a, b])
    ctl.removeAt(0)
    assert [it.path for it in ctl.items] == [b]
    FakeAnalyzer.made[0].done.emit(a, (None,) * 4)     # llega tarde: no hace nada
    FakeAnalyzer.made[0].end()
    assert FakeAnalyzer.made[-1].paths == [b] and ctl.items[0].status == "analizando"
    ctl.clearList()
    assert ctl.count == 0 and ctl.cur["status"] == "none"


def analysis(bpm=100.0, cam="8A"):
    from viplive import analysis as A
    g = A.Grid(bpm=bpm, t0=0.0)
    return A.Analysis(version=A.ANALYSIS_VERSION, duration=60, grid=g, auto_grid=g,
                      rb_grid=None, rb_dynamic=False, key=None, camelot=cam,
                      key_from_tags=True, tempo_variable=False, tempo_range=None,
                      segments=[], hooks=[], vocal_env=[])


def ready_songs(ctl, tmp_path, *names, bpms=None):
    """Canciones ya «preparadas» (sin audio: solo para la lista)."""
    paths = songs(tmp_path, *names)
    ctl.add_paths(paths, select=False)
    for i, it in enumerate(ctl.items):
        it.status, it.analysis = "lista", analysis(bpms[i] if bpms else 100.0)
    return paths


def test_removing_song_removes_its_mashups(ctl, tmp_path, monkeypatch):
    """Quitar una canción quita los mashups hechos con ella (si no, el mashup se quedaba
    en la lista y desaparecía sin avisar al volver a abrir la app)."""
    monkeypatch.setattr(ctl, "select", lambda i: None)     # sin abrir ni montar nada
    ready_songs(ctl, tmp_path, "a.mp3", "b.mp3", "c.mp3")
    toasts = []
    ctl.toast.connect(toasts.append)
    ctl.makeMashup(0, 1)
    ctl.makeMashup(2, 0)
    assert ctl.count == 5 and sum(bool(it.mash) for it in ctl.items) == 2
    ctl.removeAt(0)                                         # a: está en los dos
    assert [Path(it.path).name for it in ctl.items] == ["b.mp3", "c.mp3"]
    assert "2 mashups" in toasts[-1]


def test_remove_exported_keeps_songs_of_pending_mashup(ctl, tmp_path, monkeypatch):
    monkeypatch.setattr(ctl, "select", lambda i: None)
    ready_songs(ctl, tmp_path, "a.mp3", "b.mp3", "c.mp3")
    ctl.makeMashup(0, 1)
    for i in (0, 2, 3):                                    # a, b y c exportadas
        ctl.items[i].status = "exportada"
    ctl.removeExported()
    assert [Path(it.path).name if not it.mash else "mashup" for it in ctl.items] == \
        ["a.mp3", "mashup", "b.mp3"]
    ctl.clearList()
    assert ctl.count == 0


def test_undo_refreshes_list_row(ctl, tmp_path, monkeypatch):
    """⌘Z de un cambio de tono o tempo también cambia lo que pone en la lista."""
    from viplive import arrange as R
    monkeypatch.setattr(ctl, "select", lambda i: None)
    ready_songs(ctl, tmp_path, "a.mp3", "b.mp3")
    ctl.idx = 0
    ctl.track = object()                    # «abierta» (undo solo mira que lo esté)
    ctl.items[0].params = R.LiveParams()
    monkeypatch.setattr(ctl.render_timer, "start", lambda *a: None)
    changed = []
    ctl.model.dataChanged.connect(lambda a, b, *r: changed.append((a.row(), b.row())))
    ctl.setSemitones(2)
    assert "+2 st" in subtitle(ctl, 0)
    changed.clear()
    ctl.undo()
    assert "st" not in subtitle(ctl, 0)
    assert any(a <= 0 <= b for a, b in changed)


def test_apply_to_all_refreshes_list(ctl, tmp_path, monkeypatch):
    """«Aplicar a todas» con un tempo nuevo: las filas de las demás lo enseñan ya."""
    from viplive import arrange as R
    monkeypatch.setattr(ctl, "select", lambda i: None)
    ready_songs(ctl, tmp_path, "a.mp3", "b.mp3", "c.mp3")
    ctl.makeMashup(1, 2)                    # los mashups no se tocan
    ctl.idx = 0
    ctl.items[0].params = R.LiveParams(target_bpm=104.0)
    changed = []
    ctl.model.dataChanged.connect(lambda a, b, *r: changed.append((a.row(), b.row())))
    ctl.applyToAll()
    assert subtitle(ctl, 1) == "100 → 104 BPM"
    assert all(any(a <= i <= b for a, b in changed) for i in range(ctl.count))
    assert ctl.items[2].mash and ctl.items[2].params is None


def test_mashup_tempo_label_when_base_follows_voice(ctl, tmp_path, monkeypatch):
    """Con «Tempo: el de la voz», lo que cambia es la base: de 128 a 176 (88 contado
    al doble) es +37,5 %, no el +27,3 % que se restaba a la voz."""
    monkeypatch.setattr(ctl, "select", lambda i: None)
    ready_songs(ctl, tmp_path, "voz.mp3", "base.mp3", bpms=[88.0, 128.0])
    ctl.makeMashup(0, 1)
    ctl.idx = 1
    monkeypatch.setattr(ctl.render_timer, "start", lambda *a: None)
    # a más de un 8 %, primero A y luego B (cada una a su tempo; a más de un 30 %, con parón)
    assert ctl.cur["mash"]["structure"] == "seq" and ctl.cur["mash"]["structureAuto"]
    assert ctl.cur["mash"]["tempo"] == "88 → 128 BPM · parón"
    assert ctl.cur["bpm"] == "128"
    assert ctl.item_name(ctl.items[1]).endswith("(Mashup 88-128)")
    ctl.setMashParam("structure", "over")
    assert ctl.item_name(ctl.items[1]).endswith("(Mashup)")
    assert ctl.cur["mash"]["tempo"].startswith("Voz −27,3 %")
    ctl.setMashParam("tempo", "a")
    assert ctl.cur["mash"]["tempo"].startswith("Base +37,5 %")
    assert ctl.cur["bpm"] == "176"


def test_lufs_setting_reaches_mashups(ctl, tmp_path, monkeypatch):
    """Cambiar «Volumen» en Ajustes también vale para los mashups ya hechos (antes se
    quedaban con el volumen que había al crearlos, también al abrir otra sesión)."""
    from viplive import controller as C
    monkeypatch.setattr(ctl, "select", lambda i: None)
    ready_songs(ctl, tmp_path, "a.mp3", "b.mp3")
    ctl.makeMashup(0, 1)
    mash = ctl.items[1]
    assert mash.mash["params"].lufs == C.DEFAULT_LUFS == -8.0    # instalación nueva
    ctl.setOutput("lufs", 1)
    assert mash.mash["params"].lufs == C.LUFS[1][0]
    ctl.save_session()
    ctl.setOutput("lufs", 2)
    c2 = C.Controller()
    c2.lufs_i = 3
    c2.restore_session()
    m2 = next(it for it in c2.items if it.mash)
    assert m2.mash["params"].lufs == C.LUFS[3][0]
    c2.level_timer.stop()


def test_render_failure_is_shown(ctl, tmp_path, monkeypatch):
    """Si no se puede montar la versión, la ventana lo dice (antes se quedaba para
    siempre en «Montando la versión live…»); al volver a montar, el aviso se va."""
    monkeypatch.setattr(ctl, "select", lambda i: None)
    ready_songs(ctl, tmp_path, "a.mp3")
    ctl.idx = 0
    ctl._render_failed(ctl.gen - 1, "viejo")          # de otro montaje: no cuenta
    assert "renderError" not in ctl.cur
    ctl._render_failed(ctl.gen, "no hay voz")
    assert ctl.cur["renderError"] == "no hay voz"
    ctl._start_render()
    assert "renderError" not in ctl.cur


def test_bpm_chip_uses_decimal_comma(ctl, tmp_path, monkeypatch):
    """El chip de BPM ponía «88.03 BPM» y al cambiar el tempo «88,03 → 100 BPM»."""
    from viplive.controller import bpm_text
    assert bpm_text(88.03) == "88,03" and bpm_text(128.0) == "128" and bpm_text(99.5) == "99,5"
    monkeypatch.setattr(ctl, "select", lambda i: None)
    ready_songs(ctl, tmp_path, "a.mp3", bpms=[88.03])
    ctl.idx = 0
    assert ctl.cur["bpm"] == "88,03"


def test_undo_in_mashup(ctl, tmp_path, monkeypatch):
    """⌘Z / ⇧⌘Z también en un mashup: sus opciones y el cambio de voz por base."""
    monkeypatch.setattr(ctl, "select", lambda i: None)
    monkeypatch.setattr(ctl.render_timer, "start", lambda *a: None)
    a, b = ready_songs(ctl, tmp_path, "a.mp3", "b.mp3")
    ctl.makeMashup(0, 1)
    ctl.idx = 1
    ctl.setMashParam("ending", "a")
    ctl.swapMashup()
    m = ctl.items[1]
    assert m.mash["a"].path == b and m.mash["params"].ending == "a"
    ctl.undo()
    assert m.mash["a"].path == a and m.path.endswith(f"{a}|{b}") and m.mash["params"].ending == "a"
    ctl.undo()
    assert m.mash["params"].ending == "b"
    ctl.redo()
    ctl.redo()
    assert m.mash["a"].path == b and m.mash["params"].ending == "a"
    assert ctl.cur["mash"]["voice"] == "b"


def test_session_keeps_songs_whose_file_is_missing(ctl, tmp_path, monkeypatch):
    """Una canción de un disco externo sin conectar no desaparece de la sesión: sale con
    su aviso (y «Reintentar»). Antes se quitaba y, al guardar, se perdía para siempre."""
    from viplive import controller as C
    monkeypatch.setattr(ctl, "select", lambda i: None)
    a, b = ready_songs(ctl, tmp_path, "a.mp3", "b.mp3")
    ctl.makeMashup(0, 1)
    ctl.save_session()
    os.remove(b)
    c2 = C.Controller()
    c2.restore_session()
    assert [it.path for it in c2.items if not it.mash] == [a, b]
    assert any(it.mash for it in c2.items)
    c2.level_timer.stop()
    assert W.failure_text(FileNotFoundError(b), b) == W.MISSING


def test_open_missing_file_marks_row(ctl, tmp_path):
    """Si al abrir una canción ya preparada su archivo ya no está (y no queda en
    memoria), la fila y la ventana lo dicen con un motivo claro."""
    a, b = ready_songs(ctl, tmp_path, "a.mp3", "b.mp3")
    os.remove(b)
    changed = []
    ctl.model.dataChanged.connect(lambda x, y, *r: changed.append((x.row(), y.row())))
    ctl.select(1)
    assert ctl.cur["status"] == "error" and ctl.cur["message"] == W.MISSING
    assert subtitle(ctl, 1) == "No se pudo procesar"
    assert any(x <= 1 <= y for x, y in changed) and ctl.readyCount == 1


def test_mix_row_follows_list_changes(ctl, tmp_path, monkeypatch):
    """El botón «Mezcla» encendido sigue en su pareja aunque se quite una canción de
    arriba (antes se quedaba en el número de fila y se encendía en otra)."""
    monkeypatch.setattr(ctl, "select", lambda i: None)
    monkeypatch.setattr(C_MixWorker(), "start", lambda self: None)
    a, b, c = ready_songs(ctl, tmp_path, "a.mp3", "b.mp3", "c.mp3")
    ctl.mixWithNext(1)                    # b → c
    assert ctl.mix["state"] == "loading" and ctl.mix["row"] == 1
    ctl.removeAt(0)
    assert ctl.mix["state"] == "loading" and ctl.mix["row"] == 0
    ctl.stopMix()


def C_MixWorker():
    from viplive import controller as C
    return C.MixWorker


def test_shutdown_reports_running_threads(ctl):
    """Al cerrar con algo en marcha, shutdown() lo dice para no destruir hilos vivos
    (Qt aborta: «QThread: Destroyed while thread is still running»)."""
    import time
    from PySide6.QtCore import QThread

    class Slow(QThread):
        def run(self):
            while not self.isInterruptionRequested():
                time.sleep(0.01)
            time.sleep(0.3)

    t = Slow()
    ctl.renderers.add(t)
    t.start()
    assert ctl.shutdown(wait_ms=50) is False
    assert ctl.shutdown(wait_ms=3000) is True
    t.wait()


def test_models_notice_once_for_the_queue(ctl, tmp_path):
    """Con la cola de una en una, el aviso de la primera descarga de modelos sale una
    vez y no con cada canción."""
    toasts = []
    ctl.toast.connect(toasts.append)
    ctl.add_paths(songs(tmp_path, "a.mp3", "b.mp3"))
    w = FakeAnalyzer.made[0]
    assert w.warned is False
    w.notice.emit("Primera vez: descargando…")
    w.end()
    assert FakeAnalyzer.made[1].warned is True and toasts == ["Primera vez: descargando…"]


def test_kinds_and_short_styles(ctl):
    """El selector tiene tres tipos (la X pasa por ellos); la Corta recuerda si era la
    seguida (de serie) o la de salto."""
    from viplive import controller as C
    assert C.KINDS == ["live", "extended", "short"]
    assert "Open Show" not in C.R.PRESETS
    ctl.setKind("short")
    assert ctl.default_preset == "Short Edit"
    ctl.setPreset("Short Edit con salto")
    ctl.setKind("live")
    ctl.setKind("short")
    assert ctl.default_preset == "Short Edit con salto"
    seen = []
    for _ in range(3):
        ctl.toggleKind()
        seen.append(C.R.PRESETS[ctl.default_preset].get("kind", "live"))
    assert seen == ["live", "extended", "short"]
    names = {p["name"]: p["kind"] for p in ctl.presets}
    assert "Open Show" not in names and names["Short Edit con salto"] == "short"


def role(c, i, name):
    m = c.model
    return m.data(m.index(i), Qt.UserRole + m.ROLES.index(name))


def test_mix_skips_mashup_rows(ctl, tmp_path, monkeypatch):
    """Un mashup sale justo debajo de la canción de su voz: la «Mezcla» de esa canción
    sigue siendo con la siguiente canción (se salta el mashup), no se corta."""
    monkeypatch.setattr(ctl, "select", lambda i: None)
    monkeypatch.setattr(C_MixWorker(), "start", lambda self: None)
    a, b, c = ready_songs(ctl, tmp_path, "a.mp3", "b.mp3", "c.mp3")
    ctl.makeMashup(0, 1)
    assert [bool(it.mash) for it in ctl.items] == [False, True, False, False]
    assert role(ctl, 0, "mix") == 2 and role(ctl, 0, "mixTo") == "b"
    assert role(ctl, 1, "mix") == 0                       # el mashup no mezcla
    assert role(ctl, 2, "mix") == 2 and role(ctl, 2, "mixTo") == ""   # la de justo debajo
    assert role(ctl, 3, "mix") == 0                       # la última
    toasts = []
    ctl.toast.connect(toasts.append)
    ctl.mixWithNext(0)
    assert ctl.mix["state"] == "loading" and ctl.mix["row"] == 0 and not toasts
    assert ctl._mix["pathA"] == a and ctl._mix["pathB"] == b
    ctl.stopMix()
    ctl.mixWithNext(1)                                    # desde el mashup: no
    assert ctl.mix["state"] == "idle" and "mashup" in toasts[-1]
    # si b deja de estar lista, el botón de a (dos filas más arriba) se entera
    changed = []
    ctl.model.dataChanged.connect(lambda tl, br, *r: changed.append((tl.row(), br.row())))
    ctl.items[2].status = "analizando"
    ctl.model.changed(2)
    assert changed[-1][0] == 0 and role(ctl, 0, "mix") == 1


class FakeExporter:
    def __init__(self, jobs):
        self.jobs, self.skipped, self.asked = jobs, 0, False
        self.n_stems = 0

    def isRunning(self):
        return True

    def isInterruptionRequested(self):
        return self.asked

    def requestInterruption(self):
        self.asked = True

    def wait(self, *a):
        return True


def test_export_row_spinner_and_cancel(ctl, tmp_path, monkeypatch):
    """La canción que se exporta lleva su ruedita y «Exportando…» en la lista; cancelar
    vacía la cola (también lo que esperaba turno), lo dice abajo y al terminar avisa de
    cuántas se guardaron."""
    monkeypatch.setattr(ctl, "select", lambda i: None)
    a, b, c = ready_songs(ctl, tmp_path, "a.mp3", "b.mp3", "c.mp3")
    ex = FakeExporter([(it, None) for it in ctl.items])
    ctl.exporter = ex
    ctl.export_wait.append(([(ctl.items[2], None)], False))
    ctl._export_progress(b, "Exportando…")
    assert role(ctl, 1, "exporting") and not role(ctl, 0, "exporting")
    assert subtitle(ctl, 1) == "Exportando…"
    assert ctl.busy and ctl.busyText == "Exportando 1 de 3…"
    ctl.cancelExport()
    assert ex.asked and ctl.export_wait == []
    assert ctl.busyText.startswith("Cancelando")
    toasts = []
    ctl.toast.connect(toasts.append)
    ex.skipped = 2
    monkeypatch.setattr(ex, "isRunning", lambda: False)
    ctl._export_finished(1)
    assert toasts == ["Exportación cancelada: 1 guardada y 2 sin exportar"]
    assert not role(ctl, 1, "exporting") and ctl.export_path == ""


def test_export_worker_stops_between_songs(tmp_path, monkeypatch):
    """Al cancelar, la que se está guardando termina y las siguientes no empiezan."""
    from viplive import arrange as R
    QApplication.instance() or QApplication([])
    made = []

    def fake_export(t, p, o, result=None):
        out = Path(o.out_dir) / f"{len(made)}.mp3"
        out.write_bytes(b"x")
        made.append(out)
        w.requestInterruption()             # se cancela mientras se guarda la primera
        return out

    class Cache:
        def get(self, it, model):
            return object()

    monkeypatch.setattr(W.X, "export", fake_export)
    monkeypatch.setattr(W, "last_result", lambda *a: None)
    items = [W.Item(str(tmp_path / f"{k}.mp3")) for k in range(3)]
    w = W.ExportWorker([(it, R.LiveParams()) for it in items], Cache(), "m",
                       W.X.ExportOptions(out_dir=str(tmp_path)), "x", None)
    done, finished = [], []
    w.item_done.connect(lambda *a: done.append(a), Qt.DirectConnection)
    w.finished_all.connect(finished.append, Qt.DirectConnection)
    w.start()
    assert w.wait(10000)
    assert len(made) == 1 and len(done) == 1 and finished == [1] and w.skipped == 2


def test_old_session_keeps_old_short_and_mashup(ctl, tmp_path, monkeypatch):
    """Una sesión de antes de mejoras-7 se abre como sonaba: su corta personalizada era la
    del salto (sin short_style, ahora sería la seguida) y su mashup era la voz de A sobre
    B, sin compases sin graves y con B entera (sin structure, ahora podría pasar a
    «Primero A, luego B»)."""
    from viplive import controller as C
    monkeypatch.setattr(ctl, "select", lambda i: None)
    a, b = ready_songs(ctl, tmp_path, "a.mp3", "b.mp3")
    import json
    from dataclasses import asdict
    from viplive import arrange as R
    old_p = {k: v for k, v in asdict(R.LiveParams(**R.PRESETS["Short Edit"])).items()
             if k not in ("short_style", "body_cut", "beat_stop", "pool_levels", "intro_bass",
                     "hype_intro")}
    old_m = {"intro_bars": 8, "vocal_start": "voice", "a_bars": 0, "ending": "b",
             "tempo": "b", "outro_bars": 8, "shift": None, "vocal_db": 0.0,
             "clean_vocals": True, "lufs": None, "trim_start": None, "trim_end": None}
    C.SESSION.write_text(json.dumps({"version": 1, "selected": 0, "items": [
        {"path": a, "preset": "Short Edit", "custom": True, "params": old_p},
        {"path": b, "preset": "Hype (con efectos)", "custom": False},
        {"path": f"{C.MASH_PREFIX}{a}|{b}", "mash": {"a": a, "b": b, "params": old_m}}]}))
    c2 = C.Controller()
    c2.restore_session()
    song = next(it for it in c2.items if it.path == a)
    assert W.params_from(song.saved).short_style == "jump"
    m = next(it for it in c2.items if it.mash)
    mp = m.mash["params"]
    assert (mp.structure, mp.drop_bars, mp.max_len) == ("over", 0, 0)
    c2.level_timer.stop()
    # lo de ahora (con short_style y structure) se queda como está
    assert W.params_from({**old_p, "short_style": "pool"}).short_style == "pool"


def test_apply_to_all_other_style_redoes_song_specific(ctl, tmp_path, monkeypatch):
    """«Aplicar a todas» un Clásico tocado a una canción que estaba en Extended: no se
    queda con lo de cada canción del Extended (0 compases a capela): se rehace con el
    estilo nuevo al abrirla y encima van los ajustes copiados. Con el mismo estilo, sus
    ajustes se cambian directamente, como antes."""
    from viplive import arrange as R
    monkeypatch.setattr(ctl, "select", lambda i: None)
    ready_songs(ctl, tmp_path, "a.mp3", "b.mp3", "c.mp3")
    clasico = "Live Mashup (como tus ejemplos)"
    a, b, c = ctl.items
    a.preset, a.custom = clasico, True
    a.params = R.LiveParams(**{**R.PRESETS[clasico], "intro_bars": 12, "acapella_bars": 4})
    b.preset = "Extended"
    b.params = R.LiveParams(**R.PRESETS["Extended"], trim_start=2)
    c.preset = clasico
    c.params = R.LiveParams(**{**R.PRESETS[clasico], "acapella_bars": 6})
    ctl.idx = 0
    ctl.applyToAll()
    assert b.params is None and b.preset == clasico
    assert b.overrides["intro_bars"] == 12 and b.overrides["kind"] == "live"
    assert "acapella_bars" not in b.overrides and b.overrides["trim_start"] == 2
    assert c.params.intro_bars == 12 and c.params.acapella_bars == 6


def test_old_open_show_session_falls_back():
    """El Open Show se quitó: una canción guardada así se abre con su estilo de serie."""
    from viplive import workers as W
    assert W.params_from({"kind": "openshow", "intro_bars": 16}) is None
    assert W.params_from({"kind": "extended"}).kind == "extended"
