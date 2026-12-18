"""Open Show: intro con la voz del estribillo sin bombo, subida, parón y drop al tema
entero hasta su final (lo medido en 18 open shows del USB del DJ). Audio sintético."""

import sys
import xml.etree.ElementTree as ET
from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from viplive import arrange as R  # noqa: E402
from viplive import audio as AU  # noqa: E402
from viplive import export as X  # noqa: E402
from viplive import fx  # noqa: E402
from viplive import lanes as LN  # noqa: E402
from viplive import partdrag as PD  # noqa: E402
from viplive import rekordbox  # noqa: E402

from test_core import _rms_db, synth_structured  # noqa: E402

SR = AU.SR


@pytest.fixture(scope="module")
def structured():
    return synth_structured()


@pytest.fixture(scope="module")
def rendered(structured):
    t, _ = structured
    p = R.default_params(t, "Open Show")
    return p, R.render(t, p, master=False)


def test_openshow_structure(structured):
    """16 compases del 1.er estribillo (voz y pads sin batería ni bajo la 1.ª mitad; la
    2.ª con bajo y charles, sin bombo) y el drop: el tema desde un compás fuerte (bombo y
    bajo a su nivel) hasta su final, sin final de DJ."""
    t, bt = structured
    a = t.analysis
    nb = len(a.bar_times) - 1
    p = R.default_params(t, "Open Show")
    assert (p.kind, p.intro_bars, p.outro_bars, p.build, p.gap) == ("openshow", 16, 0, "riser", True)
    secs, _ = R.make_sections(t, p)
    intro = [s for s in secs if s.kind == R.OPEN_INTRO]
    assert sum(s.b1 - s.b0 for s in intro) == 16
    c0 = a.bar_at(bt(16))                                  # el 1.er estribillo
    assert all(c0 <= s.b0 and s.b1 <= a.bar_at(bt(24)) for s in intro)
    first, second = intro[:len(intro) // 2], intro[len(intro) // 2:]
    assert sum(s.b1 - s.b0 for s in first) == 8
    assert all(s.stems == ("vocals", "other") and s.filt == "hp_soft" for s in first)
    assert all(set(s.stems) == {"vocals", "other", "bass", R.HATS} for s in second)
    assert all("drums" not in s.stems for s in intro)       # nunca el bombo
    body = [s for s in secs if s.kind != R.OPEN_INTRO]
    assert [(s.kind, s.b1) for s in body] == [(R.FULL, nb)]
    assert body[0].b0 == a.bar_at(bt(4))                   # la batería entra en el 4
    assert R.drop_bar(t, a.first_vocal_bar, c0) == body[0].b0


def test_openshow_sound(structured, rendered):
    """La intro sin bombo, unos 3 dB por debajo del tema; en el último pulso antes del
    drop, silencio (salvo la subida que acaba ahí); el drop entra con el bombo."""
    t, _ = structured
    p, r = rendered
    drop = next(s for s in r.sections if s.kind == R.FULL)
    d = int(round(drop.out_start * SR))
    bar = int(r.bar_len * SR)
    beat = bar // 4
    low = lambda x: _rms_db(fx.lowpass(x, 90))
    first_half = r.audio[:, :8 * bar]
    body = r.audio[:, d + bar:d + 9 * bar]
    assert low(first_half) < low(body) - 20                # ni bombo ni bajo
    rel = AU.lufs(r.audio[:, :d - 2 * bar]) - AU.lufs(body)
    assert -5.0 < rel < -1.5, rel
    gap = r.audio[:, d - beat + 512:d - int(0.012 * SR) - 512]
    before = r.audio[:, d - 2 * bar:d - bar]
    assert _rms_db(fx.lowpass(gap, 2000)) < _rms_db(fx.lowpass(before, 2000)) - 20
    assert low(r.audio[:, d:d + beat]) > low(r.audio[:, d - 2 * beat:d - beat]) + 3   # + bombo
    assert r.audio.shape[1] / SR > t.mix.shape[1] / SR - 60


def test_openshow_cues_export_and_lists(structured, rendered, tmp_path):
    """E = el principio (Intro), A = el drop; « (Open Show)» en el nombre y la lista
    OPEN SHOW en el XML de rekordbox."""
    t, _ = structured
    p, r = rendered
    names = [c[1] for c in r.cues]
    assert names[0] == "Intro" and "Drop" in names
    pads = rekordbox.assign_pads(r.cues, 0.0, t.analysis.grid.bpm)
    a = next(x for x in pads if x[0] == rekordbox.PAD_A)
    drop = next(s for s in r.sections if s.kind == R.FULL)
    assert a[2] == "Drop" and a[3] == pytest.approx(drop.out_start)
    out = X.export(t, p, X.ExportOptions(out_dir=str(tmp_path), ext=".wav"), result=r)
    assert "(Open Show)" in out.name
    root = ET.parse(tmp_path / X.XML_NAME).getroot()
    lists = [n.get("Name") for n in root.iter("NODE")]
    assert "OPEN SHOW" in lists
    assert rekordbox.list_for("Dile (Open Show)") == "OPEN SHOW"
    assert X.list_for(p) == "OPEN SHOW"


def test_openshow_lanes_and_edges(structured, rendered):
    """En las pistas la intro va en la fila de la intro y los charles en la batería
    (como capa: sin bombo); el borde derecho de la intro la alarga (ripple) y el del
    tema lo corta antes."""
    t, _ = structured
    p, r = rendered
    ln = LN.lanes_for(r, p)
    intro = next(x for x in ln["lanes"] if x["key"] == "intro")
    assert intro["clips"] and intro["clips"][0]["kind"] == R.OPEN_INTRO
    drums = next(x for x in ln["stems"] if x["key"] == "drums")
    assert any(b["fx"] and "Charles" in b["note"] for b in drums["blocks"])
    es = {e.id: e for e in PD.edges(r, p, t.analysis)}
    assert set(es) == {"intro_end", "tema_end"}
    assert es["intro_end"].mode == "ripple" and es["intro_end"].lo == 4 - 16
    assert es["intro_end"].apply(8) == {"intro_bars": 24}
    q = replace(p, **es["intro_end"].apply(8))
    secs, _ = R.make_sections(t, q)
    assert sum(s.b1 - s.b0 for s in secs if s.kind == R.OPEN_INTRO) == 24
    nb = len(t.analysis.bar_times) - 1
    assert es["tema_end"].apply(-8) == {"body_end": nb - 8}


def test_openshow_intro_bars_range(structured):
    """8, 24 y 32 compases (el rango de las referencias): la mitad sin bajo y la otra con."""
    t, _ = structured
    for m in (8, 24, 32):
        p = replace(R.default_params(t, "Open Show"), intro_bars=m)
        secs, _ = R.make_sections(t, p)
        intro = [s for s in secs if s.kind == R.OPEN_INTRO]
        assert sum(s.b1 - s.b0 for s in intro) == m
        assert sum(s.b1 - s.b0 for s in intro if "bass" not in s.stems) == m // 2
