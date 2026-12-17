"""rekordbox: desfase de los MP3 al leer su rejilla y XML que se exporta (rejilla con
el primer pulso y su número en el compás, tonalidad, Location, XML dañado)."""

import shutil
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path
from urllib.parse import unquote

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from viplive import audio as AU  # noqa: E402
from viplive import export as X  # noqa: E402
from viplive import rekordbox as RB  # noqa: E402

SR = AU.SR
FFMPEG = shutil.which("ffmpeg")


def _ff(*args):
    subprocess.run([FFMPEG, "-v", "error", "-y", *args], check=True)


@pytest.mark.skipif(not FFMPEG, reason="hace falta ffmpeg")
def test_mp3_decoder_offset(tmp_path):
    """Lo que adelanta rekordbox a ffmpeg en un MP3 (medido con su onda en la biblioteca):
    sin cabecera nada; con cabecera LAME en estéreo, el retardo (576 + 529); si
    rekordbox no la ve (joint stereo, carátula enorme delante) también el marco de la
    cabecera (1152 más)."""
    sine = ["-f", "lavfi", "-i", "sine=f=330:d=2", "-ac", "2", "-c:a", "libmp3lame", "-b:a", "320k"]
    plain = tmp_path / "sin.mp3"
    _ff(*sine, "-write_xing", "0", str(plain))
    assert RB.mp3_decoder_offset(str(plain)) == 0.0
    st = tmp_path / "estereo.mp3"
    _ff(*sine, str(st))
    data = bytearray(st.read_bytes())
    i = data.index(b"Info") if b"Info" in data else data.index(b"Xing")
    k = data.index(b"\xff", 0)
    while not (data[k] == 0xFF and data[k + 1] & 0xE0 == 0xE0):
        k = data.index(b"\xff", k + 1)
    assert i - k < 64
    data[k + 3] &= 0x3F                       # modo estéreo (00)
    st.write_bytes(bytes(data))
    assert round(RB.mp3_decoder_offset(str(st)) * SR) == 576 + 529
    joint = tmp_path / "joint.mp3"
    data[k + 3] = (data[k + 3] & 0x3F) | 0x40  # joint stereo (01)
    joint.write_bytes(bytes(data))
    assert round(RB.mp3_decoder_offset(str(joint)) * SR) == 1152 + 576 + 529
    # etiqueta ID3 de 300 KB delante (carátula grande): rekordbox ya no ve la cabecera
    big = tmp_path / "grande.mp3"
    size = 300 * 1024
    syncsafe = bytes([(size >> 21) & 0x7F, (size >> 14) & 0x7F, (size >> 7) & 0x7F, size & 0x7F])
    data[k + 3] &= 0x3F
    big.write_bytes(b"ID3\x03\x00\x00" + syncsafe + b"\x00" * size + bytes(data[k:]))
    assert round(RB.mp3_decoder_offset(str(big)) * SR) == 1152 + 576 + 529



def test_first_beat_and_battito():
    """rekordbox empieza la rejilla en el primer pulso (< 1 pulso) y dice qué pulso del
    compás es: el «1» a 1,5 pulsos → primer pulso a 0,5 que es el 4."""
    beat = 0.6
    assert RB.first_beat(0.025, 100) == pytest.approx((0.025, 1))
    t, b = RB.first_beat(1.5 * beat, 100)
    assert t == pytest.approx(0.5 * beat) and b == 4
    t, b = RB.first_beat(2.2 * beat, 100)
    assert t == pytest.approx(0.2 * beat) and b == 3
    t, b = RB.first_beat(-0.3 * beat, 100)           # el «1» antes de empezar
    assert t == pytest.approx(0.7 * beat) and b == 2
    t, b = RB.first_beat(4 * beat, 100)              # un compás entero dentro: otro «1»
    assert t == pytest.approx(0.0, abs=1e-9) and b == 1


def _track(root):
    tr, = root.find("COLLECTION").findall("TRACK")
    return tr


def test_xml_grid_starts_on_first_beat(tmp_path):
    f = tmp_path / "a.wav"
    f.write_bytes(b"\0" * 10)
    xmlp = tmp_path / "x.xml"
    RB.write_xml(str(xmlp), str(f), "T", "A", 100.0, 1.0, [], 60)   # «1» a 1 s (pulso 0,6 s)
    te = _track(ET.parse(xmlp).getroot()).findall("TEMPO")
    assert len(te) == 1 and te[0].get("Inizio") == "0.400" and te[0].get("Battito") == "4"
    # tempo variable: solo la primera marca se lleva al primer pulso; las demás, en su «1»
    RB.write_xml(str(xmlp), str(f), "T", "A", 100.0, 0, [], 60,
                 tempos=[(1.0, 100.0), (3.4, 110.0)])
    te = _track(ET.parse(xmlp).getroot()).findall("TEMPO")
    assert [(x.get("Inizio"), x.get("Battito")) for x in te] == [("0.400", "4"), ("3.400", "1")]


def test_xml_tonality_location_and_duplicates(tmp_path):
    """Tonalidad como rekordbox («Dbm»), Location con «[ ] & ' #» codificados y, si un XML
    antiguo tenía la misma pista con otra codificación, se sustituye (no se duplica)."""
    d = tmp_path / "Mi música #1 & 'cía'"
    d.mkdir()
    f = d / "Canción [94] [4A].mp3"
    f.write_bytes(b"\0" * 10)
    xmlp = tmp_path / "x.xml"
    old = "file://localhost" + str(f.resolve()).replace(" ", "%20")   # [ ] & ' # sin codificar
    root = RB._new_root()
    ET.SubElement(root.find("COLLECTION"), "TRACK", TrackID="7", Name="vieja", Location=old)
    ET.ElementTree(root).write(xmlp, encoding="UTF-8", xml_declaration=True)
    RB.write_xml(str(xmlp), str(f), "Canción", "Artista", 94.0, 0.025, [], 200, key="C#m")
    tr = _track(ET.parse(xmlp).getroot())
    loc = tr.get("Location")
    assert loc.startswith("file://localhost/") and "//Users" not in loc
    for raw in ("[", "]", "&", "'", "#", " ", "ó"):
        assert raw not in loc[len("file://localhost/"):]
    assert unquote(loc[len("file://localhost"):]) == str(f.resolve())
    assert tr.get("Tonality") == "Dbm" and tr.get("Name") == "Canción"
    assert RB.tonality("8A") == "Am" and RB.tonality("F#") == "F#" and RB.tonality("Ebm") == "Ebm"


def test_xml_damaged_is_set_aside(tmp_path):
    """Un XML cortado a medias no bloquea las exportaciones: se aparta y se empieza otro."""
    f = tmp_path / "a.wav"
    f.write_bytes(b"\0" * 10)
    xmlp = tmp_path / X.XML_NAME
    xmlp.write_text('<?xml version="1.0"?><DJ_PLAYLISTS><COLLECTION><TRACK Name="x"')
    RB.write_xml(str(xmlp), str(f), "T", "A", 100.0, 0.0, [], 60)
    assert len(ET.parse(xmlp).getroot().find("COLLECTION").findall("TRACK")) == 1
    assert (tmp_path / "VipLive_rekordbox (dañado).xml").exists()
    assert not list(tmp_path.glob("*.tmp"))
