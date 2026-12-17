"""Exportar una versión: archivo de audio con etiquetas y carátula, y entrada en el
XML de rekordbox con rejilla y hot cues."""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from . import rekordbox
from .arrange import LiveParams, Result, Track, render
from .audio import (SR, encode, measure_lag, normalize_lufs, safe_name, true_peak_limit,
                    unique_path)

SUFFIX = " (Live Mashup)"
# «Short Edit» es como llaman las DJ pools a la versión corta (otras: «Cut Mix», «Quick Hit»)
SUFFIXES = {"live": SUFFIX, "extended": " (Extended)", "short": " (Short Edit)"}


def suffix_for(p: LiveParams | None) -> str:
    return SUFFIXES.get(getattr(p, "kind", "live"), SUFFIX)
XML_NAME = "VipLive_rekordbox.xml"


@dataclass
class ExportOptions:
    out_dir: str
    ext: str = ".mp3"
    bpm_in_name: bool = True
    key_in_name: bool = False
    write_xml: bool = True
    overwrite: bool = False
    extras: bool = False          # también el a capela y el instrumental de la canción
    also_extended: bool = False   # con un live mashup, también la versión extended


def clean_stem(stem: str) -> str:
    """Quita del final las etiquetas de BPM y tonalidad del archivo original
    («[81] [10B]», «(100 Bpm)», «(12B)»…), que ya no valen para la versión nueva."""
    tag = r"[\[\(]\s*(\d{2,3}(\.\d+)?\s*(bpm)?|\d{1,2}[ab])\s*[\]\)]"
    stem = re.sub(rf"^(\s*{tag})+\s*", "", stem, flags=re.I)
    stem = re.sub(rf"(\s*{tag})+\s*$", "", stem, flags=re.I)
    return stem.strip() or "cancion"


EXTRAS = {"acapella": " (Acapella)", "instrumental": " (Instrumental)"}


def out_name(t: Track, o: ExportOptions, suffix: str = SUFFIX) -> str:
    a = t.analysis
    name = clean_stem(Path(t.path).stem) + suffix
    if o.bpm_in_name:
        bpm = a.grid.bpm
        name += f" [{round(bpm) if abs(bpm - round(bpm)) < 0.05 else round(bpm, 1)}]"
    if o.key_in_name and a.camelot:
        name += f" [{a.camelot}]"
    return safe_name(name) + o.ext


def export(t: Track, p: LiveParams, o: ExportOptions, result: Result | None = None) -> Path:
    r = result or render(t, p)
    sfx = suffix_for(p)
    out = Path(o.out_dir) / out_name(t, o, sfx)
    if not o.overwrite:
        out = unique_path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    a = t.analysis
    encode(r.audio, out, source=t.path, title=(t.title or Path(t.path).stem) + sfx,
           bpm=a.grid.bpm, key=a.key)
    if o.write_xml:
        lag = measure_lag(r.audio, str(out))
        # tempo variable: una marca de tempo por compás (o por cambio) para que la
        # rejilla de rekordbox siga a la de la versión
        tempos = rekordbox.tempo_marks(r.bar_times, lag) if r.variable and r.bar_times else None
        rekordbox.write_xml(
            str(Path(o.out_dir) / XML_NAME), str(out),
            title=(t.title or Path(t.path).stem) + sfx, artist=t.artist, bpm=a.grid.bpm,
            first_downbeat=lag, cues=[(k, n, s + lag) for k, n, s in r.cues],
            total_time=r.audio.shape[1] / SR, key=a.key, tempos=tempos)
    if o.extras:
        export_extras(t, p, o)
    if o.also_extended and getattr(p, "kind", "live") == "live":
        from dataclasses import replace as _r
        from .arrange import default_params
        pe = _r(default_params(t, "Extended"), lufs=p.lufs)
        export(t, pe, _r(o, extras=False, also_extended=False))
    return out


def extras_audio(t: Track, p: LiveParams) -> dict[str, "np.ndarray"]:
    """La canción entera solo con la voz (limpia) y sin la voz, con el mismo volumen
    final que la versión live."""
    import numpy as np
    voc = t.clean_vocals() if p.clean_vocals else t.stems["vocals"]
    inst = t.stems["drums"] + t.stems["bass"] + t.stems["other"]
    out = {}
    for kind, x in (("acapella", voc), ("instrumental", inst)):
        x = x.astype(np.float32, copy=True)
        if p.lufs is not None:
            x = normalize_lufs(x, p.lufs)
        out[kind] = true_peak_limit(x, -1.0)
    return out


def export_extras(t: Track, p: LiveParams, o: ExportOptions) -> list[Path]:
    a = t.analysis
    first = next((b for b in a.bar_times if b >= 0), 0.0)
    done = []
    for kind, x in extras_audio(t, p).items():
        out = Path(o.out_dir) / out_name(t, o, EXTRAS[kind])
        if not o.overwrite:
            out = unique_path(out)
        title = (t.title or Path(t.path).stem) + EXTRAS[kind]
        encode(x, out, source=t.path, title=title, bpm=a.grid.bpm, key=a.key)
        if o.write_xml:
            lag = measure_lag(x, str(out))
            tempos = rekordbox.tempo_marks(a.bar_times, lag) if a.variable else None
            rekordbox.write_xml(str(Path(o.out_dir) / XML_NAME), str(out), title=title,
                                artist=t.artist, bpm=a.grid.bpm, first_downbeat=first + lag,
                                cues=[], total_time=x.shape[1] / SR, key=a.key, tempos=tempos)
        done.append(out)
    return done
