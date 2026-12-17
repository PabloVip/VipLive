"""Revisión de la lógica central: casos límite e interacciones entre funciones que se
añadieron por separado (rejilla editada, cachés, etiquetas de tonalidad, cachés en
disco a medio escribir…). Solo audio sintético: no hacen falta modelos ni Qt."""

import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from test_core import make_track, synth_song  # noqa: E402
from viplive import analysis as A  # noqa: E402
from viplive import arrange as R  # noqa: E402

SR = 44100


@pytest.fixture(scope="module")
def song():
    return synth_song()


def test_gains_follow_grid_changes(song):
    """Los volúmenes de cada parte se guardan en el Track para no medirlos en cada
    montaje; si se cambia la rejilla (×2, mover el «1»), los mismos números de compás
    son otro trozo de audio y no puede valer lo medido antes."""
    t = make_track(song)
    p = R.default_params(t, "Live Mashup (como tus ejemplos)")
    secs, _ = R.make_sections(t, p)
    R.section_gains(t, secs, p)                       # llena la caché con la rejilla de antes
    for a2 in (t.analysis.set_bpm(t.analysis.grid.bpm * 2), t.analysis.shift_downbeat(2)):
        t.analysis = a2
        secs2, _ = R.make_sections(t, p)
        fresh = R.Track(t.path, t.mix, t.stems, a2)
        assert R.section_gains(t, secs2, p) == pytest.approx(R.section_gains(fresh, secs2, p))
