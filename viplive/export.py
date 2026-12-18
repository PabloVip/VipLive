"""Exportar una versión: archivo de audio con etiquetas y carátula, y entrada en el
XML de rekordbox con rejilla y hot cues."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from . import rekordbox
from .arrange import (LiveParams, Result, Track, key_shift, render, tempo_rate, version_bpm,
                      version_key)
from .audio import (SR, ExportError, encode, ensure_dir, fit_name, lufs, measure_lag,
                    os_error_message, true_peak, true_peak_gain, true_peak_limit,
                    unique_path)

# Sufijos según el USB del DJ (5.629 nombres; ver el README):
# - «Live Mashup» para todo live con intro y final a capela: es el término de 160 de sus
#   307 lives (los Complet cortos también lo llevan) y lo que busca en su lista LIVE. El
#   Hype con efectos también es un live mashup (no una «Hype Intro», que es la canción
#   entera tras un ritmo): «(Live Mashup)». El Clásico corto y el largo, igual: solo
#   cambia cuánto tema queda, no las partes.
# - «Short Edit» es como llaman las DJ pools a la versión corta (18 en el USB; «Quick
#   Hit» 7, «Cut Mix» 1; «Intro Edit», 25, es otra cosa: solo le ponen intro).
# - «Hype Intro» la de intro de ritmo (201 de 216 en el USB del DJ lo llevan en el
#   nombre); si acaba a capela, «Hype Intro + Acapella Out» (los 6 del USB que acaban
#   así lo dicen en el nombre: «Hype Intro Acapella Out», «Acap Out (Hype Intro…)»).
# - «Extended» (833 nombres).
SUFFIX = " (Live Mashup)"
SUFFIXES = {"live": SUFFIX, "extended": " (Extended)", "short": " (Short Edit)",
            "hype": " (Hype Intro)", "hype_acap": " (Hype Intro + Acapella Out)"}


def version_type(p) -> str:
    """El tipo de versión para el nombre y la lista: el kind, o «hype» (Hype Intro)."""
    kind = getattr(p, "kind", "live")
    return "hype" if kind == "live" and getattr(p, "hype_intro", False) else kind


def suffix_for(p: LiveParams | None) -> str:
    vt = version_type(p)
    if vt == "hype" and getattr(p, "outro_bars", 0) > 0:
        return SUFFIXES["hype_acap"]          # la Hype Intro que acaba a capela
    return SUFFIXES.get(vt, SUFFIX)


def preset_suffix(name: str | None) -> str:
    """El sufijo de un estilo (arrange.PRESETS) sin montar nada."""
    from .arrange import PRESETS
    pr = PRESETS.get(name or "", {})
    return suffix_for(LiveParams(**{k: v for k, v in pr.items()
                                    if k in ("kind", "hype_intro", "outro_bars")}))


# lista del XML de rekordbox para cada tipo (ver rekordbox.LISTS); «HYPE INTRO», como su
# lista GENEROS/HypeIntro
LISTS = {"live": "LIVE", "extended": "EXTENDED", "short": "CORTA", "hype": "HYPE INTRO"}


def list_for(p: LiveParams | None) -> str:
    return LISTS.get(version_type(p), "LIVE")


XML_NAME = "VipLive_rekordbox.xml"


@dataclass
class ExportOptions:
    out_dir: str
    ext: str = ".mp3"
    bpm_in_name: bool = True
    key_in_name: bool = False     # la tonalidad en el nombre de todo lo que se exporta
    # aunque key_in_name esté apagado, los live mashup la llevan si la tonalidad viene del
    # archivo original (etiqueta o nombre, p. ej. de Mixed In Key) y no de la detección:
    # el 61 % de los Live de la biblioteca del DJ llevan la Camelot en el nombre
    key_if_reliable: bool = True
    write_xml: bool = True
    overwrite: bool = False
    extras: bool = False          # también el a capela y el instrumental de la canción
    stems: bool = False           # también las 4 pistas separadas de la canción (stems)
    also_extended: bool = False   # con un live mashup, también la versión extended


def clean_stem(stem: str) -> str:
    """El nombre de la canción sin las etiquetas de BPM y tonalidad del original
    («[81] [10B]», «(100 Bpm)», «(12B)»…), que ya no valen para la versión nueva, ni lo
    que añaden las pools («[None]», «[Reggaeton]», «(Boxremixes)», «4A - »…): ver
    filehints.clean_name."""
    from .filehints import clean_name
    return clean_name(stem)


EXTRAS = {"acapella": " (Acapella)", "instrumental": " (Instrumental)"}


def out_name(t: Track, o: ExportOptions, suffix: str = SUFFIX,
             p: LiveParams | None = None) -> str:
    """Nombre del archivo, con el BPM y la tonalidad de la versión (con el tempo y el
    tono que lleve p)."""
    a = t.analysis
    tail = suffix.strip()
    if o.bpm_in_name:
        bpm = version_bpm(a, p)
        tail += f" [{round(bpm) if abs(bpm - round(bpm)) < 0.05 else round(bpm, 1)}]"
    cam = version_key(a, p)[1]
    if cam and (o.key_in_name or _reliable_live_key(t, o, suffix, p)):
        tail += f" [{cam}]"
    return fit_name(clean_stem(Path(t.path).stem), tail, o.ext)


def _reliable_live_key(t: Track, o: ExportOptions, suffix: str, p: LiveParams | None) -> bool:
    """¿El live mashup lleva la tonalidad en el nombre aunque key_in_name esté apagado?
    Sí si la del original es fiable (de su etiqueta o su nombre). No en el a capela, el
    instrumental ni las pistas separadas."""
    return bool(o.key_if_reliable and getattr(p, "kind", "live") == "live"
                and suffix == suffix_for(p) and getattr(t.analysis, "key_from_tags", False))


def song_title(t: Track) -> str:
    """El título de la canción para las etiquetas y el XML, sin lo que añaden las pools ni
    las etiquetas de BPM y tonalidad del original («Azote [None] [100]» → «Azote»)."""
    return clean_stem(t.title or Path(t.path).stem)


def _xml(o: ExportOptions, track: Path, **kw) -> None:
    """Añade la pista al XML de rekordbox de la carpeta. Si no se puede escribir, el
    audio ya está guardado: se dice así."""
    xml = Path(o.out_dir) / XML_NAME
    try:
        rekordbox.write_xml(str(xml), str(track), **kw)
    except OSError as e:
        raise ExportError(f"Se guardó «{track.name}», pero no el XML de rekordbox: "
                          + os_error_message(e, o.out_dir)) from e


def export(t: Track, p: LiveParams, o: ExportOptions, result: Result | None = None) -> Path:
    t = t.pinned()          # la rejilla de este momento, aunque la interfaz la cambie a la vez
    r = result or render(t, p)
    sfx = suffix_for(p)
    ensure_dir(o.out_dir)
    out = Path(o.out_dir) / out_name(t, o, sfx, p)
    if not o.overwrite:
        out = unique_path(out)
    a = t.analysis
    bpm, key = version_bpm(a, p), version_key(a, p)[0]
    title = song_title(t) + sfx
    encode(r.audio, out, source=t.path, title=title, bpm=bpm, key=key)
    if o.write_xml:
        lag = measure_lag(r.audio, str(out))
        # tempo variable: una marca de tempo por compás (o por cambio) para que la
        # rejilla de rekordbox siga a la de la versión
        tempos = rekordbox.tempo_marks(r.bar_times, lag) if r.variable and r.bar_times else None
        _xml(
            o, out,
            title=title, artist=t.artist, bpm=bpm,
            first_downbeat=(r.bar_times[0] if r.bar_times else 0.0) + lag,
            cues=[(k, n, s + lag) for k, n, s in r.cues],
            total_time=r.audio.shape[1] / SR, key=key, tempos=tempos, playlist=list_for(p))
    if o.extras:
        export_extras(t, p, o)
    if o.stems:
        export_stems(t, p, o)
    if o.also_extended and getattr(p, "kind", "live") == "live":
        from dataclasses import replace as _r
        from .arrange import default_params
        pe = _r(default_params(t, "Extended"), lufs=p.lufs, target_bpm=p.target_bpm,
                semitones=p.semitones)
        export(t, pe, _r(o, extras=False, stems=False, also_extended=False))
    return out


def extras_audio(t: Track, p: LiveParams) -> dict[str, "np.ndarray"]:
    """La canción entera solo con la voz (limpia) y sin la voz, con el tempo y el tono
    de la versión y su mismo criterio de volumen (shared_level, como las pistas
    separadas): no se igualan cada uno por su lado. Con un live, UNA ganancia, la que
    lleva la canción entera (a capela + instrumental) a p.lufs, y el mismo limitador
    para los dos; con un extended o una corta, el volumen del original.

    Así el a capela y el instrumental suman la canción al volumen de la versión: los DJ
    los ponen a la vez (o el a capela encima de su live) y antes el a capela, igualado
    solo a −9 LUFS, salía varios dB más fuerte que la voz en el tema (y el instrumental,
    algo más fuerte que la base)."""
    voc = t.clean_vocals() if p.clean_vocals else t.stems["vocals"]
    inst = t.stems["drums"] + t.stems["bass"] + t.stems["other"]
    rate, semis = tempo_rate(t.analysis, p), key_shift(p)
    xs = {"acapella": voc, "instrumental": inst}
    if rate != 1.0 or semis:
        from . import stretch as ST
        if ST.available():
            xs = {k: ST.stretch(x, rate, semis) for k, x in xs.items()}
        else:
            rate, semis = 1.0, 0
    out, _ = shared_level(t, p, xs, stretched=rate != 1.0 or bool(semis), own_peaks=True)
    return out


def _whole_song_grid(t: Track, p: LiveParams):
    """Rejilla, BPM y tonalidad de la canción entera con el tempo y el tono de p (para el
    a capela, el instrumental y las pistas separadas): (compases, primer «1» ≥ 0, bpm,
    tonalidad)."""
    import numpy as np
    from . import stretch as ST
    a = t.analysis
    # con otro tempo, la rejilla del original llega antes (t / rate), como el audio
    rate = tempo_rate(a, p) if ST.available() else 1.0
    bars = np.asarray(a.bar_times, float) / rate
    first = next((b for b in bars if b >= 0), 0.0)
    bpm, key = a.grid.bpm * rate, version_key(a, p)[0] if ST.available() else a.key
    return bars, first, bpm, key


def _write_whole(t: Track, o: ExportOptions, x, out: Path, title: str, grid,
                 playlist: str) -> None:
    """Escribe una pista de la canción entera (sin cues) y su entrada en el XML (en la
    lista playlist)."""
    bars, first, bpm, key = grid
    encode(x, out, source=t.path, title=title, bpm=bpm, key=key)
    if o.write_xml:
        lag = measure_lag(x, str(out))
        tempos = rekordbox.tempo_marks(bars, lag) if t.analysis.variable else None
        _xml(o, out, title=title, artist=t.artist, bpm=bpm, first_downbeat=first + lag,
             cues=[], total_time=x.shape[1] / SR, key=key, tempos=tempos, playlist=playlist)


def export_extras(t: Track, p: LiveParams, o: ExportOptions) -> list[Path]:
    t = t.pinned()
    grid = _whole_song_grid(t, p)
    done = []
    for kind, x in extras_audio(t, p).items():
        out = Path(o.out_dir) / out_name(t, o, EXTRAS[kind], p)
        if not o.overwrite:
            out = unique_path(out)
        _write_whole(t, o, x, out, song_title(t) + EXTRAS[kind], grid, kind.upper())
        done.append(out)
    return done


# --------------------------------------------------------------------------- pistas separadas
# Los nombres de Serato DJ (Vocals, Melody, Bass, Drums), en inglés como «Acapella» e
# «Instrumental», que es como los ven los DJ en las pools y en el software. «Vocals» y
# no «Acapella»: es la voz tal como sale de la separación (sin limpiar), para que las
# cuatro sumen la canción; el a capela limpio es el de EXTRAS.
STEMS = {"vocals": " (Vocals)", "drums": " (Drums)", "bass": " (Bass)", "other": " (Melody)"}
# Cada canción en su carpeta: cuatro archivos por canción en la carpeta de salida
# taparían las versiones. Una carpeta se arrastra entera a rekordbox, Serato o Traktor.
STEMS_DIR = " (Stems)"


def stems_dir(t: Track, o: ExportOptions) -> Path:
    return Path(o.out_dir) / fit_name(clean_stem(Path(t.path).stem), STEMS_DIR.strip(), "")


def stems_names(t: Track, o: ExportOptions, p: LiveParams | None) -> list[Path]:
    d = stems_dir(t, o)
    return [d / out_name(t, o, STEMS[k], p) for k in STEMS]


def _free_set(paths: list[Path]) -> list[Path]:
    """Los cuatro nombres libres con el mismo número de copia (« (1)», « (2)»…): así los
    de una misma tanda siguen yendo juntos."""
    if not any(q.exists() for q in paths):
        return paths
    for i in range(1, 1000):
        alt = [q.with_name(f"{q.stem} ({i}){q.suffix}") for q in paths]
        if not any(q.exists() for q in alt):
            return alt
    return [unique_path(q) for q in paths]


def stems_audio(t: Track, p: LiveParams | None, ceiling_db: float | None = None
                ) -> tuple[dict[str, "np.ndarray"], float]:
    """Las cuatro pistas de la canción entera con el tempo y el tono de p, y la ganancia
    común aplicada. No se igualan una a una: llevan todas la misma ganancia y el mismo
    limitador (el de la mezcla), así siguen sumando la canción y el DJ puede ponerlas a
    la vez en varios platos (shared_level)."""
    xs = {k: t.stems[k] for k in STEMS}
    rate, semis = tempo_rate(t.analysis, p), key_shift(p)
    if rate != 1.0 or semis:
        from . import stretch as ST
        if ST.available():
            xs = {k: ST.stretch(x, rate, semis) for k, x in xs.items()}
        else:
            rate, semis = 1.0, 0
    return shared_level(t, p, xs, ceiling_db, stretched=rate != 1.0 or bool(semis))


def shared_level(t: Track, p: LiveParams | None, xs: dict[str, "np.ndarray"],
                 ceiling_db: float | None = None, stretched: bool = False,
                 own_peaks: bool = False) -> tuple[dict[str, "np.ndarray"], float]:
    """Volumen de unas pistas que suman la canción (las cuatro separadas, o el a capela
    y el instrumental): la misma ganancia y el mismo limitador para todas (los de su
    suma), así siguen sumando la canción. Si aun así alguna pasa de ceiling_db de pico
    real, se bajan todas por igual. Devuelve (pistas nuevas, ganancia).

    El volumen sigue al de la versión elegida (arrange.keeps_level): en un live (o sin
    versión) la ganancia lleva la suma a p.lufs y el techo es −1 dBTP; en un extended
    o una corta, que se quedan al volumen del original, las pistas también
    (sin ganancia) y el techo es el pico real del original (como su tema, que no se
    toca), o entre −1 y 0 dBTP si cambian el tempo o el tono (stretched: el estirado
    mueve los picos, como en arrange.master_audio). Así, juntas suenan como esa
    versión.

    own_peaks (el a capela y el instrumental): una pista que aún pase del techo (la voz
    y la base se tapan en parte los picos en la suma, así que por separado a veces los
    tienen más altos) pasa por su propio limitador, que solo toca esos picos, en vez de
    bajar todas por igual: con las canciones reales eso las dejaba 1,5–1,8 dB por debajo
    de la versión."""
    import numpy as np
    from .arrange import keeps_level, source_peak_db
    keep = p is not None and keeps_level(p)
    if ceiling_db is None:
        ceiling_db = -1.0
        if keep:
            peak = source_peak_db(t)
            ceiling_db = float(np.clip(peak, -1.0, 0.0))
            if not stretched:
                ceiling_db = max(peak, ceiling_db)
    mix = sum(xs.values())
    g = 1.0
    target = None if keep else getattr(p, "lufs", None)
    if target is not None:
        cur = lufs(mix)
        if np.isfinite(cur):
            g = float(10 ** (np.clip(target - cur, -12, 10) / 20))   # como normalize_lufs
    mix *= np.float32(g)
    curve = true_peak_gain(mix, ceiling_db)
    del mix
    # (copias nuevas: las pistas de la canción se quedan como están)
    xs = {k: (x * np.float32(g) if curve is None else x * np.float32(g) * curve)
          for k, x in xs.items()}
    if own_peaks:
        return {k: true_peak_limit(x, ceiling_db) for k, x in xs.items()}, g
    ceil = 10 ** (ceiling_db / 20)
    top = max(true_peak(x) for x in xs.values())
    if top > ceil:
        s = np.float32(ceil / top)
        g *= float(s)
        for k in xs:
            xs[k] *= s
    return xs, g


def export_stems(t: Track, p: LiveParams | None, o: ExportOptions) -> list[Path]:
    """Exporta la voz, la batería, el bajo y la melodía de la canción entera, con el tempo
    y el tono de p, en «<canción> (Stems)/», cada una con sus etiquetas y su entrada en
    el XML de rekordbox (con la misma rejilla: cuadran al cargarlas en varios platos)."""
    t = t.pinned()
    grid = _whole_song_grid(t, p)
    d = stems_dir(t, o)
    ensure_dir(d)
    outs = stems_names(t, o, p)
    if not o.overwrite:
        outs = _free_set(outs)
    xs, _ = stems_audio(t, p)
    base = song_title(t)
    for (kind, x), out in zip(xs.items(), outs):
        _write_whole(t, o, x, out, base + STEMS[kind], grid, "STEMS")
    return outs


# --------------------------------------------------------------------------- mashup

MASHUP_SUFFIX = " (Mashup)"
MASHUP_DROP = ("TSRC", "ISRC", "BARCODE", "UPC", "album_artist")


def song_name(title: str, path: str, artist: str = "") -> str:
    """Nombre corto de una canción para el mashup: su título (de la etiqueta) o el del
    archivo sin «Artista - » delante ni etiquetas de BPM y tono, y sin lo que añaden las
    pools (la versión y quién la hizo, el género, el BPM: filehints.song_part)."""
    from .filehints import song_part
    return song_part(title, path, artist)


def track_name(t) -> str:
    """song_name de una canción (Track o elemento de la lista: con title, path, artist)."""
    return song_name(getattr(t, "title", "") or "", t.path, getattr(t, "artist", "") or "")


def mashup_title(ta: Track, tb: Track) -> str:
    """«A x B» (A pone la voz; B, la base), como los mashups de DJ."""
    return f"{track_name(ta)} x {track_name(tb)}"


def mashup_artist(ta: Track, tb: Track) -> str:
    seen = []
    for a in (ta.artist, tb.artist):
        if a and a not in seen:
            seen.append(a)
    return ", ".join(seen)


def mashup_suffix(bpm_from: float | None = None, bpm_to: float | None = None) -> str:
    """« (Mashup)», o « (Mashup 97-126)» si cambia de tempo al pasar de A a B (como las
    pools: 202 mashups del USB del DJ llevan los dos BPM)."""
    if bpm_from and bpm_to and round(bpm_from) != round(bpm_to):
        return f" (Mashup {round(bpm_from)}-{round(bpm_to)})"
    return MASHUP_SUFFIX


def mashup_out_name(ta: Track, tb: Track, o: ExportOptions, bpm: float,
                    camelot: str | None = None, bpm_from: float | None = None) -> str:
    tail = mashup_suffix(bpm_from, bpm).strip()
    if o.bpm_in_name:
        tail += f" [{round(bpm) if abs(bpm - round(bpm)) < 0.05 else round(bpm, 1)}]"
    if o.key_in_name and camelot:
        tail += f" [{camelot}]"
    return fit_name(mashup_title(ta, tb), tail, o.ext)


def export_mashup(ta: Track, tb: Track, p, o: ExportOptions, result=None) -> Path:
    """Exporta el mashup de ta (voz) y tb (base): audio con la carátula y etiquetas de
    la canción de la voz, título «A x B (Mashup)» («A x B (Mashup 97-126)» si cambia de
    tempo), el tempo y la tonalidad de la base y su entrada en el XML de rekordbox
    (rejilla, con una marca de tempo por compás si cambia, y hot cues)."""
    from . import mashup as MX
    r = result or MX.render(ta, tb, p, names=(track_name(ta), track_name(tb)))
    camelot = tb.analysis.camelot
    ensure_dir(o.out_dir)
    bpm_from = getattr(r, "bpm_from", 0.0) or None
    out = Path(o.out_dir) / mashup_out_name(ta, tb, o, r.bpm, camelot, bpm_from)
    if not o.overwrite:
        out = unique_path(out)
    title = mashup_title(ta, tb) + mashup_suffix(bpm_from, r.bpm)
    artist = mashup_artist(ta, tb)
    # con la carátula y el álbum de la canción de la voz, pero no su código ISRC ni de
    # barras ni su artista del álbum: el mashup no es esa grabación
    encode(r.audio, out, source=ta.path, title=title, bpm=r.bpm, key=r.key,
           artist=artist, drop=MASHUP_DROP)
    if o.write_xml:
        lag = measure_lag(r.audio, str(out))
        tempos = rekordbox.tempo_marks(r.bar_times, lag) if r.variable and r.bar_times else None
        first = next((t for t in r.bar_times if t >= -1e-6), 0.0)
        _xml(
            o, out, title=title, artist=artist,
            bpm=r.bpm, first_downbeat=first + lag, cues=[(k, n, s + lag) for k, n, s in r.cues],
            total_time=r.audio.shape[1] / SR, key=r.key, tempos=tempos, playlist="MASHUP")
    return out


# --------------------------------------------------------------------------- tres canciones / transición

def chain_title(tracks: list[Track]) -> str:
    """«A x B x C» (o «A x B» en una transición)."""
    return " x ".join(track_name(t) for t in tracks)


def chain_artist(tracks: list[Track]) -> str:
    seen = []
    for t in tracks:
        if t.artist and t.artist not in seen:
            seen.append(t.artist)
    return ", ".join(seen)


def chain_out_name(tracks: list[Track], o: ExportOptions, bpm: float, camelot: str | None,
                   suffix: str) -> str:
    tail = suffix.strip()
    if o.bpm_in_name:
        tail += f" [{round(bpm) if abs(bpm - round(bpm)) < 0.05 else round(bpm, 1)}]"
    if o.key_in_name and camelot:
        tail += f" [{camelot}]"
    return fit_name(chain_title(tracks), tail, o.ext)


def export_chain(tracks: list[Track], p, o: ExportOptions, result=None) -> Path:
    """Exporta un mashup de tres canciones («A x B x C (Mashup)») o una transición
    («A x B (Transition 97-126)»): la carátula y etiquetas de la primera, el tempo y la
    tonalidad de la última y su entrada en el XML de rekordbox (lista MASHUP o
    TRANSITION, rejilla con una marca de tempo por compás si cambia y hot cues)."""
    from . import mashup3 as M3
    names = [track_name(t) for t in tracks]
    r = result or M3.render(tracks, p, names=names)
    last = tracks[-1]
    camelot = M3.chain_camelot([t.analysis for t in tracks], p)
    sfx = M3.name_suffix([t.analysis.grid.bpm for t in tracks], p)
    ensure_dir(o.out_dir)
    out = Path(o.out_dir) / chain_out_name(tracks, o, r.bpm, camelot, sfx)
    if not o.overwrite:
        out = unique_path(out)
    title = chain_title(tracks) + sfx
    artist = chain_artist(tracks)
    encode(r.audio, out, source=tracks[0].path, title=title, bpm=r.bpm, key=r.key,
           artist=artist, drop=MASHUP_DROP)
    if o.write_xml:
        lag = measure_lag(r.audio, str(out))
        tempos = rekordbox.tempo_marks(r.bar_times, lag) if r.variable and r.bar_times else None
        first = next((t for t in r.bar_times if t >= -1e-6), 0.0)
        _xml(o, out, title=title, artist=artist, bpm=r.bpm, first_downbeat=first + lag,
             cues=[(k, n, s + lag) for k, n, s in r.cues], total_time=r.audio.shape[1] / SR,
             key=r.key, tempos=tempos,
             playlist="TRANSITION" if getattr(p, "kind", "") == "transition" else "MASHUP")
    return out


def export_mash(tracks: list[Track], p, o: ExportOptions) -> Path:
    """Un mashup de la lista: de dos canciones (export_mashup), de tres o una transición."""
    if len(tracks) == 2 and getattr(p, "kind", "mashup") != "transition":
        return export_mashup(tracks[0], tracks[1], p, o)
    return export_chain(tracks, p, o)


def mash_out_name(tracks: list[Track], p, o: ExportOptions) -> str:
    """El nombre del archivo de un mashup de la lista (antes de montarlo)."""
    from . import mashup as MX
    from . import mashup3 as M3
    a = [t.analysis for t in tracks]
    if len(tracks) == 2 and getattr(p, "kind", "mashup") != "transition":
        bpm = MX.mash_bpm(a[0], a[1], p)
        tc = MX.tempo_change(a[0].grid.bpm, a[1].grid.bpm, p)
        return mashup_out_name(tracks[0], tracks[1], o, bpm, a[1].camelot,
                               tc[0] if tc else None)
    bpms = [x.grid.bpm for x in a]
    return chain_out_name(tracks, o, M3.chain_bpm(bpms, p), M3.chain_camelot(a, p),
                          M3.name_suffix(bpms, p))
