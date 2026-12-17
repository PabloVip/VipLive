"""Pruebas de las optimizaciones (velocidad y memoria): tienen que dar exactamente el
mismo audio que el cálculo directo."""

import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from viplive import audio as AU  # noqa: E402


@pytest.mark.parametrize("n", [64, 1000, AU.TP_CHUNK, AU.TP_CHUNK + 64, 300_001])
def test_block_true_peaks_same_as_whole(n):
    """El pico real por trozos (con margen) es idéntico, bit a bit, al de sobremuestrear
    la señal entera de una vez."""
    from scipy.signal import resample_poly
    rng = np.random.default_rng(n)
    blk = 64
    nb = int(np.ceil(n / blk))
    pad = np.zeros((2, nb * blk), np.float32)
    pad[:, :n] = rng.standard_normal((2, n)).astype(np.float32) * 0.4
    whole = np.abs(resample_poly(pad, 4, 1, axis=1)).max(0).reshape(nb, blk * 4).max(1)
    assert np.array_equal(AU._block_true_peaks(pad, blk), whole)
