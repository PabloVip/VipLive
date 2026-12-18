"""Errores de octava del tempo: los temas de 152–162 BPM (dembow rápido, hard techno)
salían a la mitad (76–81) porque comb_grid pliega el tempo a [76, 152). Se doblan si
los pulsos de beat_this van al doble; hacia abajo no se toca (ver analysis.OCTAVE_UP_MAX).
Audio y pulsos sintéticos."""

import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from viplive import analysis as A  # noqa: E402
from viplive import audio as AU  # noqa: E402

from test_core import synth_song  # noqa: E402

SR = AU.SR


def beats_at(bpm, dur=180.0, offset=0.3, frame=0.02, jitter=0.0, seed=0):
    """Pulsos como los da beat_this: en tramas de 20 ms (y con algo de error)."""
    rng = np.random.default_rng(seed)
    b = offset + np.arange(0, dur * bpm / 60) * 60 / bpm
    b = b + rng.normal(0, jitter, len(b))
    return np.round(b / frame) * frame


@pytest.mark.parametrize("bpm", [152.0, 155.0, 158.0, 160.0, 162.0])
def test_beats_bpm_resolution(bpm):
    """Pulsos en tramas de 20 ms: uno a uno saldría 150 o 157,9; de 8 en 8, a ±0,5 %."""
    assert A.beats_bpm(beats_at(bpm, jitter=0.005)) == pytest.approx(bpm, rel=0.005)


@pytest.mark.parametrize("true_bpm", [152.0, 155.0, 158.0, 160.0, 162.0])
def test_fast_songs_are_doubled(true_bpm):
    """Plegado a 76–81 y beat_this al doble: era medio tempo."""
    period = 60 / (true_bpm / 2)
    out = A.octave_check(period, beats_at(true_bpm))
    assert 60 / out == pytest.approx(true_bpm)


@pytest.mark.parametrize("bpm, beats_bpm", [
    (80.0, 80.0),       # reguetón a 80 y beat_this de acuerdo
    (78.0, 78.0),
    (90.0, 180.0),      # 90 no es medio tempo de nada que se pinche (fuera de 152–162)
    (100.0, 200.0),
    (82.0, 164.0),      # 164: los «doblados» de las pools (reguetón a 82 escrito al doble)
    (145.0, 72.5),      # hacia abajo nunca: dembow/techno legítimo a 140–152
    (150.0, 75.0),
])
def test_octave_left_alone(bpm, beats_bpm):
    period = 60 / bpm
    assert A.octave_check(period, beats_at(beats_bpm)) == period


def test_octave_without_beats():
    assert A.octave_check(60 / 79.0, None) == 60 / 79.0
    assert A.octave_check(60 / 79.0, beats_at(158.0)[:10]) == 60 / 79.0     # pocos pulsos


def test_fixed_grid_fast_song():
    """De punta a punta con audio: un tema a 158 BPM sale a 158 con los pulsos de
    beat_this; sin ellos, a 79 como antes (el plegado)."""
    mix, st, beat, offset = synth_song(bpm=158.0, bars=64)
    dur = mix.shape[1] / SR
    beats = offset + np.arange(0, dur / beat) * beat
    period, *_ = A.fixed_grid(st, mix, beats, dur)
    assert 60 / period == pytest.approx(158.0, abs=0.05)
    period, *_ = A.fixed_grid(st, mix, None, dur)
    assert 60 / period == pytest.approx(79.0, abs=0.05)


def test_fixed_grid_normal_song_untouched():
    """Un tema a 100 con beat_this a 200 (oye las corcheas) no se toca."""
    mix, st, beat, offset = synth_song(bpm=100.0)
    dur = mix.shape[1] / SR
    beats = offset + np.arange(0, dur / beat * 2) * beat / 2
    period, *_ = A.fixed_grid(st, mix, beats, dur)
    assert 60 / period == pytest.approx(100.0, abs=0.05)
