"""Montaje de la versión «live mashup».

Estructura (sacada de los live mashups de referencia):
  1. Intro melódica     solo la melodía (la intro original o la de la estrofa en bucle)
  2. Voz + melodía      la voz a capela sobre la melodía; el bajo, opcional, en la 2.ª mitad
  3. Tema completo      entra todo en el «1» (con la mezcla original, sin artefactos)
  4. Final a capela     solo la voz, y se acaba con eco, reverb o fundido

Además: versión extended (intro con ritmo y la canción entera hasta su propio final,
make_extended), versión corta (short edit: un bloque seguido del tema con intro y final
de batería y bajo, o la 1.ª estrofa y el 1.er estribillo y un salto al último,
make_short) y Open Show (intro con la voz del estribillo sin bombo, subida y drop al
tema entero, make_openshow).

Todas las partes empiezan y acaban en una línea de compás, así que la versión final
tiene una rejilla limpia: el compás 1 empieza en 0:00."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field, replace

import numpy as np

from . import fx
from .analysis import Analysis, level_db
from .audio import SR, lufs, master as _master, true_peak_limit
from .separation import STEMS

INTRO, ACAPELLA, FULL, OUTRO, TAIL = "intro", "acapella", "full", "outro", "tail"
BEAT_INTRO, BEAT_OUTRO = "beat_intro", "beat_outro"          # de la versión extended
LAST_HOOK = "last_hook"                                         # de la versión corta
OPEN_INTRO = "open_intro"                                       # del Open Show
SECTION_NAMES = {INTRO: "Intro melódica", ACAPELLA: "Voz + melodía", FULL: "Tema completo",
                 OUTRO: "Final a capela", TAIL: "Cola", BEAT_INTRO: "Intro con ritmo",
                 BEAT_OUTRO: "Final instrumental", LAST_HOOK: "Último estribillo",
                 OPEN_INTRO: "Intro con el estribillo"}
INSTRUMENTAL = ("drums", "bass", "other")
DRUMS_BASS = ("drums", "bass")         # intro y final de las cortas de DJ pool («DB×8»)
HATS = "hats"                          # la batería sin bombo (paso alto): «stem» del Open Show
# Tipos de versión que se quedan al volumen del original (sin normalizar a LUFS ni bajar
# el tema con el limitador): en los extended, open show y cortas de referencia el tema
# es idéntico al original y suena igual de fuerte (+0,04 dB de mediana, picos > 0 dBTP).
KEEP_LEVEL_KINDS = ("extended", "short", "openshow")
SHORT_STYLES = {"pool": "Seguida (como las DJ pools)", "jump": "Con salto al último estribillo"}

BUILDS = {"none": "Nada", "roll": "Redoble de caja", "riser": "Subida (ruido)",
          "filter": "Filtro que quita los graves", "stutter": "Repetición de la voz"}
ENDINGS = {"echo": "Eco que se apaga", "reverb": "Reverb", "stop": "Frenazo (como un vinilo)",
           "fade": "Fundido corto"}
VOCAL_START = {"voice": "Donde empieza a cantar", "hook": "En el estribillo"}
OUTRO_SOURCE = {"last": "Los últimos compases cantados", "hook": "El último estribillo",
                "next": "Lo que sigue tras el corte"}
# con el tema recortado (body_cut), el estribillo del final es el primero (el gancho)
OUTRO_SOURCE_CUT = {"next": "La letra que sigue al corte", "hook": "El estribillo",
                    "last": "Los últimos compases cantados"}
# En 10 de los 12 live mashups de referencia la intro lleva batería (desde el principio o
# desde la mitad): así el DJ puede cuadrar la mezcla. Se saca del arranque del tema.
INTRO_DRUMS = {"none": "No", "half": "2.ª mitad", "all": "Toda"}
# Cuánto tema queda en un live con el tema recortado (body_cut): las frases candidatas
# (compases cantados desde que entra la voz hasta el corte, de 8 en 8) y a cuál se acerca
# (None = al 57 % del original). Nombres en el USB del DJ (307 lives):
#   normal  32–48, la más cercana al 57 % (las 23 lives alineadas: cuerpo de 37 compases)
#   short   24–32, hacia 30: «Complet Live Mashup» (53 archivos, 126 s de mediana: 8 de
#           intro, 0–4 a capela, ~28–32 de tema y 8 a capela)
#   long    40–56, hacia 48: «(Melodic) Intro + Acapella Out» (79 archivos, ~165 s: unos
#           48 compases de tema y ~10 a capela)
BODY_LEN = {"short": "Corto", "normal": "Normal", "long": "Largo"}
BODY_RANGE = {"short": (24, 32, 30), "normal": (32, 48, None), "long": (40, 56, 48)}


@dataclass
class LiveParams:
    kind: str = "live"             # "live" (live mashup), "extended" (intro con ritmo y la
                                   # canción entera), "short" (versión corta: lo esencial del
                                   # tema) u "openshow" (intro con el estribillo y drop)
    start_bar: int = 0             # compás donde entra la voz (si vocal_start == "voice")
    end_bar: int = 0               # compás (exclusivo) donde acaba la voz
    vocal_start: str = "voice"
    intro_bars: int = 8
    intro_filter: bool = False     # la intro melódica entra filtrada y se abre
    intro_drums: str = "none"      # batería en la intro (INTRO_DRUMS)
    drums_out: int = 0             # compases que esa batería sigue bajo la voz, cerrándose
    voice_alone: int = 0           # compases de voz sola al entrar (sin melodía ni bajo)
                                   # con un paso bajo (0 = se corta justo al entrar la voz)
    acapella_bars: int = 8
    bass_second_half: bool = True
    build: str = "none"            # preparación antes de que entre el tema (BUILDS)
    build_bars: int = 2            # compases que dura la preparación
    impact: bool = False           # golpe en el «1» donde entra el tema
    gap: bool = False              # silencio en el último pulso antes de entrar
    fx_level: float = 0.7          # volumen de los efectos generados (0..1)
    outro_bars: int = 8
    outro_source: str = "last"
    outro_melody: bool = False
    ending: str = "echo"
    clean_vocals: bool = True
    vocal_space: float = 0.0       # reverb y eco en el final a capela (0..1)
    balance: bool = True           # subir las partes sin batería al nivel de un live mashup
    lufs: float | None = None      # normalizar volumen (None = no)
    choruses: int = 2              # versión corta con salto: estribillos que se quedan (1–3)
    short_style: str = "pool"      # versión corta: «pool» (un bloque seguido) o «jump» (salto)
    # Tempo y tono de la versión (se aplican al final del montaje, con stretch.py):
    target_bpm: float | None = None  # BPM al que suena la versión (None = el original)
    semitones: int = 0             # cambio de tono (+1 = medio tono arriba)
    # Inicio y Fin (se marcan en la onda): compases de la versión que se quitan. Son de
    # cada canción y no cambian el montaje: se recorta la versión ya hecha (trim_result).
    trim_start: int | None = None  # compases que se quitan al principio (None = ninguno)
    trim_end: int | None = None    # compases que se quitan al final, contados desde el final
                                   # de la última parte (0 = solo la cola; None = nada)
    # Versión corta: compás del original (exclusivo) donde acaba lo cantado antes del final
    # instrumental (se arrastra el borde del último estribillo en la vista de pistas).
    # En un live con body_cut, dónde se corta el tema (borde Tema | Final).
    # En el extended y el open show sin final añadido, dónde se corta la canción (None =
    # hasta su propio final).
    # None = automático (el final del último estribillo; con body_cut, hacia el 57 % del
    # original). Es de cada canción.
    body_end: int | None = None
    # Receta de los live de las DJ pools (medida en 34 lives; estilo Clásico):
    intro_bass: bool = False       # con la batería de la intro, también el bajo («M | BDM»)
    body_cut: bool = False         # el tema se corta en una frase hacia el 57 % del original
                                   # (32–48 compases cantados), sin saltar al último estribillo
    body_len: str = "normal"       # con body_cut, cuánto tema queda (BODY_LEN): «normal»
                                   # (lo de antes), «short» (como los Complet) o «long»
                                   # (como los «Melodic Intro + Acapella Out»)
    beat_stop: bool = False        # al pasar al final a capela, el instrumental para en el «1»
                                   # y deja una cola de eco; la voz sigue seca
    pool_levels: bool = False      # niveles de la receta (melodía sola de la intro, intro con
                                   # batería y final a capela, también bajando: POOL_*) y 4
                                   # compases a capela (0 si ya canta con su ritmo)
    # Hype Intro (como las de las pools, 30 medidas): 8 compases de batería y bajo del
    # estribillo, la canción original desde su principio y su propio final. Con drums_out,
    # esa batería sigue debajo del principio de la canción hasta que entra su ritmo (más
    # baja: hype_under_layer). Se exporta «(Hype Intro)».
    hype_intro: bool = False


PRESETS: dict[str, dict] = {
    # Hype Intro (5 de referencia: Ivanmi, Dirty Sou, Merino, Urban, DannySapy): la intro
    # suena entera (sin filtro) con batería y, al entrar la voz, la batería sigue y se
    # apaga cerrando un paso bajo en ~2 compases (los agudos se van en 1, el bombo el último).
    "Hype (con efectos)": dict(
        # Como las Hype Intro de referencia: intro sin filtrar con batería, que al entrar la
        # voz se apaga cerrándose mientras la voz suena sola un compás; redoble de menos a
        # más y el tema entra limpio (0 de 16 entradas llevan golpe de platillo).
        vocal_start="voice", intro_bars=8, intro_filter=False, intro_drums="all", drums_out=2,
        voice_alone=1, acapella_bars=8,
        bass_second_half=True, build="roll", build_bars=2, impact=False, outro_bars=8, outro_source="last",
        outro_melody=False, ending="echo", vocal_space=0.35),
    # Como los live de las DJ pools (34 medidos, 23 alineados con su original): 8 compases
    # de intro (4 de melodía sola y 4 con batería y bajo), 4 a capela antes de que entre
    # su batería (0 si la canción ya canta con su ritmo), el tema recortado hacia el 57 % del original, el instrumental que
    # para en el «1» con una cola de eco y 8 compases a capela con lo que sigue tras el
    # corte (la letra no salta), sin el final instrumental del original.
    "Live Mashup (como tus ejemplos)": dict(
        vocal_start="voice", intro_bars=8, intro_filter=False, intro_drums="half",
        intro_bass=True, acapella_bars=4, bass_second_half=True, build="none", outro_bars=8,
        outro_source="next", outro_melody=False, ending="echo", vocal_space=0.0,
        body_cut=True, beat_stop=True, pool_levels=True),
    # Hype Intro de las pools (30 medidas, 9 alineadas): 8 compases de batería y bajo del
    # estribillo casi al nivel del tema, la canción original desde su principio (la
    # batería de la intro sigue debajo, más baja, hasta que entra la suya) y su propio
    # final. Sin a capela, sin redoble y sin eco.
    "Hype Intro": dict(
        vocal_start="voice", intro_bars=8, intro_filter=False, intro_drums="none", drums_out=2,
        voice_alone=0, acapella_bars=0, build="none", impact=False, gap=False, outro_bars=0,
        ending="fade", vocal_space=0.0, hype_intro=True),
    "Live Mashup desde el estribillo": dict(
        vocal_start="hook", intro_bars=8, intro_filter=False, intro_drums="half", acapella_bars=8,
        bass_second_half=True, build="riser", build_bars=2, impact=True, outro_bars=8, outro_source="hook",
        outro_melody=False, ending="echo", vocal_space=0.2),
    # Extended (16 pares edit/original alineados del USB del DJ): 8 compases de intro con un
    # bucle del instrumental de un estribillo (batería, bajo y melodía, sin compás de
    # batería sola), la voz entra como en el original en el compás 8 y la canción sigue
    # entera hasta SU final (16 de 16; 14 no añaden nada). Solo si tras la última voz
    # quedan menos de 4 compases con batería, se repiten 4 de ritmo (2 de 16).
    "Extended": dict(
        kind="extended", vocal_start="voice", intro_bars=8, intro_filter=False,
        intro_drums="none", acapella_bars=0, build="none", impact=False, gap=False,
        outro_bars=0, ending="fade", vocal_space=0.0),
    # Versión corta como las de las DJ pools (7 de 8 recortadas sin ningún salto): 8
    # compases de batería y bajo, un bloque seguido de 28–40 compases desde donde el tema
    # está a tope hasta antes de una bajada, y 8 de batería y bajo: 44–56 compases.
    "Short Edit": dict(
        kind="short", short_style="pool", vocal_start="voice", intro_bars=8,
        intro_filter=False, intro_drums="none", acapella_bars=0, build="none", impact=False,
        gap=False, outro_bars=8, ending="fade", vocal_space=0.0, choruses=2),
    # La corta de antes: intro con ritmo, la 1.ª estrofa y el 1.er estribillo, un salto al
    # último estribillo y final instrumental (se quitan la 2.ª estrofa, el puente y los
    # estribillos repetidos): unos 2–2:45 min.
    "Short Edit con salto": dict(
        kind="short", short_style="jump", vocal_start="voice", intro_bars=8,
        intro_filter=False, intro_drums="none", acapella_bars=0, build="none", impact=False,
        gap=False, outro_bars=8, ending="fade", vocal_space=0.0, choruses=2),
    # Open Show (18 de referencia: abrir la sesión o el show): 16 compases de intro con la
    # voz del estribillo sobre los pads, sin bombo ni bajo; en la 2.ª mitad entran el bajo
    # y los charles, 2 compases de subida, un pulso de parón y el drop: el tema entero
    # desde un compás fuerte hasta su propio final (sin final de DJ).
    "Open Show": dict(
        kind="openshow", vocal_start="hook", intro_bars=16, intro_filter=False,
        intro_drums="none", acapella_bars=0, build="riser", build_bars=2, impact=False,
        gap=True, outro_bars=0, ending="fade", vocal_space=0.0),
    "Solo final a capela": dict(
        vocal_start="voice", intro_bars=0, acapella_bars=0, build="none", outro_bars=8,
        outro_source="last", outro_melody=False, ending="echo", vocal_space=0.0),
    "Solo entrada a capela": dict(
        vocal_start="voice", intro_bars=8, intro_drums="half", acapella_bars=8, bass_second_half=True,
        build="none", outro_bars=0, ending="fade", vocal_space=0.0),
}

# Variantes de un estilo (sin tarjeta propia: se eligen junto al selector de tipo, con la
# tecla D o en Ajustes). Son los formatos de las pools que más tiene el DJ en su USB:
CLASICO = "Live Mashup (como tus ejemplos)"
CLASICO_SHORT = "Live Mashup corto (como Complet)"
CLASICO_LONG = "Live Mashup largo (Intro + Acapella Out)"
HYPE_INTRO = "Hype Intro"
HYPE_4 = "Hype Intro de 4 compases"
HYPE_ACAP = "Hype Intro + final a capela"
# El Clásico corto, como los «Complet Live Mashup» (53 de 307 lives, 126 s) y el largo,
# como los «(Melodic) Intro + Acapella Out» (79, ~165 s): solo cambia cuánto tema queda.
PRESETS[CLASICO_SHORT] = dict(PRESETS[CLASICO], body_len="short")
PRESETS[CLASICO_LONG] = dict(PRESETS[CLASICO], body_len="long")
# La Hype Intro con 4 compases de intro (5 de las 27 medidas; 8 en 10) y la que acaba con
# 8 compases a capela («Hype Intro Acapella Out», 6 de 203 en el USB): el ritmo para en el
# «1» con eco, como en los live, y la voz se apaga con eco.
PRESETS[HYPE_4] = dict(PRESETS[HYPE_INTRO], intro_bars=4)
PRESETS[HYPE_ACAP] = dict(PRESETS[HYPE_INTRO], outro_bars=8, ending="echo", beat_stop=True)
# estilo → sus variantes, en el orden en que se enseñan (el estilo mismo incluido)
VARIANTS: dict[str, list[str]] = {CLASICO: [CLASICO_SHORT, CLASICO, CLASICO_LONG],
                                  HYPE_INTRO: [HYPE_INTRO, HYPE_4, HYPE_ACAP]}
VARIANT_OF = {v: base for base, vs in VARIANTS.items() for v in vs}


def base_preset(name: str | None) -> str | None:
    """El estilo de una variante (el mismo si no es una variante)."""
    return VARIANT_OF.get(name, name)


@dataclass
class Section:
    kind: str
    b0: int                        # compases del original [b0, b1)
    b1: int
    stems: tuple[str, ...]         # o ("mix",) para la mezcla original
    note: str = ""
    filt: str | None = None        # "lp_open"
    src_start: float = 0.0
    src_end: float = 0.0
    out_start: float = 0.0
    rate: float = 1.0              # tempo de la versión / tempo del original
    under: int = 0                 # Hype Intro: compases del principio con la batería de la
                                   # intro debajo (más baja)

    @property
    def length(self) -> float:
        """Lo que dura en la versión."""
        return (self.src_end - self.src_start) / self.rate

    def to_src(self, t: float) -> float:
        """Tiempo en la versión -> tiempo en el original."""
        return self.src_start + (t - self.out_start) * self.rate

    def to_out(self, t: float) -> float:
        """Tiempo en el original -> tiempo en la versión."""
        return self.out_start + (t - self.src_start) / self.rate


@dataclass
class Track:
    """Una canción cargada: audio original, pistas y análisis."""
    path: str
    mix: np.ndarray
    stems: dict[str, np.ndarray]
    analysis: Analysis
    title: str = ""
    artist: str = ""
    _clean: np.ndarray | None = field(default=None, repr=False)
    _loud: dict = field(default_factory=dict, repr=False)

    def clean_vocals(self) -> np.ndarray:
        if self._clean is None:
            self._clean = fx.clean_vocal(self.stems["vocals"])
        return self._clean

    def pinned(self, clean: bool = False) -> "Track":
        """Copia con el análisis de este momento (comparte audio y cachés). Los montajes
        van en hilos aparte y la interfaz cambia `analysis` al tocar el ritmo: así un
        montaje a medias no mezcla compases de dos rejillas. Con clean, antes se limpia
        la voz (para que la copia no la vuelva a calcular)."""
        if clean:
            self.clean_vocals()
        return replace(self, analysis=self.analysis)


@dataclass
class Result:
    audio: np.ndarray
    sections: list[Section]
    cues: list[tuple[str, str, float]]     # (tipo, nombre, segundos en la versión)
    bar_len: float                         # con tempo variable, la duración media
    warnings: list[str]
    bar_times: list[float] = field(default_factory=list)   # compases de la versión (s),
                                                            # con el final de la última parte
    variable: bool = False                 # tempo variable: los compases no duran lo mismo


def output_bars(bar_times, secs: list[Section], end: bool = False) -> np.ndarray:
    """Inicios de compás (s) en la versión: cada compás del original llevado a donde
    suena. Con end, también el final de la última parte (para saber cuánto dura el
    último compás)."""
    bars = np.asarray(bar_times, float)
    out = []
    for s in secs:
        b = bars[max(s.b0, 0):max(min(s.b1, len(bars)), 0)]
        t = s.out_start + (b - s.src_start) / s.rate
        out.append(t[(t >= s.out_start - 1e-3) & (t < s.out_start + s.length - 1e-3)])
    if end and secs:
        out.append(np.array([secs[-1].out_start + secs[-1].length]))
    return np.concatenate(out) if out else np.zeros(0)


# --------------------------------------------------------------------------- tempo y tono
# El DJ puede llevar la versión a otro tempo (98 → 100 para un set de reguetón, 126 → 128)
# y a otro tono. Se aplica al final del montaje (stretch.py, como el Master Tempo de
# rekordbox): todos los tiempos del Result salen ya en la versión.

MAX_TEMPO = 0.12        # ±12 %: más ya no suena natural
WARN_TEMPO = 0.08       # desde ±8 % se avisa
MAX_SEMITONES = 6


def tempo_rate(a: Analysis | None, p: LiveParams | None) -> float:
    """Cuánto se acelera la versión para sonar a p.target_bpm (1 = como el original).
    Doblar o partir el tempo no es cambiarlo: 200 en una de 98 BPM es 100 contado al doble.
    Fuera de ±MAX_TEMPO (p. ej. el tempo de otra canción aplicado a todas) no se toca."""
    tb = getattr(p, "target_bpm", None)
    if not tb or a is None or tb <= 0:
        return 1.0
    bpm = a.grid.bpm
    r = min((tb / (bpm * k) for k in (0.5, 1.0, 2.0)), key=lambda x: abs(np.log(x)))
    if abs(r - 1) < 1e-9 or abs(r - 1) > MAX_TEMPO + 1e-9:
        return 1.0
    return float(r)


def key_shift(p: LiveParams | None) -> int:
    return int(np.clip(getattr(p, "semitones", 0) or 0, -MAX_SEMITONES, MAX_SEMITONES))


def version_bpm(a: Analysis, p: LiveParams | None) -> float:
    """El tempo al que suena la versión."""
    return a.grid.bpm * tempo_rate(a, p)


def version_key(a: Analysis, p: LiveParams | None) -> tuple[str | None, str | None]:
    """La tonalidad de la versión: (nombre, camelot)."""
    from .analysis import transpose_key
    k = key_shift(p)
    if not k or not a.key:
        return a.key, a.camelot
    return transpose_key(a.key, k)


def tempo_warnings(a: Analysis, p: LiveParams) -> list[str]:
    out = []
    tb, rate = p.target_bpm, tempo_rate(a, p)
    if tb and rate == 1.0 and min(abs(tb / (a.grid.bpm * k) - 1) for k in (0.5, 1, 2)) > 1e-6:
        bpm = f"{tb:.2f}".rstrip("0").rstrip(".").replace(".", ",")     # 112,64 (con coma)
        out.append(f"{bpm} BPM queda muy lejos de su tempo ({a.grid.bpm:.0f}): se deja como está")
    elif abs(rate - 1) > WARN_TEMPO:
        out.append(f"Un {abs(rate - 1) * 100:.0f} % más {'rápida' if rate > 1 else 'lenta'}: "
                   "puede sonar artificial")
    if abs(key_shift(p)) >= 4:
        out.append("Tanto cambio de tono puede sonar artificial en la voz")
    return out


def retime(audio: np.ndarray, secs: list[Section], cues, bars: np.ndarray, bar_len: float,
           rate: float, semitones: int):
    """Cambia el tempo y el tono de la versión ya montada y lleva sus tiempos (partes,
    cues, compases) a donde suenan ahora: con rate > 1 todo llega antes (t / rate)."""
    from . import stretch as ST
    audio = ST.stretch(audio, rate, semitones)
    secs = [replace(s, out_start=s.out_start / rate, rate=s.rate * rate) for s in secs]
    cues = [(k, n, x / rate) for k, n, x in cues]
    return audio, secs, cues, np.asarray(bars, float) / rate, bar_len / rate


# --------------------------------------------------------------------------- Inicio y Fin
# El DJ marca en la onda dónde empieza y acaba la versión (p. ej. sin la mitad de la
# intro o sin el final a capela). Se cuenta en compases de la versión: el Inicio, desde
# el principio; el Fin, desde el final, así al cambiar los compases de la intro el Fin
# sigue en el mismo sitio de la música (y al revés). Se corta en la línea de compás y
# se recolocan partes, cues y rejilla: la versión recortada empieza en su compás 1.

TRIM_CUT = int(0.012 * SR)      # el Fin se adelanta 12 ms (como los cortes entre partes:
TRIM_FADE = 256                 # el golpe del compás siguiente empieza antes) y se funde en 6 ms


def has_trim(p) -> bool:
    return bool(getattr(p, "trim_start", None)) or getattr(p, "trim_end", None) is not None


def untrimmed(p):
    """Los mismos ajustes sin Inicio ni Fin (lo que se monta: el recorte va aparte)."""
    return replace(p, trim_start=None, trim_end=None) if has_trim(p) else p


def version_bars(bar_times) -> list[float]:
    """Las líneas de compás de la versión (desde 0:00), con el final de la última parte."""
    return [float(x) for x in bar_times if x >= -1e-6]


def trim_bars(bar_times, start: int | None, end: int | None) -> tuple[int, int | None] | None:
    """(compás donde empieza, compás donde acaba o None = hasta el final del audio), en
    índices de version_bars; None si no hay recorte. Si no caben (la versión tiene ahora
    menos compases), el Inicio se queda dentro y el Fin deja al menos un compás."""
    n = len(version_bars(bar_times)) - 1          # compases (la última línea es el final)
    if n < 1:
        return None
    i0 = int(np.clip(start or 0, 0, n - 1))
    i1 = None if end is None else n - int(np.clip(end, 0, n))
    if i1 is not None and i1 <= i0:
        i1 = i0 + 1
    if i0 == 0 and i1 is None:
        return None
    return i0, i1


def trim_span(bar_times, duration: float, start: int | None, end: int | None
              ) -> tuple[float, float]:
    """(Inicio, Fin) en segundos de la versión entera; sin recorte, (0, duración)."""
    tb = trim_bars(bar_times, start, end)
    if tb is None:
        return 0.0, float(duration)
    bt = version_bars(bar_times)
    return bt[tb[0]], (bt[tb[1]] if tb[1] is not None else float(duration))


def trim(audio: np.ndarray, secs: list[Section], cues, bar_times, start: int | None,
         end: int | None, scale: float = 1.0):
    """Recorta la versión montada: (audio, partes, cues, compases) desde el compás start
    y quitando end compases del final. Las partes que quedan a medias se acortan (con
    su compás y su tiempo en el original, para el A/B), las que quedan fuera se quitan
    y todo se mueve para que la versión empiece en 0:00. scale: duración en la versión
    / duración en las partes (el mashup al tempo de la voz)."""
    tb = trim_bars(bar_times, start, end)
    if tb is None:
        return audio, secs, cues, bar_times
    bt = version_bars(bar_times)
    n = audio.shape[1]
    t0 = bt[tb[0]]
    t1 = bt[tb[1]] if tb[1] is not None else n / SR
    s0 = int(round(t0 * SR))
    s1 = n if tb[1] is None else min(int(round(t1 * SR)), n)
    out = np.array(audio[:, s0:s1], dtype=np.float32, copy=True)
    m = out.shape[1]
    if s0 > 0:                       # sin clic: el corte cae en el «1», como el compás 1
        fi = min(FADE_IN, m)
        out[:, :fi] *= np.linspace(0, 1, fi, dtype=np.float32)
    if tb[1] is not None and m:
        e = max(m - TRIM_CUT, 0)
        f = min(TRIM_FADE, e)
        if f:
            out[:, e - f:e] *= np.linspace(1, 0, f, dtype=np.float32)
        out[:, e:] = 0

    # partes (en su escala): las que quedan fuera se van, las de los bordes se acortan
    eps = 1e-3
    a, b = t0 / scale, (None if tb[1] is None else t1 / scale)
    pbars = np.asarray(bt, float) / scale

    def inside(lo, hi):              # compases de la versión en [lo, hi)
        return int(np.sum((pbars >= lo - eps) & (pbars < hi - eps)))

    new = []
    for s in secs:
        o0, o1 = s.out_start, s.out_start + s.length
        if o1 <= a + eps or (b is not None and o0 >= b - eps):
            continue
        s = replace(s)
        if o0 < a - eps:
            s.b0 += inside(o0, a)
            s.src_start = s.to_src(a)
            s.out_start = a
        if b is not None and o1 > b + eps:
            s.b1 -= inside(b, o1)
            s.src_end = s.to_src(b)
        s.out_start -= a
        new.append(s)

    # cues: los de fuera se quitan; si el Inicio cae a mitad de una parte, el cue de esa
    # parte pasa al principio (sigue habiendo un cue en el compás 1)
    end_t = t1 if tb[1] is not None else float("inf")
    kept = [(k, nm, x - t0) for k, nm, x in cues if t0 - eps <= x < end_t - eps]
    if not any(abs(x) < eps for _, _, x in kept):
        here = next((s for s in secs if s.out_start - eps < a < s.out_start + s.length - eps),
                    None)
        before = [c for c in cues if c[2] < t0 - eps]
        if here is not None and before and before[-1][0] == here.kind and \
                before[-1][1] != "Estribillo":
            kept.insert(0, (before[-1][0], before[-1][1], 0.0))
    bars = [x - t0 for x in bt if x >= t0 - 1e-6 and x <= end_t + 1e-6]
    return out, new, kept, bars


def trim_result(r: "Result", p, master: bool = True) -> "Result":
    """La versión con el Inicio y el Fin de p (la misma si no hay). Se recorta la
    versión ya acabada, así suena igual que lo que se ve en la onda; si se normaliza el
    volumen (LUFS), se vuelve a medir sobre lo que queda (no en las que se quedan al
    volumen del original: ya está)."""
    start, end = getattr(p, "trim_start", None), getattr(p, "trim_end", None)
    if trim_bars(r.bar_times, start, end) is None:
        return r
    audio, secs, cues, bars = trim(r.audio, r.sections, r.cues, r.bar_times, start, end,
                                   getattr(r, "scale", 1.0))
    if master and getattr(p, "lufs", None) is not None and not keeps_level(p):
        audio = _master(audio, p.lufs)
    return replace(r, audio=audio, sections=secs, cues=cues, bar_times=bars)


# --------------------------------------------------------------------------- estructura

def default_params(t: Track, preset: str | None = None) -> LiveParams:
    a = t.analysis
    p = LiveParams(start_bar=a.first_vocal_bar, end_bar=a.last_vocal_bar + 1)
    if preset:
        p = replace(p, **PRESETS[preset])
    if p.kind in ("extended", "short", "openshow") or p.hype_intro:
        return p
    if p.pool_levels and p.vocal_start == "voice":
        p.acapella_bars, p.start_bar = pool_acapella(t, p)
        return p
    # Si en el original la batería entra poco después de la voz, el tema completo
    # entra justo ahí.
    if p.acapella_bars:
        bars = a.bar_times
        lev = [level_db(t.stems["drums"], bars[i], bars[i + 1]) for i in range(len(bars) - 1)]
        ref = float(np.percentile(lev, 90))
        sb = _vocal_start_bar(a, p)

        def entry(margin: float, span: int) -> int | None:
            return next((i for i in range(sb, min(sb + span + 1, len(lev)))
                         if lev[i] > ref - margin and (i + 1 >= len(lev) or lev[i + 1] > ref - margin)),
                        None)
        # primero donde entra la batería de verdad (casi a su nivel normal); si no, donde
        # empieza a sonar algo de batería. Un compás de redoble suelto no cuenta.
        on = entry(6, 20)
        if on is None or not 4 <= on - sb <= 20:
            on = entry(15, 16)
        if on is not None and 4 <= on - sb <= 20 and p.vocal_start == "voice":
            p.acapella_bars = on - sb
    return p


def pool_acapella(t: Track, p: LiveParams) -> tuple[int, int]:
    """(compases a capela, compás donde entra la voz) como en los live de las pools: 0, 4
    u 8 compases (mediana 4; 0 en el 41 %; 8 arrastrando el borde de la voz). 0 si la
    canción ya canta con su ritmo desde que entra la voz. Si su batería entra más tarde,
    4: la voz entra 4 compases antes de la batería y lo cantado antes se salta (los pro
    no ponen intros a capela de 8–16 compases: Sexy Movimiento, Siente el Boom o Sábado
    Rebelde empiezan donde entra el ritmo)."""
    a = t.analysis
    nb = len(a.bar_times) - 1
    sb, n = int(np.clip(p.start_bar, 0, max(nb - 1, 0))), max(p.acapella_bars, 0)
    if not n or nb < 2:
        return n, p.start_bar
    lev, ref = _drum_levels(t)

    def steady(i: int, margin: float) -> bool:
        return lev[i] > ref - margin and (i + 1 >= len(lev) or lev[i + 1] > ref - margin)
    if steady(sb, 6):
        return 0, p.start_bar           # ya canta con su ritmo: la voz entra con el tema
    # dónde entra la batería de verdad (si no, donde empieza a sonar algo de batería)
    on = next((i for i in range(sb + 1, min(sb + 21, len(lev))) if steady(i, 6)), None)
    if on is None:
        on = next((i for i in range(sb + 1, min(sb + 17, len(lev))) if steady(i, 15)), None)
    n = min(n, 8)
    if on is None or on - sb <= n:
        return n, p.start_bar
    return n, on - n


def _vocal_start_bar(a: Analysis, p: LiveParams) -> int:
    if p.vocal_start == "hook":
        hb = [h for h in a.hook_bars() if h < p.end_bar - 4]
        if hb:
            return hb[0]
    return p.start_bar


def beat_bar(t: Track, sb: int, eb: int) -> int:
    """Primer compás desde sb con la batería a su nivel normal (dos seguidos): de ahí sale
    el ritmo para la intro de la versión extended."""
    a = t.analysis
    bars = a.bar_times
    lev = [level_db(t.stems["drums"], bars[i], bars[i + 1]) for i in range(len(bars) - 1)]
    ref = float(np.percentile(lev, 90))
    for i in range(sb, max(sb, eb - 1)):
        if lev[i] > ref - 6 and lev[i + 1] > ref - 6:
            return i
    hb = [h for h in a.hook_bars() if sb <= h < eb]
    return hb[0] if hb else sb


def _timeline(secs: list[Section], a: Analysis) -> list[Section]:
    tt = 0.0
    for s in secs:
        s.src_start, s.src_end = a.bar_times[s.b0], a.bar_times[s.b1]
        s.out_start = tt
        tt += s.length
    return secs


def _drum_levels(t: Track) -> tuple[list[float], float]:
    """Nivel de la batería en cada compás y su nivel «normal» (percentil 90)."""
    return _stem_levels(t, "drums")


def _stem_levels(t: Track, stem: str) -> tuple[list[float], float]:
    """Nivel de un stem en cada compás y su nivel «normal» (percentil 90)."""
    bars = t.analysis.bar_times
    key = ("stem-levels", stem) + tuple(bars)
    if key not in t._loud:
        x = t.stems[stem]
        lev = [level_db(x, bars[i], bars[i + 1]) for i in range(len(bars) - 1)]
        t._loud[key] = (lev, float(np.percentile(lev, 90)) if lev else -60.0)
    lev, ref = t._loud[key]
    return list(lev), ref


def _own_intro(t: Track, kind: str, b0: int, b1: int, stems: tuple[str, ...]
               ) -> list[Section]:
    """La intro del original (compases b0..b1). Si su primer compás casi no suena (el
    compás 0 suele empezar antes que el archivo, o el archivo empieza con un silencio),
    en su lugar va el que está 4 compases después (el mismo sitio de la frase): si no,
    la versión empezaría con uno o dos segundos de silencio."""
    if b1 - b0 > 4 and _mostly_silent(t, stems, b0):
        return [Section(kind, b0 + 4, b0 + 5, stems, note="intro original"),
                Section(kind, b0 + 1, b1, stems, note="intro original")]
    return [Section(kind, b0, b1, stems, note="intro original")]


def _mostly_silent(t: Track, stems: tuple[str, ...], b: int) -> bool:
    """¿Más de medio compás b sin sonar desde su inicio?"""
    a = t.analysis
    x = _source(t, stems, False, int(round(a.bar_times[b] * SR)),
                int(round(a.bar_times[b + 1] * SR)))
    return _silent_head(x) >= x.shape[1] // 2


LOOP_POS = 0.44         # de dónde sale el bucle de la intro del extended (mediana)


def intro_loop_bar(t: Track, sb: int, eb: int) -> int:
    """De dónde sale el bucle de la intro del extended: 4 compases (en la rejilla de 4 de
    sus estribillos) con batería, bajo y melodía a su nivel. En los extended de
    referencia el bucle sale de un estribillo o de la mitad del tema, no del arranque
    (posición mediana 0,44 del tema; p25 0,16, p75 0,56): el estribillo que lo cumpla más
    cerca de ahí; si no, el tramo así más cerca de ahí; si no, beat_bar."""
    a = t.analysis
    nb = len(a.bar_times) - 1
    ld, rd = _stem_levels(t, "drums")
    lb, rb = _stem_levels(t, "bass")
    lo, ro = _stem_levels(t, "other")

    def full(b0: int) -> bool:
        return b0 >= 0 and b0 + 4 <= nb and all(
            ld[i] > rd - 6 and lb[i] > rb - 8 and lo[i] > ro - 10 for i in range(b0, b0 + 4))
    where = lambda b: abs((b + 2) / max(nb, 1) - LOOP_POS)
    cands = [b0 for r in chorus_runs(a) for b0 in range(max(r[0], sb), r[1] - 3, 4) if full(b0)]
    if not cands:
        cands = [b for b in range(sb, nb - 3, 4) if full(b)]
    if cands:
        return min(cands, key=where)
    return beat_bar(t, sb, eb)


def _beat_intro(t: Track, sb: int, eb: int, m: int, mode: str = "classic",
                loop_from: int | None = None) -> list[Section]:
    """m compases de intro con ritmo antes del compás sb: la intro original si ya la tiene
    con batería; si no, el ritmo del tema en bucle. Según mode:
      · "classic": 1 compás de batería sola y el instrumental desde beat_bar (la corta con
        salto y el mashup);
      · "pro": todo con el instrumental (batería, bajo y melodía) de un estribillo
        (intro_loop_bar), como los extended de referencia (12 de 13 sin batería sola);
      · "pool": batería y bajo del arranque del bloque (loop_from), como las cortas de
        las DJ pools («DB×8»)."""
    if not m:
        return []
    nb = len(t.analysis.bar_times) - 1
    lev, ref = _drum_levels(t)
    # Si el original ya tiene esos compases con ritmo antes de la voz (p. ej. ya es una
    # versión extended), se deja su intro tal cual: suena más natural que un bucle.
    if mode != "pool" and sb >= m and all(lev[i] > ref - 8 for i in range(sb - m, sb)):
        return _own_intro(t, BEAT_INTRO, sb - m, sb, ("mix",))
    if mode in ("pro", "pool"):
        bb = intro_loop_bar(t, sb, eb) if mode == "pro" else \
            int(np.clip(sb if loop_from is None else loop_from, 0, max(nb - 1, 0)))
        stems = INSTRUMENTAL if mode == "pro" else DRUMS_BASS
        note = "ritmo del estribillo" if mode == "pro" else "batería y bajo"
        loop = max(1, min(4, nb - bb))
        secs, done = [], 0
        while done < m:
            n = min(loop, m - done)
            secs.append(Section(BEAT_INTRO, bb, bb + n, stems, note=note))
            done += n
        return secs
    bb = beat_bar(t, sb, eb)
    loop = max(1, min(4, nb - bb))
    # 1.er compás: la batería sola; después, el instrumental del tema en bucle
    secs = [Section(BEAT_INTRO, bb, bb + 1, ("drums",), note="batería sola")]
    done, k = 1, 1
    while done < m:
        b0 = bb + (k % loop)
        n = min(loop - (k % loop), m - done)
        secs.append(Section(BEAT_INTRO, b0, b0 + n, INSTRUMENTAL, note="ritmo del tema"))
        done += n
        k += n
    return secs


def _beat_outro(t: Track, start: int, eb: int, n_out: int,
                stems: tuple[str, ...] = INSTRUMENTAL) -> list[Section]:
    """n_out compases de final instrumental tras el compás eb: si el original sigue con
    batería, se usa tal cual (sin la voz); si no, el instrumental de los últimos compases
    (desde start) en bucle. stems: lo que suena (DRUMS_BASS en la corta de pool)."""
    nb = len(t.analysis.bar_times) - 1
    lev, ref = _drum_levels(t)
    secs = []
    follow = 0
    while follow < n_out and eb + follow < nb and lev[eb + follow] > ref - 10:
        follow += 1
    if follow:
        secs.append(Section(BEAT_OUTRO, eb, eb + follow, stems, note="sigue el tema"))
    loop = max(1, min(4, eb - start))
    # El bucle: los últimos compases antes de eb con la batería a su nivel. Al acabar la
    # voz muchos temas ya se están apagando (o acaban a capela): un bucle de ahí deja el
    # final instrumental con huecos o en silencio. Se busca hacia atrás de 4 en 4 (en la
    # misma frase) y, si no hay ninguno con ritmo, se queda el de siempre. También el
    # último pulso: el final de una frase a veces es un parón, y en bucle se oiría un
    # hueco cada vez.
    bt = t.analysis.bar_times

    def steady(k: int) -> bool:
        q = (bt[k] - bt[k - 1]) / 4
        return all(lev[i] > ref - 10 for i in range(k - loop, k)) and \
            level_db(t.stems["drums"], bt[k] - q, bt[k]) > ref - 10
    e = next((k for k in range(eb, start + loop - 1, -4) if steady(k)), eb)
    done = follow
    while done < n_out:
        n = min(loop, n_out - done)
        secs.append(Section(BEAT_OUTRO, e - loop, e - loop + n, stems,
                            note="ritmo en bucle"))
        done += n
    return secs


END_LOOP = 4            # compases de ritmo que se añaden si el tema acaba en seco


def ending_loop(t: Track, sb: int) -> tuple[int, int] | None:
    """¿Hace falta añadir ritmo al final del extended? Los extended de referencia dejan
    el final propio del tema (16 de 16) y solo 2 de 16 añaden 4 compases de ritmo: los
    temas que acaban en seco, a todo volumen, justo con la voz (Dale Comba, Llegamos).
    Los que acaban con su cola (bajan, se apagan o se quedan con la melodía: Columbia, Tu
    Príncipe, El Teléfono, Eenie Meenie) se dejan tal cual. Si tras la última voz quedan
    menos de 4 compases con batería y el último compás suena a todo volumen (mezcla y
    batería a su nivel), devuelve (x, e): tras el final (x = último compás) se repite el
    instrumental de los 4 compases [e − 4, e) con ritmo. None si no hace falta."""
    a = t.analysis
    nb = len(a.bar_times) - 1
    if nb - sb < 2 * END_LOOP or not a.has_vocals:
        return None
    lev, ref = _drum_levels(t)
    mlev, mref = _mix_levels(t)
    lv = int(np.clip(a.last_vocal_strong, sb, nb - 1))
    drum = [i for i in range(lv + 1, nb) if lev[i] > ref - 10]
    if len(drum) >= END_LOOP:
        return None
    bt = a.bar_times
    k = nb - 1                       # el último compás con música (el de la rejilla puede
    if bt[nb] - a.duration > 0.5 * (bt[nb] - bt[nb - 1]):   # pasar del final del archivo)
        k = nb - 2
    if not (mlev[k] > mref - 4 and lev[k] > ref - 6):
        return None                  # acaba con su cola: se deja como está

    def steady(j: int) -> bool:
        q = (bt[j] - bt[j - 1]) / 4
        return all(lev[i] > ref - 10 for i in range(j - END_LOOP, j)) and \
            level_db(t.stems["drums"], bt[j] - q, bt[j]) > ref - 10
    e = next((j for j in range(k + 1, sb + END_LOOP - 1, -4) if steady(j)), None)
    if e is None:
        return None
    return nb, e


def _mix_levels(t: Track) -> tuple[list[float], float]:
    """Nivel de la mezcla en cada compás y su nivel «normal» (percentil 90)."""
    bars = t.analysis.bar_times
    key = ("mix-levels",) + tuple(bars)
    if key not in t._loud:
        lev = [level_db(t.mix, bars[i], bars[i + 1]) for i in range(len(bars) - 1)]
        t._loud[key] = (lev, float(np.percentile(lev, 90)) if lev else -60.0)
    lev, ref = t._loud[key]
    return list(lev), ref


def make_extended(t: Track, p: LiveParams) -> tuple[list[Section], list[str]]:
    """Versión extended: intro con el ritmo del tema y la canción entera hasta su propio
    final (como los extended de las pools). Con outro_bars > 0, como antes: la canción
    hasta que acaba la voz (end_bar) y outro_bars compases de final instrumental."""
    a = t.analysis
    nb = len(a.bar_times) - 1
    warn = []
    eb = int(np.clip(p.end_bar, 1, nb))
    sb = int(np.clip(p.start_bar, 0, eb - 1))
    m, n_out = max(p.intro_bars, 0), max(p.outro_bars, 0)
    song_start = sb if m else 0
    secs = _beat_intro(t, sb, eb, m, mode="pro")
    if n_out:
        secs.append(Section(FULL, song_start, eb, ("mix",)))
        secs += _beat_outro(t, song_start, eb, n_out)
    else:
        end = nb if p.body_end is None else int(np.clip(p.body_end, song_start + 1, nb))
        loop = ending_loop(t, song_start) if end >= nb else None
        if loop is None:
            secs.append(Section(FULL, song_start, end, ("mix",)))
        else:
            x, e = loop
            secs.append(Section(FULL, song_start, x, ("mix",)))
            secs.append(Section(BEAT_OUTRO, e - END_LOOP, e, INSTRUMENTAL,
                                note="ritmo para mezclar"))
    if not a.has_vocals:
        warn.append("No encuentro voz en esta canción: el extended empieza en el compás 1.")
    return _timeline(secs, a), warn


# --------------------------------------------------------------------------- versión corta

def bar_chroma(t: Track) -> np.ndarray:
    """Armonía de cada compás: croma de cada pulso (sin la media de la canción) de la voz,
    el bajo y la melodía, normalizado. Sirve para saber qué compases suenan igual (p. ej.
    dónde empieza otra vez el estribillo). Forma (compases, 4, 12)."""
    a = t.analysis
    key = ("bar-chroma",) + tuple(a.bar_times)
    if key in t._loud:
        return t._loud[key]
    import librosa
    sr2, hop = 11025, 512
    harm = (t.stems["other"] + t.stems["bass"] + t.stems["vocals"]).mean(0)
    y = librosa.resample(harm, orig_sr=SR, target_sr=sr2)
    ch = librosa.feature.chroma_cqt(y=y, sr=sr2, hop_length=hop)
    ch = ch - ch.mean(1, keepdims=True)
    bt = np.array(a.bar_times)
    nb = len(bt) - 1
    F = np.zeros((nb, 4, 12), np.float32)
    for i in range(nb):
        for q in range(4):
            t0 = bt[i] + q * (bt[i + 1] - bt[i]) / 4
            t1 = t0 + (bt[i + 1] - bt[i]) / 4
            f0, f1 = int(max(t0, 0) * sr2 / hop), int(max(t1, 0) * sr2 / hop)
            seg = ch[:, f0:max(f1, f0 + 1)]
            if seg.shape[1]:
                F[i, q] = seg.mean(1)
        F[i] /= np.linalg.norm(F[i]) + 1e-9
    t._loud[key] = F
    return F


def bar_similarity(F: np.ndarray, i: int, j: int, n: int = 8, shift: int = 0) -> float:
    """Parecido (−1..1) entre los n compases desde i y los n desde j (j transportado
    shift semitonos, por si el último estribillo sube de tono)."""
    n = min(n, len(F) - i, len(F) - j)
    if n <= 0 or i < 0 or j < 0:
        return -1.0
    A = F[i:i + n].reshape(n, -1)
    B = np.roll(F[j:j + n], shift, axis=2).reshape(n, -1)
    return float(np.mean(np.sum(A * B, axis=1)))


def chorus_runs(a: Analysis) -> list[list[int]]:
    """Estribillos con voz como tramos [inicio, fin) en compases: las partes «chorus» de
    All-In-One seguidas se juntan (un estribillo de 16 suele venir en dos de 8). Si no
    hay etiquetas, salen de los estribillos detectados (8 compases cada uno)."""
    nb = len(a.bar_times) - 1
    runs: list[list[int]] = []
    for lab, s, e in a.segments:
        if lab != "chorus":
            continue
        b0, b1 = a.bar_at(s), min(a.bar_at(e), nb)
        if b1 - b0 < 2:
            continue
        if runs and b0 - runs[-1][1] <= 1:
            runs[-1][1] = max(runs[-1][1], b1)
        else:
            runs.append([b0, b1])
    runs = [r for r in runs if np.mean(a.vocal_frac[r[0]:r[1]] or [0]) > 0.3]
    if not runs:
        for h in a.hook_bars():
            if runs and h - runs[-1][1] <= 1:
                runs[-1][1] = max(runs[-1][1], min(h + 8, nb))
            elif not runs or h >= runs[-1][1]:
                runs.append([h, min(h + 8, nb)])
    return runs


def _voice_at(a: Analysis, t0: float, t1: float) -> float:
    """Fracción de tiempo con voz entre t0 y t1 (s)."""
    from .analysis import ENV_STEP
    env = a.vocal_env
    i0, i1 = int(max(t0, 0) / ENV_STEP), int(max(t1, 0) / ENV_STEP)
    seg = env[i0:max(i1, i0 + 1)]
    return float(np.mean(seg)) if seg else 0.0


def _cuts_word(a: Analysis, b: int) -> bool:
    """¿Hay una palabra cantada que cruza la línea del compás b?"""
    t, h = a.bar_times[b], a.grid.beat / 2
    return _voice_at(a, t - h, t) > 0.5 and _voice_at(a, t, t + h) > 0.5


POOL_BLOCK = (28, 40)    # compases del bloque seguido de las cortas de pool (Mi Lova 28,
POOL_DEFAULT = 32        # MYLO 28, Tamo Loco 40); si no hay bajada clara, 32


def plan_pool(t: Track, p: LiveParams) -> dict:
    """La corta de DJ pool (7 de 8 recortadas sin ningún salto): un bloque seguido que
    empieza donde el tema está a tope (batería, bajo y voz a su nivel) y acaba en un
    final de frase justo antes de una bajada (el compás siguiente pierde el bombo o el
    bajo), de 28 a 40 compases. Mismo formato que _plan_short_k (sin salto)."""
    a = t.analysis
    nb = len(a.bar_times) - 1
    eb = int(np.clip(p.end_bar, 1, nb))
    sb = int(np.clip(p.start_bar, 0, eb - 1))
    warn: list[str] = []
    ld, rd = _stem_levels(t, "drums")
    lb, rb = _stem_levels(t, "bass")
    lv, rv = _stem_levels(t, "vocals")
    # la rejilla de frases: la del 1.er estribillo (si lo hay), si no la de la voz
    runs = [r for r in chorus_runs(a) if r[1] > sb + 2 and r[0] < eb]
    anchor = runs[0][0] if runs else sb

    def strong(i: int) -> bool:
        return 0 <= i < nb and ld[i] > rd - 10 and lb[i] > rb - 10 and lv[i] > rv - 10
    start = next((b for b in range(anchor % 4, eb, 4) if b >= sb - 3 and strong(b)
                  and strong(b + 1) and b + POOL_BLOCK[0] <= nb), None)
    if start is None:
        start = sb
    lo, hi = POOL_BLOCK

    def drops(e: int) -> bool:
        return e >= nb or ld[e] < rd - 10 or lb[e] < rb - 10
    end = next((start + n for n in range(lo, hi + 1, 4) if start + n <= nb and drops(start + n)),
               None)
    if end is None:      # sin bajada clara: el final de un estribillo, o 32 compases
        ends = [r[1] for r in runs if lo <= r[1] - start <= hi]
        end = ends[0] if ends else start + POOL_DEFAULT
    end = int(min(end, nb))
    if end - start < 8:
        start, end = sb, eb
    if not a.has_vocals:
        warn.append("No encuentro voz en esta canción: la versión corta no sabe qué quitar.")
    return dict(start=start, x=None, y=None, end=end, warn=warn, score=None, before=None,
                pool=True)


def plan_short(t: Track, p: LiveParams) -> dict:
    """Como _plan_short_k, pero si con los estribillos pedidos no hay un salto que no se
    note, prueba con menos (si no, la «corta» saldría más larga que el original).
    Con short_style «pool», el bloque seguido de plan_pool."""
    if getattr(p, "short_style", "pool") == "pool":
        return plan_pool(t, p)
    plan = _plan_short_k(t, p)
    if plan["x"] is None and plan.get("no_jump"):
        for k in range(int(np.clip(p.choruses, 1, 3)) - 1, 0, -1):
            alt = _plan_short_k(t, replace(p, choruses=k))
            if alt["x"] is not None:
                alt["warn"].append(f"Con {p.choruses} estribillos no hay un salto que no se "
                                   f"note: he dejado {k}.")
                return alt
    return plan


def _plan_short_k(t: Track, p: LiveParams) -> dict:
    """Decide la versión corta. Devuelve start (compás donde empieza la canción), x (hasta
    dónde se toca seguido), y (dónde se retoma), end (fin de la parte cantada) y avisos.
    Sin salto, x = y = None.

    Se salta al último tramo de estribillos (el que de verdad suena como el primero):
      · con 1 estribillo, desde el inicio del 1.º: la estrofa 1 enlaza con el último;
      · con 2, desde el final del 1.º (entero); con 3, desde el final del 2.º.
    Entre todos los sitios posibles (inicios de frase de 4 compases) se elige el empalme
    que menos se nota: lo que suena después de y se parece a lo que venía después de x,
    y lo que suena antes de x se parece a lo que había antes de y en el original."""
    a = t.analysis
    nb = len(a.bar_times) - 1
    eb = int(np.clip(p.end_bar, 1, nb))
    sb = int(np.clip(p.start_bar, 0, eb - 1))
    warn: list[str] = []
    runs = [r for r in chorus_runs(a) if r[1] > sb + 2 and r[0] < eb]
    # si la canción empieza cantando el estribillo, ese no cuenta (es la presentación)
    counted = runs[1:] if runs and runs[0][0] <= sb + 2 else runs
    # la canción empieza en la rejilla de 4 compases del 1.er estribillo (frases cuadradas)
    anchor = counted[0][0] if counted else sb
    start = max(anchor - 4 * int(np.ceil((anchor - sb) / 4)), 0) if anchor > sb else sb
    plan = dict(start=start, x=None, y=None, end=eb, warn=warn, score=None, before=None)
    k = int(np.clip(p.choruses, 1, 3))
    if len(counted) < 2:
        if a.has_vocals:
            warn.append("No encuentro estribillos que se repitan: la versión corta solo "
                        "acorta la intro y el final.")
        return plan
    if k > len(counted):
        return plan                     # se queda todo lo cantado
    ref = counted[0][0]                 # el 1.er estribillo: así empieza un estribillo
    F = bar_chroma(t)
    hooks = set(a.hook_bars())

    def match(i: int, j: int) -> float:
        """Parecido de 8 compases (vale también si el último estribillo sube de tono)."""
        return max(bar_similarity(F, i, j, 8, sh) - (0.1 if sh else 0) for sh in (0, 1, 2, -1))

    if k == 1:
        xs = [ref]
    else:
        # ese estribillo entero (o, si es muy largo, al menos sus 16 primeros compases)
        r = counted[k - 2]
        xs = sorted(set(range(r[0] + 16, r[1], 4)) | {r[1]})

    def pick(run):
        """El mejor empalme (x, y) con y dentro de un tramo de estribillos."""
        base = set(range(run[0], run[1] - 3, 4)) | {h for h in hooks if run[0] <= h < run[1] - 3}
        best = None
        for x in xs:
            inside = any(r[0] <= x < r[1] for r in counted)     # x dentro de un estribillo
            for b0 in sorted(base):
                for y in (b0 - 1, b0, b0 + 1):
                    # al menos 8 compases del último estribillo (si los tiene)
                    if y - x < 8 or y >= eb - 2 or run[1] - y < min(8, run[1] - run[0]):
                        continue
                    # lo que viene detrás de y: lo mismo que detrás de x (si x está dentro
                    # de un estribillo) o, si x es el final del estribillo, otro estribillo
                    after = match(x, y) if inside else match(ref, y) - 0.15
                    before = bar_similarity(F, x - 2, y - 2, 2)
                    rem = run[1] - y
                    sc = after + 0.5 * before - (0.12 if y != b0 else 0) \
                        - 0.25 * max(rem - 16, 0) / 8 - 0.25 * max(8 - rem, 0) / 4 \
                        - 0.01 * abs(16 - rem)
                    if best is None or sc > best[0]:
                        best = (sc, x, y, after, before, run)
        return best

    opts = [o for o in (pick(r) for r in counted[max(k - 1, 1):]) if o]
    # el último tramo que de verdad suena como un estribillo (a veces el «estribillo»
    # final es otra cosa: un puente, una versión distinta…)
    good = [o for o in opts if o[3] >= 0.45] or [o for o in opts if o[3] >= 0.3]
    if not good:
        warn.append("No encuentro dónde saltar sin que se note: la versión corta se queda "
                    "con todos los estribillos.")
        plan["no_jump"] = True
        return plan
    _, x, y, after, before, last = good[-1]
    plan.update(x=x, y=y, end=min(last[1], nb), score=after, before=before)
    return plan


def make_short(t: Track, p: LiveParams) -> tuple[list[Section], list[str]]:
    """Versión corta. «pool»: 8 compases de batería y bajo, un bloque seguido del tema y
    8 de batería y bajo. «jump»: intro con ritmo, la canción hasta el 1.er estribillo,
    salto al último estribillo y final instrumental. Todos los cortes, en líneas de
    compás."""
    a = t.analysis
    plan = plan_short(t, p)
    pool = bool(plan.get("pool"))
    m, n_out = max(p.intro_bars, 0), max(p.outro_bars, 0)
    s0, x, y, end = plan["start"], plan["x"], plan["y"], plan["end"]
    if p.body_end is not None:          # el final de lo cantado, a mano (al menos 1 compás)
        nb = len(a.bar_times) - 1
        end = int(np.clip(p.body_end, (y if y is not None else s0) + 1, nb))
    if pool:
        secs = _beat_intro(t, s0, end, m, mode="pool", loop_from=s0)
    else:
        secs = _beat_intro(t, s0, end, m)
    if x is not None:
        secs.append(Section(FULL, s0, x, ("mix",)))
        secs.append(Section(LAST_HOOK, y, end, ("mix",), note=f"salta {y - x} compases"))
    else:
        secs.append(Section(FULL, s0, end, ("mix",)))
    if n_out:
        secs += _beat_outro(t, y if y is not None else s0, end, n_out,
                            DRUMS_BASS if pool else INSTRUMENTAL)
    warn = list(plan["warn"])
    if not a.has_vocals and not pool:
        warn.append("No encuentro voz en esta canción: la versión corta no sabe qué quitar.")
    return _timeline(secs, a), warn


# --------------------------------------------------------------------------- open show

def drop_bar(t: Track, sb: int, before: int) -> int:
    """Dónde entra el tema en el drop del Open Show: el primer compás fuerte (bombo y
    bajo a su nivel, dos compases seguidos) en la rejilla de frases de 4, antes de
    `before` (el 1.er estribillo). En las referencias el tema entra en su compás 0, 2,
    4–5, 9 o 16: un compás con todo, no una intro floja. Si no hay, `before`."""
    nb = len(t.analysis.bar_times) - 1
    ld, rd = _stem_levels(t, "drums")
    lb, rb = _stem_levels(t, "bass")

    def strong(i: int) -> bool:
        return 0 <= i < nb - 1 and all(ld[k] > rd - 6 and lb[k] > rb - 8 for k in (i, i + 1))
    ph = before % 4
    for b in range(ph, max(before, 1) + 1, 4):
        if strong(b):
            return b
    for b in range(0, max(before, 1) + 1):          # fuera de la rejilla, el primero fuerte
        if strong(b):
            return b
    return int(np.clip(before, 0, max(nb - 1, 0)))


def openshow_plan(t: Track, p: LiveParams) -> dict:
    """El estribillo que canta la intro (c0, compases que se repiten) y el compás del drop."""
    a = t.analysis
    nb = len(a.bar_times) - 1
    eb = int(np.clip(p.end_bar, 1, nb))
    sb = int(np.clip(p.start_bar, 0, eb - 1))
    runs = [r for r in chorus_runs(a) if r[1] - r[0] >= 4]
    warn: list[str] = []
    if runs:
        c0, c1 = runs[0]
    else:
        hb = [h for h in a.hook_bars() if h < nb - 4]
        if hb:
            c0, c1 = hb[0], min(hb[0] + 8, nb)
        else:
            c0, c1 = sb, min(sb + 8, nb)
            if a.has_vocals:
                warn.append("No encontré el estribillo: la intro canta desde que empieza la voz.")
    # muchos temas arrancan con su estribillo tras unos compases de instrumental: la
    # intro empieza donde ya canta (en las referencias la voz suena en el 88 % de la intro)
    on = getattr(a, "vocal_on", None) or []
    c0 = next((b for b in range(c0, max(c1 - 4, c0)) if b < len(on) and on[b]), c0)
    span = max(4, min(c1 - c0, max(p.intro_bars, 4)) // 4 * 4)
    span = min(span, max(nb - c0, 1))
    drop = drop_bar(t, sb, max(min(c0, sb + 16), 0))
    return dict(c0=c0, c1=c1, span=span, drop=drop, warn=warn)


def make_openshow(t: Track, p: LiveParams) -> tuple[list[Section], list[str]]:
    """Open Show: intro de intro_bars compases con el estribillo del propio tema —la voz
    y los pads o acordes (other) sin batería ni bajo, con un paso alto suave; en la
    2.ª mitad entran el bajo y los charles (la batería sin bombo)—, y el drop: el tema
    entero desde un compás fuerte, seguido hasta su propio final. La subida (2 compases),
    el pulso de parón y el golpe del drop son los efectos de entrada del tema (build,
    gap, impact) que ya hace render."""
    a = t.analysis
    nb = len(a.bar_times) - 1
    plan = openshow_plan(t, p)
    m = max(p.intro_bars, 0)
    secs: list[Section] = []
    c0, span = plan["c0"], plan["span"]
    half = m // 2 if m >= 4 else m
    done = 0
    while done < m:
        k = done % span
        n = min(span - k, m - done, (half - done) if done < half else m - done)
        n = max(n, 1)
        first = done < half
        st = ("vocals", "other") if first else ("vocals", "other", "bass", HATS)
        secs.append(Section(OPEN_INTRO, c0 + k, c0 + k + n, st,
                            note="voz y pads" if first else "entran el bajo y los charles",
                            filt="hp_soft" if first else None))
        done += n
    drop = plan["drop"] if m else 0
    end = nb if p.body_end is None else int(np.clip(p.body_end, drop + 1, nb))
    secs.append(Section(FULL, drop, end, ("mix",), note="drop"))
    warn = list(plan["warn"])
    if not a.has_vocals:
        warn.append("No encuentro voz en esta canción: la intro del Open Show queda sin voz.")
    return _timeline(secs, a), warn


# --------------------------------------------------------------------------- receta de las pools

def pool_body_end(t: Track, sb: int, drop: int, eb: int, n_out: int,
                  length: str = "normal") -> int:
    """Dónde se corta el tema en un live como los de las pools: al final de una frase de
    8 compases (contando desde que entra la voz) entre 32 y 48 compases cantados, la más
    cercana al 57 % del original (en las 23 alineadas: corte al 57 % [44; 86 %], cuerpo
    de 37 compases). Lo que sigue al corte tiene que tener voz para el final a capela;
    si la canción es corta, el final a capela son sus últimos compases cantados.

    Con length «short» o «long» (BODY_RANGE), otra frase, siempre antes (o después) que
    la normal si cabe: hacia 30 compases cantados, como los Complet, o hacia 48, como los
    «Intro + Acapella Out»; si no hay ninguna así, una frase de 8 (o de 4) menos o más
    que la normal. Si tampoco cabe, la normal."""
    a = t.analysis
    nb = len(a.bar_times) - 1
    vf = list(a.vocal_frac or [])
    k = max(min(n_out, 8), 1)

    def voiced(c: int) -> float:
        seg = vf[c:c + k]
        return float(np.mean(seg)) if seg else 0.0

    def fits(c: int) -> bool:
        return c >= drop + 8 and c + n_out <= eb and c < nb

    def pick(lo_b: int, hi_b: int, target: float, keep=lambda c: True) -> int | None:
        for step in (8, 4):              # frases de 8; si no hay ninguna con voz, de 4
            cands = [sb + x for x in range(lo_b, hi_b + 1, step)]
            ok = [c for c in cands if fits(c) and keep(c)]
            good = [c for c in ok if voiced(c) >= 0.4]
            if good:
                return min(good, key=lambda c: (abs(c - target), c))
        return None

    lo_b, hi_b, _ = BODY_RANGE["normal"]
    normal = pick(lo_b, hi_b, 0.575 * nb)
    if normal is None:
        ok = [c for c in (sb + x for x in range(lo_b, hi_b + 1, 8))
              if c >= drop + 8 and c + n_out <= eb]
        normal = min(ok, key=lambda c: (abs(c - 0.575 * nb), c)) if ok else \
            int(np.clip(eb - n_out, drop + 1, max(nb - 1, drop + 1)))
    if length not in ("short", "long"):
        return normal
    lo_b, hi_b, aim = BODY_RANGE[length]
    sign = -1 if length == "short" else 1
    keep = (lambda c: c < normal) if sign < 0 else (lambda c: c > normal)
    c = pick(lo_b, hi_b, sb + aim, keep)
    if c is None:                        # una frase menos (o más) que la normal
        c = next((x for x in (normal + sign * 8, normal + sign * 4)
                  if fits(x) and voiced(x) >= 0.4), None)
    if c is None:
        c = next((x for x in (normal + sign * 8, normal + sign * 4) if fits(x)), normal)
    return c


def _pool_cut(t: Track, p: LiveParams, sb: int, drop: int, eb: int
              ) -> tuple[int, int, int, list[str]]:
    """(fin del tema, inicio y fin del final a capela) de un live con body_cut. El final
    a capela, según outro_source: lo que sigue tras el corte («next», la letra no salta),
    el primer estribillo («hook», el gancho que todos conocen) o los últimos compases
    cantados («last»)."""
    a = t.analysis
    nb = len(a.bar_times) - 1
    n_out = max(p.outro_bars, 0)
    lo = min(drop + 1, nb - 1)
    if p.body_end is not None:
        cut = int(np.clip(p.body_end, lo, max(nb - 1, lo)))
    else:
        cut = pool_body_end(t, sb, drop, eb, n_out, p.body_len)
    warn: list[str] = []
    src = p.outro_source
    if src == "hook":
        hb = [h for h in a.hook_bars() if sb <= h <= nb - 2]
        if hb:
            return cut, hb[0], min(hb[0] + n_out, nb), warn
        warn.append("No encontré el estribillo: el final a capela sigue la letra tras el corte.")
        src = "next"
    if src == "last":
        return cut, max(eb - n_out, 0), eb, warn
    return cut, cut, min(cut + n_out, nb), warn


def hype_beat_bar(t: Track, sb: int, eb: int) -> int:
    """De dónde sale el ritmo de la intro de una Hype Intro: del primer estribillo (en 7
    de 9 Hype Intro alineadas, el ritmo es del estribillo o de una parte posterior), si
    ahí la batería suena a su nivel 4 compases seguidos; si no, la frase (de 4 compases
    desde la voz) con más batería y bajo."""
    a = t.analysis
    nb = len(a.bar_times) - 1
    lev, ref = _drum_levels(t)

    def full(i: int) -> bool:
        return 0 <= i and i + 4 <= nb and all(lev[j] > ref - 6 for j in range(i, i + 4))
    for r in chorus_runs(a):
        if sb <= r[0] < eb and full(r[0]):
            return r[0]
    cands = [i for i in range(sb, max(eb - 3, sb + 1), 4) if full(i)]
    if cands:
        bars = a.bar_times
        bass = [level_db(t.stems["bass"], bars[i], bars[i + 1]) for i in range(len(bars) - 1)]
        return max(cands, key=lambda i: sum(10 ** (lev[j] / 10) + 10 ** (bass[j] / 10)
                                            for j in range(i, i + 4)))
    return beat_bar(t, sb, eb)


def make_hype_intro(t: Track, p: LiveParams) -> tuple[list[Section], list[str]]:
    """Hype Intro: intro de batería y bajo del estribillo en bucle, la canción original
    desde su principio y su propio final (con outro_bars, final a capela con sus últimos
    compases cantados)."""
    a = t.analysis
    nb = len(a.bar_times) - 1
    warn: list[str] = []
    eb = int(np.clip(p.end_bar, 1, nb))
    sb = int(np.clip(p.start_bar, 0, eb - 1))
    m, n_out = max(p.intro_bars, 0), max(p.outro_bars, 0)
    secs: list[Section] = []
    if m:
        cb = hype_beat_bar(t, sb, eb)
        loop = max(1, min(4, nb - cb))
        done = 0
        while done < m:
            n = min(loop, m - done)
            secs.append(Section(BEAT_INTRO, cb, cb + n, ("drums", "bass"),
                                note="ritmo del estribillo"))
            done += n
    # la canción desde su principio (sin los compases enteros de silencio del archivo)
    s0 = 0
    while s0 < min(4, nb - 1) and _silent_bar(t, s0):
        s0 += 1
    end = max(eb - n_out, s0 + 1) if n_out else nb
    full = Section(FULL, s0, end, ("mix",))
    if m and p.drums_out > 0:
        full.under = _beat_under(t, s0, end)
    secs.append(full)
    if n_out and eb > end:
        secs.append(Section(OUTRO, end, eb,
                            ("vocals", "other") if p.outro_melody else ("vocals",)))
    if not a.has_vocals and n_out:
        warn.append("No encuentro voz en esta canción: el final a capela puede quedar vacío.")
    return _timeline(secs, a), warn


def _silent_bar(t: Track, b: int) -> bool:
    a = t.analysis
    x = _extract(t.mix, int(round(a.bar_times[b] * SR)), int(round(a.bar_times[b + 1] * SR)))
    return x.shape[1] > 0 and _silent_head(x) >= x.shape[1]


HYPE_UNDER_MAX = 16     # compases que la batería de la intro sigue, como mucho


def _beat_under(t: Track, b0: int, end: int) -> int:
    """Compases desde b0 en los que la batería de la intro sigue debajo de la canción:
    mientras la canción no tenga aún su propia batería (si no, se doblaría). En las
    Hype Intro de las pools el ritmo de la intro no deja hueco a capela (0 compases en
    15 de 27): sigue debajo de la intro cantada del original hasta que entra su ritmo."""
    lev, ref = _drum_levels(t)
    k = 0
    while k < HYPE_UNDER_MAX and b0 + k < min(end, len(lev)) and lev[b0 + k] <= ref - 6:
        k += 1
    return k


def make_sections(t: Track, p: LiveParams) -> tuple[list[Section], list[str]]:
    if p.kind == "extended":
        return make_extended(t, p)
    if p.kind == "short":
        return make_short(t, p)
    if p.kind == "openshow":
        return make_openshow(t, p)
    if p.hype_intro:
        return make_hype_intro(t, p)
    a = t.analysis
    nb = len(a.bar_times) - 1
    warn = []
    if not a.has_vocals and (p.acapella_bars or p.outro_bars):
        warn.append("No encuentro voz en esta canción: las partes a capela pueden quedar "
                    "vacías. Prueba con un estilo sin a capela o con otra versión.")
    eb = int(np.clip(p.end_bar, 1, nb))
    sb = int(np.clip(_vocal_start_bar(a, p), 0, eb - 1))
    if p.vocal_start == "hook" and not [h for h in a.hook_bars() if h < p.end_bar - 4]:
        warn.append("No encontré el estribillo: empiezo donde entra la voz.")
    if p.outro_bars == 0:
        eb = nb                     # sin final a capela: el tema llega a su final natural
    drop = min(sb + max(p.acapella_bars, 0), eb)

    # Final: últimos compases cantados o el último estribillo (con body_cut, el tema se
    # corta antes y el final a capela sigue la letra: _pool_cut).
    out_b = max(eb - max(p.outro_bars, 0), drop)
    full_end = None
    if p.body_cut and p.outro_bars:
        full_end, out_b, eb, w = _pool_cut(t, p, sb, drop, eb)
        warn += w
    elif p.outro_source == "hook" and p.outro_bars:
        hb = [h for h in a.hook_bars() if drop < h <= eb - 2]
        if hb:
            out_b = hb[-1]
            eb = min(out_b + p.outro_bars, nb)
        else:
            warn.append("No encontré un estribillo después de la entrada: el final a capela "
                        "usa los últimos compases cantados.")
    secs: list[Section] = []

    m = max(p.intro_bars, 0)
    if m:
        own = sb >= m and level_db(t.stems["other"], a.bar_times[sb - m], a.bar_times[sb]) > \
            level_db(t.stems["other"], a.bar_times[sb], a.bar_times[min(sb + m, eb)]) - 12
        if own:
            secs += _own_intro(t, INTRO, sb - m, sb, ("other",))
        else:
            loop = max(1, min(m, max(drop - sb, 4), 8, nb - sb))
            # si la voz entra ya en el compás 0 (que suele empezar antes que el archivo) y
            # ahí no suena la melodía, el bucle sale de 4 compases después (misma frase):
            # si no, la versión empezaría en silencio
            ls = sb + 4 if sb + 4 + loop <= nb and _mostly_silent(t, ("other",), sb) else sb
            done = 0
            while done < m:
                n = min(loop, m - done)
                secs.append(Section(INTRO, ls, ls + n, ("other",), note="melodía en bucle"))
                done += n
        if p.intro_filter:
            for s in secs:
                s.filt = "lp_open"

    if drop > sb:
        half = sb + (drop - sb) // 2 if p.bass_second_half and drop - sb >= 2 else drop
        alone = int(np.clip(p.voice_alone, 0, max(half - sb - 1, 0)))
        if alone:
            secs.append(Section(ACAPELLA, sb, sb + alone, ("vocals",), note="voz sola"))
        if half > sb + alone:
            secs.append(Section(ACAPELLA, sb + alone, half, ("vocals", "other")))
        if drop > half:
            secs.append(Section(ACAPELLA, half, drop, ("vocals", "other", "bass"),
                                note="entra el bajo"))
    full_start = 0 if (p.acapella_bars == 0 and m == 0) else drop
    fe = out_b if full_end is None else full_end
    if fe > full_start:
        secs.append(Section(FULL, full_start, fe, ("mix",)))
    if eb > out_b:
        secs.append(Section(OUTRO, out_b, eb,
                            ("vocals", "other") if p.outro_melody else ("vocals",)))

    tt = 0.0
    for s in secs:
        s.src_start, s.src_end = a.bar_times[s.b0], a.bar_times[s.b1]
        s.out_start = tt
        tt += s.length
    return secs, warn


# --------------------------------------------------------------------------- render

def _extract(x: np.ndarray, a: int, b: int) -> np.ndarray:
    """x[:, a:b] rellenando con silencio fuera del archivo."""
    n = x.shape[1]
    out = np.zeros((x.shape[0], b - a), dtype=np.float32)
    lo, hi = max(a, 0), min(b, n)
    if hi > lo:
        out[:, lo - a:hi - a] = x[:, lo:hi]
    return out


def _silent_head(x: np.ndarray, floor_db: float = -45.0) -> int:
    """Muestras de silencio al principio de x (hasta que algo supera floor_db dBFS o queda
    a menos de 30 dB de lo más fuerte del trozo). Si todo x es silencio, todo x: p. ej.
    un compás 0 que empieza antes que el archivo, donde no suena nada.
    Se mide el nivel (RMS) cada 10 ms, no el pico: unos tics sueltos de otra pista que
    se cuelan en la separación (a −30 dB del resto) no son música."""
    hop = int(0.010 * SR)
    m = (np.asarray(x, np.float32) ** 2).mean(0)
    n = len(m) // hop
    if n == 0:
        return 0
    pk = np.sqrt(m[:n * hop].reshape(n, hop).mean(1))
    if pk.max() <= 10 ** (floor_db / 20):
        return x.shape[1]
    thr = max(10 ** (floor_db / 20), pk.max() * 10 ** (-30 / 20))
    loud = np.nonzero(pk > thr)[0]
    return int(loud[0] * hop) if len(loud) else 0


def _source(t: Track, stems: tuple[str, ...], clean: bool, a: int, b: int) -> np.ndarray:
    if stems == ("mix",):
        return _extract(t.mix, a, b)
    no_drums = "drums" not in stems
    out = None
    for s in stems:
        if s == HATS:
            src = hats(t)
        else:
            src = t.clean_vocals() if (s == "vocals" and clean and no_drums) else t.stems[s]
        seg = _extract(src, a, b)
        out = seg if out is None else out + seg
    return out


HATS_HZ = 2000.0         # los charles (y el chasquido de la caja) sin el bombo


def hats(t: Track) -> np.ndarray:
    """La batería sin bombo (paso alto a HATS_HZ), para la 2.ª mitad del Open Show."""
    if "hats" not in t._loud:
        t._loud["hats"] = fx.highpass(t.stems["drums"], HATS_HZ, order=4)
    return t._loud["hats"]


# Nivel de cada parte respecto al tema completo, medido en live mashups hechos a mano
# (12 de referencia): la intro va unos 5 dB por debajo, la voz con la melodía unos 2,5
# y el final a capela unos 4. Solo se sube (nunca se baja) y con un tope.
BALANCE = {INTRO: (-5.0, 9.0), ACAPELLA: (-2.5, 5.0), OUTRO: (-4.0, 5.0)}
OPEN_INTRO_REL = -3.0


def _loudness(t: Track, secs: list[Section], clean: bool) -> float:
    # por tiempos, no por números de compás: con otra rejilla son otro trozo de audio
    key = (clean,) + tuple((s.stems, s.src_start, s.src_end) for s in secs)
    if key not in t._loud:
        x = np.concatenate([_source(t, s.stems, clean, int(round(s.src_start * SR)),
                                    int(round(s.src_end * SR))) for s in secs], axis=1)
        v = lufs(x) if x.shape[1] > SR else float("-inf")
        t._loud[key] = v if np.isfinite(v) else None
    return t._loud[key]


FADE_IN = 32        # fundido al empezar la versión (0,7 ms): la línea del compás 1 cae en el
                    # inicio del ataque del bombo, así que ahí la señal ya parte de casi 0


def drums_out_bars(secs: list[Section], p: LiveParams) -> int:
    """Compases que la batería de la intro sigue bajo la voz (como mucho, la mitad de la
    parte a capela: el resto queda limpio para la preparación del tema)."""
    acap = sum(s.b1 - s.b0 for s in secs if s.kind == ACAPELLA)
    return int(min(max(p.drums_out, 0), acap // 2))


def intro_drum_layer(t: Track, secs: list[Section], p: LiveParams,
                     extra: int = 0) -> np.ndarray | None:
    """Batería para la intro: los primeros compases del tema completo en bucle, cuadrados
    al compás de la intro. Acaba justo donde entra la voz (y la batería se va) o, con
    drums_out, sigue unos compases bajo la voz mientras se cierra un paso bajo.
    extra: muestras que sigue tras la línea de compás de la voz (si la voz empieza tarde
    en el compás, la batería sigue hasta que canta y se apaga en 30 ms)."""
    intro = [s for s in secs if s.kind == INTRO]
    full = next((s for s in secs if s.kind == FULL), None)
    if p.intro_drums not in ("half", "all") or not intro or not full:
        return None
    a = t.analysis
    nbars = sum(s.b1 - s.b0 for s in intro)
    n_out = drums_out_bars(secs, p)
    first = nbars // 2 if p.intro_drums == "half" and nbars >= 4 else 0
    loop = max(1, min(4, full.b1 - full.b0, nbars - first))
    o_bar = [0.0]
    for s in secs:                       # dónde empieza cada compás (intro y, si sigue, voz)
        if s.kind not in (INTRO, ACAPELLA):
            break
        for b in range(s.b0, s.b1):
            o_bar.append(o_bar[-1] + a.bar_times[b + 1] - a.bar_times[b])
    n_all = nbars + n_out
    total = int(round(o_bar[n_all] * SR))
    extra = int(extra) if not n_out and len(o_bar) > n_all + 1 else 0
    n_draw = n_all + (1 if extra > 0 else 0)
    total += max(extra, 0)
    lay = np.zeros((2, total), np.float32)
    c, f = int(0.012 * SR), 256
    drums = t.stems["drums"]
    if a.variable:
        # Con tempo variable los compases de la intro y los del arranque del tema no duran
        # lo mismo: en bucles de varios compases la batería se iría descuadrando. Se pone
        # compás a compás, cada uno en su línea (y como mucho tan largo como el de la intro).
        chunks = [(k, 1, full.b0 + (k - first) % loop) for k in range(first, n_draw)]
    else:
        chunks = [(k, min(loop, n_draw - k), full.b0) for k in range(first, n_draw, loop)]
    for k, n, sb in chunks:
        s0, s1 = a.bar_times[sb], a.bar_times[sb + n]                # el arranque del tema
        o0 = int(round(o_bar[k] * SR))
        pre = min(f, o0 - c) if o0 - c > 0 else 0
        a0 = int(round(s0 * SR)) - (c if o0 > 0 else 0) - pre
        a1 = int(round(s1 * SR)) - c
        if a.variable:
            a1 = min(a1, int(round(s0 * SR)) + int(round(o_bar[k + n] * SR)) - o0 - c)
        seg = _extract(drums, a0, a1)
        if p.intro_bass:                 # «M | BDM»: el bajo con la batería, del mismo sitio
            seg += _extract(t.stems["bass"], a0, a1)
        if pre:
            seg[:, :pre] *= np.linspace(0, 1, pre, dtype=np.float32)
        else:
            # el 1.er golpe: la línea está en el inicio del ataque del bombo; un fundido
            # de 6 ms se comería la pegada, basta con 0,7 ms para que no haga clic
            seg[:, :FADE_IN] *= np.linspace(0, 1, FADE_IN, dtype=np.float32)
        seg[:, -f:] *= np.linspace(1, 0, f, dtype=np.float32)
        p0 = o0 - (c if o0 > 0 else 0) - pre
        m = min(seg.shape[1], total - p0)
        lay[:, p0:p0 + m] += seg[:, :m]
    if extra > 0:
        fo = min(extra, int(0.03 * SR))
        lay[:, total - fo:] *= np.linspace(1, 0, fo, dtype=np.float32)
    if n_out:
        # Se apaga como en las Hype Intro: un paso bajo que se cierra (a 1 compás de 2 ya
        # solo queda ~1 kHz) y el volumen que baja; lo último que se oye es el bombo.
        e0 = int(round(o_bar[nbars] * SR)) - c
        m = total - e0
        tt = np.linspace(0, 1, m)
        seg = lay[:, e0:].copy()
        filt = fx.sweep(seg, "lp", 19000, 120, curve=tt ** 0.7) * ((1 - tt) ** 1.5)[None, :]
        k = min(2048, m)
        mixc = np.ones(m, np.float32)
        mixc[:k] = np.linspace(0, 1, k)           # entra el filtro sin salto
        lay[:, e0:] = seg * (1 - mixc) + filt * mixc
    return lay


def hype_under_layer(t: Track, secs: list[Section], gain: float = 1.0
                     ) -> tuple[int, np.ndarray] | None:
    """Hype Intro: la batería de la intro (su bucle, sin el bajo) sigue debajo de los
    primeros compases de la canción (Section.under): −8 dB en el primero, bajando a −14
    en el segundo (deja sitio a la voz que entra) y, si la canción aún no tiene su ritmo,
    otra vez a −8 hasta que entra; se va antes de esa línea de compás. Devuelve (muestra
    de la versión donde empieza, capa) o None. Si la canción empieza con un silencio, la
    capa entra cuando empieza la música (hasta ahí sigue la intro: el relleno de huecos)."""
    full = next((s for s in secs if s.kind == FULL and s.under > 0), None)
    intro = [s for s in secs if s.kind == BEAT_INTRO]
    if full is None or not intro:
        return None
    a = t.analysis
    c, f = int(0.012 * SR), 256
    cb, loop = intro[0].b0, max(intro[0].b1 - intro[0].b0, 1)
    m = sum(s.b1 - s.b0 for s in intro)
    o0 = int(round(full.out_start * SR)) - c - f          # donde empieza la capa
    n = full.under
    edges = [int(round((a.bar_times[full.b0 + j] - full.src_start) / full.rate * SR))
             for j in range(n + 1)]
    lay = np.zeros((2, edges[-1] + f), np.float32)
    env = np.zeros(lay.shape[1], np.float32)
    lo, hi = HYPE_UNDER_DB
    for j in range(n):
        L = edges[j + 1] - edges[j]
        src = int(round(a.bar_times[cb + (m + j) % loop] * SR)) - c - f
        seg = _extract(t.stems["drums"], src, src + L + f)
        if j:                                # fundido cruzado de 6 ms entre compases
            seg[:, :f] *= np.linspace(0, 1, f, dtype=np.float32)
        if j < n - 1:
            seg[:, -f:] *= np.linspace(1, 0, f, dtype=np.float32)
        lay[:, edges[j]:edges[j] + seg.shape[1]] += seg
        if j == 1:
            db = np.linspace(lo, hi, L + f)
        else:
            db = np.full(L + f, lo)
            if j == 2:                       # vuelve en un pulso
                q = min(L // 4, L + f)
                db[:f + q] = np.linspace(hi, lo, f + q)
        env[edges[j]:edges[j] + L + f] = 10 ** (db / 20)
    env[:f] *= np.linspace(0, 1, f)                        # empalma con el fin de la intro
    q = min(int(0.25 * (edges[-1] - edges[-2])), edges[-1])  # y se va en el último medio pulso
    env[edges[-1] - q:edges[-1]] *= np.linspace(1, 0, q) ** 2
    env[edges[-1]:] = 0
    # si la canción empieza en silencio, la capa entra con la música
    a0 = int(round(full.src_start * SR))
    head = _silent_head(_source(t, ("mix",), False, a0, a0 + edges[1]))
    if head >= int(0.08 * SR):
        k = min(head + f, len(env))
        fo = min(head // 2, int(0.03 * SR))
        env[:k] = 0
        env[k:k + fo] *= np.linspace(0, 1, min(fo, len(env) - k))
    return o0, lay * env[None, :] * np.float32(gain)


def beat_stop_layer(t: Track, full: Section, beat: float, gain: float = 1.0) -> np.ndarray:
    """El golpe del instrumental (batería, bajo y melodía) en el «1» del compás que sigue
    al tema en el original, que para en ese pulso, y su cola de eco a negras. Empieza 12
    ms + 6 ms antes de la línea de compás (como los cortes entre partes)."""
    c, f = int(0.012 * SR), 256
    b = int(round(beat * SR))
    # el «1» que sigue al tema; si ahí el original hace un parón (sin batería), el mismo
    # sitio una frase antes (8 o 4 compases): el golpe tiene que sonar a tema
    nb = len(t.analysis.bar_times) - 1
    lev, ref = _drum_levels(t)
    cut = full.b1
    src_b = next((x for x in (cut, cut - 8, cut - 4, cut - 1) if 0 <= x < nb and lev[x] > ref - 6),
                 cut)
    a0 = int(round(t.analysis.bar_times[src_b] * SR)) - c
    hit = _source(t, INSTRUMENTAL, False, a0 - f, a0 + b) * np.float32(gain)
    n = hit.shape[1]
    env = np.ones(n, np.float32)
    env[:f] = np.linspace(0, 1, f)                         # el tema se funde aquí
    h = f + int(0.55 * b)                                  # suena medio pulso y se apaga
    env[h:] = np.cos(np.linspace(0, np.pi / 2, n - h)) ** 2
    hit *= env
    tail = fx.echo_out(hit, beat, repeats=10, feedback=BEAT_STOP_FB, tail_beats=10)
    out = np.zeros((2, n + tail.shape[1]), np.float32)
    out[:, :n] = hit
    out[:, n:n + tail.shape[1]] += tail * np.float32(BEAT_STOP_TAIL)
    return out


# Cola del «stop en el 1» (perfil medido en la batería de 34 lives: −7, −9 y −15 dB en los
# pulsos 2–4 y −21, −28, −37… en el compás siguiente): eco a negras que baja ~4 dB en cada
# repetición, la primera a unos −7 dB del compás de antes.
BEAT_STOP_FB, BEAT_STOP_TAIL = 0.62, 1.0


# Intro con batería (referencias): la parte con batería unos 3 dB por debajo del tema; la
# de solo melodía, unos 7.
INTRO_MELODY_REL, INTRO_DRUMS_REL = -7.0, -3.0
# Receta de las pools (pool_levels), medida compás a compás en 34 lives: la melodía sola
# de la intro a −11,7 dB del tema, la intro con batería y bajo a −3,1 y el final a capela
# a −6,1. Los objetivos van en LUFS de cada parte antes del limitador: con el volumen de
# serie (−8 LUFS) el limitador aprieta el tema y las partes suaves quedan ~2 dB más
# cerca (calibrado con 10 originales del USB). Se sube y también se baja.
POOL_INTRO_MELODY_REL, POOL_INTRO_DRUMS_REL, POOL_OUTRO_REL = -12.5, -5.5, -8.0
POOL_FLOOR = -12.0
# Hype Intro: la intro de batería y bajo a −1,8 dB del tema (30 medidas).
HYPE_INTRO_REL = -4.2      # (en LUFS antes del limitador; tras él, compás a compás, ~−1,8)
# y su batería, debajo de los primeros compases de la canción: −8 dB en el primero y de
# −8 a −14 en el segundo (como en las Hype Intro medidas)
HYPE_UNDER_DB = (-8.0, -14.0)


def _intro_gains(t: Track, secs: list[Section], intro: list[Section], p: LiveParams,
                 ref: float) -> tuple[float, float]:
    key = ("intro-gains", p.intro_drums, p.clean_vocals, ref) + \
        tuple((s.kind, s.stems, s.b0, s.b1, s.src_start, s.src_end) for s in secs)
    if p.intro_bass or p.pool_levels:
        key += ("pool", p.intro_bass, p.pool_levels)
    rel, floor = (POOL_INTRO_MELODY_REL, POOL_FLOOR) if p.pool_levels else (INTRO_MELODY_REL, 0)
    drel = POOL_INTRO_DRUMS_REL if p.pool_levels else INTRO_DRUMS_REL
    if key in t._loud:
        return t._loud[key]
    mel = np.concatenate([_source(t, s.stems, p.clean_vocals, int(round(s.src_start * SR)),
                                  int(round(s.src_end * SR))) for s in intro], axis=1)
    lay = intro_drum_layer(t, secs, p)
    gm, gd = 1.0, 1.0
    v = lufs(mel) if mel.shape[1] > SR else float("-inf")
    if np.isfinite(v):
        gm = float(10 ** (np.clip(ref + rel - v, floor, 9) / 20))
    if lay is not None:
        m = min(mel.shape[1], lay.shape[1])
        on = np.flatnonzero(np.abs(lay[:, :m]).max(0) > 0)
        if len(on) > SR:
            r0, r1 = on[0], on[-1] + 1
            for _ in range(5 if p.pool_levels else 3):   # la mezcla de los dos, al nivel buscado
                v = lufs(mel[:, r0:r1] * gm + lay[:, r0:r1] * gd)
                if not np.isfinite(v):
                    break
                gd = float(np.clip(gd * 10 ** ((ref + drel - v) / 20), 0.1, 2.0))
    t._loud[key] = (gm, gd)
    return gm, gd


def section_gains(t: Track, secs: list[Section], p: LiveParams) -> dict[str, float]:
    """Ganancia (lineal) de cada tipo de parte para que no quede demasiado baja."""
    gains = {k: 1.0 for k in (INTRO, ACAPELLA, FULL, OUTRO, BEAT_INTRO, BEAT_OUTRO,
                              LAST_HOOK, OPEN_INTRO, "intro_drums")}
    full = next((s for s in secs if s.kind == FULL), None)
    if not p.balance or not full:
        return gains
    bars = t.analysis.bar_times
    ref_sec = replace(full, b1=min(full.b1, full.b0 + 48))      # basta con un buen trozo
    if p.hype_intro:
        # la canción entra desde su principio (a veces sin ritmo): el tema, desde su ritmo
        b0 = beat_bar(t, full.b0, full.b1)
        ref_sec = replace(full, b0=b0, b1=min(full.b1, b0 + 48))
    ref_sec.src_start, ref_sec.src_end = bars[ref_sec.b0], bars[ref_sec.b1]
    ref = _loudness(t, [ref_sec], p.clean_vocals)
    if ref is None:
        return gains
    op = [s for s in secs if s.kind == OPEN_INTRO]
    if op:
        # la intro del Open Show, unos 3 dB por debajo del tema (mediana de las 18 de
        # referencia: −3,0; p25 −4,3, p75 −2,3): aquí también se baja si suena más fuerte
        cur = _loudness(t, op, p.clean_vocals)
        if cur is not None:
            gains[OPEN_INTRO] = float(10 ** (np.clip(ref + OPEN_INTRO_REL - cur, -6, 6) / 20))
    for kind, (rel, cap) in BALANCE.items():
        ss = [s for s in secs if s.kind == kind]
        cur = _loudness(t, ss, p.clean_vocals) if ss else None
        if kind == INTRO and ss and p.intro_drums in ("half", "all"):
            gains[INTRO], gains["intro_drums"] = _intro_gains(t, secs, ss, p, ref)
            continue
        floor = 0.0
        if p.pool_levels and kind == OUTRO:
            rel, floor = POOL_OUTRO_REL, POOL_FLOOR
        if cur is not None:
            gains[kind] = float(10 ** (np.clip(ref + rel - cur, floor, cap) / 20))
    if p.hype_intro:
        ss = [s for s in secs if s.kind == BEAT_INTRO]
        cur = _loudness(t, ss, p.clean_vocals) if ss else None
        if cur is not None:
            gains[BEAT_INTRO] = float(10 ** (np.clip(ref + HYPE_INTRO_REL - cur, -9, 9) / 20))
    return gains


def render(t: Track, p: LiveParams, master: bool = True) -> Result:
    t = t.pinned(p.clean_vocals)
    a = t.analysis
    secs, warn = make_sections(t, p)
    beat = a.grid.beat
    bar_len = a.grid.bar
    if not secs:
        return Result(np.zeros((2, SR), np.float32), [], [], bar_len, ["No hay nada que montar."])
    var = a.variable
    obars = output_bars(a.bar_times, secs, end=True)

    def bars_before(o: int, n: float = 1) -> int:
        """Muestras de los n compases de la versión que acaban en la muestra o (con tempo
        variable cada compás dura lo suyo; si no, n × bar_len como siempre)."""
        if not var:
            return int(round(n * bar_len * SR))
        i = int(np.argmin(np.abs(obars - o / SR)))
        j = max(i - int(np.ceil(n)), 0)
        return int(round((obars[i] - obars[j]) * SR)) if i > j else int(round(n * bar_len * SR))

    total = int(round(sum(s.length for s in secs) * SR))
    tail_n = int((10 * beat + 0.5) * SR)
    out = np.zeros((2, total + tail_n), dtype=np.float32)
    f = 256                                 # fundido cruzado de ~6 ms
    pos = 0
    spans = []                              # (inicio en la salida, muestras, inicio en el original, parte)
    intro_len = sum(s.length for s in secs if s.filt == "lp_open") * SR
    gains = section_gains(t, secs, p)
    for i, s in enumerate(secs):
        # El fundido termina justo en la línea de compás: la parte que entra arranca
        # 6 ms antes y la que sale se apaga antes del golpe del compás siguiente
        # (si no, se cuela medio bombo o medio platillo: un clic).
        # El corte se adelanta 12 ms respecto a la línea de compás (el ataque de un
        # golpe empieza un poco antes de su pico). Como se adelanta igual al salir de
        # una parte que al entrar en la siguiente, la rejilla no se mueve.
        c = int(0.012 * SR)
        a0 = int(round(s.src_start * SR)) - (c if i > 0 else 0)
        a1 = int(round(s.src_end * SR)) - (c if i < len(secs) - 1 else 0)
        n = a1 - a0
        pre = f if i > 0 else 0
        seg = _source(t, s.stems, p.clean_vocals, a0 - pre, a1)
        if gains[s.kind] != 1.0:
            seg *= np.float32(gains[s.kind])
        if s.filt == "hp_soft":
            # (Open Show) paso alto suave: deja sitio para el bajo y el drop
            seg = fx.highpass(seg, 200.0)
        if s.filt == "lp_open":
            # un solo barrido para toda la intro, aunque la melodía vaya en bucle
            prog = (pos - pre) + np.arange(seg.shape[1])
            curve = np.clip(prog / max(intro_len, 1), 0, 1) ** 0.7
            seg = fx.sweep(seg, "lp", 250, 20000, curve=curve)
        if pre:
            seg[:, :f] *= np.linspace(0, 1, f, dtype=np.float32)
        if i < len(secs) - 1 or (s.kind == OUTRO and p.ending in ("echo", "reverb")):
            # (el final a capela con eco o reverb corta la voz en seco en la línea de
            # compás: sin fundido, si la voz sigue sonando ahí, un clic justo antes de la cola)
            seg[:, -f:] *= np.linspace(1, 0, f, dtype=np.float32)
        o0 = pos - pre
        out[:, o0:o0 + seg.shape[1]] += seg
        spans.append((pos, n, a0, s))
        pos += n
    end = pos

    # Hueco al empezar una parte: si en el original arranca con silencio (el compás 1 del
    # archivo suele traer un respiro antes de la música), la parte anterior sigue sonando
    # —su continuación en el original— hasta que entra la música, y se funde con ella.
    intro_gap = 0                           # (y la batería de la intro, si la lleva)
    for k in range(1, len(spans)):
        o, n, a0, s = spans[k]
        prev = spans[k - 1][3]
        # (desde la línea de compás exacta: los 12 ms de antes son aún del compás anterior)
        c = int(0.012 * SR)
        gap = _silent_head(_source(t, s.stems, p.clean_vocals, a0 + c, a0 + min(n, int(bar_len * SR))))
        if gap < int(0.08 * SR):
            continue
        gap += c
        if prev.kind == INTRO and s.kind == ACAPELLA:
            intro_gap = gap - c             # tras la línea de compás donde entra la voz
            if s.stems == ("vocals",) and p.intro_drums in ("half", "all"):
                # «voz sola»: la melodía se va en la línea de compás; lo que sigue hasta
                # que canta es la batería de la intro (drums_out, o intro_gap si no hay)
                continue
        fo = min(gap // 2, int(0.03 * SR))
        if prev.kind in (INTRO, BEAT_INTRO) and prev.b1 - prev.b0 >= 1:
            # la intro va en bucle: sigue el bucle (repite su último compás), que la
            # continuación en el original puede ser un parón
            r0 = int(round(a.bar_times[prev.b1 - 1] * SR)) - int(0.012 * SR)
            fill = _source(t, prev.stems, p.clean_vocals, r0 - f, r0 + gap)
        else:
            a1p = int(round(prev.src_end * SR)) - int(0.012 * SR)
            fill = _source(t, prev.stems, p.clean_vocals, a1p - f, a1p + gap)
        fill *= np.float32(gains[prev.kind])
        fill[:, :f] *= np.linspace(0, 1, f, dtype=np.float32)      # empalma con el fundido
        fill[:, -fo:] *= np.linspace(1, 0, fo, dtype=np.float32)   # y se va al entrar la música
        out[:, o - f:o - f + fill.shape[1]] += fill

    lay = intro_drum_layer(t, secs, p, extra=intro_gap)
    if lay is not None:
        lay *= np.float32(gains["intro_drums"])
        if intro_len:
            curve = np.clip(np.arange(lay.shape[1]) / max(intro_len, 1), 0, 1) ** 0.7
            lay = fx.sweep(lay, "lp", 250, 20000, curve=curve)
        out[:, :lay.shape[1]] += lay

    under = hype_under_layer(t, secs, gains[BEAT_INTRO])
    if under is not None:
        o, ul = under
        m = min(ul.shape[1], out.shape[1] - o)
        out[:, o:o + m] += ul[:, :m]

    def out_t(kind: str) -> float | None:
        s = next((s for s in secs if s.kind == kind), None)
        return s.out_start if s else None

    # Sílabas antes del «1» (anacrusa): la voz que empieza hasta 2 pulsos antes de la
    # parte cantada suena sobre el final de la intro, en vez de cortarse. En la versión
    # corta, lo mismo al saltar al último estribillo (si antes del salto no se canta).
    first_voc = next((s for s in secs if "vocals" in s.stems or s.stems == ("mix",)), None)
    pickups = [first_voc] if first_voc else []
    pickups += [s for s in secs if s.kind == LAST_HOOK]
    vsrc = t.clean_vocals() if p.clean_vocals else t.stems["vocals"]
    for sec in pickups:
        if sec.out_start <= 0:
            continue
        pick = int(2 * beat * SR)
        a0 = int(round(sec.src_start * SR))
        pre = _extract(vsrc, a0 - pick, a0)
        ref = level_db(vsrc, sec.src_start, sec.src_start + 4 * beat)
        if level_db(pre, 0, pre.shape[1] / SR) <= ref - 18:
            continue
        if sec.kind == LAST_HOOK:
            # solo la frase que arranca antes del «1» (desde el último silencio), y solo
            # si en lo que suena antes del salto no se está cantando a la vez
            fr = int(0.01 * SR)
            db = np.array([level_db(pre, i / SR, (i + fr) / SR) for i in range(0, pick - fr + 1, fr)])
            quiet = np.flatnonzero(db < ref - 30)
            if not len(quiet):
                continue                               # la voz no para: no hay entrada limpia
            p0 = (quiet[-1] + 1) * fr
            if pick - p0 < int(0.04 * SR):
                continue                               # nada que añadir
            prev = secs[secs.index(sec) - 1]           # lo que suena antes del salto
            e = int(round(prev.src_end * SR))
            heard = _extract(vsrc, e - (pick - p0), e)
            if level_db(heard, 0, heard.shape[1] / SR) > ref - 18:
                continue                               # ya se canta ahí: no se pisa
            pre[:, :p0] = 0
            pre[:, p0:p0 + 256] *= np.linspace(0, 1, min(256, pick - p0), dtype=np.float32)
        o = int(round(sec.out_start * SR)) - pick
        if o >= 0:
            env = np.ones(pick, np.float32)
            env[:256] = np.linspace(0, 1, 256)
            env[-f:] *= np.linspace(1, 0, f)  # se funde con el arranque de la parte
            out[:, o:o + pick] += pre * env * np.float32(gains[sec.kind])

    # Versión corta: si al pasar al final instrumental hay una palabra a medias, la voz
    # sigue un pulso y se apaga (en vez de cortarse en seco en la línea de compás).
    if p.kind == "short":
        c = int(0.012 * SR)
        kk = int(round(beat * SR))
        for s, nxt in zip(secs, secs[1:]):
            if s.kind in (FULL, LAST_HOOK) and nxt.kind == BEAT_OUTRO and s.b1 < len(a.bar_times) - 1 \
                    and _cuts_word(a, s.b1):
                e = int(round(s.src_end * SR)) - c
                v = _extract(t.stems["vocals"], e - f, e + kk)
                env = np.concatenate([np.linspace(0, 1, f, dtype=np.float32),
                                      np.linspace(1, 0, kk, dtype=np.float32) ** 2])
                o = int(round(nxt.out_start * SR)) - c - f
                m = min(v.shape[1], out.shape[1] - o)
                out[:, o:o + m] += (v * env)[:, :m]

    # Ambiente en el final a capela: reverb + eco con cola que sigue sonando.
    # (La entrada de la voz va seca: así lo prefiere el usuario.)
    if p.vocal_space > 0:
        for s in secs:
            if s.kind == OUTRO:
                a0 = int(round(s.src_start * SR))
                v = _extract(t.clean_vocals() if p.clean_vocals else t.stems["vocals"],
                             a0, int(round(s.src_end * SR)))
                v = v * np.float32(gains[s.kind])
                rv = fx.reverb(v, p.vocal_space, tail_s=2.0)
                ec = fx.tempo_echo(v, a.bar_len_at(s.b0) / 4 if var else beat, p.vocal_space,
                                   tail_s=2.0)
                wet = np.zeros((2, v.shape[1] + 2 * SR), np.float32)
                wet[:, :min(rv.shape[1], wet.shape[1])] += rv[:, :wet.shape[1]]
                wet[:, :min(ec.shape[1], wet.shape[1])] += 0.8 * ec[:, :wet.shape[1]]
                o = int(round(s.out_start * SR))
                m = min(wet.shape[1], out.shape[1] - o)
                if s.kind == ACAPELLA:   # que no ensucie el tema completo: cola corta
                    nxt = int(round((s.out_start + s.length) * SR)) - o
                    if m > nxt + int(beat * SR):
                        m2 = nxt + int(beat * SR)
                        wet[:, nxt:m2] *= np.linspace(1, 0, m2 - nxt)
                        m = m2
                out[:, o:o + m] += wet[:, :m]

    # Entrada del tema completo: preparación, silencio y golpe.
    drop_t = out_t(FULL)
    lvl = 0.3 + p.fx_level                  # 0,3–1,3; con 0,7 los efectos van a su nivel
    b = int(round(beat * SR))
    c = int(0.012 * SR)
    if drop_t and drop_t > 0:
        d = int(round(drop_t * SR))          # línea de compás donde entra el tema
        nb = min(bars_before(d, max(p.build_bars, 1)), d)
        bd = nb / SR / (4 * max(p.build_bars, 1)) if var else beat     # pulso de la preparación
        b = int(round(bd * SR))
        full = next(s for s in secs if s.kind == FULL)
        if p.build == "roll":
            # la caja se busca en el primer tramo del tema con la batería a pleno
            fs = int(round(full.src_start * SR))
            bl_n = int(round(bar_len * SR))
            dr = t.stems["drums"]
            if var:
                bt = a.bar_times
                sb = lambda k: int(round(bt[min(full.b0 + k, len(bt) - 1)] * SR))
            else:
                sb = lambda k: fs + k * bl_n
            k0 = max(range(8), key=lambda k: np.sqrt(np.mean(
                _extract(dr, sb(k), sb(k + 1)) ** 2)))
            src = _extract(dr, sb(k0), sb(k0 + 2))
            roll = fx.drum_roll(src, bd, nb)
            # nivel: al final, algo por debajo de lo que suena antes de entrar el tema
            ref = np.sqrt(np.mean(out[:, d - nb:d] ** 2)) + 1e-6
            top = np.sqrt(np.mean(roll[:, -nb // 4:] ** 2)) + 1e-9
            out[:, d - nb:d] += roll * (ref / top) * 0.8 * lvl
        elif p.build == "riser":
            r = fx.riser(nb)
            ref = np.sqrt(np.mean(out[:, d - nb:d] ** 2)) + 1e-6
            top = np.sqrt(np.mean(r[:, -nb // 4:] ** 2)) + 1e-9
            out[:, d - nb:d] += r * (ref / top) * 0.6 * lvl
        elif p.build == "filter":
            e = d - c - f                              # sin tocar el arranque del tema
            m = e - (d - nb)
            if m > 4096:
                seg = out[:, d - nb:e].copy()
                tt = np.linspace(0, 1, m)
                filt = fx.sweep(seg, "hp", 30, 700, curve=tt ** 2)
                k = 2048
                mixc = np.ones(m, np.float32)
                mixc[:k] = np.linspace(0, 1, k)        # entra el filtro sin salto
                out[:, d - nb:e] = seg * (1 - mixc) + filt * mixc
        elif p.build == "stutter":
            probe = d - c - f - 1                      # justo antes del fundido con el tema
            sp = next((x for x in spans if x[0] <= probe < x[0] + x[1] and x[3].kind == ACAPELLA), None)
            if sp:
                spos, sn, sa0, ss = sp
                r0 = max(d - bars_before(d), spos)
                re = spos + sn - f                     # antes del fundido con el tema
                v = t.clean_vocals() if p.clean_vocals else t.stems["vocals"]
                gv = np.float32(gains[ACAPELLA])
                src_at = lambda o: sa0 + (o - spos)
                if re > r0:
                    out[:, r0:re] -= _extract(v, src_at(r0), src_at(re)) * gv   # quitar la voz normal
                    # el trozo que se repite: el pulso con más voz de la primera mitad
                    cands = [r0 + k * b for k in range(2) if r0 + k * b + b <= spos + sn]
                    best = max(cands or [r0], key=lambda o: np.sum(_extract(v, src_at(o), src_at(o) + b) ** 2))
                    chunk = _extract(v, src_at(best), src_at(best) + b) * gv
                    st = fx.stutter(chunk, bd, d - r0)
                    st[:, -64:] *= np.linspace(1, 0, 64)
                    out[:, r0:d] += st
        if p.gap:
            # silencio en el último pulso, sin tocar el arranque del tema (empieza 12 ms antes)
            g0, g1 = d - b, d - c - f
            if g1 > g0 + 256:
                out[:, g0:g0 + 256] *= np.linspace(1, 0, 256)
                out[:, g0 + 256:g1] = 0
        if p.impact:
            n = min(int(2.0 * SR), out.shape[1] - d)
            im = fx.impact(n)
            ref = np.sqrt(np.mean(out[:, d:d + int(bar_len * SR)] ** 2)) + 1e-6
            g = ref / (np.sqrt(np.mean(im[:, :b] ** 2)) + 1e-9) * 0.45 * lvl
            # que no dispare los picos: el golpe no puede subir el pico más de un 25 %
            base = out[:, d:d + min(b, n)]
            top = np.abs(base).max() + 1e-6
            for _ in range(12):
                if np.abs(base + im[:, :base.shape[1]] * g).max() <= top * 1.25:
                    break
                g *= 0.8
            out[:, d:d + n] += im * g

    # Salida del ritmo como en los live de las pools: en el «1» del compás donde empieza
    # el final a capela, el instrumental da su golpe y para; queda una cola de eco a
    # negras (−7, −12, −17… dB) y la voz sigue seca.
    if p.beat_stop:
        for s, nxt in zip(secs, secs[1:]):
            if s.kind == FULL and nxt.kind == OUTRO:
                stop_layer = beat_stop_layer(t, s, a.bar_len_at(s.b1) / 4 if var else beat,
                                             gains[FULL])
                o = int(round(nxt.out_start * SR)) - c - f
                m = min(stop_layer.shape[1], out.shape[1] - o)
                out[:, o:o + m] += stop_layer[:, :m]

    # Final.
    last = secs[-1]
    if var:                                 # el pulso del último compás
        beat = bars_before(end) / SR / 4
    b = int(round(beat * SR))
    if last.kind == OUTRO:
        k = fx.echo_source(out[:, max(end - 8 * b, 0):end], beat)
        if p.ending == "echo":
            # repite la última palabra cantada aunque la voz acabe antes del compás
            s0 = end - k * b
            tail = fx.echo_out(out[:, s0:s0 + b], beat)
            o = s0 + b
            m = min(tail.shape[1], out.shape[1] - o)
            out[:, o:o + m] += tail[:, :m]
            stop = o + min(m, int(8 * beat * SR))
        elif p.ending == "reverb":
            src = out[:, max(end - bars_before(end), 0):end]
            wet = fx.reverb(src, 0.8, tail_s=4.0)
            o = end - src.shape[1]
            m = min(wet.shape[1], out.shape[1] - o)
            out[:, o:o + m] += wet[:, :m] * 1.6
            stop = min(end + int(4.0 * SR), out.shape[1])
        elif p.ending == "stop":
            dur = min(int(2 * beat * SR), out.shape[1] - end)
            used = fx.stop_consumed(dur)
            s0 = max(end - used, 0)                     # frena justo al acabar
            y = fx.tape_stop(out[:, s0:s0 + used], dur)
            out[:, s0:] = 0
            out[:, s0:s0 + dur] = y
            stop = s0 + dur
        else:
            # la voz sigue 2 pulsos tras el último compás y se funde
            kk = min(2 * b, out.shape[1] - end)
            src_end = int(round(last.src_end * SR))
            out[:, end:end + kk] += _source(t, ("vocals",), p.clean_vocals, src_end, src_end + kk) \
                * np.float32(gains[OUTRO])
            stop = end + kk
        stop = min(max(stop, end), out.shape[1])
        if p.ending == "fade":
            fade = stop - end
        elif p.ending == "stop":
            fade = min(256, stop - end)
        else:
            fade = min(int(0.5 * SR), stop - end)
        if fade > 0:
            out[:, stop - fade:stop] *= np.linspace(1, 0, fade, dtype=np.float32) ** 2
        out = out[:, :stop]
    elif last.kind == LAST_HOOK or (p.kind == "short" and last.kind == FULL) or \
            (last.kind == FULL and p.kind in ("extended", "openshow")
             and last.b1 < len(a.bar_times) - 1):
        # versión corta sin final instrumental (o el extended cortado antes de su final):
        # el tema sigue 2 pulsos y se apaga
        kk = min(2 * b, out.shape[1] - end)
        src_end = int(round(last.src_end * SR))
        tail = _source(t, ("mix",), p.clean_vocals, src_end, src_end + kk)
        out[:, end:end + kk] += tail * np.linspace(1, 0, kk, dtype=np.float32) ** 2
        out = out[:, :end + kk]
    elif p.hype_intro and last.kind == FULL:
        # Hype Intro: su propio final, con lo que suena tras la última línea de compás
        # hasta que se apaga (sin eco ni fundido añadidos)
        src_end = int(round(last.src_end * SR))
        kk = int(np.clip(t.mix.shape[1] - src_end, 0, out.shape[1] - end))
        tail = _extract(t.mix, src_end, src_end + kk)
        hop = int(0.01 * SR)
        if kk >= hop:
            rms = np.sqrt((tail[:, :kk // hop * hop] ** 2).mean(0).reshape(-1, hop).mean(1))
            loud = np.flatnonzero(rms > 1e-3)
            kk = min(kk, (int(loud[-1]) + 6) * hop) if len(loud) else 0
        out[:, end:end + kk] += tail[:, :kk]
        out = out[:, :end + kk]
    elif last.kind == BEAT_OUTRO:
        # el ritmo sigue un pulso más y se apaga (no acaba en seco)
        kk = min(b, out.shape[1] - end)
        src_end = int(round(last.src_end * SR))
        tail = _source(t, INSTRUMENTAL, p.clean_vocals, src_end, src_end + kk)
        out[:, end:end + kk] += tail * np.linspace(1, 0, kk, dtype=np.float32) ** 2
        out = out[:, :end + kk]
    else:
        out = out[:, :end]

    # Tempo y tono de la versión: al final, sobre la versión entera (los cortes y los
    # efectos ya están a compás) y antes de normalizar y limitar.
    cues = make_cues(t, secs)
    rate, semis = tempo_rate(a, p), key_shift(p)
    warn = warn + tempo_warnings(a, p)
    if rate != 1.0 or semis:
        from . import stretch as ST
        if ST.available():
            out, secs, cues, obars, bar_len = retime(out, secs, cues, obars, bar_len, rate, semis)
        else:
            warn = warn + ["Falta python-stretch: no se cambia el tempo ni el tono"]

    fi = min(FADE_IN, out.shape[1])         # (corto: no se come el ataque del 1.er golpe)
    out[:, :fi] *= np.linspace(0, 1, fi, dtype=np.float32)
    fo = min(256, out.shape[1])
    out[:, -fo:] *= np.linspace(1, 0, fo, dtype=np.float32)    # y sin clic al acabar
    if master:
        out = master_audio(t, p, out, secs)

    # Inicio y Fin: lo último, sobre la versión acabada (trim_result)
    return trim_result(Result(out, secs, cues, bar_len, warn, [float(x) for x in obars], var),
                       p, master)


def keeps_level(p) -> bool:
    """¿La versión se queda al volumen del original? (extended, corta y open show)."""
    return getattr(p, "kind", "live") in KEEP_LEVEL_KINDS


def source_peak_db(t: Track) -> float:
    """Pico real del original (dBTP)."""
    if "tp" not in t._loud:
        from .audio import true_peak
        t._loud["tp"] = float(20 * np.log10(true_peak(t.mix) + 1e-12))
    return t._loud["tp"]


BODY_KINDS = (FULL, LAST_HOOK)
LEVEL_XF = 512           # muestras para pasar de lo limitado a lo intacto (~12 ms)


def master_audio(t: Track | None, p, out: np.ndarray, secs: list[Section]) -> np.ndarray:
    """Volumen final. Live (y mashup): a p.lufs si lo hay y limitador de pico real a
    −1 dBTP. Extended, corta y open show: al volumen del original, como los de las
    pools: el tema (las partes que suenan tal cual el original) no se toca, y lo nuevo
    (intro, final, efectos) pasa por el limitador con techo en el pico real del original
    (entre −1 y 0 dBTP). Así suena igual de fuerte que el original al pincharlo después."""
    if not keeps_level(p) or t is None:
        return _master(out, p.lufs)          # (con la subida que falta a −8: audio.master)
    ceil = float(np.clip(source_peak_db(t), -1.0, 0.0))
    lim = true_peak_limit(out, ceil)
    if lim is out:
        return out
    if tempo_rate(t.analysis, p) != 1.0 or key_shift(p):
        # con otro tempo o tono el tema ya no es el original: el estiramiento mueve los
        # picos (+2–7 dB) y sin limitar se recortaba al exportar (distorsión). Se limita
        # entero y se sube lo que baja el limitador, para que siga igual de fuerte.
        cur = lufs(out)
        return _master(out, cur, ceil, makeup=True) if np.isfinite(cur) else lim
    n = out.shape[1]
    keep = np.zeros(n, np.float32)              # 1 = como el original (sin limitar)
    for s in secs:
        if s.kind not in BODY_KINDS:
            continue
        a0 = int(round(s.out_start * SR)) + LEVEL_XF
        a1 = int(round((s.out_start + s.length) * SR)) - LEVEL_XF
        if a1 > a0:
            keep[max(a0, 0):min(a1, n)] = 1.0
    if not keep.any():
        return lim
    from scipy.ndimage import uniform_filter1d
    keep = np.clip(uniform_filter1d(keep, LEVEL_XF), 0, 1).astype(np.float32)
    res = (lim * (1 - keep) + out * keep).astype(np.float32)
    # lo que se añade encima del tema (la continuación de la parte anterior en el hueco
    # con que empieza, p. ej. el drop del open show en un compás que empieza antes del
    # archivo) no puede pasar del pico del original: el original queda intacto
    return true_peak_limit(res, max(source_peak_db(t), ceil))


def make_cues(t: Track, secs: list[Section]) -> list[tuple[str, str, float]]:
    cues: list[tuple[str, str, float]] = []
    seen = set()
    for s in secs:
        if s.kind in seen:
            continue
        seen.add(s.kind)
        name = {INTRO: "Intro", ACAPELLA: "Voz", FULL: "Entra el tema",
                OUTRO: "Final a capela", BEAT_INTRO: "Intro", OPEN_INTRO: "Intro",
                BEAT_OUTRO: "Final instrumental", LAST_HOOK: "Último estribillo"}.get(s.kind)
        if s.kind == FULL and any(x.kind == OPEN_INTRO for x in secs):
            name = "Drop"
        if name:
            cues.append((s.kind, name, s.out_start))
    extra = []
    a = t.analysis
    for full in (s for s in secs if s.kind in (FULL, LAST_HOOK)):
        for h in a.hook_bars():
            hs = a.bar_times[h]
            if full.src_start + 4 < hs < full.src_end - 4:
                extra.append(("full", "Estribillo", full.out_start + hs - full.src_start))
    # los cues de las partes van siempre; los estribillos, en los huecos que queden
    cues += extra[:max(0, 8 - len(cues))]
    cues.sort(key=lambda c: c[2])
    return cues


def params_to_dict(p: LiveParams) -> dict:
    return asdict(p)
