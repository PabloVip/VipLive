"""Exportar una versión: archivo de audio con etiquetas y carátula, y entrada en el
XML de rekordbox con rejilla y hot cues."""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from . import rekordbox
from .arrange import LiveParams, Result, Track, render
from .audio import SR, encode, measure_lag, safe_name, unique_path

SUFFIX = " (Live Mashup)"
XML_NAME = "VipLive_rekordbox.xml"


@dataclass
class ExportOptions:
    out_dir: str
    ext: str = ".mp3"
    bpm_in_name: bool = True
    key_in_name: bool = False
    write_xml: bool = True
    overwrite: bool = False


def clean_stem(stem: str) -> str:
    """Quita del final las etiquetas de BPM y tonalidad del archivo original
    («[81] [10B]», «(100 Bpm)», «(12B)»…), que ya no valen para la versión nueva."""
    tag = r"[\[\(]\s*(\d{2,3}(\.\d+)?\s*(bpm)?|\d{1,2}[ab])\s*[\]\)]"
    stem = re.sub(rf"^(\s*{tag})+\s*", "", stem, flags=re.I)
    stem = re.sub(rf"(\s*{tag})+\s*$", "", stem, flags=re.I)
    return stem.strip() or "cancion"


def out_name(t: Track, o: ExportOptions) -> str:
    a = t.analysis
    name = clean_stem(Path(t.path).stem) + SUFFIX
    if o.bpm_in_name:
        bpm = a.grid.bpm
        name += f" [{round(bpm) if abs(bpm - round(bpm)) < 0.05 else round(bpm, 1)}]"
    if o.key_in_name and a.camelot:
        name += f" [{a.camelot}]"
    return safe_name(name) + o.ext


def export(t: Track, p: LiveParams, o: ExportOptions, result: Result | None = None) -> Path:
    r = result or render(t, p)
    out = Path(o.out_dir) / out_name(t, o)
    if not o.overwrite:
        out = unique_path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    a = t.analysis
    encode(r.audio, out, source=t.path, title=(t.title or Path(t.path).stem) + SUFFIX,
           bpm=a.grid.bpm, key=a.key)
    if o.write_xml:
        lag = measure_lag(r.audio, str(out))
        rekordbox.write_xml(
            str(Path(o.out_dir) / XML_NAME), str(out),
            title=(t.title or Path(t.path).stem) + SUFFIX, artist=t.artist, bpm=a.grid.bpm,
            first_downbeat=lag, cues=[(k, n, s + lag) for k, n, s in r.cues],
            total_time=r.audio.shape[1] / SR, key=a.key)
    return out
