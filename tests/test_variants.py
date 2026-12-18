"""Variantes de los estilos (sin tarjeta propia) y los ajustes nuevos del live en Ajustes:
el Clásico corto / normal / largo (cuánto tema queda, como los Complet y los «Intro +
Acapella Out» del USB del DJ), la Hype Intro de 4 compases y la que acaba a capela; el
nombre y la lista al exportar; Ajustes ↔ ajustes de la versión; la tecla D; «Aplicar a
todas» y la sesión (también las de antes)."""

import json
import os
import sys
from dataclasses import asdict, replace
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

from viplive import arrange as R  # noqa: E402
from viplive import export as X  # noqa: E402
from viplive import rekordbox  # noqa: E402
from viplive import watch  # noqa: E402

from test_core import make_track, synth_song, synth_structured  # noqa: E402


@pytest.fixture(scope="module")
def long_song():
    """96 compases, voz del 8 al 88 y batería desde el 12."""
    return make_track(synth_song(bars=96, vocal_bars=(8, 88), drums_from=12))


@pytest.fixture(scope="module")
def structured():
    return synth_structured()[0]


def cut_of(t, name):
    p = R.default_params(t, name)
    secs, warn = R.make_sections(t, p)
    full = [s for s in secs if s.kind == R.FULL]
    outro = [s for s in secs if s.kind == R.OUTRO]
    return p, full[-1].b1, outro, warn


# --------------------------------------------------------------------------- montaje

@pytest.mark.parametrize("which", ["long_song", "structured"])
def test_classic_lengths_are_ordered(which, request):
    """Corto < normal < largo, en frases (de 8 desde que entra la voz si se puede) y el
    final a capela sigue la letra tras el corte en las tres."""
    t = request.getfixturevalue(which)
    cuts = {}
    for name in R.VARIANTS[R.CLASICO]:
        p, cut, outro, warn = cut_of(t, name)
        assert not warn and p.body_cut and p.outro_source == "next"
        assert outro[0].b0 == cut and outro[-1].b1 - cut == p.outro_bars
        assert (cut - p.start_bar) % 4 == 0
        cuts[p.body_len] = cut - p.start_bar
    assert cuts["short"] < cuts["normal"] < cuts["long"]
    assert 24 <= cuts["short"] <= 32                 # como los Complet (≈ 28–32 de tema)
    assert 40 <= cuts["long"] <= 56                  # como los «Intro + Acapella Out»


def test_classic_normal_is_unchanged(long_song):
    """El Clásico de siempre corta donde cortaba (body_len «normal», lo de serie): la
    frase más cercana al 57 % entre 32 y 48 compases cantados."""
    p, cut, _, _ = cut_of(long_song, R.CLASICO)
    assert p.body_len == "normal"
    nb = len(long_song.analysis.bar_times) - 1
    cands = [p.start_bar + x for x in (32, 40, 48)]
    assert cut == min(cands, key=lambda c: (abs(c - 0.575 * nb), c))
    a = R.pool_body_end(long_song, p.start_bar, p.start_bar + p.acapella_bars, p.end_bar, 8)
    assert a == R.pool_body_end(long_song, p.start_bar, p.start_bar + p.acapella_bars,
                                p.end_bar, 8, "normal") == cut


def test_short_song_long_falls_back_to_normal():
    """Si la canción no da para más tema, el largo se queda como el normal (sin avisos)."""
    t = make_track(synth_song(bars=48, vocal_bars=(4, 44), drums_from=8))
    _, normal, _, _ = cut_of(t, R.CLASICO)
    _, long_, _, warn = cut_of(t, R.CLASICO_LONG)
    _, short, _, _ = cut_of(t, R.CLASICO_SHORT)
    assert long_ == normal and short < normal and not warn


def test_variants_change_only_their_keys():
    """Cada variante es su estilo con uno o dos ajustes distintos; no hay tarjetas nuevas."""
    full = lambda n: {**asdict(R.LiveParams()), **R.PRESETS[n]}
    diff = lambda a, b: {k for k in full(a) if full(a)[k] != full(b)[k]}
    assert diff(R.CLASICO_SHORT, R.CLASICO) == diff(R.CLASICO_LONG, R.CLASICO) == {"body_len"}
    assert diff(R.HYPE_4, R.HYPE_INTRO) == {"intro_bars"}
    assert diff(R.HYPE_ACAP, R.HYPE_INTRO) == {"outro_bars", "ending", "beat_stop"}
    for base, vs in R.VARIANTS.items():
        assert base in vs and all(R.base_preset(v) == base for v in vs)
    assert R.base_preset("Extended") == "Extended" and R.base_preset(None) is None


def test_hype_variants_structure(structured):
    t = structured
    p4 = R.default_params(t, R.HYPE_4)
    secs, _ = R.make_sections(t, p4)
    assert sum(s.b1 - s.b0 for s in secs if s.kind == R.BEAT_INTRO) == 4
    assert secs[-1].kind == R.FULL                   # su propio final
    pa = R.default_params(t, R.HYPE_ACAP)
    secs, warn = R.make_sections(t, pa)
    assert not warn and [s.kind for s in secs][-2:] == [R.FULL, R.OUTRO]
    assert secs[-1].b1 - secs[-1].b0 == 8 and secs[-1].b1 == pa.end_bar
    r = R.render(t, replace(pa, lufs=None))
    assert r.audio.shape[1] > 0 and np.isfinite(r.audio).all()


# --------------------------------------------------------------------------- nombres

@pytest.mark.parametrize("name,suffix,lst", [
    ("Hype (con efectos)", " (Live Mashup)", "LIVE"),          # es un live mashup
    (R.CLASICO, " (Live Mashup)", "LIVE"),
    (R.CLASICO_SHORT, " (Live Mashup)", "LIVE"),               # Complet: «Live Mashup»
    (R.CLASICO_LONG, " (Live Mashup)", "LIVE"),                # mismas partes, más tema
    (R.HYPE_INTRO, " (Hype Intro)", "HYPE INTRO"),
    (R.HYPE_4, " (Hype Intro)", "HYPE INTRO"),
    (R.HYPE_ACAP, " (Hype Intro + Acapella Out)", "HYPE INTRO"),
    ("Extended", " (Extended)", "EXTENDED"),
    ("Short Edit", " (Short Edit)", "CORTA"),
    ("Short Edit con salto", " (Short Edit)", "CORTA"),
])
def test_names_and_lists_per_variant(structured, name, suffix, lst):
    p = R.default_params(structured, name)
    assert X.suffix_for(p) == suffix == X.preset_suffix(name)
    assert X.list_for(p) == lst
    title = "Tema" + suffix
    assert rekordbox.list_for(title) == lst                    # XML antiguos, por el nombre
    assert watch.is_export_name(f"/x/{title} [96].mp3")         # no se vuelve a procesar


def test_hype_with_dragged_outro_is_named_acapella_out(structured):
    """La Hype Intro a la que se le pone final a capela en Ajustes también lo dice."""
    p = R.default_params(structured, R.HYPE_INTRO)
    assert X.suffix_for(replace(p, outro_bars=4)) == " (Hype Intro + Acapella Out)"


# --------------------------------------------------------------------------- controlador

pytest.importorskip("PySide6")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from test_trim_ui import FakeAnalyzer, ctl, song  # noqa: E402,F401


def open_as(c, name):
    c.setPreset(name)
    return c.items[0]


def test_presets_cards_and_keys_skip_variants(ctl):  # noqa: F811
    """Las tarjetas y las teclas 1–6 son los estilos; las variantes van en su selector."""
    names = [p["name"] for p in ctl.presets]
    assert not set(names) & {R.CLASICO_SHORT, R.CLASICO_LONG, R.HYPE_4, R.HYPE_ACAP,
                             R.HYPE_EXT}
    live = [p["name"] for p in ctl.presets if p["kind"] == "live"]
    assert len(live) == 6
    ctl.presetAt(1)
    assert ctl.items[0].preset == R.CLASICO
    v = ctl.variants
    assert [x["label"] for x in v[R.CLASICO]] == ["Corto", "Normal", "Largo"]
    assert [x["label"] for x in v[R.HYPE_INTRO]] == ["Normal", "Intro de 4", "Final a capela",
                                                   "Extendida"]


def test_pick_variant_untouched_is_like_a_style(ctl):  # noqa: F811
    it = open_as(ctl, R.CLASICO)
    assert ctl.cur["base"] == R.CLASICO and ctl.cur["variant"] == 1
    ctl.pickVariant(0)
    assert it.preset == R.CLASICO_SHORT and not it.custom and it.params.body_len == "short"
    assert ctl.cur["base"] == R.CLASICO and ctl.cur["variant"] == 0
    assert ctl.default_preset == ctl.last_live == R.CLASICO_SHORT   # la carpeta vigilada
    assert ctl.watch["style"] == "Clásico corto"
    ctl.undo()
    assert it.preset == R.CLASICO and it.params.body_len == "normal"


def test_pick_variant_keeps_tweaks(ctl):  # noqa: F811
    """Con los ajustes personalizados, cambiar de variante solo cambia lo suyo."""
    it = open_as(ctl, R.CLASICO)
    ctl.setParam("intro_bars", 12)
    ctl.setParam("body_end", 40)                     # un corte arrastrado
    ctl.pickVariant(2)
    assert it.preset == R.CLASICO_LONG and it.custom
    assert it.params.intro_bars == 12 and it.params.body_len == "long"
    assert it.params.body_end is None                # el corte se vuelve a buscar
    # Hype Intro personalizada: intro de 4 y luego final a capela
    open_as(ctl, R.HYPE_INTRO)
    ctl.setParam("build", "riser")
    ctl.pickVariant(1)
    assert it.params.intro_bars == 4 and it.params.build == "riser"
    ctl.pickVariant(2)
    p = it.params
    assert (p.intro_bars, p.outro_bars, p.ending, p.beat_stop) == (8, 8, "echo", True)
    assert ctl.cur["variant"] == 2


def test_body_len_setting(ctl):  # noqa: F811
    """«Cortar el tema»: No / Corto / Normal / Largo, y el final ya no puede seguir la letra
    tras un corte que no hay."""
    it = open_as(ctl, R.CLASICO)
    ctl.setBodyLen("")
    assert not it.params.body_cut and it.params.outro_source == "last" and it.custom
    assert ctl.cur["variant"] == -1 and ctl.params["body_cut"] is False
    ctl.setBodyLen("normal")                          # misma variante: vuelve a cortar
    assert it.params.body_cut and it.params.body_end is None
    ctl.setParam("body_end", 33)
    ctl.setBodyLen("normal")                          # otra vez: lo busca solo
    assert it.params.body_end is None
    ctl.setBodyLen("short")
    assert it.preset == R.CLASICO_SHORT and it.params.body_cut and it.params.body_len == "short"
    # en otro live (Hype con efectos) es un ajuste más
    it = open_as(ctl, "Hype (con efectos)")
    ctl.setBodyLen("long")
    assert it.preset == "Hype (con efectos)" and it.params.body_cut \
        and it.params.body_len == "long" and it.custom


@pytest.mark.parametrize("key,ui,value", [
    ("intro_bass", True, True), ("beat_stop", 1, True), ("body_cut", 0, False),
    ("drums_out", 2.0, 2), ("outro_source", "hook", "hook"), ("body_end", None, None),
    ("start_bar", 5, 4),
])
def test_settings_map_to_params(ctl, key, ui, value):  # noqa: F811
    it = open_as(ctl, R.CLASICO)
    ctl.setParam(key, ui)
    got = getattr(it.params, key)
    assert got == value and type(got) is type(value)
    shown = ctl.params[key]
    assert shown == (value + 1 if key == "start_bar" else value)


def test_set_params_is_one_undo_step(ctl):  # noqa: F811
    """El «Final: A capela» de la Hype Intro cambia tres ajustes con un solo ⌘Z."""
    it = open_as(ctl, R.HYPE_INTRO)
    before = it.params
    ctl.setParams({"outro_bars": 8, "ending": "echo", "beat_stop": True})
    assert (it.params.outro_bars, it.params.ending, it.params.beat_stop) == (8, "echo", True)
    assert ctl.cur["variant"] == 2                    # el selector de arriba, a la par
    ctl.undo()
    assert it.params == before


def test_drag_keeps_variant_selector_in_sync(ctl):  # noqa: F811
    """Arrastrar la intro de la Hype Intro a 4 compases marca «Intro de 4»."""
    it = open_as(ctl, R.HYPE_INTRO)
    ctl._apply_params({"intro_bars": 4})
    assert ctl.cur["variant"] == 1
    ctl._apply_params({"intro_bars": 12})
    assert ctl.cur["variant"] == -1
    assert it.custom


def test_cycle_variant_key(ctl):  # noqa: F811
    it = open_as(ctl, R.CLASICO)
    seen = []
    for _ in range(3):
        ctl.cycleVariant()
        seen.append(it.preset)
    assert seen == [R.CLASICO_LONG, R.CLASICO_SHORT, R.CLASICO]
    open_as(ctl, "Short Edit")
    ctl.cycleVariant()
    assert it.preset == "Short Edit con salto"
    toasts = []
    ctl.toast.connect(toasts.append)
    open_as(ctl, "Extended")
    ctl.cycleVariant()
    assert it.preset == "Extended" and toasts == ["Este estilo no tiene variantes"]


def test_apply_to_all_copies_the_new_flags(ctl):  # noqa: F811
    cur = open_as(ctl, R.CLASICO_LONG)
    b = ctl.items[1]
    b.params = R.default_params(ctl.track, R.CLASICO)
    ctl.setParams({"beat_stop": False, "intro_bass": False, "outro_source": "hook",
                   "body_end": 41, "drums_out": 1})
    ctl.applyToAll()
    assert b.preset == R.CLASICO_LONG and b.custom
    p = b.params
    assert (p.body_cut, p.body_len, p.beat_stop, p.intro_bass, p.outro_source, p.drums_out,
            p.pool_levels) == (True, "long", False, False, "hook", 1, True)
    assert p.body_end is None                         # el corte es de cada canción
    # sin tocar nada: pasa la variante (y cada una la monta con lo suyo)
    open_as(ctl, R.HYPE_ACAP)
    ctl.applyToAll()
    assert b.preset == R.HYPE_ACAP and not b.custom and b.params is None
    assert cur.preset == R.HYPE_ACAP


def test_session_keeps_variants_and_new_flags(ctl, tmp_path):  # noqa: F811
    from viplive import controller as C
    a = open_as(ctl, R.CLASICO_SHORT)
    ctl.setParams({"beat_stop": False, "intro_bass": False, "body_end": 30})
    ctl.items[1].preset = R.HYPE_4
    ctl.save_session()
    c2 = C.Controller()
    try:
        c2.restore_session()
        a2 = next(it for it in c2.items if it.path == a.path)
        b2 = next(it for it in c2.items if it.path == ctl.items[1].path)
        assert a2.preset == R.CLASICO_SHORT and a2.custom and b2.preset == R.HYPE_4
        from viplive.workers import params_from
        p = params_from(a2.saved)
        assert (p.body_len, p.beat_stop, p.intro_bass, p.body_end) == ("short", False, False, 30)
    finally:
        c2.level_timer.stop()


def test_old_session_still_loads(ctl, tmp_path):  # noqa: F811
    """Una sesión de antes (sin body_len ni las banderas nuevas) se abre con lo de serie."""
    from viplive import controller as C
    from viplive.workers import params_from
    old = {k: v for k, v in asdict(R.LiveParams(intro_bars=12)).items()
           if k not in ("body_len", "body_cut", "beat_stop", "intro_bass", "pool_levels",
                        "hype_intro", "body_end")}
    old["algo_que_ya_no_existe"] = 1
    data = {"version": 1, "selected": 0, "items": [
        {"path": ctl.items[0].path, "preset": R.CLASICO, "custom": True, "params": old},
        {"path": ctl.items[1].path, "preset": "Un estilo que ya no existe", "custom": False}]}
    C.SESSION.write_text(json.dumps(data))
    c2 = C.Controller()
    try:
        c2.restore_session()
        it = next(x for x in c2.items if x.path == ctl.items[0].path)
        p = params_from(it.saved)
        assert p.intro_bars == 12 and p.body_len == "normal" and not p.body_cut
    finally:
        c2.level_timer.stop()


# --------------------------------------------------------------------------- QML

def test_sheet_and_selector_per_style(ctl, tmp_path):  # noqa: F811
    """La ventana con cada estilo: sin avisos de QML, el selector de variantes solo en el
    Clásico y la Hype Intro, y en Ajustes solo las filas que valen para ese estilo."""
    from PySide6.QtTest import QTest
    from test_ui_qml import find, load_main
    eng, win, warns = load_main(ctl)
    ctl.curChanged.emit()
    sheet = find(win, "sheet")
    sheet.setProperty("open", True)
    QTest.qWait(300)
    var, body, hype_end = find(win, "variant"), find(win, "bodyLen"), find(win, "hypeEnd")

    def shown(item):
        # visible de verdad: él y su fila (la tarjeta de Ajustes se ve)
        x = item
        while x is not None:
            if not x.property("visible"):
                return False
            x = x.parentItem()
        return True
    expect = {R.CLASICO: (True, True, False, 1), R.CLASICO_SHORT: (True, True, False, 0),
              R.HYPE_INTRO: (True, False, True, 0), R.HYPE_ACAP: (True, False, True, 2),
              "Hype (con efectos)": (False, True, False, None),
              "Extended": (False, False, False, None)}
    for name, (v, bl, he, idx) in expect.items():
        ctl.setPreset(name)
        QTest.qWait(80)
        assert (shown(var), shown(body), shown(hype_end)) == (v, bl, he), name
        if idx is not None:
            assert var.property("currentIndex") == idx, name
    ctl.setPreset(R.HYPE_INTRO)
    QTest.qWait(50)
    assert hype_end.property("currentIndex") == 0
    ctl.setParams({"outro_bars": 8})
    QTest.qWait(50)
    assert hype_end.property("currentIndex") == 1 and var.property("currentIndex") == 2
    assert not warns, warns
    win.close()
