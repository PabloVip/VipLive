"""Tempo variable (canciones tocadas sin claqueta): la rejilla sigue los pulsos reales,
los cortes y bucles caen en el bombo, las uniones no hacen clic y el XML de rekordbox
lleva una marca de tempo por compás. Con audio sintético cuyo tempo sube poco a poco;
los pulsos de beat_this se simulan (en las pruebas no hay modelos)."""

import sys
import xml.etree.ElementTree as ET
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from viplive import analysis as A  # noqa: E402
from viplive import arrange as R  # noqa: E402
from viplive import audio as AU  # noqa: E402
from viplive import rekordbox  # noqa: E402

SR = AU.SR


def _fades(n, f=int(0.003 * SR)):
    """Entrada y salida de 3 ms: el audio sintético no trae saltos propios (así un clic
    en la versión solo puede venir de una unión)."""
    g = np.ones(n)
    g[:f] = np.linspace(0, 1, f)
    g[-f:] = np.linspace(1, 0, f)
    return g


def synth_ramp(bpm0=94.0, bpm1=106.0, offset=0.3, bars=48, vocal_bars=(8, 40), drums_from=12):
    """Como synth_song de test_core, pero el tempo sube de bpm0 a bpm1 a lo largo de la
    canción (como una banda que acelera). Devuelve también los pulsos reales."""
    nb = bars * 4
    bpm = np.linspace(bpm0, bpm1, nb + 1)
    bt = offset + np.concatenate([[0], np.cumsum(60 / bpm[:-1])])     # nb + 1 pulsos
    n = int((bt[-1] + 1) * SR)
    t = np.arange(n) / SR
    drums = np.zeros(n, np.float32)
    bass = np.zeros(n, np.float32)
    kick = np.sin(2 * np.pi * 60 * np.arange(int(0.15 * SR)) / SR) * \
        np.exp(-np.arange(int(0.15 * SR)) / (0.03 * SR))
    hat = np.random.default_rng(0).standard_normal(int(0.03 * SR)) * \
        np.exp(-np.arange(int(0.03 * SR)) / (0.005 * SR)) * 0.2
    for k in range(nb):
        s = int(bt[k] * SR)
        if k // 4 >= drums_from:
            drums[s:s + len(kick)] += kick * (1.0 if k % 4 == 0 else 0.6)
            h = int((bt[k] + bt[k + 1]) / 2 * SR)
            drums[h:h + len(hat)] += hat
        if k % 4 == 0:
            L = int((bt[min(k + 3, nb)] - bt[k]) * SR)
            bass[s:s + L] += 0.3 * np.sin(2 * np.pi * [55, 73.4, 65.4, 49][(k // 4) % 4] *
                                          np.arange(L) / SR)
    other = np.zeros(n, np.float32)
    roots = [220, 293.7, 261.6, 196]
    for b in range(bars):
        s, e = int(bt[4 * b] * SR), int(bt[4 * b + 4] * SR)
        f = roots[b % 4]
        tt = t[s:e]
        other[s:e] = 0.1 * (np.sin(2 * np.pi * f * tt) + np.sin(2 * np.pi * f * 1.25 * tt) +
                            np.sin(2 * np.pi * f * 1.5 * tt)) * _fades(e - s)
    vocals = np.zeros(n, np.float32)
    v0, v1 = vocal_bars
    s, e = int(bt[4 * v0] * SR), int(bt[4 * v1] * SR)
    tt = t[s:e]
    vocals[s:e] = 0.2 * np.sin(2 * np.pi * (440 + 30 * np.sin(2 * np.pi * 5 * tt)) * tt) * \
        _fades(e - s)
    st = {k: np.stack([v, v]).astype(np.float32) for k, v in
          dict(vocals=vocals, drums=drums, bass=bass, other=other).items()}
    return sum(st.values()), st, bt


def fake_beat_this(bt, drop=(30, 31, 90), extra=(50.5, 120.5)):
    """Lo que daría beat_this: pulsos a 50 fotogramas por segundo (cuantizados a 20 ms),
    con alguno que falta y algún contratiempo de más."""
    b = [x for i, x in enumerate(bt) if i not in drop]
    b += [bt[int(e)] + (bt[int(e) + 1] - bt[int(e)]) * (e % 1) for e in extra]
    return np.round(np.sort(b) / 0.02) * 0.02


@pytest.fixture(scope="module")
def ramp():
    return synth_ramp()


def _analysis(mix, st, grid, var_beats=(), dur=None):
    dur = dur or mix.shape[1] / SR
    a = A.Analysis(version=A.ANALYSIS_VERSION, duration=dur, grid=grid, auto_grid=grid,
                   rb_grid=None, rb_dynamic=False, key=None, camelot=None, key_from_tags=False,
                   tempo_variable=bool(len(var_beats)), tempo_range=None, segments=[], hooks=[],
                   vocal_env=A.vocal_envelope(st["vocals"]), var_beats=list(var_beats),
                   var_checked=True)
    a.rebuild_bars()
    return a


def fixed_grid(mix, st):
    """La rejilla fija de siempre (comb_grid + refine_to_kicks), «1» en el compás 0."""
    period, t0, _ = A.comb_grid(st)
    period = A.snap_bpm(period)
    t0 = A.fix_half_beat(st, period, t0, None)
    t0, _ = A.refine_to_kicks(st["drums"], mix, period, t0, mix.shape[1] / SR)
    probs = A.downbeat_votes(st, period, t0, None, None)
    return period, t0 + int(np.argmax(probs)) * period


def variable_track(ramp):
    mix, st, bt = ramp
    period, t0 = fixed_grid(mix, st)
    vg = A.variable_grid(st, mix, fake_beat_this(bt), period, t0, mix.shape[1] / SR)
    g = A.Grid(60 / period, vg["t0"], "auto", var=vg["use"])
    return R.Track("ramp.wav", mix, st, _analysis(mix, st, g, vg["beats"])), vg, period, t0


def _kick_offsets(x, times, win=0.08):
    """Ataque del bombo (paso bajo) cerca de cada tiempo, en ms; nan si no hay golpe."""
    env = A._lowpass_abs(x[None, :] if x.ndim == 1 else x)
    off = A.kick_attacks(env, np.asarray(times), win) - np.asarray(times)
    return off * 1000


def test_regular_beats_fills_and_drops():
    bt = 0.3 + np.cumsum(np.full(200, 0.6))
    b = fake_beat_this(bt, drop=(10, 11, 12, 80), extra=(40.5, 41.5))
    v = A.regular_beats(b, 0.6, 0.3, 125.0)
    inside = v[(v > bt[0] - 0.01) & (v < bt[-1] + 0.01)]
    assert len(inside) == len(bt)                       # ni falta ni sobra ninguno
    assert np.abs(inside - bt).max() < 0.021            # (cuantizados a 20 ms)
    assert v[0] <= 0 and v[-1] >= 125.0                  # cubre toda la canción
    # beat_this a doble tempo: se queda uno de cada dos
    b2 = np.sort(np.concatenate([bt, bt[:-1] + 0.3]))
    v2 = A.regular_beats(b2, 0.6, 0.3, 125.0)
    assert np.abs(np.diff(v2)).min() > 0.5


def test_variable_grid_follows_ramp(ramp):
    mix, st, bt = ramp
    t, vg, period, t0 = variable_track(ramp)
    assert vg["use"] and vg["drift_ms"] > 100
    assert vg["err_fixed"] - vg["err_var"] > A.VAR_GAIN_MS
    assert vg["range"][0] < 96 and vg["range"][1] > 104
    # los compases son los «1» reales (con el bombo, desde el compás 12)
    a = t.analysis
    downs = bt[::4]
    bars = np.array(a.bar_times)
    real = downs[12:-1]
    near = np.array([bars[np.argmin(np.abs(bars - d))] for d in real])
    assert np.abs(near - real).max() < 0.004, f"{np.abs(near - real).max() * 1000:.1f} ms"
    # y la rejilla fija se va más de 100 ms en algún sitio
    k = np.round((real - t0) / period)
    assert np.abs(t0 + k * period - real).max() > 0.1
    # los compases cubren la canción como con la rejilla fija
    assert bars[0] <= 0 < bars[1] and bars[-1] >= a.duration > bars[-2]


def test_steady_song_keeps_fixed_grid():
    """Una canción a tempo fijo no cambia: la rejilla variable no se usa."""
    from test_core import synth_song
    mix, st, beat, offset = synth_song()
    bt = offset + beat * np.arange(48 * 4 + 1)
    period, t0 = fixed_grid(mix, st)
    vg = A.variable_grid(st, mix, fake_beat_this(bt), period, t0, mix.shape[1] / SR)
    assert vg and not vg["use"] and vg["drift_ms"] < A.VAR_MIN_MS


@pytest.mark.parametrize("preset", ["Hype (con efectos)", "Live Mashup (como tus ejemplos)",
                                    "Extended", "Short Edit"])
def test_render_bars_on_kicks(ramp, preset):
    """En la versión, cada línea de compás cae en el bombo (antes, con la rejilla fija,
    se iba >100 ms) y no hay clics en las uniones aunque los compases que se juntan no
    duren lo mismo."""
    t, vg, period, t0 = variable_track(ramp)
    # (sin redoble: sus golpes antes del tema no son el bombo)
    r = R.render(t, R.replace(R.default_params(t, preset), build="none"), master=False)
    assert r.variable and len(r.bar_times) >= 2
    lens = np.diff(r.bar_times)
    assert lens.max() - lens.min() > 0.1                 # de verdad no duran lo mismo
    for s in r.sections:                                 # cada parte empieza en un compás
        assert np.min(np.abs(np.array(r.bar_times) - s.out_start)) < 1e-6
    off = _kick_offsets(r.audio, r.bar_times[:-1])
    ok = off[np.isfinite(off)]
    assert len(ok) >= 8
    # el ataque del bombo, a menos de 10 ms de la línea (el bombo sintético tarda unos
    # 3 ms en subir)
    assert np.abs(ok).max() < 10, f"bombo a {np.abs(ok).max():.1f} ms de la línea"
    # con la rejilla fija de antes, en cambio, se va mucho más
    a = t.analysis
    fixed = R.Track(t.path, t.mix, t.stems, _analysis(t.mix, t.stems, A.Grid(60 / period, t0)))
    rf = R.render(fixed, R.replace(R.default_params(fixed, preset), build="none"), master=False)
    lines = np.arange(0, rf.audio.shape[1] / SR - 0.1, rf.bar_len)
    of = _kick_offsets(rf.audio, lines, win=0.25)
    assert np.nanmax(np.abs(of)) > 50
    # clics en las uniones: salto de la señal frente a su nivel local
    from scipy.ndimage import uniform_filter1d
    m = r.audio.mean(0)
    d = np.abs(np.diff(m))
    loc = np.sqrt(np.maximum(uniform_filter1d(d ** 2, 441), 0))
    for s in r.sections[1:]:
        j = int(round(s.out_start * SR))
        w = slice(max(j - 600, 0), j + 600)
        clicks = (d[w] > 10 * loc[w]) & (d[w] > 0.03)
        assert not clicks.any(), f"clic en {s.kind} ({s.out_start:.2f} s)"


def test_intro_drum_loop_stays_on_beat(ramp):
    """La batería de la intro (compases del tema en bucle) cae en las líneas de la
    intro aunque esos compases duren otra cosa."""
    t, *_ = variable_track(ramp)
    p = R.replace(R.default_params(t, "Hype (con efectos)"), build="none")
    secs, _ = R.make_sections(t, p)
    lay = R.intro_drum_layer(t, secs, p)
    assert lay is not None
    bars = R.output_bars(t.analysis.bar_times, secs)
    n_intro = sum(s.b1 - s.b0 for s in secs if s.kind == R.INTRO)
    lines = bars[1:n_intro]
    off = _kick_offsets(lay, lines)
    ok = off[np.isfinite(off)]
    assert len(ok) >= n_intro - 2 and np.abs(ok).max() < 10


def test_rekordbox_tempo_marks(ramp, tmp_path):
    """XML: con tempo variable, una marca de tempo por compás (o por cambio) que cae en
    cada línea; con tempo fijo, una sola como siempre."""
    from viplive import export as X
    t, *_ = variable_track(ramp)
    p = R.default_params(t, "Live Mashup (como tus ejemplos)")
    r = R.render(t, p)
    X.export(t, p, X.ExportOptions(out_dir=str(tmp_path), ext=".wav"), result=r)
    tr, = ET.parse(tmp_path / X.XML_NAME).getroot().find("COLLECTION").findall("TRACK")
    tempos = tr.findall("TEMPO")
    assert len(tempos) > 10
    starts = np.array([float(x.get("Inizio")) for x in tempos])
    bpms = np.array([float(x.get("Bpm")) for x in tempos])
    assert np.all(np.diff(starts) > 0) and all(x.get("Battito") == "1" for x in tempos)
    assert bpms.min() < 96 and bpms.max() > 103
    # la rejilla que dibuja rekordbox con esas marcas cae en los compases de la versión
    lag = starts[0] - r.bar_times[0]
    for b in r.bar_times[:-1]:
        i = np.searchsorted(starts, b + lag + 1e-4) - 1
        k = round((b + lag - starts[i]) / (240 / bpms[i]))
        assert abs(starts[i] + k * 240 / bpms[i] - (b + lag)) < 0.002


def test_tempo_marks_merge_steady_bars():
    bars = 0.5 + 2.0 * np.arange(20)
    assert rekordbox.tempo_marks(bars) == [(0.5, 120.0)]
    bars = np.concatenate([bars, bars[-1] + 2.1 * np.arange(1, 5)])
    m = rekordbox.tempo_marks(bars, 0.01)
    assert len(m) == 2 and m[1] == (pytest.approx(bars[19] + 0.01), round(240 / 2.1, 2))


def test_variable_grid_edits_and_cache(ramp, tmp_path, monkeypatch):
    """Mover el «1», ×2 / ÷2 y guardar en caché conservan la rejilla variable; un BPM
    puesto a mano la vuelve fija. Un análisis guardado de antes se completa al cargarlo."""
    t, vg, period, t0 = variable_track(ramp)
    a = t.analysis
    assert a.variable
    b = a.shift_downbeat(1)
    assert b.variable and b.grid.source == "manual"
    vb = np.array(a.var_beats)
    j = int(np.argmin(np.abs(vb - a.grid.t0)))
    assert b.grid.t0 == pytest.approx(vb[j + 1])
    assert np.allclose(np.array(b.bar_times[2:10]), np.array(a.bar_times[2:10]) +
                       np.diff(vb)[j], atol=0.03)
    d = a.set_bpm(a.grid.bpm * 2)
    assert d.variable and len(d.bar_times) > 1.9 * len(a.bar_times)
    h = d.set_bpm(d.grid.bpm / 2)
    assert h.variable and np.allclose(h.bar_times[1:-1], a.bar_times[1:-1], atol=1e-6)
    assert not a.set_bpm(101.0).variable
    c = A.Analysis.from_json(a.to_json())
    assert c.variable and c.bar_times == a.bar_times
    # caché de antes (sin comprobar el tempo): se completa con beat_this y se guarda
    from viplive import separation as S
    mix, st, bt = ramp
    monkeypatch.setattr(S, "CACHE_DIR", tmp_path / "cache")
    f = tmp_path / "ramp.wav"
    f.write_bytes(b"no es audio")
    cfile = S.cache_dir(str(f), "m") / "analysis.json"
    cfile.parent.mkdir(parents=True)
    old = _analysis(mix, st, A.Grid(60 / period, t0))
    old.var_checked = False
    cfile.write_text(old.to_json())
    monkeypatch.setattr(A, "analyze", lambda *a, **k: pytest.fail("no debería reanalizar"))
    monkeypatch.setattr(A, "run_beat_this", lambda audio: None)       # sin modelo: igual
    got = A.load_or_analyze(str(f), mix, st, "m", hints=None)
    assert not got.variable and not got.var_checked
    monkeypatch.setattr(A, "run_beat_this", lambda audio: (fake_beat_this(bt), None))
    got = A.load_or_analyze(str(f), mix, st, "m", hints=None)
    assert got.variable and got.var_checked and got.grid.var
    assert A.Analysis.from_json(cfile.read_text()).variable


def test_wave_beat_ticks_follow_each_bar():
    """En la onda, las marcas de pulso dividen cada compás en 4 según lo que dura ese
    compás (con tempo variable no todos duran lo mismo)."""
    pytest.importorskip("PySide6")
    from viplive import waveitem
    rate = 100.0
    bands = np.zeros((3, int(20 * rate)), np.float32)
    bars = np.array([0.0, 2.0, 4.4, 6.4, 8.4])          # el 2.º compás dura 2,4 s
    waveitem.set_wave(bands, rate, bars)
    w = 1000                                            # 10 s: 100 px por segundo
    img = waveitem.render_rgba(0.0, 10.0, w, 100, 1.0)
    top = img.view(np.uint8).reshape(100, w, 4)[2, :, 3]
    marks = np.flatnonzero(top > 0)
    for t in (2.6, 3.2, 3.8):                           # pulsos del compás largo
        assert np.min(np.abs(marks - t * 100)) <= 1
    assert np.min(np.abs(marks - 2.5 * 100)) > 3        # no donde caería con 2 s
    waveitem.set_wave(None, rate, None)
