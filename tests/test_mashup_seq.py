"""Mashup «Primero A, luego B» (structure="seq") y lo que cambió con el estudio de los
mashups del USB del DJ: estructura y compases, rampa de tempo (sin clics, compases en
orden y sin saltos de tempo mayores que un paso de la rampa), parón, compases sin graves
antes de B, sin transportar por defecto, cola de B acortada, nombre «(Mashup 97-126)»,
rejilla variable en el XML de rekordbox, pistas y bordes, y la prueba de mezcla con
tempos lejanos.

Cambios de valores por defecto (a propósito): MAX_SHIFT 3 → 0, a_bars automático 16–32
(antes 16–48), drop_bars 2 (antes no había), max_len 300 s (antes B hasta el final) y
MAX_STRETCH 0,12 → 0,08. Con structure="over", drop_bars=0, max_len=0 y el mismo shift,
«over» suena igual que antes (comprobado bit a bit al hacer el cambio)."""

import sys
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

pytest.importorskip("python_stretch")
from viplive import arrange as R  # noqa: E402
from viplive import lanes as LN  # noqa: E402
from viplive import mashup as MX  # noqa: E402
from viplive import mixpreview as MP  # noqa: E402
from viplive import partdrag as PD  # noqa: E402
from viplive import rekordbox as RB  # noqa: E402
from viplive.audio import SR  # noqa: E402

from test_mashup import bursts_at, synth_track  # noqa: E402

HOOKS_B = [16, 32, 48]


def base(bpm, bars=64, **kw):
    return synth_track(bpm, bars, (8, bars - 8), [h for h in HOOKS_B + [64, 80, 96, 112, 128]
                                                   if h < bars - 8],
                       "10A", offset=0.4, voice_hz=330, seed=1, title="Base", **kw)


@pytest.fixture(scope="module")
def voice():
    # A: 100 BPM, canta del compás 4 al 40 (5–41 del análisis), estribillos en 12 y 28
    return synth_track(100, 44, (4, 40), [12, 28], "8A", burst=True, title="Voz")


@pytest.fixture(scope="module")
def same(voice):
    """94 BPM (6 %): un tempo para las dos, con puente."""
    tb = base(94)
    return voice, tb, MX.render(voice, tb, MX.MashParams(structure="seq", clean_vocals=False),
                                master=False)


@pytest.fixture(scope="module")
def ramp(voice):
    """120 BPM (20 %): cada una a su tempo, con rampa."""
    tb = base(120)
    return voice, tb, MX.render(voice, tb, MX.MashParams(clean_vocals=False), master=False)


def band_db(x, t0, t1, lo=35.0, hi=70.0):
    """Nivel (dB) del bombo y el bajo de juguete (49–55 Hz) entre t0 y t1."""
    from scipy.signal import butter, sosfiltfilt
    seg = x.mean(0)[int(t0 * SR):int(t1 * SR)]
    y = sosfiltfilt(butter(4, [lo, hi], "bandpass", fs=SR, output="sos"), seg)
    return 20 * np.log10(np.sqrt(np.mean(y ** 2)) + 1e-9)


def clicks_near(r, times, win=0.05):
    from scipy.ndimage import uniform_filter1d
    m = r.audio.mean(0)
    d = np.abs(np.diff(m))
    loc = np.sqrt(uniform_filter1d(d ** 2, 441))
    bad = np.flatnonzero((d > 10 * loc) & (d > 0.03)) / SR
    return [b for b in bad for j in times if abs(b - j) < win]


# --------------------------------------------------------------------------- elección

def test_defaults_follow_the_references():
    p = MX.MashParams()
    assert p.structure == "auto" and p.bridge_bars == 8 and p.drop_bars == 2
    assert p.max_len == 300 and MX.MAX_STRETCH == 0.08 and MX.MAX_SHIFT == 0
    assert MX.A_BARS_MAX == 32


@pytest.mark.parametrize("bpm_b, structure, mode", [
    (94, "over", ""), (93, "over", ""),         # 6–7 %: voz de A sobre B
    (110, "seq", "ramp"), (120, "seq", "ramp"),  # 10–20 %: rampa
    (140, "seq", "break"),                       # 40 %: parón
    (200, "over", ""),                           # 100 = 200 / 2: el mismo tempo
])
def test_structure_auto(bpm_b, structure, mode):
    tp = MX.tempo_plan(100, bpm_b)
    p = MX.MashParams()
    assert MX.structure_for(p, tp) == structure
    if structure == "seq":
        assert MX.seq_mode(tp) == mode
    # elegida a mano, manda; con «solo la voz de A» no hay B: siempre «over»
    assert MX.structure_for(replace(p, structure="seq"), tp) == "seq"
    assert MX.structure_for(replace(p, structure="over"), tp) == "over"
    assert MX.structure_for(replace(p, structure="seq", ending="a"), tp) == "over"


def test_ramp_bars():
    assert MX.ramp_bars(97, 126) == 8           # 29 BPM: ~3 por compás, como mucho 8
    assert MX.ramp_bars(111, 104) == 3          # 7 BPM: al menos 3
    assert MX.ramp_bars(100, 115) == 5
    assert MX.ramp_bars(64, 120) == 3           # 128 → 120 (medio tiempo)


def test_a_bars_capped_at_32():
    """Voz de A sobre B: como mucho 32 compases (antes 48) aunque el 1.er estribillo
    acabe más tarde."""
    ta = synth_track(100, 80, (4, 76), [40], "8A", title="Voz")
    assert MX.auto_a_bars(ta, 5) == 32


# --------------------------------------------------------------------------- estructura

def test_seq_structure_same_tempo(same):
    ta, tb, r = same
    pl = r.plan
    assert pl.structure == "seq" and pl.mode == "same"
    kinds = [s.kind for s in r.sections]
    assert kinds[0] == MX.MASH_A and kinds[-1] == MX.MASH_B
    assert MX.MASH in kinds                                  # el puente
    a_bars = sum(s.b1 - s.b0 for s in r.sections if s.kind == MX.MASH_A)
    assert pl.a0 == max(pl.s_a - MX.INTRO_BARS, 0)
    assert a_bars == pl.s_a - pl.a0 + pl.a_bars             # intro de A + su voz tal cual
    assert pl.bridge == 8 == sum(s.b1 - s.b0 for s in r.sections if s.kind == MX.MASH)
    assert pl.take in tb.analysis.hook_bars()               # B entra en su estribillo
    # A tal cual (su mezcla) y en el puente solo la base de B; B entera al final
    assert all(s.stems == ("mix",) for s in r.sections if s.kind == MX.MASH_A)
    assert all("vocals" not in s.stems for s in r.sections if s.kind == MX.MASH)
    # un solo tempo: el de B (A se estira un 6 %, menos del 8 %)
    bt = np.array(r.bar_times)
    assert np.allclose(np.diff(bt), 240 / 94, atol=1e-6)
    assert r.bpm == pytest.approx(94) and not r.variable and r.bpm_from == 0
    names = [c[1] for c in r.cues]
    assert names[:2] == ["Intro", "Voz"] and "Puente" in names and "Entra Base" in names


def test_seq_a_bars_land_on_the_grid(same):
    """Cada compás de A (el pitido de su voz) cae en su línea de compás de la versión, en
    A tal cual y en el puente (la voz sigue sobre la base de B)."""
    ta, tb, r = same
    pl = r.plan
    bt = np.array(r.bar_times)
    want = list(bt[1:pl.a_bars + pl.s_a - pl.a0 + pl.bridge - 1])
    got = bursts_at(r.audio, want)
    err = np.abs(got - np.array(want)) * 1000
    assert err.max() < 5, f"error máximo {err.max():.1f} ms"


def test_seq_bridge_off_is_a_cut_on_the_phrase(voice):
    tb = base(94)
    r = MX.render(voice, tb, MX.MashParams(structure="seq", bridge_bars=0), master=False)
    kinds = [s.kind for s in r.sections]
    assert MX.MASH not in kinds and r.plan.bridge == 0
    # los 2 compases antes de B: A sin bombo ni bajo (su voz y su melodía)
    a = [s for s in r.sections if s.kind == MX.MASH_A]
    assert a[-1].stems == ("vocals", "other") and a[-1].b1 - a[-1].b0 == 2
    sb = next(s for s in r.sections if s.kind == MX.MASH_B)
    assert band_db(r.audio, a[-1].out_start + 0.2, sb.out_start - 0.05) < \
        band_db(r.audio, a[-1].out_start - 4, a[-1].out_start - 0.2) - 20
    assert not clicks_near(r, [s.out_start for s in r.sections[1:]])


def test_seq_tempo_of_a(voice):
    """Tempo de la voz: A tal cual y B se estira hasta el de A."""
    tb = base(94)
    r = MX.render(voice, tb, MX.MashParams(structure="seq", tempo="a"), master=False)
    assert r.bpm == pytest.approx(100, abs=0.01)
    bt = np.array(r.bar_times)
    assert np.allclose(np.diff(bt), 2.4, atol=2e-3)
    sb = next(s for s in r.sections if s.kind == MX.MASH_B)
    assert sb.rate == pytest.approx(100 / 94)
    end = sb.out_start + sb.length               # B acaba donde acaba su archivo
    assert end - r.bar_len - 0.1 <= r.audio.shape[1] / SR <= end + 0.01


# --------------------------------------------------------------------------- rampa y parón

def test_ramp_structure_and_grid(ramp):
    ta, tb, r = ramp
    pl = r.plan
    assert pl.structure == "seq" and pl.mode == "ramp" and pl.bridge == 0
    n = MX.ramp_bars(100, 120)
    assert pl.ramp == n == 7
    kinds = [s.kind for s in r.sections]
    assert kinds.count(MX.MASH_X) >= 2 and kinds[-1] == MX.MASH_B
    bt = np.array(r.bar_times)
    assert np.all(np.diff(bt) > 0)                          # en orden
    bpm = 240 / np.diff(bt)
    i0 = int(np.argmin(np.abs(bt - next(s.out_start for s in r.sections if s.kind == MX.MASH_X))))
    ib = int(np.argmin(np.abs(bt - next(s.out_start for s in r.sections if s.kind == MX.MASH_B))))
    assert ib - i0 == n
    assert np.allclose(bpm[:i0], 100, atol=0.01)            # A a su tempo
    assert np.allclose(bpm[ib:ib + 20], 120, atol=0.01)     # B al suyo
    step = (120 - 100) / n
    assert np.all(np.diff(bpm[i0 - 1:ib + 1]) >= -1e-6)     # sube sin volver atrás…
    assert np.diff(bpm[i0 - 1:ib + 1]).max() <= step + 0.01  # …un paso de la rampa cada vez
    assert r.variable and r.bpm == pytest.approx(120) and r.bpm_from == pytest.approx(100)
    assert any(c[1] == "Cambio de tempo" for c in r.cues)


def test_ramp_bars_land_and_no_clicks(ramp):
    """Los compases de A durante la rampa (cada uno a su velocidad) caen en su sitio y
    las juntas no hacen clic."""
    ta, tb, r = ramp
    pl = r.plan
    bt = np.array(r.bar_times)
    ib = int(np.argmin(np.abs(bt - next(s.out_start for s in r.sections if s.kind == MX.MASH_B))))
    want = list(bt[pl.s_a - pl.a0 + 1:ib])
    got = bursts_at(r.audio, want)
    err = np.abs(got - np.array(want)) * 1000
    assert err.max() < 5, f"error máximo {err.max():.1f} ms"
    assert not clicks_near(r, list(bt[1:ib + 2]))
    assert np.isfinite(r.audio).all()


def test_ramp_pulls_the_bass_down(ramp):
    """Durante la rampa los graves de A bajan ~12 dB; los 2 últimos compases, sin bombo
    ni bajo; y B entra con los suyos."""
    ta, tb, r = ramp
    xs = [s for s in r.sections if s.kind == MX.MASH_X]
    with_bass = [s for s in xs if s.stems == ("mix",)]
    no_bass = [s for s in xs if s.stems != ("mix",)]
    assert sum(s.b1 - s.b0 for s in no_bass) == 2 and r.plan.drop == 2
    t_x = xs[0].out_start
    ref = band_db(r.audio, t_x - 8, t_x - 0.2)
    during = band_db(r.audio, t_x + 1.0, with_bass[-1].out_start + with_bass[-1].length - 0.1)
    assert -15 < during - ref < -9
    sb = next(s for s in r.sections if s.kind == MX.MASH_B)
    assert band_db(r.audio, no_bass[0].out_start + 0.2, sb.out_start - 0.05) < ref - 25
    assert band_db(r.audio, sb.out_start + 0.1, sb.out_start + 4) > ref - 6


def test_break_when_very_far(voice):
    tb = base(140)
    r = MX.render(voice, tb, MX.MashParams(clean_vocals=False), master=False)
    pl = r.plan
    assert pl.mode == "break" and pl.brk == 2 and pl.ramp == 0
    x = [s for s in r.sections if s.kind == MX.MASH_X]
    assert len(x) == 1 and x[0].stems == ("vocals",) and x[0].b1 - x[0].b0 == 2
    bt = np.array(r.bar_times)
    bpm = 240 / np.diff(bt)
    ib = int(np.argmin(np.abs(bt - x[0].out_start - x[0].length)))
    assert np.allclose(bpm[:ib], 100, atol=0.01) and np.allclose(bpm[ib:ib + 10], 140, atol=0.01)
    ref = band_db(r.audio, x[0].out_start - 6, x[0].out_start - 0.2)
    assert band_db(r.audio, x[0].out_start + 0.1, x[0].out_start + x[0].length - 0.1) < ref - 30
    assert any(c[1] == "Parón" for c in r.cues)
    assert not clicks_near(r, [s.out_start for s in r.sections[1:]])


def test_half_time_voice_ramp():
    """A a medio tiempo (64 → 128 contra 115): los compases de A cuentan doble en la
    rejilla de la versión y la rampa sigue siendo continua."""
    ta = synth_track(64, 40, (4, 36), [12, 28], "8A", title="Voz")
    tb = base(115)
    r = MX.render(ta, tb, MX.MashParams(), master=False)
    assert r.plan.tempo.m == 2 and r.plan.mode == "ramp"
    bt = np.array(r.bar_times)
    assert np.all(np.diff(bt) > 0)
    bpm = 240 / np.diff(bt)
    assert bpm[0] == pytest.approx(128, abs=0.01) and bpm[-2] == pytest.approx(115, abs=0.01)
    assert np.abs(np.diff(bpm)).max() < 3.5     # 128 → 115 en 4 compases de la versión


# --------------------------------------------------------------------------- sin graves

def test_over_drop_bars(voice):
    """«Voz de A sobre B»: los 2 compases antes de que entre B, la base sin bombo ni bajo
    (solo su melodía) bajo la voz de A; con 0, como antes."""
    tb = base(94)
    p = MX.MashParams(structure="over", clean_vocals=False)
    pl = MX.plan(voice, tb, p)
    mash = [s for s in pl.sections if s.kind == MX.MASH]
    assert mash[-1].stems == ("other",) and mash[-1].b1 == pl.take
    assert mash[-1].b1 - mash[-1].b0 == 2 and pl.drop == 2
    assert all(s.stems == R.INSTRUMENTAL for s in mash[:-1])
    # los compases de la voz no cambian
    assert sum(s.b1 - s.b0 for s in mash) == pl.a_bars
    pl0 = MX.plan(voice, tb, replace(p, drop_bars=0))
    assert all(s.stems != ("other",) for s in pl0.sections)
    for k in (1, 4):
        plk = MX.plan(voice, tb, replace(p, drop_bars=k))
        assert sum(s.b1 - s.b0 for s in plk.sections if s.note == "sin graves") == k
    r = MX.render(voice, tb, p, master=False)
    m0 = next(s for s in r.sections if s.note == "sin graves")
    assert band_db(r.audio, m0.out_start + 0.2, m0.out_start + m0.length - 0.1) < \
        band_db(r.audio, m0.out_start - 6, m0.out_start - 0.2) - 20
    assert not clicks_near(r, [s.out_start for s in r.sections[1:]])


def test_seq_drop_in_bridge(same):
    ta, tb, r = same
    br = [s for s in r.sections if s.kind == MX.MASH]
    assert br[-1].stems == ("other",) and br[-1].b1 - br[-1].b0 == 2 == r.plan.drop


# --------------------------------------------------------------------------- tono

def test_no_transpose_by_default(voice):
    """8A sobre 10A chocan en Camelot, pero no se transporta (nadie lo hace en las 25
    parejas de referencia); a mano sí."""
    assert MX.key_plan("8A", "10A").semitones == 0
    assert MX.key_plan("8A", "10A").level == "clash"
    assert MX.key_plan("8A", "9A").level == "good"
    tb = base(94)
    for st in ("over", "seq"):
        pl = MX.plan(voice, tb, MX.MashParams(structure=st))
        assert pl.key.semitones == 0
    assert MX.plan(voice, tb, MX.MashParams(shift=-1)).key.semitones == -1


# --------------------------------------------------------------------------- cola de B

@pytest.mark.parametrize("structure", ["over", "seq"])
def test_long_b_is_trimmed(voice, structure):
    """B de 160 compases (6:48): la versión pasaría de 5 minutos; B acaba tras un
    estribillo con su final instrumental de 8 compases. Con max_len=0, hasta el final."""
    tb = base(94, bars=160)
    p = MX.MashParams(structure=structure, clean_vocals=False)
    r = MX.render(voice, tb, p, master=False)
    dur = r.audio.shape[1] / SR
    assert 200 < dur <= p.max_len + 1
    assert r.sections[-1].kind == MX.BEAT_OUTRO and r.plan.trimmed
    assert sum(s.b1 - s.b0 for s in r.sections if s.kind == MX.BEAT_OUTRO) == MX.OUTRO_BARS
    sb = next(s for s in r.sections if s.kind == MX.MASH_B)
    ends = {e for _, r1 in R.chorus_runs(tb.analysis) for e in (r1, r1 + 8)}
    assert sb.b1 in ends and sb.b1 - sb.b0 >= 16
    assert any(c[1] == "Final instrumental" for c in r.cues)
    full = MX.plan(voice, tb, replace(p, max_len=0))
    assert full.sections[-1].kind == MX.MASH_B and not full.trimmed
    assert full.sections[-1].b1 == len(tb.analysis.bar_times) - 1


def test_short_b_is_not_trimmed(same):
    ta, tb, r = same
    assert not r.plan.trimmed and r.sections[-1].kind == MX.MASH_B


# --------------------------------------------------------------------------- exportar

def test_name_and_variable_grid(ramp, tmp_path):
    """Cambia de tempo: «Voz x Base (Mashup 100-120) [120]», en la lista MASHUP, y en el
    XML una marca de tempo por compás de la rampa (100 → 120, sin volver atrás)."""
    import xml.etree.ElementTree as ET

    from viplive import export as X
    ta, tb, r = ramp
    o = X.ExportOptions(out_dir=str(tmp_path), ext=".wav")
    out = X.export_mashup(ta, tb, MX.MashParams(clean_vocals=False), o, result=r)
    assert out.name == "Voz x Base (Mashup 100-120) [120].wav"
    root = ET.parse(tmp_path / X.XML_NAME).getroot()
    tr = root.find("COLLECTION").find("TRACK")
    assert tr.get("Name") == "Voz x Base (Mashup 100-120)"
    assert float(tr.get("AverageBpm")) == pytest.approx(120, abs=0.01)
    marks = [(float(t.get("Inizio")), float(t.get("Bpm"))) for t in tr.findall("TEMPO")]
    bpms = [b for _, b in marks]
    assert len(marks) >= r.plan.ramp + 1
    assert bpms[0] == pytest.approx(100, abs=0.01) and bpms[-1] == pytest.approx(120, abs=0.01)
    assert all(b2 >= b1 - 0.01 for b1, b2 in zip(bpms, bpms[1:]))
    assert all(t2 > t1 for (t1, _), (t2, _) in zip(marks, marks[1:]))
    # la lista: por el nombre también («(Mashup 97-126)» no es un live mashup)
    assert RB.list_for("A x B (Mashup 97-126)") == "MASHUP"
    assert RB.list_for("A x B (Mashup)") == "MASHUP"
    assert RB.list_for("A (Live Mashup)") == "LIVE"
    lists = {n.get("Name"): n for n in root.iter("NODE")}
    assert "MASHUP" in lists


def test_name_without_tempo_change(same):
    from viplive import export as X
    assert X.mashup_suffix(None, 94) == " (Mashup)"
    assert X.mashup_suffix(94.2, 94.4) == " (Mashup)"
    assert X.mashup_suffix(97, 126) == " (Mashup 97-126)"
    ta, tb, r = same
    assert MX.tempo_change(100, 94, MX.MashParams(structure="seq")) is None
    assert MX.tempo_change(100, 120, MX.MashParams()) == (100, 120)
    assert MX.tempo_change(100, 120, MX.MashParams(structure="over")) is None
    assert MX.mash_bpm(ta.analysis, base(120).analysis, MX.MashParams()) == pytest.approx(120)


# --------------------------------------------------------------------------- interfaz

def test_lanes_and_parts(same, ramp):
    for _, _, r in (same, ramp):
        d = LN.lanes_for(r, MX.MashParams())
        keys = [ln["key"] for ln in d["lanes"]]
        assert keys[0] == "a" and d["lanes"][0]["name"] == "Tema A"
        assert "intro" not in keys                 # sin intro de la base
        a_clips = d["lanes"][0]["clips"]
        assert a_clips[0]["kind"] == MX.MASH_A and a_clips[0]["short"] == "A"
    d = LN.lanes_for(ramp[2], MX.MashParams())
    assert [c["short"] for c in d["lanes"][0]["clips"]] == ["A", "Rampa"]
    ds = ramp[2].display_sections()
    assert [x["short"] for x in ds] == ["A", "Rampa", "Entra B"]


def seq_version(ta, tb, p):
    pl = MX.plan(ta, tb, p)
    return SimpleNamespace(sections=pl.sections, bar_times=[float(x) for x in pl.obars],
                           plan=pl, scale=1.0,
                           labels={MX.MASH_A: ("Voz", "A"), MX.MASH: ("Voz de A", "Puente"),
                                   MX.MASH_B: ("Entra B", "Entra B")})


def test_seq_edges(voice):
    """Bordes de «seq»: el final de A tal cual y el del puente (ripple: B se desplaza)."""
    tb = base(94)
    p = MX.MashParams(structure="seq", clean_vocals=False)
    r = seq_version(voice, tb, p)

    def layout(r):
        bt = np.asarray(R.version_bars(r.bar_times))
        return [(c.kind, int(np.argmin(np.abs(bt - c.t0))), int(np.argmin(np.abs(bt - c.t1))))
                for c in PD.clips_of(r)]
    lay = layout(r)
    es = {e.id: e for e in PD.edges(r, p, tb.analysis, voice.analysis)}
    assert set(es) == {"a_bars", "bridge"}
    assert es["a_bars"].handles[0]["lane"] == "a"
    assert es["bridge"].apply(-8) == {"bridge_bars": 0}
    assert es["bridge"].hi == 8                      # hasta 16
    for e in es.values():
        for d in (e.lo, -4, 4, e.hi):
            d = e.clamp(d)
            if not d:
                continue
            got = layout(seq_version(voice, tb, replace(p, **e.apply(d))))
            want = []
            for k, s, en in lay:
                if s >= e.bar:
                    s, en = s + d, en + d
                elif en == e.bar:
                    en += d
                if en > s:
                    want.append((k, s, en))
            assert got == want, (e.id, d)


# --------------------------------------------------------------------------- mezcla

def test_mixpreview_ramp_and_break():
    """«Escuchar la mezcla» con tempos lejanos: A acelera en sus últimos compases (uno a
    uno, ~3 BPM por compás) y B entra en el «1» siguiente a su tempo; con más de un 30 %,
    parón."""
    from test_mixpreview import first_click, version
    a, sa, bar_a = version(100, [("full", 24), ("beat_outro", 8)])
    b, sb, bar_b = version(120, [("beat_intro", 8), ("full", 24)])
    b[:] = 0
    b[:, :32] = 0.8                                     # un clic en el compás 1 de B
    mp = MP.build(a, sa, bar_a, b, sb, bar_b, match_level=False)
    n = MP.far_plan(100, 120)[1]
    assert mp.mode == "ramp" and mp.bars == n == 7
    want = mp.change_start + sum(240 / (100 + 20 * (j + 1) / n) for j in range(n))
    assert mp.overlap_start == pytest.approx(want, abs=2 / SR)
    o0 = int(round(mp.overlap_start * SR))
    assert abs(first_click(mp.audio[0], o0 - 50, o0 + 2000) - o0) < 40
    assert np.isfinite(mp.audio).all() and np.abs(mp.audio).max() <= 1.0
    assert "cambio de tempo en 7 compases" in MP.tempo_note(100, 120)
    a2, sa2, bar_a2 = version(90, [("full", 24), ("beat_outro", 8)])
    mp = MP.build(a2, sa2, bar_a2, b, sb, bar_b, match_level=False)   # 90 → 120: 33 %
    assert mp.mode == "break" and mp.bars == 2
    assert mp.overlap_start == pytest.approx(mp.change_start + 2 * bar_a2, abs=2 / SR)
    assert "parón" in MP.tempo_note(90, 120)
    # cerca, como siempre
    a3, sa3, bar_a3 = version(118, [("full", 24), ("beat_outro", 8)])
    assert MP.build(a3, sa3, bar_a3, b, sb, bar_b, match_level=False).mode == "mix"


def test_mashup_options_in_the_window(voice, ramp, tmp_path, monkeypatch):
    """La ventana con un mashup «Primero A, luego B» (rampa) y con «Voz de A sobre B»:
    carga sin avisos de QML, enseña la estructura elegida y sus opciones se cambian."""
    pytest.importorskip("PySide6")
    import os
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtCore import QSettings
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication

    import test_ui_qml as U
    from viplive import controller as C
    app = QApplication.instance() or QApplication([])
    monkeypatch.setattr(C, "QSettings",
                        lambda *a: QSettings(str(tmp_path / "a.ini"), QSettings.IniFormat))
    monkeypatch.setattr(C, "SESSION", tmp_path / "s.json")
    monkeypatch.setattr(C, "AnalyzeWorker", U.FakeAnalyzer)
    c = C.Controller()
    c.out_dir = str(tmp_path / "out")
    c.audio_out.setMuted(True)
    c.mix_out.setMuted(True)
    monkeypatch.setattr(c, "_start_render", lambda: None)
    monkeypatch.setattr(c.render_timer, "start", lambda *a: None)
    monkeypatch.setattr(c, "select", lambda i: None)
    ta, tb, r = ramp
    paths = []
    for n in ("Voz.mp3", "Base.mp3"):
        f = tmp_path / n
        f.write_bytes(b"no es audio")
        paths.append(str(f))
    c.add_paths(paths, select=False)
    for it, t in zip(c.items, (ta, tb)):
        it.status, it.analysis = "lista", t.analysis
    c.makeMashup(0, 1)
    c.idx = next(i for i, it in enumerate(c.items) if it.mash)
    it = c.items[c.idx]
    it.status = "lista"
    c.result, c._result_params = r, (it.path, None, it.mash["params"])
    c.curChanged.emit()
    c.resultChanged.emit()
    c.paramsChanged.emit()
    m = c.cur["mash"]
    assert m["structure"] == "seq" and m["structureAuto"] and m["seqMode"] == "ramp"
    assert m["tempo"] == "100 → 120 BPM · rampa de 7 compases" and not m["tempoFar"]
    assert c.item_name(it) == "Voz x Base (Mashup 100-120)"
    eng, win, warns = U.load_main(c)
    QTest.qWait(300)
    c.setLanesView(True)
    QTest.qWait(200)
    for key, value in (("drop_bars", 4), ("shift", -2), ("structure", "over"),
                       ("structure", "seq"), ("bridge_bars", 0)):
        c.setMashParam(key, value)
        QTest.qWait(60)
    p = it.mash["params"]
    assert (p.drop_bars, p.shift, p.structure, p.bridge_bars, p.ending) == (4, -2, "seq", 0, "b")
    c.setMashParam("shift", None)
    assert it.mash["params"].shift is None and c.cur["mash"]["shift"] == 0
    c.setLanesView(False)
    QTest.qWait(100)
    assert not warns, warns
    win.close()
    assert app is not None


def test_seq_b_entering_at_bar_zero(voice, monkeypatch):
    """«Primero A, luego B» sin puente con B entrando en su compás 0 (estribillo al
    principio; ese compás empieza antes del archivo): antes, el volumen de B se medía en
    un trozo vacío (índice negativo) y el montaje fallaba."""
    tb = base(94)
    a = tb.analysis
    assert a.bar_times[0] < 0
    a.hooks = [a.bar_times[0] + 0.01] + list(a.hooks)
    span = MX.beat_span(tb)
    monkeypatch.setattr(MX, "beat_span", lambda t: (0, span[1]))   # (con ritmo desde el 0)
    # (B entra donde lo haría con el puente de serie, aunque vaya sin él: sin compases de
    # base que pedir antes, entra en el primer estribillo, el del compás 0)
    monkeypatch.setattr(MX, "BRIDGE_BARS", 0)
    p = MX.MashParams(structure="seq", bridge_bars=0, clean_vocals=False)
    assert MX.plan(voice, tb, p).take == 0
    r = MX.render(voice, tb, p, master=False)
    assert np.isfinite(r.audio).all() and np.abs(r.audio).max() > 0.01


def test_seq_bridge_dragged_to_zero_comes_back(voice):
    """El puente arrastrado a 0 compases (corte seco) deja su borde donde acaba A, en la
    fila del puente (que sigue saliendo en la vista de pistas): se saca otra vez."""
    tb = base(94)
    p0 = MX.MashParams(structure="seq", clean_vocals=False)
    e0 = PD.find(PD.edges(seq_version(voice, tb, p0), p0, tb.analysis, voice.analysis),
                 "bridge")
    p = replace(p0, **e0.apply(e0.lo))
    assert p.bridge_bars == 0
    r = seq_version(voice, tb, p)
    e = PD.find(PD.edges(r, p, tb.analysis, voice.analysis), "bridge")
    assert e is not None and e.zero and e.lo == 0 and e.hi == PD.BRIDGE_MAX
    a_end = [c for c in PD.clips_of(r) if c.kind == MX.MASH_A][-1].t1
    assert e.t == pytest.approx(a_end) and e.handles[0]["lane"] == "voz"
    keys = [ln["key"] for ln in LN.lanes_for(r, p)["lanes"]]
    assert "voz" in keys
    back = replace(p, **e.apply(8))
    assert back.bridge_bars == 8
    assert [(s.kind, s.b0, s.b1) for s in seq_version(voice, tb, back).sections] == \
        [(s.kind, s.b0, s.b1) for s in seq_version(voice, tb, p0).sections]


def test_seq_a_bars_edge_limit_with_ramp(voice):
    """Con rampa, A necesita sus compases de después para la rampa: el borde de A no deja
    arrastrar más allá de donde se puede montar (antes se quedaba unos compases antes de
    donde se soltaba)."""
    tb = base(120)
    p = MX.MashParams(structure="seq", clean_vocals=False)
    r = seq_version(voice, tb, p)
    assert r.plan.mode == "ramp"
    e = PD.find(PD.edges(r, p, tb.analysis, voice.analysis), "a_bars")
    for d in (e.hi, e.hi - 1):
        q = replace(p, **e.apply(d))
        e2 = PD.find(PD.edges(seq_version(voice, tb, q), q, tb.analysis, voice.analysis),
                     "a_bars")
        assert e2.bar == e.bar + d


def test_seq_master_like_over(voice, monkeypatch):
    """«Primero A, luego B» acaba con el mismo volumen final que «over» (audio.master: a
    −8 LUFS se sube lo que le quita el limitador); antes se quedaba en normalizar y
    limitar, más bajo que las demás versiones."""
    calls = []
    real = MX.AU_master
    monkeypatch.setattr(MX, "AU_master", lambda x, t: (calls.append(t), real(x, t))[1])
    tb = base(94)
    MX.render(voice, tb, MX.MashParams(structure="seq", clean_vocals=False, lufs=-8.0))
    assert calls == [-8.0]


def test_trimmed_b_final_edge_lands(voice):
    """Con B acortada (pasaba de max_len), arrastrar el final instrumental no cambia
    dónde acaba B: el borde queda donde se suelta (antes, con un final más corto cabía
    otro estribillo de B y el borde saltaba hacia el otro lado)."""
    tb = base(94, bars=160)
    for structure in ("seq", "over"):
        p = MX.MashParams(structure=structure, clean_vocals=False)
        r = seq_version(voice, tb, p) if structure == "seq" else None
        if r is None:
            pl = MX.plan(voice, tb, p)
            r = SimpleNamespace(sections=pl.sections, plan=pl, scale=1.0, labels={},
                                bar_times=[float(x) for x in R.output_bars(
                                    tb.analysis.bar_times, pl.sections, end=True)])
        assert r.plan.trimmed
        e = PD.find(PD.edges(r, p, tb.analysis, voice.analysis), "final_end")
        b_end = next(s for s in r.sections if s.kind == MX.MASH_B).b1
        for d in (-4, -7, 8):
            q = replace(p, **e.apply(d))
            pl2 = MX.plan(voice, tb, q)
            assert next(s for s in pl2.sections if s.kind == MX.MASH_B).b1 == b_end, (structure, d)
