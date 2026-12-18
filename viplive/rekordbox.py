"""rekordbox: leer la rejilla que ya analizó rekordbox y exportar un XML importable
con rejilla y hot cues de las versiones generadas.

El formato de los archivos de análisis (ANLZ0000.DAT) está documentado por el
proyecto crate-digger de Deep Symmetry; esto es una implementación propia."""

from __future__ import annotations

import math
import os
import re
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
    "last_hook": (224, 200, 0), "open_intro": (40, 226, 20),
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


# Pads como los usa el DJ (sus hot cues en el USB: A+E en 213 de 511 pistas, solo A en
# 178; 1–2 pads por pista): E = el principio (el compás 1: en 280 de 303), A = donde
# entra la voz o el tema al acabar la intro (compás 8 en el 55–70 % de sus edits) y B,
# C, D los siguientes en orden de tiempo. Así A y E significan siempre lo mismo.
PAD_A, PAD_E = 0, 4
PAD_REST = (1, 2, 3)               # B, C, D
INTRO_KINDS = ("intro", "beat_intro", "open_intro")     # (en el Open Show, A = el drop)
FILLER = ("Estribillo",)           # cues de relleno: solo si quedan pads libres
START_NAME = "Inicio"              # E cuando el Inicio recortado no dejó cue en el compás 1


def assign_pads(cues: list[tuple[str, str, float]], start: float, bpm: float
                ) -> list[tuple[int, str, str, float]]:
    """Hot cues → [(pad, tipo, nombre, segundos)] (pad 0 = A … 4 = E), en orden de tiempo.

    - E: el principio de la versión (start = su compás 1; o el cue que caiga ahí).
    - A: el primer cue tras la intro («Voz» en el live y el mashup, «Entra el tema» en
      la extended y la corta). Sin intro (intro de 0 compases o el Inicio recortado
      después de ella) la entrada es el propio compás 1: A y E en el mismo sitio.
    - B, C, D: los demás en orden de tiempo, primero las partes («Entra el tema»,
      «Entra B», «Final…») y con los pads que sobren, los estribillos.
    Como mucho 5 hot cues: el DJ usa 1–2 y un estribillo nunca va en E."""
    cues = sorted(cues, key=lambda c: c[2])
    tol = 60.0 / max(bpm, 1.0) / 4                 # un cuarto de pulso
    at_start = [c for c in cues if c[2] <= start + tol]
    rest = [c for c in cues if c[2] > start + tol]
    if at_start:
        e = at_start[-1]           # el de la parte que empieza ahí (si hay varios, el último)
    else:
        e = ("intro", START_NAME, start)
    out = [(PAD_E, *e)]
    if at_start and e[0] in INTRO_KINDS and rest:
        a = next((c for c in rest if c[1] not in FILLER), rest[0])
        rest.remove(a)
    else:
        a = e
    out.append((PAD_A, *a))
    parts = [c for c in rest if c[1] not in FILLER]
    fill = [c for c in rest if c[1] in FILLER]
    pick = sorted((parts + fill)[:len(PAD_REST)], key=lambda c: c[2])
    out += [(pad, *c) for pad, c in zip(PAD_REST, pick)]
    return sorted(out, key=lambda x: (x[3], x[0]))


# Listas del XML, como las del DJ en GENEROS/ («LIVE», «EXTENDED»…) dentro de una
# carpeta «VipLive», y una por día de exportación como su carpeta Fechas/DD-MM-AAAA.
FOLDER = "VipLive"
DATES_FOLDER = "Fechas"
LISTS = ("LIVE", "HYPE INTRO", "EXTENDED", "CORTA", "OPEN SHOW", "MASHUP", "TRANSITION",
         "ACAPELLA", "INSTRUMENTAL", "STEMS")
# para pistas de XML antiguos (una sola lista plana): la lista sale del nombre
_LIST_BY_SUFFIX = (("(Live Mashup)", "LIVE"), ("(Hype Intro)", "HYPE INTRO"),
                   ("(Hype Intro + Acapella Out)", "HYPE INTRO"),
                   ("(Extended)", "EXTENDED"),
                   ("(Short Edit)", "CORTA"), ("(Open Show)", "OPEN SHOW"),
                   ("(Mashup)", "MASHUP"), ("(Transition)", "TRANSITION"),
                   ("(Acapella)", "ACAPELLA"), ("(Instrumental)", "INSTRUMENTAL"),
                   ("(Vocals)", "STEMS"), ("(Drums)", "STEMS"), ("(Bass)", "STEMS"),
                   ("(Melody)", "STEMS"))


def list_for(name: str | None) -> str:
    """La lista de una pista por el sufijo de su título («… (Extended)» → EXTENDED; un
    mashup que cambia de tempo, «… (Mashup 97-126)» o «(Mashup 88-104-126)», → MASHUP;
    «… (Transition 97-126)» → TRANSITION)."""
    n = (name or "").rstrip()
    if re.search(r"\(Mashup \d+(?:-\d+)+\)$", n):
        return "MASHUP"
    if re.search(r"\(Transition \d+(?:-\d+)*\)$", n):
        return "TRANSITION"
    return next((lst for sfx, lst in _LIST_BY_SUFFIX if n.endswith(sfx)), "LIVE")


def _old_lists(root: ET.Element) -> dict[str, str]:
    """TrackID → lista de tipo, según las listas que ya tiene el XML."""
    out: dict[str, str] = {}
    pls = root.find("PLAYLISTS")
    if pls is None:
        return out
    for node in pls.iter("NODE"):
        if node.get("Type") == "1" and node.get("Name") in LISTS:
            for t in node.findall("TRACK"):
                if t.get("Key"):
                    out[t.get("Key")] = node.get("Name")
    return out


def _date_name(iso: str) -> str | None:
    """«2026-12-17» → «17-12-2026» (como sus listas de Fechas)."""
    parts = (iso or "").split("-")
    if len(parts) != 3 or not all(p.isdigit() for p in parts):
        return None
    return f"{parts[2]}-{parts[1]}-{parts[0]}"


def _playlist(parent: ET.Element, name: str, keys: list[str]) -> None:
    node = ET.SubElement(parent, "NODE", Name=name, Type="1", KeyType="0",
                         Entries=str(len(keys)))
    for k in keys:
        ET.SubElement(node, "TRACK", Key=k)


def _write_playlists(root: ET.Element, lists: dict[str, str]) -> None:
    """Rehace PLAYLISTS: ROOT / VipLive / (una lista por tipo y Fechas / DD-MM-AAAA).
    lists: TrackID → lista de tipo. Las fechas salen de DateAdded de cada pista."""
    old = root.find("PLAYLISTS")
    if old is not None:
        root.remove(old)
    tracks = root.find("COLLECTION").findall("TRACK")
    by_list: dict[str, list[str]] = {}
    by_date: dict[str, list[str]] = {}
    for t in tracks:
        tid = t.get("TrackID")
        by_list.setdefault(lists.get(tid) or list_for(t.get("Name")), []).append(tid)
        d = t.get("DateAdded")
        if d and _date_name(d):
            by_date.setdefault(d, []).append(tid)
    pls = ET.SubElement(root, "PLAYLISTS")
    node_root = ET.SubElement(pls, "NODE", Type="0", Name="ROOT", Count="1")
    names = [n for n in LISTS if by_list.get(n)]
    folder = ET.SubElement(node_root, "NODE", Type="0", Name=FOLDER,
                           Count=str(len(names) + (1 if by_date else 0)))
    for n in names:
        _playlist(folder, n, by_list[n])
    if by_date:
        dates = ET.SubElement(folder, "NODE", Type="0", Name=DATES_FOLDER,
                              Count=str(len(by_date)))
        for d in sorted(by_date, reverse=True):        # la más reciente arriba
            _playlist(dates, _date_name(d), by_date[d])


def write_xml(xml_path: str, track_path: str, title: str, artist: str, bpm: float,
              first_downbeat: float, cues: list[tuple[str, str, float]], total_time: float,
              key: str | None = None, playlist: str | None = None,
              tempos: list[tuple[float, float]] | None = None,
              date: str | None = None) -> None:
    """Añade (o sustituye) la pista en el XML. cues: [(tipo, nombre, segundos)].
    tempos: con tempo variable, [(inicio s, bpm)] de cada tramo (ver tempo_marks); cada
    uno empieza en un «1» de compás. Si no, una sola marca en first_downbeat.

    Hot cues en los pads que usa el DJ (assign_pads) y una sola memory cue, en el
    compás 1: con Auto Cue en MEMORY (su XDJ) la pista se carga ahí. playlist: la
    lista de tipo (LISTS; si no, sale del sufijo del título); date: «AAAA-MM-DD» del
    día de exportación (hoy si no se da), para la lista de Fechas."""
    xml_path = str(xml_path)
    root = _load_xml(xml_path)
    coll = root.find("COLLECTION")
    lists = _old_lists(root)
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
                 DateAdded=date or time.strftime("%Y-%m-%d"),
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
    if cues:
        pads = assign_pads(cues, max(float(first_downbeat), 0.0), bpm)
        start = next(t for pad, _, _, t in pads if pad == PAD_E)
        ET.SubElement(tr, "POSITION_MARK", Name="", Type="0", Start=f"{start:.3f}", Num="-1")
        for pad, kind_, name, t in pads:
            r, g, b = CUE_COLORS.get(kind_, (48, 90, 255))
            ET.SubElement(tr, "POSITION_MARK", Name=name, Type="0", Start=f"{t:.3f}",
                          Num=str(pad), Red=str(r), Green=str(g), Blue=str(b))
    coll.set("Entries", str(len(coll.findall("TRACK"))))
    lists[tid] = playlist if playlist in LISTS else list_for(title)
    _write_playlists(root, lists)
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
