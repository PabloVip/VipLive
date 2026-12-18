"""Carpeta vigilada: qué archivos nuevos se procesan y cuándo han terminado de llegar.
La parte pura no necesita Qt; la de Qt se salta si no está PySide6."""

import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from viplive import watch as W  # noqa: E402


class Clock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


def write(p: Path, n: int = 100):
    p.parent.mkdir(parents=True, exist_ok=True)
    with open(p, "ab") as f:
        f.write(b"x" * n)


@pytest.mark.parametrize("name", [
    "Tema (Live Mashup).mp3", "Tema (Live Mashup) [128].mp3",
    "Tema (Extended) [128] [8A].wav", "Tema (Short Edit) [96.5].aiff",
    "Tema (Live Mashup) [128] (2).mp3", "Tema (Acapella) [100].flac",
    "Tema (Instrumental).mp3", "Tema (Hype Intro + Acapella Out) [100].mp3",
    # mashups y pistas separadas (antes se volvían a procesar como canciones nuevas)
    "A x B (Mashup) [94].mp3", "A x B (Mashup 97-126) [126].mp3", "Tema (Vocals) [100].wav",
    "Tema (Melody).mp3", "Tema (Open Show) [128].mp3",
])
def test_export_names_are_skipped(name):
    assert W.is_export_name(name)
    assert not W.is_candidate(f"/m/in/{name}", "/m/in", "/m/in")   # exporta ahí mismo


@pytest.mark.parametrize("name", [
    "Tema (Extended Mix).mp3", "Tema (Live Mashup Remix).mp3", "Tema (Clean).m4a",
    "Tema [128] [8A].wav", "Extended (Live Mashup) Intro.mp3", "Tema (Intro Edit).flac",
    "Mini Mini X Vibora (Mashup By Rh).wav",
])
def test_pool_names_are_kept(name):
    assert not W.is_export_name(name)
    assert W.is_candidate(f"/m/in/{name}", "/m/in", "/m/out")


def test_candidate_extensions_hidden_and_output():
    ok = lambda p, out="/m/out": W.is_candidate(p, "/m/in", out)
    for ext in (".mp3", ".wav", ".aiff", ".aif", ".flac", ".m4a", ".MP3"):
        assert ok("/m/in/a" + ext)
    for name in ("a.crdownload", "a.mp3.download", "a.part", "a.txt", "a.xml", "._a.mp3",
                 ".a.mp3"):
        assert not ok("/m/in/" + name)
    # la carpeta de salida dentro de la vigilada: lo de dentro no cuenta
    assert not ok("/m/in/VipLive/b.mp3", "/m/in/VipLive")
    assert ok("/m/in/VipLiveX/b.mp3", "/m/in/VipLive")      # solo esa carpeta
    # la misma carpeta para todo: valen los originales (las versiones, por el nombre)
    assert ok("/m/in/b.mp3", "/m/in")
    assert not ok("/m/in/b (Live Mashup).mp3", "/m/in")
    # vigilar una subcarpeta de la de salida
    assert W.is_candidate("/m/out/pool/b.mp3", "/m/out/pool", "/m/out")


def test_settle_waits_until_size_is_stable():
    pend, ready = W.settle({}, {"a": (10, 1.0)}, now=0.0)
    assert ready == [] and pend["a"] == ((10, 1.0), 0.0)
    pend, ready = W.settle(pend, {"a": (20, 2.0)}, now=1.5)      # sigue creciendo
    assert ready == [] and pend["a"][1] == 1.5
    pend, ready = W.settle(pend, {"a": (20, 2.0)}, now=3.0)      # 1,5 s quieto: aún no
    assert ready == []
    pend, ready = W.settle(pend, {"a": (20, 2.0)}, now=3.6)
    assert ready == ["a"] and "a" not in pend
    # vacío (aún sin datos): no se da por terminado
    pend, ready = W.settle({}, {"b": (0, 1.0)}, now=0.0)
    pend, ready = W.settle(pend, {"b": (0, 1.0)}, now=10.0)
    assert ready == [] and "b" in pend
    # desaparece (descarga cancelada o renombrada): se olvida
    pend, ready = W.settle(pend, {}, now=11.0)
    assert pend == {} and ready == []


def test_scan_depth_and_hidden(tmp_path):
    write(tmp_path / "a.mp3")
    write(tmp_path / "pack" / "b.mp3")
    write(tmp_path / "pack" / "deeper" / "c.mp3")
    write(tmp_path / ".hidden" / "d.mp3")
    files, dirs = W.scan(str(tmp_path))
    names = sorted(Path(p).name for p in files)
    assert names == ["a.mp3", "b.mp3"]
    assert str(tmp_path / "pack") in dirs and str(tmp_path / ".hidden") not in dirs
    with pytest.raises(OSError):
        W.scan(str(tmp_path / "no-existe"))


def test_state_only_new_files_once_and_stable(tmp_path):
    root = tmp_path / "Descargas"
    out = root / "VipLive"
    write(root / "vieja.mp3")
    clock = Clock()
    st = W.WatchState(str(root), str(out), clock=clock)
    assert st.poll() == []

    write(root / "nueva.mp3")
    (root / "VipLive_rekordbox.xml").write_text("<x/>")  # aquí exportó VipLive alguna vez
    write(root / "nueva (Live Mashup) [128].mp3")      # una versión de VipLive
    write(out / "otra.mp3")                             # en la carpeta de salida
    write(root / "nota.txt")
    assert st.poll() == []                              # recién llegada: espera
    clock.t += 1.0
    write(root / "nueva.mp3")                           # aún se está copiando
    assert st.poll() == []
    clock.t += 1.0
    assert st.poll() == []                              # 1 s sin cambiar
    clock.t += 1.5
    got = st.poll()
    assert [Path(p).name for p in got] == ["nueva.mp3"]
    clock.t += 5
    assert st.poll() == []                              # nunca dos veces
    # aunque se sobrescriba o se vuelva a vigilar la carpeta en la misma sesión
    write(root / "nueva.mp3")
    st2 = W.WatchState(str(root), str(out), seen=st.seen, clock=clock)
    write(root / "nueva.mp3")
    clock.t += 5
    st2.poll()
    clock.t += 5
    assert st2.poll() == []


def test_state_folder_disappears_and_comes_back(tmp_path):
    root = tmp_path / "USB"
    write(root / "a.mp3")
    clock = Clock()
    st = W.WatchState(str(root), None, clock=clock)
    moved = tmp_path / "fuera"
    os.rename(root, moved)
    assert st.poll() == [] and st.lost
    write(moved / "b.mp3")
    os.rename(moved, root)                  # vuelve el disco con algo que no se vio llegar
    assert st.poll() == [] and not st.lost
    clock.t += 5
    assert st.poll() == []
    # lo que llega después sí
    write(root / "c.mp3")
    st.poll()
    clock.t += 3
    assert [Path(p).name for p in st.poll()] == ["c.mp3"]


def test_state_subfolder_pack(tmp_path):
    clock = Clock()
    st = W.WatchState(str(tmp_path), None, clock=clock)
    write(tmp_path / "Pack semana" / "x.m4a")
    write(tmp_path / "Pack semana" / "y.flac")
    st.poll()
    clock.t += 3
    assert sorted(Path(p).name for p in st.poll()) == ["x.m4a", "y.flac"]


def test_qt_watcher_emits_new_files(tmp_path):
    pytest.importorskip("PySide6")
    from PySide6.QtCore import QCoreApplication, QEventLoop, QTimer
    app = QCoreApplication.instance() or QCoreApplication([])
    write(tmp_path / "vieja.mp3")
    w = W.FolderWatcher()
    w.POLL_IDLE = w.POLL_BUSY = 100
    got = []
    w.found.connect(got.extend)
    w.start(str(tmp_path), str(tmp_path / "out"))
    w.state.wait = 0.3
    write(tmp_path / "nueva.wav")
    loop = QEventLoop()
    QTimer.singleShot(1500, loop.quit)
    w.found.connect(lambda _: QTimer.singleShot(200, loop.quit))
    loop.exec()
    w.stop()
    assert [Path(p).name for p in got] == ["nueva.wav"]
    assert not w.active and app is not None


def test_pool_extended_names_are_processed(tmp_path):
    """Un «Tema (Extended).mp3» de una pool se procesa; el mismo nombre en la carpeta de
    salida o junto al XML de VipLive, no."""
    w = tmp_path / "w"; w.mkdir(); out = tmp_path / "out"
    f = w / "Tema (Extended).mp3"; f.write_bytes(b"x")
    assert W.is_candidate(str(f), str(w), str(out))
    assert not W.is_candidate(str(f), str(w), str(w))
    (w / "VipLive_rekordbox.xml").write_text("<x/>")
    assert not W.is_candidate(str(f), str(w), str(out))
