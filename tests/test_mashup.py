"""Mashup de dos canciones con audio sintético: la voz de A cae en los compases de B
(después de cambiar tempo y tono), tonalidad elegida, estructura, duración y sin
saturar, NaN ni clics."""

import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

pytest.importorskip("python_stretch")
from viplive import analysis as A  # noqa: E402
from viplive import arrange as R  # noqa: E402
from viplive import mashup as MX  # noqa: E402
from viplive.audio import SR  # noqa: E402

BURST_HZ = 3000.0


def synth_track(bpm, bars, vocal_bars, hooks, camelot, offset=0.25, burst=False,
                voice_hz=440.0, seed=0, title="t"):
    """Canción de juguete: bombo en cada pulso, bajo y acordes graves, y «voz» (un tono)
    en vocal_bars. Con burst, la voz lleva además un pitido agudo centrado en cada línea
    de compás: así se ve dónde cae cada compás de A en el mashup.
    (Como la música empieza a los `offset` s, el compás k de aquí es el k + 1 del
    análisis: el 0 es el que acaba en el primer «1».)"""
    beat = 60 / bpm
    n = int((offset + bars * 4 * beat + 1) * SR)
    t = np.arange(n) / SR
    rng = np.random.default_rng(seed)
    drums = np.zeros(n, np.float32)
    k = int(0.12 * SR)
    kick = (np.sin(2 * np.pi * 55 * np.arange(k) / SR) * np.exp(-np.arange(k) / (0.03 * SR)))
    for b in range(bars * 4):
        s = int((offset + b * beat) * SR)
        drums[s:s + k] += kick * (1.0 if b % 4 == 0 else 0.6)
    bass = (0.15 * np.sin(2 * np.pi * 49 * t)).astype(np.float32)
    other = (0.05 * np.sin(2 * np.pi * 98 * t) + 0.01 * rng.standard_normal(n)
             ).astype(np.float32)
    # el «otro» se filtra a graves para que no se confunda con los pitidos de la voz
    from scipy.signal import butter, sosfiltfilt
    other = sosfiltfilt(butter(4, 400, "lowpass", fs=SR, output="sos"), other).astype(np.float32)
    vocals = np.zeros(n, np.float32)
    v0, v1 = vocal_bars
    s, e = int((offset + v0 * 4 * beat) * SR), int((offset + v1 * 4 * beat) * SR)
    vocals[s:e] = 0.15 * np.sin(2 * np.pi * voice_hz * t[s:e])
    if burst:
        L = int(0.03 * SR)
        w = np.hanning(L) * np.sin(2 * np.pi * BURST_HZ * np.arange(L) / SR)
        for b in range(v0, v1 + 1):
            c = int(round((offset + b * 4 * beat) * SR))
            if c - L // 2 >= 0 and c + L // 2 < n:
                vocals[c - L // 2:c - L // 2 + L] += 0.6 * w
    st = {k: np.stack([v, v]).astype(np.float32) for k, v in
          dict(vocals=vocals, drums=drums, bass=bass, other=other).items()}
    mix = sum(st.values())
    g = A.Grid(bpm=bpm, t0=offset)
    a = A.Analysis(version=A.ANALYSIS_VERSION, duration=n / SR, grid=g, auto_grid=g,
                   rb_grid=None, rb_dynamic=False, key=None, camelot=camelot,
                   key_from_tags=False, tempo_variable=False, tempo_range=None, segments=[],
                   hooks=[offset + h * 4 * beat for h in hooks],
                   vocal_env=A.vocal_envelope(st["vocals"]))
    a.rebuild_bars()
    return R.Track(f"{title}.wav", mix, st, a, title, "")


@pytest.fixture(scope="module")
def pair():
    # A: 100 BPM, canta del compás 4 al 40, estribillo en el 12 (y en el 28)
    ta = synth_track(100, 44, (4, 40), [12, 28], "8A", burst=True, title="Voz")
    # B: 94 BPM, canta del 8 al 56, estribillos en el 16, 32 y 48
    tb = synth_track(94, 64, (8, 56), [16, 32, 48], "10A", offset=0.4, voice_hz=330,
                     seed=1, title="Base")
    return ta, tb


def bursts_at(x, times, win=0.06):
    """Dónde está (s) el pitido más cercano a cada tiempo esperado."""
    from scipy.ndimage import uniform_filter1d
    from scipy.signal import butter, sosfiltfilt
    hp = sosfiltfilt(butter(6, 2000, "highpass", fs=SR, output="sos"), x.mean(0))
    env = uniform_filter1d(hp ** 2, int(0.004 * SR))
    out = []
    for t in times:
        a, b = int((t - win) * SR), int((t + win) * SR)
        out.append((a + int(np.argmax(env[a:b]))) / SR)
    return np.array(out)


def test_tempo_plan():
    tp = MX.tempo_plan(94, 88)
    assert tp.m == 1 and abs(tp.rate - 88 / 94) < 1e-9 and not tp.far
    tp = MX.tempo_plan(64, 128)            # A a medio tiempo: un compás de A = 2 de B
    assert tp.m == 2 and abs(tp.rate - 1) < 1e-9
    tp = MX.tempo_plan(140, 70)
    assert tp.m == 0.5 and abs(tp.rate - 1) < 1e-9
    assert MX.tempo_plan(100, 80).far      # un 20 %: avisa
    assert MX.tempo_plan(100, 90).far      # un 10 %: ya no se estira (antes, hasta un 12 %)
    assert not MX.tempo_plan(100, 93).far  # un 7 %: vale (los DJ estiran hasta ~8 %)


@pytest.mark.parametrize("ka, kb, st, level", [
    ("8A", "8A", 0, "same"),
    ("8A", "8B", 0, "good"),               # relativa: no se mueve
    ("8A", "9A", 0, "good"),               # vecina en la rueda: no se mueve
    ("8A", "10A", 2, "same"),              # 2 semitonos arriba: la misma
    ("8A", "3A", 1, "same"),               # 1 semitono arriba (7 pasos en la rueda)
    ("8A", "2B", 0, "clash"),              # haría falta 6: no se mueve y avisa
])
def test_key_plan(ka, kb, st, level):
    """Con transporte automático (max_shift=3, lo que hacía antes por defecto)."""
    kp = MX.key_plan(ka, kb, max_shift=3)
    assert kp.semitones == st and kp.level == level
    assert abs(kp.semitones) <= 3
    if level != "clash":
        assert MX.shift_camelot(ka, kp.semitones) == kp.target


def test_key_plan_nearest_neighbour():
    kp = MX.key_plan("8A", "2A", max_shift=3)   # ±1 semitono llega a 1A o 3A (vecinas de 2A)
    assert abs(kp.semitones) == 1 and kp.level == "good"
    assert MX.key_plan(None, "8A").semitones == 0


def test_structure_b_takes_over(pair):
    ta, tb = pair
    pl = MX.plan(ta, tb, MX.MashParams())
    kinds = [s.kind for s in pl.sections]
    assert kinds[0] == MX.BEAT_INTRO and kinds[-1] == MX.MASH_B
    intro = sum(s.b1 - s.b0 for s in pl.sections if s.kind == MX.BEAT_INTRO)
    voz = sum(s.b1 - s.b0 for s in pl.sections if s.kind == MX.MASH)
    assert intro == MX.INTRO_BARS
    assert voz == pl.a_bars                  # mismo tempo base: un compás de A = uno de B
    assert pl.take in tb.analysis.hook_bars()    # B entra en el «1» de un estribillo
    assert pl.s_a == 5 and pl.a_bars % 4 == 0 and 16 <= pl.a_bars <= 48
    # la base no lleva la voz de B hasta que entra B
    assert all(s.stems != ("mix",) for s in pl.sections if s.kind != MX.MASH_B)


def test_vocal_lands_on_b_bars(pair):
    ta, tb = pair
    p = MX.MashParams(clean_vocals=False)
    r = MX.render(ta, tb, p, master=False)
    pl = r.plan
    ob = np.array(r.bar_times)
    # cada compás de A (s_a…s_a+a_bars) cae en su compás de B: el 1.º en el inicio de
    # frase de B (después de la intro)
    want = [ob[pl.vocal_bar + k] for k in range(0, pl.a_bars)]
    got = bursts_at(r.audio, want)
    err = np.abs(got - np.array(want)) * 1000
    assert err.max() < 5, f"error máximo {err.max():.1f} ms"
    assert abs(ob[pl.vocal_bar] - ob[MX.INTRO_BARS]) < 1e-9


def test_render_length_levels_and_no_nan(pair):
    ta, tb = pair
    r = MX.render(ta, tb, MX.MashParams())
    secs = r.sections
    total = sum(s.length for s in secs)
    n = r.audio.shape[1] / SR
    # B acaba donde acaba su archivo (el último compás puede quedar a medias)
    assert total - tb.analysis.grid.bar - 0.1 <= n <= total + 0.01
    assert np.isfinite(r.audio).all()
    assert np.abs(r.audio).max() <= 10 ** (-1 / 20) * 1.12   # limitador a −1 dB (pico real)
    assert r.bpm == pytest.approx(94)
    assert r.plan.key.semitones == 0          # sin transportar (8A sobre 10A: chocan)
    names = [c[1] for c in r.cues]
    assert names[0] == "Intro" and "Voz" in names and "Entra Base" in names


def test_vocal_is_pitched_to_b(pair):
    """A en 8A, B en 10A: moviendo la voz a mano 2 semitonos (440 Hz → 494 Hz)."""
    ta, tb = pair
    r = MX.render(ta, tb, MX.MashParams(clean_vocals=False, shift=2), master=False)
    ob = np.array(r.bar_times)
    a0, a1 = int(ob[r.plan.vocal_bar + 2] * SR), int(ob[r.plan.vocal_bar + 6] * SR)
    seg = r.audio[0, a0:a1]
    f = np.fft.rfftfreq(len(seg), 1 / SR)
    spec = np.abs(np.fft.rfft(seg * np.hanning(len(seg))))
    band = (f > 380) & (f < 600)
    peak = f[band][np.argmax(spec[band])]
    assert abs(peak - 440 * 2 ** (2 / 12)) < 4


def test_only_a_ending(pair):
    ta, tb = pair
    r = MX.render(ta, tb, MX.MashParams(ending="a", clean_vocals=False), master=False)
    kinds = [s.kind for s in r.sections]
    assert MX.MASH_B not in kinds and kinds[-1] == MX.BEAT_OUTRO
    outro = sum(s.b1 - s.b0 for s in r.sections if s.kind == MX.BEAT_OUTRO)
    assert outro == MX.OUTRO_BARS
    pl = r.plan
    ob = np.array(r.bar_times)
    want = [ob[pl.vocal_bar + k] for k in range(0, pl.a_bars, 3)]
    got = bursts_at(r.audio, want)
    assert np.abs(got - np.array(want)).max() < 0.005
    # el estribillo de A (compás 12, el 13 del análisis) cae en un estribillo de B
    hook_out = ob[pl.vocal_bar + (13 - pl.s_a)]
    mash = [s for s in r.sections if s.kind == MX.MASH][0]
    b_hooks = [mash.out_start + tb.analysis.bar_times[h] - mash.src_start
               for h in tb.analysis.hook_bars() if mash.b0 <= h < mash.b1]
    assert min(abs(hook_out - h) for h in b_hooks) < 0.01


def test_tempo_of_a(pair):
    """Con el tempo de A, la base se estira y la voz sigue cayendo en los compases."""
    ta, tb = pair
    r = MX.render(ta, tb, MX.MashParams(tempo="a", clean_vocals=False), master=False)
    assert r.bpm == pytest.approx(100, abs=0.01)
    ob = np.array(r.bar_times)
    assert np.diff(ob[2:20]).mean() == pytest.approx(2.4, abs=0.002)
    want = [ob[r.plan.vocal_bar + k] for k in range(0, r.plan.a_bars, 3)]
    got = bursts_at(r.audio, want)
    assert np.abs(got - np.array(want)).max() < 0.006
    # las partes de la interfaz, en tiempos del mashup
    ds = r.display_sections()
    end = ds[-1]["start"] + ds[-1]["length"]
    assert end - r.bar_len - 0.1 <= r.audio.shape[1] / SR <= end + 0.01


def test_place_vocal_variable_rate():
    """Tramos con velocidades distintas (tempo variable): cada compás en su sitio."""
    ta = synth_track(100, 20, (0, 18), [8], "8A", burst=True, offset=0.5)
    bt = ta.analysis.bar_times
    # compases de salida que se van alargando (de 2,4 a ~2,7 s)
    out_t = [1.0]
    for k in range(12):
        out_t.append(out_t[-1] + 2.4 * (1 + 0.01 * k))
    anchors = [(bt[2 + k], out_t[k]) for k in range(13)]
    y = MX.place_vocal(ta.stems["vocals"], anchors, 0, int(40 * SR))
    got = bursts_at(y, out_t[:12])
    assert np.abs(got - np.array(out_t[:12])).max() < 0.005
    assert np.isfinite(y).all()


def test_no_clicks_at_joins(pair):
    from scipy.ndimage import uniform_filter1d
    ta, tb = pair
    for p in (MX.MashParams(), MX.MashParams(ending="a")):
        r = MX.render(ta, tb, p)
        m = r.audio.mean(0)
        d = np.abs(np.diff(m))
        loc = np.sqrt(uniform_filter1d(d ** 2, 441))
        bad = np.flatnonzero((d > 10 * loc) & (d > 0.03)) / SR
        joins = [s.out_start for s in r.sections[1:]]
        near = [b for b in bad for j in joins if abs(b - j) < 0.05]
        assert not near, near


def test_hook_vocal_start(pair):
    ta, tb = pair
    pl = MX.plan(ta, tb, MX.MashParams(vocal_start="hook"))
    assert pl.s_a == 13


def test_phrase_start_lead_in():
    """La voz empieza 1 compás antes de la frase (un grito): la frase es la siguiente y
    ese compás suena sobre el final de la intro."""
    t = synth_track(100, 40, (3, 36), [12, 28], "8A")      # estribillos: 13 y 29
    assert MX.phrase_start(t, 4) == (5, 1)
    assert MX.phrase_start(t, 6) == (5, 0)
    assert MX.phrase_start(t, 9) == (9, 0)


def test_export(pair, tmp_path):
    """Se exporta como «Voz x Base (Mashup) [94]» con el tempo y el tono de la base y
    entra en el XML de rekordbox con su rejilla y sus hot cues."""
    import xml.etree.ElementTree as ET

    from viplive import export as X
    ta, tb = pair
    o = X.ExportOptions(out_dir=str(tmp_path), ext=".wav")
    out = X.export_mashup(ta, tb, MX.MashParams(), o)
    assert out.name == "Voz x Base (Mashup) [94].wav" and out.exists()
    tr = ET.parse(tmp_path / X.XML_NAME).getroot().find("COLLECTION").find("TRACK")
    assert tr.get("Name") == "Voz x Base (Mashup)"
    assert float(tr.get("AverageBpm")) == pytest.approx(94, abs=0.01)
    tempo = tr.find("TEMPO")
    assert float(tempo.get("Bpm")) == pytest.approx(94, abs=0.01)
    assert 0 <= float(tempo.get("Inizio")) < 60 / 94 * 4
    names = [m.get("Name") for m in tr.findall("POSITION_MARK") if m.get("Num") != "-1"]
    assert names[0] == "Intro" and "Voz" in names
    # con el tempo de la voz, el nombre y el XML llevan el de A
    out = X.export_mashup(ta, tb, MX.MashParams(tempo="a"), o)
    assert out.name == "Voz x Base (Mashup) [100].wav"


def test_far_tempo_warning_names_what_changes():
    """Con tempos muy distintos el aviso dice qué se estira: la voz (tempo de la base) o
    la base (tempo de la voz)."""
    ta = synth_track(100, 24, (4, 20), [8], "8A", title="Voz")
    tb = synth_track(80, 24, (4, 20), [8], "8A", seed=1, title="Base")
    wb = MX.plan(ta, tb, MX.MashParams(tempo="b", structure="over")).warnings
    wa = MX.plan(ta, tb, MX.MashParams(tempo="a", structure="over")).warnings
    assert any("la voz cambia" in w for w in wb)
    assert any("la base cambia" in w for w in wa) and not any("la voz cambia" in w for w in wa)
