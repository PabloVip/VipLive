"""«Escuchar la mezcla»: B cuadrada a compás y frase sobre el final de A, tempo igualado
remuestreando, sin saturar ni clics, y avisos de tempo y tonalidad."""

import sys
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from viplive import mixpreview as MP
from viplive import stretch as ST  # noqa: E402
from viplive.audio import SR  # noqa: E402


@dataclass
class Sec:
    kind: str
    out_start: float
    length: float


def version(bpm, kinds_bars, click_bars=True, amp=0.5, tail_beats=1, seed=0):
    """Versión de juguete: partes (tipo, compases) seguidas desde 0:00, un clic corto en
    cada línea de compás y ruido de fondo grave + agudo."""
    bar = 240 / bpm
    secs, t = [], 0.0
    for kind, nb in kinds_bars:
        secs.append(Sec(kind, t, nb * bar))
        t += nb * bar
    n = int(round((t + tail_beats * bar / 4) * SR))
    rng = np.random.default_rng(seed)
    x = (rng.standard_normal(n) * 0.05 * amp).astype(np.float32)
    tt = np.arange(n) / SR
    x += (0.2 * amp * np.sin(2 * np.pi * 55 * tt)).astype(np.float32)       # «bajo»
    if click_bars:
        for k in range(int(t / bar) + 1):
            s = int(round(k * bar * SR))
            x[s:s + 32] += amp
    return np.stack([x, x]), secs, bar


def first_click(x, start, stop):
    """Primera muestra en [start, stop) que salta claramente sobre el fondo."""
    d = np.abs(np.diff(x[start:stop]))
    return start + 1 + int(np.argmax(d > 0.2))


def test_alignment_same_tempo():
    a, sa, bar = version(120, [("full", 24), ("beat_outro", 8)])
    b, sb, _ = version(120, [("beat_intro", 8), ("full", 24)], amp=0.0001)
    # B: solo un clic aislado en su compás 1 (el resto en silencio)
    b[:] = 0
    b[:, :32] = 0.8
    mp = MP.build(a, sa, bar, b, sb, bar, match_level=False)
    assert mp.bars == 8
    assert mp.tempo.rate == 1.0 and not mp.tempo.far
    # la prueba empieza 4 compases antes de los 8 últimos de A
    assert mp.a_start == pytest.approx(32 * bar - 12 * bar, abs=1e-6)
    assert mp.overlap_start == pytest.approx(4 * bar, abs=1 / SR)
    assert mp.overlap_end == pytest.approx(12 * bar, abs=1 / SR)
    assert mp.swap == pytest.approx(8 * bar, abs=1 / SR)
    # dura 4 + 8 + 4 compases
    assert mp.duration == pytest.approx(16 * bar, abs=2 / SR)


def test_b_bar_one_lands_on_the_right_sample():
    """Con A en silencio, el único sonido es el clic del compás 1 de B (y su ganancia aún
    es 0 al entrar), así que se mira el compás 5 de B, ya con volumen."""
    a, sa, bar_a = version(128, [("full", 24), ("outro", 8)])
    a[:] = 0
    b, sb, bar_b = version(124, [("intro", 8), ("full", 24)])
    b[:] = 0
    for k in range(32):                                  # clic en cada compás de B
        s = int(round(k * bar_b * SR))
        b[:, s:s + 24] = 0.8
    mp = MP.build(a, sa, bar_a, b, sb, bar_b, match_level=False)
    o0 = int(round(mp.overlap_start * SR))
    for k in (4, 6, 9):                                  # ya suben los agudos de B
        want = o0 + k * bar_a * SR                       # en el tempo de A
        got = first_click(mp.audio[0], int(want - 0.05 * SR), int(want + 0.05 * SR))
        assert abs(got - want) <= 16, f"compás {k + 1} de B a {got - want:.0f} muestras"


def test_resample_ratio():
    m = MP.tempo_match(128, 124)
    assert m.rate == pytest.approx(128 / 124)
    assert m.octave == 1 and not m.far
    assert m.semitones == pytest.approx(12 * np.log2(128 / 124))
    x = np.zeros((2, SR * 4), np.float32)
    x[:, SR] = 1.0                                       # impulso a 1 s
    y, rate = MP.resample(x, m.rate)
    assert rate == pytest.approx(m.rate, rel=1e-5)
    assert y.shape[1] == pytest.approx(x.shape[1] / m.rate, abs=2)
    assert int(np.argmax(np.abs(y[0]))) == pytest.approx(SR / m.rate, abs=1)
    # medio / doble tiempo: 70 y 140 BPM son el mismo tempo
    h = MP.tempo_match(140, 70)
    assert h.octave == 2 and h.rate == pytest.approx(1.0)
    assert MP.tempo_match(100, 112).far and MP.tempo_note(100, 112)
    assert not MP.tempo_match(100, 107).far and MP.tempo_note(100, 107) == ""
    assert MP.tempo_match(150, 72).octave == 2 and not MP.tempo_match(150, 72).far


def test_half_time_phrase():
    """B a medio tiempo: su compás dura dos de A, la frase se cuenta en compases de A."""
    a, sa, bar_a = version(140, [("full", 24), ("beat_outro", 8)])
    b, sb, bar_b = version(70, [("beat_intro", 8), ("full", 16)])
    mp = MP.build(a, sa, bar_a, b, sb, bar_b)
    assert mp.tempo.octave == 2 and mp.bars == 8
    assert np.isfinite(mp.audio).all()


def test_no_clipping_nan_and_length():
    a, sa, bar_a = version(100, [("full", 20), ("outro", 8)], amp=1.5, seed=1)
    b, sb, bar_b = version(96, [("beat_intro", 16), ("full", 20)], amp=1.5, seed=2)
    mp = MP.build(a, sa, bar_a, b, sb, bar_b)
    assert mp.audio.dtype == np.float32 and mp.audio.shape[0] == 2
    assert np.isfinite(mp.audio).all()
    assert np.abs(mp.audio).max() <= 10 ** (-1 / 20) + 1e-3
    # la mezcla dura lo más corto: el final de A (8); 4 + 8 + 4 compases de A
    assert mp.bars == 8
    assert mp.duration == pytest.approx(16 * bar_a, abs=2 / SR)
    # A ya no suena al acabar la mezcla y B sí
    o1 = int(mp.overlap_end * SR)
    assert np.sqrt(np.mean(mp.audio[:, o1 + SR // 2:o1 + SR] ** 2)) > 0.05


def test_short_a_and_no_intro_or_outro():
    """Sin final ni intro marcados se usan 8 compases; con A cortísima no se sale de A."""
    a, sa, bar = version(120, [("full", 10)])
    b, sb, _ = version(120, [("full", 20)])
    mp = MP.build(a, sa, bar, b, sb, bar)
    # B entra a los 2 compases (no hay 4 antes de los 8 últimos) y la prueba empieza en 0:00
    assert mp.bars == 8 and mp.a_start == pytest.approx(0.0, abs=1e-6)
    assert mp.overlap_start == pytest.approx(2 * bar, abs=1 / SR)
    a2, sa2, _ = version(120, [("full", 3)])
    mp2 = MP.build(a2, sa2, bar, b, sb, bar)
    assert mp2.bars == 3 and mp2.a_start == 0 and mp2.overlap_start == 0
    assert np.isfinite(mp2.audio).all()


def test_no_clicks_at_joins():
    """Ruido continuo en A y B (sin clics propios): la diferencia entre muestras en las
    uniones (entrada de B, cambio de graves, salida de A) no se dispara respecto a lo que
    hay alrededor."""
    a, sa, bar_a = version(124, [("full", 20), ("beat_outro", 8)], click_bars=False, seed=3)
    b, sb, bar_b = version(122, [("beat_intro", 8), ("full", 20)], click_bars=False, seed=4)
    mp = MP.build(a, sa, bar_a, b, sb, bar_b)
    x = mp.audio.mean(0)
    d = np.abs(np.diff(x))
    for t in (mp.overlap_start, mp.swap, mp.overlap_end):
        i = int(t * SR)
        near = d[i - int(0.06 * SR):i + int(0.06 * SR)].max()
        ref = np.sqrt(np.mean(d[i - SR // 2:i + SR // 2] ** 2))
        assert near < 8 * ref, f"clic en {t:.2f} s ({near / ref:.1f}× lo normal)"


def test_swap_moves_the_bass():
    """Antes del cambio los graves son de A; después, de B (A en 55 Hz, B en 82 Hz)."""
    n_a, n_b = int(32 * 2 * SR), int(32 * 2 * SR)
    tt = np.arange(max(n_a, n_b)) / SR
    a = np.stack([np.sin(2 * np.pi * 55 * tt[:n_a])] * 2).astype(np.float32) * 0.4
    b = np.stack([np.sin(2 * np.pi * 82 * tt[:n_b])] * 2).astype(np.float32) * 0.4
    sa = [Sec("full", 0, 24 * 2.0), Sec("beat_outro", 48.0, 8 * 2.0)]
    sb = [Sec("beat_intro", 0, 8 * 2.0), Sec("full", 16.0, 24 * 2.0)]
    mp = MP.build(a, sa, 2.0, b, sb, 2.0, match_level=False)
    x = mp.audio[0]

    def power(f, t0, t1):
        seg = x[int(t0 * SR):int(t1 * SR)]
        ph = np.exp(-2j * np.pi * f * np.arange(len(seg)) / SR)
        return abs(np.dot(seg, ph)) / len(seg)
    before = (mp.swap - 1.5, mp.swap - 0.5)
    after = (mp.swap + 0.5, mp.swap + 1.5)
    assert power(55, *before) > 5 * power(82, *before)
    assert power(82, *after) > 5 * power(55, *after)


def test_key_match():
    assert MP.key_match("8A", "8A") == "same"
    assert MP.key_match("8A", "9A") == "good"
    assert MP.key_match("12B", "1B") == "good"
    assert MP.key_match("8A", "8B") == "good"
    assert MP.key_match("8A", "3B") == "clash"
    assert MP.key_match("8A", "10A") == "clash"
    assert MP.key_match(None, "8A") == "" and MP.key_match("8A", "") == ""
    assert MP.KEY_LABELS["clash"] == "Tonos que chocan"


def test_controller_mix_info():
    pytest.importorskip("PySide6")
    from viplive import analysis as A
    from viplive.controller import Controller

    def an(bpm, cam):
        g = A.Grid(bpm=bpm, t0=0.0)
        return A.Analysis(version=A.ANALYSIS_VERSION, duration=60, grid=g, auto_grid=g,
                          rb_grid=None, rb_dynamic=False, key=None, camelot=cam,
                          key_from_tags=True, tempo_variable=False, tempo_range=None,
                          segments=[], hooks=[], vocal_env=[])
    d = Controller.mix_info(an(128, "8A"), an(124, "9A"))
    assert d["bpm"] == "128 → 124 BPM" and not d["tempoFar"] and d["tempoNote"] == ""
    assert d["key"] == "Tonos compatibles" and d["keyText"] == "8A → 9A"
    assert "3,2 %" in d["bpmTip"]
    assert ("sin cambiar de tono" if ST.available() else "sube") in d["bpmTip"]
    d = Controller.mix_info(an(94, "4A"), an(128, None))
    assert d["tempoFar"] and d["tempoNote"] and d["key"] == "" and d["keyText"] == ""
