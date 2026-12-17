"""Tonalidad y BPM que ya trae el archivo: etiquetas (ID3, MP4, FLAC) y nombre.

Los packs de DJ suelen traer la tonalidad de Mixed In Key (más fiable que nuestra
detección) y el BPM en el nombre: «[123] [2B]», «(100 Bpm)», «(12B) Título»,
«(Extended Latino) 82 Bpm», «Mashup) 130»… Solo se aceptan formas claras; ante la
duda (rangos «100-110 Bpm», transiciones, dos valores distintos) no se usa nada."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

NAME_BPM = (60.0, 200.0)      # BPM creíble escrito en un nombre
TAG_BPM = (40.0, 250.0)       # BPM creíble en una etiqueta

_AUDIO_EXT = re.compile(r"(?:\.(?:mp3|m4a|mp4|aac|wav|aiff?|flac|ogg|opus|alac))+$", re.I)
_NUM = r"\d{2,3}(?:[.,]\d{1,2})?"
# «100-110 Bpm», «130-86BPM», «100 - 118 Bpm»: cambia de tempo, no hay un BPM único
_RANGE = re.compile(rf"(?<![\d.,]){_NUM}\s*[-–—/>]\s*{_NUM}\s*bpm", re.I)
_TRANSITION = re.compile(r"\btransi(?:ci[oó]n|tion)\b", re.I)
_BPM_WORD = re.compile(rf"(?<![\d.,])({_NUM})\s*bpm\b", re.I)
_BPM_BRACKET = re.compile(rf"[\[(]\s*({_NUM})\s*[\])]")
_BPM_TRAIL = re.compile(r"[\])]\s*-?\s*(\d{2,3})\s*$")       # «(… Mashup) 130»
_CAM = r"(1[0-2]|0?[1-9])\s*([ABab])"
_KEY_BRACKET = re.compile(rf"[\[(]\s*{_CAM}\s*[\])]")
# prefijo de Mixed In Key: «8A - Título» o «8A - 128 - Título»
_KEY_PREFIX = re.compile(r"^(1[0-2]|0?[1-9])([AB])\s*-\s*(?:(\d{2,3})\s*-\s*)?")
_MUSICAL_BRACKET = re.compile(r"[\[(]\s*([A-G](?:#|b|♯|♭)?)\s*(m|min|minor|maj|major)?\s*[\])]")


@dataclass
class FileHints:
    key: str | None = None            # p. ej. «Ebm»
    camelot: str | None = None        # p. ej. «2A»
    key_source: str = ""              # «etiqueta» | «nombre» | ""
    bpms: list[tuple[float, str]] = field(default_factory=list)   # (bpm, «etiqueta»|«nombre»)


def _clean(name: str) -> str:
    s = _AUDIO_EXT.sub("", Path(name).name)
    return re.sub(r"\s+", " ", s.replace("_", " ")).strip()


def _num(s: str) -> float:
    return float(s.replace(",", "."))


def name_bpm(name: str) -> float | None:
    """BPM escrito en el nombre del archivo, o None si no hay uno claro."""
    s = _clean(name)
    if _RANGE.search(s) or _TRANSITION.search(s):
        return None
    found = [_num(x) for x in _BPM_WORD.findall(s)]
    found += [_num(x) for x in _BPM_BRACKET.findall(s)]
    found += [_num(x) for x in _BPM_TRAIL.findall(s)]
    m = _KEY_PREFIX.match(s)
    if m and m.group(3):
        found.append(_num(m.group(3)))
    found = [b for b in found if NAME_BPM[0] <= b <= NAME_BPM[1]]
    if not found or max(found) - min(found) > 0.5:
        return None                   # nada, o dos tempos distintos: no fiarse
    return found[0]


def name_key(name: str) -> str | None:
    """Tonalidad escrita en el nombre («[2B]», «(10A)», «8A - …», «[Ebm]»), o None."""
    from .analysis import parse_key_tag
    s = _clean(name)
    found = [f"{int(n)}{l.upper()}" for n, l in _KEY_BRACKET.findall(s)]
    m = _KEY_PREFIX.match(s)
    if m:
        found.append(f"{int(m.group(1))}{m.group(2)}")
    for note, mode in _MUSICAL_BRACKET.findall(s):
        if len(note) > 1 or mode:     # «(C)» a secas es demasiado ambiguo
            found.append(note + (mode or ""))
    cams = {p[1] for p in (parse_key_tag(k) for k in found) if p}
    if len(cams) != 1:
        return None
    return next(k for k in found if parse_key_tag(k)[1] in cams)


def tag_key(value: str | None) -> tuple[str, str] | None:
    """Etiqueta de tonalidad → (nombre, camelot). Admite «11A», «Ebm», «11A/Ebm»…"""
    from .analysis import parse_key_tag
    if not value:
        return None
    value = value.strip()
    r = parse_key_tag(value)
    if r:
        return r
    parts = [parse_key_tag(p) for p in re.split(r"\s*[/|,;]\s*|\s+-\s+|\s+", value) if p]
    cams = {p[1] for p in parts if p}
    return next(p for p in parts if p) if len(cams) == 1 else None


def tag_bpm(value) -> float | None:
    try:
        b = float(str(value).strip().replace(",", ".").split()[0])
    except (ValueError, IndexError):
        return None
    return b if TAG_BPM[0] <= b <= TAG_BPM[1] else None


def gather(path: str, key_tag: str | None = None, bpm_tag=None) -> FileHints:
    """Junta lo que dicen las etiquetas (primero) y el nombre del archivo."""
    from .analysis import parse_key_tag
    h = FileHints()
    k = tag_key(key_tag)
    if k:
        h.key, h.camelot = k
        h.key_source = "etiqueta"
    else:
        nk = name_key(path)
        if nk:
            h.key, h.camelot = parse_key_tag(nk)
            h.key_source = "nombre"
    b = tag_bpm(bpm_tag) if bpm_tag is not None else None
    if b:
        h.bpms.append((b, "etiqueta"))
    nb = name_bpm(path)
    if nb and not any(abs(nb - x) < 0.5 for x, _ in h.bpms):
        h.bpms.append((nb, "nombre"))
    return h


def from_file(path: str, tags=None) -> FileHints:
    """Pistas de tonalidad/BPM de un archivo. `tags` es el resultado de audio.read_tags
    si ya se tiene (para no leer el archivo dos veces)."""
    if tags is None:
        from .audio import read_tags
        tags = read_tags(path)
    return gather(path, getattr(tags, "key", None), getattr(tags, "bpm", None))


# --------------------------------------------------------------------------- limpiar nombres
# Lo que añaden las DJ pools y las herramientas de renombrar al nombre del archivo y que
# no vale para la versión nueva (contado en una biblioteca real de ~5.600 pistas):
# «[None]», géneros entre corchetes («[Reggaeton]», «[(35)House]»), rangos de BPM
# («[89-123]»), «(Boxremixes)», «[LOW-QL]», la tonalidad delante («4A - ») o detrás
# («- 9A»), el número de pista («085 - Artista - …») y el BPM dentro del texto
# («(… Live Mashup 88Bpm)»). Lo que es del título («(Remix)», «(feat. X)», «(Original
# Mix)», «A x B») se queda.
_GENRE_WORDS = (
    "reggaeton", "reggaetoon", "reggaeton lento", "reggaeton old school", "trap",
    "trap latino", "latin trap", "dembow", "afro", "afro house", "afrobeat", "house",
    "tech house", "techno", "latin", "latin pop", "latin house", "electro latino",
    "electro", "funk", "bachata", "salsa", "merengue", "cumbia", "pop", "dance", "edm",
    "moombahton", "urbano", "urban", "remember", "otros", "other", "desconocido",
    "unknown", "none", "null")
_B = r"[\[(]"                               # abre corchete o paréntesis
_E = r"[\])]"                               # y lo cierra
_JUNK = [
    # [None], [], [Reggaeton], [(35)House], [LOW-QL], [Best Quality]
    re.compile(r"\[\s*(?:\(\d+\)\s*)?(?:" + "|".join(_GENRE_WORDS) + r")?\s*\]", re.I),
    re.compile(r"\[\s*(?:low[\s-]?ql|low[\s-]?quality|best\s+quality|hq|hd)\s*\]", re.I),
    # (Boxremixes), [www.algo.com], (prodjpool.com)
    re.compile(rf"{_B}\s*(?:www\.)?box\s*remixes(?:\.com)?\s*{_E}", re.I),
    re.compile(rf"{_B}[^\[\]()]*(?:www\.|https?://|\.(?:com|net|org|biz|es|info)\b)[^\[\]()]*{_E}",
               re.I),
    # rangos de BPM y BPM o kbps entre corchetes, en cualquier sitio: [89-123], (100-110 Bpm)
    re.compile(rf"{_B}\s*\d{{2,3}}(?:\s*[-–—]\s*\d{{1,3}})+\s*(?:bpm)?\s*{_E}", re.I),
    re.compile(rf"{_B}\s*{_NUM}(?:\s*(?:o|or|y|and|/)\s*{_NUM})?\s*bpm\s*{_E}", re.I),
    re.compile(rf"{_B}\s*\d{{2,3}}\s*kbps\s*{_E}", re.I),
    # BPM o tonalidad entre corchetes en medio: «… [88] [7A] V2»
    re.compile(rf"\[\s*(?:{_NUM}|(?:1[0-2]|0?[1-9])[ABab])\s*\]"),
    # BPM dentro del texto: «(Live Mashup 88Bpm)», «… 100-110 Bpm»
    re.compile(rf"\s*(?<![\w.,]){_NUM}(?:\s*(?:[-–—/]|o|or|y|and)\s*{_NUM})?\s*bpm\b", re.I),
    # tonalidad al final de una etiqueta con palabras: «(Live 2B)» → «(Live)»
    re.compile(r"(?<=[A-Za-z])\s+(?:1[0-2]|0?[1-9])[AB](?=\s*\))"),
    # usuario de redes del que lo subió: «@manrique.dj»
    re.compile(r"(?<!\S)@[\w.]+"),
]
# BPM suelto al final, detrás de un paréntesis: «(… Mashup) 105» (como lee name_bpm)
_TRAIL_BPM = re.compile(r"(?<=[\])])\s*-?\s*(\d{2,3})\s*$")
# delante: «4A - », «(4A) - », «8A - 128 - » (Mixed In Key)
_LEAD_KEY = re.compile(r"^\s*\(?(?:1[0-2]|0?[1-9])[ABab]\)?\s*-\s*(?:\d{2,3}\s*-\s*)?")
# detrás: «… - 9A»
_TRAIL_KEY = re.compile(r"\s+-\s*(?:1[0-2]|0?[1-9])[ABab]\s*$")
# número de pista delante solo si después sigue «Artista - Título» (no rompe «311 - Amber»)
_LEAD_TRACKNO = re.compile(r"^\s*\d{1,3}\s*[-.]\s+(?=\S.*\s-\s)")
# las etiquetas de BPM y tonalidad del principio o del final: «[81] [10B]», «(12B)»
_TAG = r"[\[\(]\s*(\d{2,3}(\.\d+)?\s*(bpm)?|\d{1,2}[ab])\s*[\]\)]"


def clean_name(stem: str) -> str:
    """El nombre de la canción sin lo que añaden las pools y los renombradores (ver
    arriba) ni las etiquetas de BPM y tonalidad del original, que ya no valen para la
    versión nueva. Si no queda nada, «cancion»."""
    s = re.sub(r"\s+", " ", stem.replace("_", " ")).strip()
    prev = None
    while s != prev:
        prev = s
        for rx in _JUNK:
            s = rx.sub("", s)
        s = _LEAD_KEY.sub("", s)
        s = _LEAD_TRACKNO.sub("", s)
        s = _TRAIL_KEY.sub("", s)
        m = _TRAIL_BPM.search(s)
        if m and NAME_BPM[0] <= int(m.group(1)) <= NAME_BPM[1]:
            s = s[:m.start()]
        s = re.sub(rf"^(\s*{_TAG})+\s*", "", s, flags=re.I)
        s = re.sub(rf"(\s*{_TAG})+\s*$", "", s, flags=re.I)
        # lo que queda suelto: «( )», espacios antes de «)», guiones colgando
        s = re.sub(r"[\[(]\s*[\])]", "", s)
        s = re.sub(r"\(\s+", "(", s)
        s = re.sub(r"\s+\)", ")", s)
        s = re.sub(r"\s+-(?:\s+-)+\s+", " - ", s)
        s = re.sub(r"\s{2,}", " ", s).strip(" -–")
    return s or "cancion"
