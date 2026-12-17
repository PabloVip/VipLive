"""Exportación: archivos (formatos, etiquetas, nombres, errores) y, de punta a punta,
que la rejilla y los cues del XML caen donde suena el MP3. Solo ffmpeg/ffprobe, sin
mutagen (no está en las pruebas de CI)."""

import errno
import json
import os
import shutil
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path
from urllib.parse import unquote

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from viplive import arrange as R  # noqa: E402
from viplive import audio as AU  # noqa: E402
from viplive import export as X  # noqa: E402
from viplive import rekordbox as RB  # noqa: E402

from test_core import make_track, synth_song  # noqa: E402

SR = AU.SR
FFMPEG = shutil.which("ffmpeg")
pytestmark = pytest.mark.skipif(not FFMPEG, reason="hace falta ffmpeg")


def _tags(path) -> dict:
    """Etiquetas que ve ffprobe (las del formato y las del audio), en minúsculas."""
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries",
                          "format_tags:stream_tags:stream=codec_type,codec_name",
                          "-of", "json", str(path)], capture_output=True, text=True).stdout
    d = json.loads(out)
    tags = {k.lower(): v for k, v in d.get("format", {}).get("tags", {}).items()}
    for s in d.get("streams", []):
        tags.update({k.lower(): v for k, v in s.get("tags", {}).items()})
    tags["_video"] = [s["codec_name"] for s in d.get("streams", []) if s["codec_type"] == "video"]
    return tags


def _ff(*args):
    subprocess.run([FFMPEG, "-v", "error", "-y", *args], check=True)


@pytest.fixture(scope="module")
def source(tmp_path_factory):
    """Un MP3 «original» con carátula y etiquetas que ya no valen en la versión."""
    d = tmp_path_factory.mktemp("src")
    f = d / "Artista - Canción.mp3"
    _ff("-f", "lavfi", "-i", "sine=f=220:d=3", "-f", "lavfi", "-i", "color=c=red:s=64x64:d=1",
        "-map", "0:a", "-map", "1:v", "-frames:v", "1", "-c:v", "png",
        "-disposition:v", "attached_pic", "-ac", "2", "-c:a", "libmp3lame", "-b:a", "128k",
        "-id3v2_version", "3", "-metadata", "title=Canción", "-metadata", "artist=Artista",
        "-metadata", "album=Disco", "-metadata", "TLEN=999000", "-metadata", "TBPM=100",
        "-metadata", "TSRC=ES0000000001", "-metadata", "iTunSMPB=00000000 00000210",
        str(f))
    return f


# --------------------------------------------------------------------------- archivos

def test_file_names():
    assert AU.safe_name('.a/b:c*d?"e<f>g|h\\i\x01') == "a_b_c_d__e_f_g_h_i_"
    long = "Ñandú " * 80
    name = AU.fit_name(long, "(Live Mashup) [94] [4A]", ".mp3")
    assert len(name.encode()) <= AU.NAME_BYTES and name.endswith(" (Live Mashup) [94] [4A].mp3")
    assert AU.fit_name("Canción", "(Extended) [128]", ".wav") == "Canción (Extended) [128].wav"


def test_encode_tags_cover_and_stale(tmp_path, source):
    """Título, BPM y tono nuevos; carátula también en AIFF; sin la duración ni los datos
    de gapless del original; en FLAC, BPM e INITIALKEY (no TBPM/TKEY)."""
    x = np.zeros((2, SR * 2), np.float32)
    x[:, ::100] = 0.1
    for ext in (".mp3", ".aiff", ".flac", ".wav"):
        out = tmp_path / f"v{ext}"
        AU.encode(x, out, source=str(source), title="Canción (Live Mashup)", bpm=96.0, key="Am")
        tg = _tags(out)
        assert tg.get("title") == "Canción (Live Mashup)", ext
        assert "tlen" not in tg and "itunsmpb" not in tg, (ext, tg)
        if ext in (".mp3", ".aiff"):
            assert tg.get("tbpm") == "96" and tg.get("tkey") == "Am", (ext, tg)
            assert tg["_video"], f"sin carátula en {ext}"
        if ext == ".flac":
            assert tg.get("bpm") == "96" and tg.get("initialkey") == "Am" and "tbpm" not in tg
            assert tg["_video"]
    # mashup: sin el ISRC de la canción de la voz
    out = tmp_path / "m.mp3"
    AU.encode(x, out, source=str(source), title="A x B (Mashup)", drop=X.MASHUP_DROP)
    assert "tsrc" not in _tags(out) and _tags(out).get("album") == "Disco"


def test_encode_failure_leaves_no_partial_file(tmp_path, monkeypatch):
    """Si ffmpeg falla (disco lleno…) no queda un archivo a medias y, al reemplazar, el
    anterior sigue entero; el disco lleno se explica en español."""
    out = tmp_path / "v.mp3"
    out.write_bytes(b"version anterior")

    def fail(*a, **k):
        return subprocess.CompletedProcess(a, 1, b"", b"Error writing trailer: No space left on device")
    monkeypatch.setattr(AU.subprocess, "run", fail)
    with pytest.raises(AU.ExportError, match="No queda espacio"):
        AU.encode(np.zeros((2, SR), np.float32), out)
    assert out.read_bytes() == b"version anterior"
    assert sorted(p.name for p in tmp_path.iterdir()) == ["v.mp3"]


def test_output_folder_errors(tmp_path):
    with pytest.raises(AU.ExportError, match="no está conectado"):
        AU.ensure_dir("/Volumes/VipLive-no-existe-123/Música")
    assert "No queda espacio" in AU.os_error_message(OSError(errno.ENOSPC, "x"), "/tmp")
    if os.geteuid() == 0:
        pytest.skip("como root se puede escribir en todo")
    ro = tmp_path / "solo_lectura"
    ro.mkdir()
    ro.chmod(0o500)
    try:
        with pytest.raises(AU.ExportError, match="No hay permiso"):
            AU.ensure_dir(ro)
        with pytest.raises(AU.ExportError, match="No hay permiso"):
            AU.ensure_dir(ro / "sub")
    finally:
        ro.chmod(0o700)


def test_measure_lag_short_audio(tmp_path):
    """Con audio demasiado corto para medir, el retardo conocido del MP3 (no 0)."""
    x = np.random.default_rng(1).standard_normal((2, SR)).astype(np.float32) * 0.1
    out = tmp_path / "c.mp3"
    AU.encode(x, out)
    assert AU.measure_lag(x, str(out)) == pytest.approx(AU.MP3_LAG)


# --------------------------------------------------------------------------- de punta a punta

@pytest.fixture(scope="module")
def late_song():
    """El primer «1» a 1 s (más de un pulso dentro): el a capela y el instrumental
    empiezan la rejilla en el pulso 4."""
    return synth_song(offset=1.0)


def test_export_mp3_grid_and_cues_on_audio(late_song, tmp_path):
    """MP3 de punta a punta: la rejilla y los cues del XML caen donde suena la versión en
    el archivo decodificado (retardo del códec incluido) y los extras empiezan en el
    primer pulso con su número en el compás."""
    t = make_track(late_song)
    p = R.default_params(t, "Hype (con efectos)")
    r = R.render(t, p)
    o = X.ExportOptions(out_dir=str(tmp_path / "sub carpeta"), ext=".mp3", extras=True)
    out = X.export(t, p, o, result=r)
    root = ET.parse(tmp_path / "sub carpeta" / X.XML_NAME).getroot()
    tracks = {tr.get("Name"): tr for tr in root.find("COLLECTION").findall("TRACK")}
    tr = next(v for k, v in tracks.items() if "Acapella" not in k and "Instrumental" not in k)
    raw = subprocess.run([FFMPEG, "-v", "error", "-i", str(out), "-f", "f32le", "-ac", "2",
                          "-ar", str(SR), "-"], capture_output=True, check=True).stdout
    dec = np.frombuffer(raw, np.float32).reshape(-1, 2).T
    a, b = r.audio.mean(0), dec.mean(0)
    seg = a[SR * 5:SR * 15]
    xc = np.correlate(b[SR * 5:SR * 15 + 3000], seg, "valid")
    lag = int(np.argmax(xc)) / SR
    te = tr.findall("TEMPO")
    first, beat_no = RB.first_beat(r.bar_times[0] + lag, t.analysis.grid.bpm)
    assert float(te[0].get("Inizio")) == pytest.approx(first, abs=0.0015)
    assert te[0].get("Battito") == str(beat_no)
    hot = [m for m in tr.findall("POSITION_MARK") if m.get("Num") != "-1"]
    assert len(hot) == min(8, len(r.cues))
    for m, (_, name, s) in zip(hot, r.cues):
        assert m.get("Name") == name and float(m.get("Start")) == pytest.approx(s + lag, abs=0.0015)
    extra = next(v for k, v in tracks.items() if "Acapella" in k)
    te = extra.findall("TEMPO")
    assert te[0].get("Battito") == "4" and float(te[0].get("Inizio")) < 0.6
    for v in tracks.values():
        assert os.path.exists(unquote(v.get("Location")[len("file://localhost"):]))
    folder = root.find("PLAYLISTS/NODE/NODE[@Name='VipLive']")
    lists = {n.get("Name"): int(n.get("Entries")) for n in folder.findall("NODE[@Type='1']")}
    assert lists == {"LIVE": 1, "ACAPELLA": 1, "INSTRUMENTAL": 1}
    day, = folder.findall("NODE[@Name='Fechas']/NODE")
    assert day.get("Entries") == str(len(tracks))

