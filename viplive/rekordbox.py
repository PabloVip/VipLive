"""rekordbox: leer la rejilla que ya analizó rekordbox y exportar un XML importable
con rejilla y hot cues de las versiones generadas.

El formato de los archivos de análisis (ANLZ0000.DAT) está documentado por el
proyecto crate-digger de Deep Symmetry; esto es una implementación propia."""

from __future__ import annotations

import math
import os
import struct
import time
import unicodedata
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import quote, unquote

import numpy as np

ANLZ_DIR = Path.home() / "Library" / "Pioneer" / "rekordbox" / "share" / "PIONEER" / "USBANLZ"


# --------------------------------------------------------------------------- lectura de ANLZ

@dataclass
class RbGrid:
    bpm: float
    first_downbeat: float       # segundos (ya corregido al tiempo que decodifica ffmpeg)
    beat_times: np.ndarray
    dynamic: bool               # tempo variable en rekordbox
    anlz_path: str


def _parse_anlz(path: Path) -> tuple[str | None, list[tuple[int, float, float]]]:
    """Devuelve (ruta guardada, [(tiempo_en_compás, bpm, segundos)])."""
    data = path.read_bytes()
    if data[:4] != b"PMAI":
        return None, []
    pos = struct.unpack(">I", data[4:8])[0]
    stored, beats = None, []
    while pos + 12 <= len(data):
        tag = data[pos:pos + 4]
        total = struct.unpack(">I", data[pos + 8:pos + 12])[0]
        if total < 12:
            break
        if tag == b"PPTH":
            n = struct.unpack(">I", data[pos + 12:pos + 16])[0]
            stored = data[pos + 16:pos + 16 + n].decode("utf-16-be", "ignore").rstrip("\x00")
        elif tag == b"PQTZ":
            count = struct.unpack(">I", data[pos + 20:pos + 24])[0]
            for i in range(count):
                o = pos + 24 + 8 * i
                bib, bpm100, ms = struct.unpack(">HHI", data[o:o + 8])
                beats.append((bib, bpm100 / 100.0, ms / 1000.0))
        pos += total
    return stored, beats


_index: dict[str, list[Path]] = {}
_index_time = 0.0


def _build_index() -> dict[str, list[Path]]:
    global _index, _index_time
    if _index and time.time() - _index_time < 300:
        return _index
    idx: dict[str, list[Path]] = {}
    if ANLZ_DIR.is_dir():
        for p in ANLZ_DIR.glob("*/*/ANLZ0000.DAT"):
            try:
                stored, _ = _parse_anlz_header(p)
            except Exception:
                continue
            if stored:
                idx.setdefault(os.path.basename(stored).lower(), []).append(p)
    _index, _index_time = idx, time.time()
    return idx


def _parse_anlz_header(path: Path) -> tuple[str | None, None]:
    """Solo la ruta (PPTH), sin leer la rejilla: para indexar rápido."""
    with open(path, "rb") as f:
        head = f.read(2048)
    if head[:4] != b"PMAI":
        return None, None
    pos = struct.unpack(">I", head[4:8])[0]
    while pos + 16 <= len(head):
        tag = head[pos:pos + 4]
        total = struct.unpack(">I", head[pos + 8:pos + 12])[0]
        if tag == b"PPTH":
            n = struct.unpack(">I", head[pos + 12:pos + 16])[0]
            return head[pos + 16:pos + 16 + n].decode("utf-16-be", "ignore").rstrip("\x00"), None
        if total < 12:
            break
        pos += total
    return None, None


# rekordbox busca la cabecera Xing/Info solo al principio del archivo: con una carátula
# muy grande en la etiqueta ID3 no la ve (medido: 252 KB sí, 501 KB no; se toma 256 KiB)
RB_XING_WINDOW = 256 * 1024


def mp3_decoder_offset(path: str) -> float:
    """Cuántos segundos van por delante los tiempos de rekordbox respecto a los de ffmpeg
    (lo que hay que restar a los de rekordbox) en un MP3.

    Medido con la onda que guarda rekordbox (PWV3, 150 por segundo) contra la de ffmpeg
    en ~40 archivos de la biblioteca: rekordbox no recorta el retardo del códec que
    apunta la cabecera LAME (retardo + 529 muestras, ~25 ms) y ffmpeg sí. Además, si
    rekordbox no reconoce la cabecera (MP3 en joint stereo, o la cabecera queda lejos
    del principio por una carátula enorme) decodifica ese primer marco como audio: 1152
    muestras de silencio más. Sin cabecera, los dos empiezan igual."""
    if not path.lower().endswith(".mp3"):
        return 0.0
    try:
        with open(path, "rb") as f:
            head = f.read(10)
            pos = 0
            if head[:3] == b"ID3" and len(head) == 10:
                size = 0
                for b in head[6:10]:
                    size = (size << 7) | (b & 0x7F)
                pos = 10 + size + (10 if head[5] & 0x10 else 0)   # con pie de página
            f.seek(pos)
            data = f.read(64 * 1024)
        k = 0
        while k < len(data) - 4 and not (data[k] == 0xFF and (data[k + 1] & 0xE0) == 0xE0):
            k += 1
        frame = data[k:k + 400]
        if len(frame) < 4:
            return 0.0
        for tag in (b"Xing", b"Info"):
            i = frame.find(tag)
            if i != -1:
                break
        else:
            return 0.0
        flags = struct.unpack(">I", frame[i + 4:i + 8])[0]
        o = i + 8 + (4 if flags & 1 else 0) + (4 if flags & 2 else 0) + \
            (100 if flags & 4 else 0) + (4 if flags & 8 else 0)
        enc = frame[o:o + 4]
        if enc not in (b"LAME", b"Lavf", b"Lavc"):
            return 0.0          # sin retardo apuntado: ffmpeg tampoco recorta
        d = frame[o + 21:o + 24]
        delay = (d[0] << 4) | (d[1] >> 4)
        mode = frame[3] >> 6                         # 0 estéreo, 1 joint, 2 dual, 3 mono
        seen = mode in (0, 3) and pos + k + i + 4 <= RB_XING_WINDOW
        return ((0 if seen else 1152) + delay + 529) / 44100.0
    except Exception:
        return 0.0


def find_grid(audio_path: str, duration: float) -> RbGrid | None:
    """Busca la rejilla de rekordbox de este archivo (por nombre)."""
    cands = _build_index().get(os.path.basename(audio_path).lower(), [])
    best = None
    for p in sorted(cands, key=lambda q: q.stat().st_mtime, reverse=True):
        try:
            _, beats = _parse_anlz(p)
        except Exception:
            continue
        if len(beats) < 16:
            continue
        last = beats[-1][2]
        if last > duration + 2 or last < 0.5 * duration:
            continue  # otra canción con el mismo nombre
        best = (p, beats)
        break
    if not best:
        return None
    p, beats = best
    off = mp3_decoder_offset(audio_path)
    t = np.array([b[2] for b in beats]) - off
    k = np.arange(len(t))
    slope, icpt = np.polyfit(k, t, 1)
    dev = np.abs(t - (icpt + slope * k)).max()
    first1 = next(i for i, b in enumerate(beats) if b[0] == 1)
    return RbGrid(bpm=60.0 / slope, first_downbeat=float(icpt + slope * first1),
                  beat_times=t, dynamic=bool(dev > 0.035), anlz_path=str(p))


# --------------------------------------------------------------------------- exportar XML

CUE_COLORS = {  # colores de hot cue de rekordbox
    "intro": (40, 226, 20), "acapella": (180, 50, 255), "full": (48, 90, 255),
    "outro": (255, 18, 123), "tail": (255, 18, 123),
    "beat_intro": (40, 226, 20), "beat_outro": (255, 140, 0),
    "last_hook": (224, 200, 0),
}


def _location(path: str) -> str:
    """URL del archivo como la escribe rekordbox: «file://localhost/» y la ruta con %XX
    salvo letras, cifras y «/:!$()*+,-._@~». rekordbox codifica también «&», «'», «[» y
    «]» (los nombres llevan «[BPM] [tono]»): así se escriben igual que en su biblioteca."""
    p = unicodedata.normalize("NFC", Path(path).resolve().as_posix())
    return "file://localhost/" + quote(p.lstrip("/"), safe="/:!$()*+,@")


def _same_location(a: str | None, b: str) -> bool:
    """¿Las dos URL son el mismo archivo? Compara la ruta ya decodificada, para no
    duplicar la pista si un XML antiguo la escribió con otra codificación."""
    if not a:
        return False
    def norm(u: str) -> str:
        return unicodedata.normalize("NFC", unquote(u))
    return a == b or norm(a) == norm(b)


# rekordbox escribe la tonalidad con bemoles salvo F# (Db, Dbm, Eb, Ab, Bb…)
_RB_NOTES = {"C#": "Db"}


def tonality(key: str | None) -> str | None:
    """La tonalidad como la escribe rekordbox en «Tonality» («Dbm», no «C#m»)."""
    if not key:
        return None
    from .analysis import parse_key_tag
    k = parse_key_tag(key)
    if not k:
        return key
    name = k[0]
    minor = name.endswith("m")
    root = name[:-1] if minor else name
    return _RB_NOTES.get(root, root) + ("m" if minor else "")


def first_beat(t0: float, bpm: float) -> tuple[float, int]:
    """rekordbox empieza la rejilla en el primer pulso del archivo (en su XML el primer
    «Inizio» siempre cae en el primer pulso, < 60/bpm s) y dice en «Battito» qué pulso
    del compás es (1 = el «1»). Dado un «1» en t0 (puede ser negativo o caer varios
    pulsos dentro), devuelve (inicio ≥ 0 del primer pulso, su número en el compás)."""
    beat = 60.0 / bpm
    k = math.floor(t0 / beat + 1e-6)        # pulsos enteros de 0 a t0
    return max(t0 - k * beat, 0.0), (-k) % 4 + 1


def tempo_marks(bar_times, offset: float = 0.0, tol: float = 0.001
                ) -> list[tuple[float, float]]:
    """Marcas de tempo para una rejilla variable: [(inicio s, bpm)], una en cada compás
    que no cae (a ±tol s) donde lo pone la marca anterior con su BPM tal como se escribe
    (2 decimales). bar_times: inicios de compás, con el final del último."""
    bt = np.asarray(bar_times, float)
    bt = bt[bt >= -1e-6]
    marks: list[tuple[float, float]] = []
    for i in range(len(bt) - 1):
        bpm = round(240.0 / (bt[i + 1] - bt[i]), 2)
        if marks:
            t, b = marks[-1]
            k = round((bt[i] - t) / (240.0 / b))
            if b == bpm and abs(t + k * 240.0 / b - bt[i]) <= tol and \
                    abs(t + (k + 1) * 240.0 / b - bt[i + 1]) <= tol:
                continue
        marks.append((float(bt[i]), bpm))
    return [(t + offset, b) for t, b in marks]


def write_xml(xml_path: str, track_path: str, title: str, artist: str, bpm: float,
              first_downbeat: float, cues: list[tuple[str, str, float]], total_time: float,
              key: str | None = None, playlist: str = "VipLive",
              tempos: list[tuple[float, float]] | None = None) -> None:
    """Añade (o sustituye) la pista en el XML. cues: [(tipo, nombre, segundos)].
    tempos: con tempo variable, [(inicio s, bpm)] de cada tramo (ver tempo_marks); cada
    uno empieza en un «1» de compás. Si no, una sola marca en first_downbeat."""
    xml_path = str(xml_path)
    root = _load_xml(xml_path)
    coll = root.find("COLLECTION")
    loc = _location(track_path)
    for tr in list(coll.findall("TRACK")):
        if _same_location(tr.get("Location"), loc):
            coll.remove(tr)
    ids = [int(t.get("TrackID")) for t in coll.findall("TRACK")
           if (t.get("TrackID") or "").isdigit()]
    tid = str(max(ids, default=0) + 1)
    ext = Path(track_path).suffix.lower()
    kind = {".mp3": "MP3 File", ".wav": "WAV File", ".aiff": "AIFF File", ".aif": "AIFF File",
            ".flac": "FLAC File"}.get(ext, "MP3 File")
    attrs = dict(TrackID=tid, Name=title, Artist=artist, Kind=kind,
                 Size=str(os.path.getsize(track_path)), TotalTime=str(int(round(total_time))),
                 SampleRate="44100", AverageBpm=f"{bpm:.2f}", Location=loc)
    ton = tonality(key)
    if ton:
        attrs["Tonality"] = ton
    tr = ET.SubElement(coll, "TRACK", **attrs)
    marks = [(float(t0), float(b)) for t0, b in (tempos or [(first_downbeat, bpm)])]
    for i, (t0, b) in enumerate(marks):
        beat_no = 1
        if i == 0:
            # el primer «1» puede caer varios pulsos dentro (o antes de empezar): la
            # rejilla arranca en el primer pulso del archivo, con su número en el compás
            t0, beat_no = first_beat(t0, round(b, 2))
        ET.SubElement(tr, "TEMPO", Inizio=f"{t0:.3f}", Bpm=f"{b:.2f}", Metro="4/4",
                      Battito=str(beat_no))
    for i, (kind_, name, t) in enumerate(cues[:8]):
        r, g, b = CUE_COLORS.get(kind_, (48, 90, 255))
        ET.SubElement(tr, "POSITION_MARK", Name=name, Type="0", Start=f"{t:.3f}", Num=str(i),
                      Red=str(r), Green=str(g), Blue=str(b))
    for kind_, name, t in cues:
        ET.SubElement(tr, "POSITION_MARK", Name=name, Type="0", Start=f"{t:.3f}", Num="-1")
    coll.set("Entries", str(len(coll.findall("TRACK"))))

    old = root.find("PLAYLISTS")
    if old is not None:
        root.remove(old)
    pls = ET.SubElement(root, "PLAYLISTS")
    tracks = coll.findall("TRACK")
    node_root = ET.SubElement(pls, "NODE", Type="0", Name="ROOT", Count="1")
    node = ET.SubElement(node_root, "NODE", Name=playlist, Type="1", KeyType="0",
                         Entries=str(len(tracks)))
    for t in tracks:
        ET.SubElement(node, "TRACK", Key=t.get("TrackID"))
    ET.indent(root)
    # a un archivo temporal y luego se cambia de nombre: si la app se cierra a medias
    # (o el disco se llena) el XML anterior queda entero
    tmp = f"{xml_path}.tmp"
    try:
        ET.ElementTree(root).write(tmp, encoding="UTF-8", xml_declaration=True)
        os.replace(tmp, xml_path)
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)


def _new_root() -> ET.Element:
    root = ET.Element("DJ_PLAYLISTS", Version="1.0.0")
    ET.SubElement(root, "PRODUCT", Name="rekordbox", Version="7.0.0", Company="AlphaTheta")
    ET.SubElement(root, "COLLECTION", Entries="0")
    return root


def _load_xml(xml_path: str) -> ET.Element:
    """El XML de VipLive tal como está o uno nuevo. Si está dañado (se cortó al
    escribirlo, se editó a mano…) se aparta como «….dañado.xml» y se empieza otro: sin
    esto, ninguna exportación más podría escribir en él."""
    if not os.path.exists(xml_path):
        return _new_root()
    try:
        root = ET.parse(xml_path).getroot()
        if root.tag == "DJ_PLAYLISTS" and root.find("COLLECTION") is not None:
            return root
    except (ET.ParseError, OSError):
        pass
    base = Path(xml_path)
    bad = base.with_name(base.stem + " (dañado).xml")
    n = 1
    while bad.exists():
        n += 1
        bad = base.with_name(f"{base.stem} (dañado {n}).xml")
    try:
        os.replace(xml_path, bad)
    except OSError:
        pass
    return _new_root()
