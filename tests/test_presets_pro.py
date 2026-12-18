"""Las recetas medidas en los live y las Hype Intro de las DJ pools (34 lives y 30 hypes
del USB del DJ): el Clásico nuevo (intro 4 + 4 con batería y bajo, a capela de 0/4/8,
tema recortado, «stop en el 1» y final a capela con lo que sigue) y el estilo Hype Intro
(ritmo del estribillo, la canción desde su principio y su propio final). También los
bordes que se arrastran, el nombre y la lista al exportar, el tempo de las etiquetas
contadas a doble tempo y el volumen de serie."""

import sys
from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from viplive import analysis as A  # noqa: E402
from viplive import arrange as R  # noqa: E402
from viplive import export as X  # noqa: E402
from viplive import lanes as LN  # noqa: E402
from viplive import partdrag as PD  # noqa: E402
from viplive import rekordbox  # noqa: E402
from viplive.audio import SR, lufs  # noqa: E402

from test_core import _plain_analysis, make_track, synth_song, synth_structured  # noqa: E402
from test_drag_parts import deltas, layout, predict, version  # noqa: E402

CLASICO = "Live Mashup (como tus ejemplos)"
HYPE = "Hype Intro"


@pytest.fixture(scope="module")
def long_song():
    """96 compases, voz del 8 al 88 y batería desde el 12 (4 compases después)."""
    return make_track(synth_song(bars=96, vocal_bars=(8, 88), drums_from=12))


@pytest.fixture(scope="module")
def sings_on_beat():
    """La voz entra ya con su ritmo (batería desde el principio)."""
    return make_track(synth_song(bars=96, vocal_bars=(8, 88), drums_from=0))


@pytest.fixture(scope="module")
def structured():
    return synth_structured()[0]


def kinds(secs):
    return [(s.kind, s.b1 - s.b0) for s in secs]


def bars_db(r, k0, k1, x=None):
    """Nivel (LUFS) de los compases k0..k1 de la versión."""
    bt = r.bar_times
    x = r.audio if x is None else x
    return lufs(x[:, int(bt[k0] * SR):int(bt[k1] * SR)])


# --------------------------------------------------------------------------- Clásico

def test_classic_structure(long_song):
    """8 de intro (melodía; batería y bajo en la 2.ª mitad), 4 a capela (la batería entra
    4 compases después de la voz), el tema cortado en una frase de 8 entre 32 y 48
    compases cantados (la más cercana al 57 %) y 8 compases a capela con lo que sigue."""
    t = long_song
    p = R.default_params(t, CLASICO)
    assert (p.intro_bars, p.acapella_bars, p.outro_bars, p.outro_source) == (8, 4, 8, "next")
    assert p.body_cut and p.beat_stop and p.intro_bass and p.pool_levels and p.build == "none"
    secs, warn = R.make_sections(t, p)
    assert not warn
    assert [k for k, _ in kinds(secs)] == [R.INTRO, R.ACAPELLA, R.ACAPELLA, R.FULL, R.OUTRO]
    sb = p.start_bar
    full = next(s for s in secs if s.kind == R.FULL)
    outro = next(s for s in secs if s.kind == R.OUTRO)
    nb = len(t.analysis.bar_times) - 1
    assert full.b0 == sb + 4
    assert full.b1 - sb in (32, 40, 48)
    assert abs(full.b1 - 0.575 * nb) <= 4                # la frase más cercana al 57 %
    assert (outro.b0, outro.b1) == (full.b1, full.b1 + 8)   # la letra sigue tras el corte
    assert outro.stems == ("vocals",)
    assert all(s.kind != R.BEAT_OUTRO for s in secs)     # sin el final instrumental


@pytest.mark.parametrize("drums_from,start", [(12, 0), (9, 0), (14, 2), (24, 12)])
def test_classic_acapella_default_4(drums_from, start):
    """A capela de 4 compases (la mediana de los pro): si la batería entra más tarde, la
    voz entra 4 compases antes de ella y lo cantado antes se salta (8 o 0, arrastrando
    el borde de la voz)."""
    t = make_track(synth_song(bars=96, vocal_bars=(8, 88), drums_from=drums_from))
    a = t.analysis
    p = R.default_params(t, CLASICO)
    assert p.acapella_bars == 4 and p.start_bar == a.first_vocal_bar + start
    on = a.bar_at(0.3 + drums_from * 4 * a.grid.beat)
    full = next(s for s in R.make_sections(t, p)[0] if s.kind == R.FULL)
    assert full.b0 == max(on, a.first_vocal_bar + 4)


def test_classic_sings_on_its_beat(sings_on_beat):
    """Si la canción ya canta con su ritmo, sin a capela: la voz entra con el tema."""
    p = R.default_params(sings_on_beat, CLASICO)
    assert p.acapella_bars == 0
    secs, _ = R.make_sections(sings_on_beat, p)
    assert [k for k, _ in kinds(secs)] == [R.INTRO, R.FULL, R.OUTRO]


def test_classic_short_song_keeps_last_bars(structured):
    """En una canción corta el corte cae donde quepa el final a capela con voz."""
    p = R.default_params(structured, CLASICO)
    secs, _ = R.make_sections(structured, p)
    full = next(s for s in secs if s.kind == R.FULL)
    outro = next(s for s in secs if s.kind == R.OUTRO)
    assert outro.b0 == full.b1 and outro.b1 <= p.end_bar
    assert np.mean(structured.analysis.vocal_frac[outro.b0:outro.b1]) > 0.4


def test_classic_outro_sources(long_song):
    """«hook»: el primer estribillo; «last»: los últimos compases cantados."""
    t = long_song
    a = t.analysis
    a.hooks = [a.bar_times[h] + 0.01 for h in (17, 41, 65)]
    try:
        p = R.default_params(t, CLASICO)
        cut = next(s for s in R.make_sections(t, p)[0] if s.kind == R.FULL).b1
        hook = R.make_sections(t, replace(p, outro_source="hook"))[0]
        assert [s for s in hook if s.kind == R.OUTRO][0].b0 == 17
        assert next(s for s in hook if s.kind == R.FULL).b1 == cut
        last = R.make_sections(t, replace(p, outro_source="last"))[0]
        o = [s for s in last if s.kind == R.OUTRO][0]
        assert (o.b0, o.b1) == (p.end_bar - 8, p.end_bar)
    finally:
        a.hooks = []


def test_classic_body_end_by_hand(long_song):
    p = R.default_params(long_song, CLASICO)
    secs, _ = R.make_sections(long_song, replace(p, body_end=50))
    full = next(s for s in secs if s.kind == R.FULL)
    outro = next(s for s in secs if s.kind == R.OUTRO)
    assert full.b1 == 50 and (outro.b0, outro.b1) == (50, 58)
    # sin final a capela, el tema llega a su final (sin cortar)
    secs, _ = R.make_sections(long_song, replace(p, outro_bars=0))
    assert secs[-1].kind == R.FULL and secs[-1].b1 == len(long_song.analysis.bar_times) - 1


def test_classic_levels_and_intro_bass(long_song):
    """Niveles de la receta (en LUFS de cada parte, antes del limitador): la melodía sola
    de la intro, la 2.ª mitad con batería y bajo y el final a capela, respecto al tema
    (también se bajan si son más fuertes)."""
    t = long_song
    p = replace(R.default_params(t, CLASICO), lufs=None)
    r = R.render(t, p, master=False)
    ref = bars_db(r, 16, 40)                                  # dentro del tema
    assert abs(bars_db(r, 0, 4) - (ref + R.POOL_INTRO_MELODY_REL)) < 1.5
    assert abs(bars_db(r, 4, 8) - (ref + R.POOL_INTRO_DRUMS_REL)) < 1.5
    assert R.POOL_INTRO_MELODY_REL < R.POOL_INTRO_DRUMS_REL < 0
    o = next(s for s in r.sections if s.kind == R.OUTRO)
    k = int(np.argmin(np.abs(np.asarray(r.bar_times) - o.out_start)))
    assert abs(bars_db(r, k + 1, k + 8) - (ref + R.POOL_OUTRO_REL)) < 1.5
    # el bajo de la intro: va con la batería, del mismo sitio, solo en la 2.ª mitad
    secs = R.make_sections(t, p)[0]
    diff = R.intro_drum_layer(t, secs, p) - R.intro_drum_layer(t, secs, replace(p, intro_bass=False))
    half = int(r.bar_times[4] * SR)
    assert np.abs(diff[:, :half - 1024]).max() == 0
    full = next(s for s in secs if s.kind == R.FULL)
    b0 = int(full.src_start * SR)
    bass = t.stems["bass"][:, b0:b0 + diff.shape[1] - half]
    assert np.sqrt(np.mean(diff[:, half:] ** 2)) > 0.5 * np.sqrt(np.mean(bass ** 2))


def test_beat_stop_profile(long_song):
    """El instrumental suena en el «1» del final a capela y se va con una cola de eco
    (−7, −11, −15… dB por pulso respecto al compás de antes); la voz sigue sola."""
    t = long_song
    p = replace(R.default_params(t, CLASICO), lufs=None)
    r1 = R.render(t, p, master=False)
    r0 = R.render(t, replace(p, beat_stop=False), master=False)
    o = next(s for s in r1.sections if s.kind == R.OUTRO)
    d, b = int(o.out_start * SR), int(t.analysis.grid.beat * SR)
    db = lambda x: 20 * np.log10(np.sqrt(np.mean(x ** 2)) + 1e-9)   # noqa: E731
    ref = db(r1.audio[:, d - 4 * b:d])
    lay = r1.audio - r0.audio
    prof = [db(lay[:, d + k * b:d + (k + 1) * b]) - ref for k in range(8)]
    assert prof[0] > -6                                    # el golpe en el «1»
    assert -10 < prof[1] < -4                              # 1.ª repetición del eco
    assert all(prof[k + 1] < prof[k] for k in range(1, 7))  # y se apaga
    assert prof[4] < -16 and prof[7] < -26
    assert db(lay[:, d - 3 * b:d - b]) < ref - 40           # antes del corte, nada
    # en las pistas se ve
    lanes = LN.lanes_for(r1, p)
    notes = {bl["note"] for st in lanes["stems"] for bl in st["blocks"]}
    assert "El ritmo para en el «1» y deja eco" in notes and "Bajo de la intro" in notes


def test_classic_edges_move_the_cut(long_song):
    """Tema | Final mueve el corte (body_end) y el final a capela empieza ahí; el fin
    del Final alarga lo que se canta tras el corte; los demás bordes fijan el corte."""
    t = long_song
    p = R.default_params(t, CLASICO)
    r = version(t, p)
    es = {e.id: e for e in PD.edges(r, p, t.analysis)}
    full = next(s for s in r.sections if s.kind == R.FULL)
    assert set(es) == {"intro_end", "voz_start", "voz_end", "final_start", "final_end"}
    assert es["final_start"].apply(-4) == {"body_end": full.b1 - 4, "outro_bars": 12}
    assert es["final_end"].apply(2) == {"outro_bars": 10, "body_end": full.b1}
    assert es["intro_end"].apply(4) == {"intro_bars": 12, "body_end": full.b1}
    assert es["voz_end"].apply(4) == {"acapella_bars": 8, "body_end": full.b1}


@pytest.mark.parametrize("source", ["next", "last", "hook"])
def test_classic_edges_land_where_dropped(long_song, source):
    t = long_song
    a = t.analysis
    a.hooks = [a.bar_times[h] + 0.01 for h in (17, 41, 65)]
    try:
        p = replace(R.default_params(t, CLASICO), outro_source=source)
        r = version(t, p)
        lay = layout(r)
        for e in PD.edges(r, p, a):
            for d in deltas(e):
                got = layout(version(t, replace(p, **e.apply(d))))
                assert got == predict(lay, e, d), (source, e.id, d)
    finally:
        a.hooks = []


# --------------------------------------------------------------------------- Hype Intro

def test_hype_intro_structure(structured):
    """8 compases de batería y bajo del 1.er estribillo, la canción desde su principio
    hasta su final (sin a capela, sin redoble, sin eco) y su batería debajo del
    principio mientras la canción no tenga la suya."""
    t = structured
    p = R.default_params(t, HYPE)
    assert (p.acapella_bars, p.voice_alone, p.build, p.outro_bars) == (0, 0, "none", 0)
    secs, _ = R.make_sections(t, p)
    intro = [s for s in secs if s.kind == R.BEAT_INTRO]
    full = next(s for s in secs if s.kind == R.FULL)
    nb = len(t.analysis.bar_times) - 1
    assert sum(s.b1 - s.b0 for s in intro) == 8
    assert all(s.stems == ("drums", "bass") for s in intro)
    assert intro[0].b0 == t.analysis.bar_at(t.analysis.segments[2][1])   # el estribillo
    assert full.b0 <= 1 and full.b1 == nb and secs[-1] is full
    assert all(s.kind not in (R.ACAPELLA, R.OUTRO) for s in secs)
    # la batería del original empieza en el compás 4: la de la intro sigue debajo hasta ahí
    assert full.under == t.analysis.bar_at(0.3 + 4 * 4 * t.analysis.grid.beat) - full.b0


def test_hype_intro_no_double_drums(sings_on_beat):
    p = R.default_params(sings_on_beat, HYPE)
    full = next(s for s in R.make_sections(sings_on_beat, p)[0] if s.kind == R.FULL)
    assert full.under == 0


def test_hype_intro_levels_and_ending(long_song):
    """La intro casi al nivel del tema (tras el limitador, −1,8 dB como las pro); su
    batería debajo de la canción a −8 dB en el primer compás y −8 → −14 en el segundo,
    hasta que entra la del original; acaba con el final del original."""
    t = long_song
    p = replace(R.default_params(t, HYPE), lufs=None)
    r = R.render(t, p, master=False)
    full = next(s for s in r.sections if s.kind == R.FULL)
    k = int(np.argmin(np.abs(np.asarray(r.bar_times) - full.out_start)))
    assert k == 8
    ref = bars_db(r, 30, 60)
    assert abs(bars_db(r, 0, 8) - (ref + R.HYPE_INTRO_REL)) < 1.5    # (antes del limitador)
    r0 = R.render(t, replace(p, drums_out=0), master=False)
    under = r.audio - r0.audio
    # la batería de la intro (sin el bajo), con su ganancia
    s = next(s for s in r.sections if s.kind == R.BEAT_INTRO)
    g = R.section_gains(t, R.make_sections(t, p)[0], p)[R.BEAT_INTRO]
    drums = lufs(t.stems["drums"][:, int(s.src_start * SR):int(s.src_end * SR)] * g)
    assert drums - 9 < bars_db(r, 8, 9, under) < drums - 7
    assert bars_db(r, 9, 10, under) < bars_db(r, 8, 9, under) - 1.5
    # sigue hasta que entra la batería del original (compás 12 de la canción)
    assert full.under == 12 and bars_db(r, 8 + 12, 8 + 13, under) == -np.inf
    # el original dura más allá de su última línea de compás: suena hasta que se apaga
    end = r.bar_times[-1]
    assert r.audio.shape[1] / SR - end < 1.5
    assert np.abs(r.audio[:, -256:]).max() < 0.05
    notes = {bl["note"] for st in LN.lanes_for(r, p)["stems"] for bl in st["blocks"]}
    assert "La batería de la intro sigue debajo" in notes and "Redoble" not in notes


def test_hype_intro_edges(structured):
    t = structured
    p = R.default_params(t, HYPE)
    r = version(t, p)
    es = {e.id: e for e in PD.edges(r, p, t.analysis)}
    assert set(es) == {"intro_end"}
    assert es["intro_end"].mode == "ripple" and es["intro_end"].apply(-4) == {"intro_bars": 4}
    lay = layout(r)
    for e in es.values():
        for d in deltas(e):
            assert layout(version(t, replace(p, **e.apply(d)))) == predict(lay, e, d)
    # con final a capela (Hype Intro + a capela), también sus bordes
    q = replace(p, outro_bars=8)
    secs = R.make_sections(t, q)[0]
    assert secs[-1].kind == R.OUTRO and secs[-1].b1 == q.end_bar
    rq = version(t, q)
    eq = {e.id for e in PD.edges(rq, q, t.analysis)}
    assert eq == {"intro_end", "final_start", "final_end"}


def test_hype_intro_name_and_list(structured, tmp_path):
    p = R.default_params(structured, HYPE)
    assert X.suffix_for(p) == " (Hype Intro)" and X.list_for(p) == "HYPE INTRO"
    assert X.preset_suffix(HYPE) == " (Hype Intro)"
    assert X.preset_suffix(CLASICO) == X.preset_suffix("Hype (con efectos)") == " (Live Mashup)"
    assert X.preset_suffix("Short Edit") == " (Short Edit)"
    assert rekordbox.list_for("Tema (Hype Intro)") == "HYPE INTRO"
    assert "HYPE INTRO" in rekordbox.LISTS
    # la Camelot en el nombre como en los live, si viene del archivo
    structured.analysis.camelot, structured.analysis.key_from_tags = "8A", True
    try:
        o = X.ExportOptions(str(tmp_path))
        name = X.out_name(structured, o, X.suffix_for(p), p)
        assert name.endswith("(Hype Intro) [100] [8A].mp3")
    finally:
        structured.analysis.camelot, structured.analysis.key_from_tags = None, False
    from viplive import watch
    assert " (Hype Intro)" in watch._TAGS


# --------------------------------------------------------------------------- tempo y volumen

@pytest.mark.parametrize("measured,tag,expect,fix", [
    (88.0, 176, 88.0, 1.0),      # Rompe: la etiqueta a doble tempo no lo dobla
    (95.0, 190, 95.0, 1.0),      # Siente el Boom
    (75.0, 150, 150.0, 2.0),     # medido a medio tempo: sí se dobla
    (128.0, 128, 128.0, 1.0),    # techno / dembow rápido: tal cual
    (140.0, 70, 140.0, 1.0),     # trap etiquetado a medio tempo: sigue a 140
])
def test_file_bpm_out_of_range_is_not_applied(measured, tag, expect, fix):
    from viplive import filehints as FH
    a = _plain_analysis(measured)
    A.apply_file_hints(a, FH.gather(f"Tema [{tag}].mp3"))
    assert a.grid.bpm == expect and a.auto_grid.bpm == expect and a.bpm_fix == fix
    assert a.file_bpm == tag


def test_default_lufs_for_new_installs(tmp_path):
    pytest.importorskip("PySide6")
    from PySide6.QtCore import QSettings
    from viplive import controller as C
    vals = [v for v, _ in C.LUFS]

    def st(**kw):
        s = QSettings(str(tmp_path / f"{len(list(tmp_path.iterdir()))}.ini"), QSettings.IniFormat)
        for k, v in kw.items():
            s.setValue(k, v)
        return s
    assert vals[C.lufs_index(st())] == -8.0                  # instalación nueva
    assert vals[C.lufs_index(st(lufs_i=0))] is None          # eligió «Original»: se respeta
    assert vals[C.lufs_index(st(lufs_i=1))] == -9.0          # la lista antigua
    assert vals[C.lufs_index(st(lufs_i=3))] == -14.0
    assert vals[C.lufs_index(st(lufs_value="orig"))] is None
    assert vals[C.lufs_index(st(lufs_value="-11", lufs_i=1))] == -11.0


def test_master_reaches_the_lufs_target(long_song):
    """Con el limitador a −1 dBTP la versión llega al volumen elegido (antes se quedaba
    1–1,5 dB por debajo)."""
    from viplive.audio import master, true_peak, true_peak_limit
    t = long_song
    r = R.render(t, replace(R.default_params(t, CLASICO), lufs=None), master=False)
    x = r.audio * np.float32(3.0)
    y = master(x, -8.0)
    assert abs(lufs(y) + 8.0) < 0.35
    assert 20 * np.log10(true_peak(y)) <= -0.9
    assert np.array_equal(master(x, None), true_peak_limit(x, -1.0))   # «Original»: igual


def test_other_styles_keep_their_old_path(long_song):
    """Los demás estilos no usan nada de lo nuevo (sus versiones salen igual que antes,
    byte a byte: comprobado con las huellas de todos los estilos) y los volúmenes de
    antes (−9, −11, −14) se masterizan igual que siempre."""
    from viplive.audio import master, normalize_lufs, true_peak_limit
    new = dict(intro_bass=False, body_cut=False, beat_stop=False, pool_levels=False,
               hype_intro=False, body_len="normal")
    for name, pr in R.PRESETS.items():
        if R.base_preset(name) in (CLASICO, HYPE):     # (y sus variantes)
            continue
        p = R.default_params(long_song, name)
        assert {k: getattr(p, k) for k in new} == new and p.outro_source != "next", name
    x = R.render(long_song, replace(R.default_params(long_song, "Hype (con efectos)"),
                                    lufs=None), master=False).audio * np.float32(2.0)
    for v in (-9.0, -11.0, -14.0):
        assert np.array_equal(master(x, v), true_peak_limit(normalize_lufs(x, v), -1.0))
