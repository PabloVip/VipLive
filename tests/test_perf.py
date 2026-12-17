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


def test_stretch_in_other_process_is_identical():
    """Estirar en el proceso aparte (para no congelar la ventana) da el mismo audio que
    hacerlo aquí."""
    from viplive import stretch as ST
    if not ST.available():
        pytest.skip("sin python-stretch")
    rng = np.random.default_rng(1)
    x = (rng.standard_normal((2, ST.PROCESS_MIN + 1234)) * 0.1).astype(np.float32)
    here = ST._stretch(x, 1.03, 1, AU.SR)
    y = ST.stretch(x, 1.03, 1)
    assert y.shape == (2, int(round(x.shape[1] / 1.03)))
    assert np.array_equal(y, here)
