"""Nombres de las canciones en los mashups y transiciones sin lo que añaden las pools al
título de la etiqueta; el volumen del a capela y el instrumental (uno solo para los
dos, como las pistas separadas); y el chip de la duración con el tipo de versión."""

import os
import sys
import xml.etree.ElementTree as ET
from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

from viplive import arrange as R  # noqa: E402
from viplive import export as X  # noqa: E402
from viplive.audio import lufs  # noqa: E402
from viplive.filehints import clean_name, song_part, strip_versions  # noqa: E402

from test_core import make_track, synth_song  # noqa: E402

CAROLINA_TAG = ("Rauw Aejandro Ft Dj Playero - DJ JUNIOR POICON - Reggaeton - Intro Outro - "
                "111 Bpmbpm")
CAROLINA_FILE = ("/m/08 - 111 Rauw Aejandro Ft Dj Playero - De Carolina - DJ JUNIOR POICON - "
                 "Reggaeton - Intro Outro.mp3")


# --------------------------------------------------------------------------- nombres

@pytest.mark.parametrize("title,path,artist,want", [
    # títulos de etiqueta con cosas de la pool (sacados del rekordbox del DJ)
    (CAROLINA_TAG, CAROLINA_FILE, "", "De Carolina"),
    (CAROLINA_TAG, CAROLINA_FILE, "Rauw Alejandro", "De Carolina"),
    ("24 - Lolo Og - Azote (Dj Santi Garcia Extended) [None] [100]", "/m/x.mp3", "Lolo Og",
     "Azote"),
    ("Omar Courtz - Comernos (F3Ly Extended) [90 Bpm]", "/m/x.mp3", "Omar Courtz", "Comernos"),
    ("Plan B - Si No Le Contesto (F3LY Hype Intro)", "/m/x.mp3", "Plan B", "Si No Le Contesto"),
    ("Choque (Dj Adrii Hype Intro 94 Bpm)", "/m/x.mp3", "Joey Montana", "Choque"),
    ("(9B) Malibu  - Rusowsky ( Dannysapy Live ) 130Bpm", "/m/x.mp3", "Rusowsky", "Malibu"),
    ("Tu Me Enamoraste Vs. Diablita (Borja Solla Hype Intro) (Extended Latino) 130 130",
     "/m/x.mp3", "Trap Capos", "Tu Me Enamoraste Vs. Diablita"),
    ("Hasta El Amanecer (Extended) (Extended Latino)", "/m/x.mp3", "Nicky Jam ",
     "Hasta El Amanecer"),
    ("Kali (Intro Dirty)", "/m/x.mp3", "Brytiago", "Kali"),
    ("Guddi Riddim (Short Edit)[Clean]", "/m/x.mp3", "", "Guddi Riddim"),
    ("La Jumpa (Sergio Villanueva Remix) (Dirty Extended)", "/m/x.mp3", "Arcangel",
     "La Jumpa (Sergio Villanueva Remix)"),
    ("Munekita (Dj Davis Acapella Hype Intro)", "/m/x.mp3", "El Alfa", "Munekita"),
    # títulos de verdad: no se tocan
    ("Travesuras (Remix)", "/m/x.mp3", "Nicky Jam", "Travesuras (Remix)"),
    ("Como Perro (Original Mix)", "/m/x.mp3", "Loopez", "Como Perro (Original Mix)"),
    ("Oye Mi Canto (with Tego Calderon, Nina Sky)", "/m/x.mp3", "N.O.R.E.",
     "Oye Mi Canto (with Tego Calderon, Nina Sky)"),
    ("Despacito - Remix", "/m/x.mp3", "Luis Fonsi", "Despacito - Remix"),
    ("Bad Bunny - VeLDAu", "/m/x.mp3", "", "Bad Bunny - VeLDAu"),     # sin artista: igual
    ("Bad Bunny - VeLDAu", "/m/x.mp3", "Bad Bunny", "VeLDAu"),
    ("Sacala (Version Corta)", "/m/x.mp3", "Hector El Father", "Sacala (Version Corta)"),
    ("Tanto la Queria", "/m/x.mp3", "Andy & Lucas", "Tanto la Queria"),
    ("Hello (Live)", "/m/x.mp3", "Adele", "Hello (Live)"),
    ("DJ Got Us Fallin' in Love", "/m/x.mp3", "Usher", "DJ Got Us Fallin' in Love"),
    # sin título: el del archivo sin «Artista - » (como antes)
    ("", "/m/Plan B - Mi Vecinita.mp3", "", "Mi Vecinita"),
    ("", "/m/Dlomalo - Uh Ma BB [96] [8A].mp3", "", "Uh Ma BB"),
])
def test_song_part(title, path, artist, want):
    assert song_part(title, path, artist) == want


def test_strip_versions_keeps_title_parts():
    assert strip_versions("A (Try It Mashup) (feat. B)") == "A (feat. B)"
    assert strip_versions("A (Remix) (Extended Latino)") == "A (Remix)"


def test_clean_name_drops_empty_bpm_range():
    assert clean_name("A X B (Extended Latino Mashup) (100bpm -130bpm)") == \
        "A X B (Extended Latino Mashup)"


def _track(title, path, artist="", seed=0):
    t = make_track(synth_song(bars=24, vocal_bars=(4, 20), drums_from=2))
    return replace(t, title=title, path=path, artist=artist)


def test_mashup_and_chain_titles_are_clean():
    """«A x B (Mashup)», «A x B x C» y la transición, sin la cadena de la pool."""
    ta = _track(CAROLINA_TAG, CAROLINA_FILE)
    tb = _track("En La Cama (Dj Junior Poicon Intro Outro) - 104bpm", "/m/En La Cama.mp3",
                "Nicky Jam")
    tc = _track("Plakito (Try It Hype Intro)", "/m/Plakito.mp3", "Yandel")
    assert X.mashup_title(ta, tb) == "De Carolina x En La Cama"
    assert X.chain_title([ta, tb, tc]) == "De Carolina x En La Cama x Plakito"
    o = X.ExportOptions(out_dir="/tmp/no", ext=".mp3")
    assert X.mashup_out_name(ta, tb, o, 104.0).startswith("De Carolina x En La Cama (Mashup")
    assert X.chain_out_name([ta, tb], o, 104.0, None, " (Transition 111-104)") \
        .startswith("De Carolina x En La Cama (Transition 111-104)")


# --------------------------------------------------------------------------- volumen de los extras

@pytest.fixture(scope="module")
def track():
    return make_track(synth_song(bars=48, vocal_bars=(8, 40), drums_from=4))


def _parts(t, p):
    voc = t.clean_vocals() if p.clean_vocals else t.stems["vocals"]
    return voc, t.stems["drums"] + t.stems["bass"] + t.stems["other"]


def _gain(x, ref):
    """Ganancia de x respecto a ref (donde suenan los dos, sin el limitador)."""
    m = np.abs(ref) > 1e-3
    return float(np.median(x[m] / ref[m]))


def test_live_extras_share_one_gain(track):
    """En un live: la misma ganancia para el a capela y el instrumental, la que lleva la
    canción entera a los LUFS de la versión; juntos suman la canción a ese volumen."""
    p = replace(R.default_params(track, R.CLASICO), lufs=-9.0)
    ex = X.extras_audio(track, p)
    voc, inst = _parts(track, p)
    ga, gi = _gain(ex["acapella"], voc), _gain(ex["instrumental"], inst)
    assert ga == pytest.approx(gi, rel=0.02)
    # (el limitador a −1 dBTP, común a los dos, puede bajarlo algo)
    assert -10.5 < lufs(ex["acapella"] + ex["instrumental"]) < -8.9
    # la ganancia es la de la canción entera (antes cada uno iba a −9 por su cuenta)
    want = 10 ** ((-9.0 - lufs(voc + inst)) / 20)
    assert gi == pytest.approx(want, rel=0.02)
    assert lufs(ex["acapella"]) < lufs(ex["acapella"] + ex["instrumental"]) - 1


@pytest.mark.parametrize("name", ["Extended", "Short Edit"])
def test_keep_level_extras_stay_at_original_level(track, name):
    p = replace(R.default_params(track, name), lufs=-9.0)     # el LUFS no cuenta
    ex = X.extras_audio(track, p)
    voc, inst = _parts(track, p)
    assert _gain(ex["acapella"], voc) == pytest.approx(1.0, abs=0.01)
    assert _gain(ex["instrumental"], inst) == pytest.approx(1.0, abs=0.01)


def test_live_original_level_extras(track):
    """Live con «Original» (sin LUFS): sin ganancia, solo el limitador a −1 dBTP."""
    p = replace(R.default_params(track, R.CLASICO), lufs=None)
    ex = X.extras_audio(track, p)
    voc, _ = _parts(track, p)
    assert _gain(ex["acapella"], voc) == pytest.approx(1.0, abs=0.01)


def test_extras_export_still_writes_both(track, tmp_path):
    p = replace(R.default_params(track, R.HYPE_INTRO), lufs=-9.0)
    t = replace(track, path=str(tmp_path / "Tema.wav"))
    X.export_extras(t, p, X.ExportOptions(out_dir=str(tmp_path), ext=".wav"))
    names = sorted(f.name for f in tmp_path.iterdir() if f.suffix == ".wav")
    assert any("(Acapella)" in n for n in names) and any("(Instrumental)" in n for n in names)
    root = ET.parse(tmp_path / X.XML_NAME).getroot()
    assert len(root.find("COLLECTION").findall("TRACK")) == 2


# --------------------------------------------------------------------------- chip de la duración

pytest.importorskip("PySide6")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from test_trim_ui import FakeAnalyzer, ctl, song  # noqa: E402,F401


@pytest.mark.parametrize("name,label", [
    (R.CLASICO, "Live"), ("Hype (con efectos)", "Live"), (R.HYPE_INTRO, "Hype Intro"),
    (R.HYPE_ACAP, "Hype Intro"), (R.HYPE_EXT, "Hype Intro"), ("Extended", "Extended"),
    ("Short Edit", "Corta"), ("Short Edit con salto", "Corta"),
])
def test_version_label(ctl, name, label):  # noqa: F811
    ctl.setPreset(name)
    assert ctl.cur["versionLabel"] == label
    ctl.items[1].params, ctl.items[1].preset = None, name     # sin abrir: por su estilo
    assert ctl.version_label(ctl.items[1]) == label


def test_version_label_mashup(ctl):  # noqa: F811
    from viplive import mashup as MX
    a, b = ctl.items[0], ctl.items[1]
    m = ctl._insert_mash(a, b, MX.MashParams(), 2)
    assert ctl.version_label(m) == "Mashup"
    tr = ctl._insert_mash(a, b, MX.MashParams(kind="transition"), 3)
    assert ctl.version_label(tr) == "Transición"


def test_duration_chip_text(ctl):  # noqa: F811
    """La ventana: el chip dice el tipo («Hype Intro: 3:32»)."""
    from PySide6.QtTest import QTest
    from test_ui_qml import find, load_main
    eng, win, warns = load_main(ctl)
    ctl.setPreset(R.HYPE_INTRO)
    ctl.curChanged.emit()
    QTest.qWait(100)
    chip = find(win, "durationChip")
    txt = chip.property("text")
    assert txt.startswith("Hype Intro: ") or txt == ctl.cur.get("duration", ""), txt
    assert not warns, warns
    win.close()
