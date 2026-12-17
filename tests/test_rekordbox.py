"""rekordbox: desfase de los MP3 al leer su rejilla y XML que se exporta (rejilla con
el primer pulso y su número en el compás, tonalidad, Location, XML dañado)."""

import shutil
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from viplive import audio as AU  # noqa: E402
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


