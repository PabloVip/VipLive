import numpy as np
import pytest

pytest.importorskip("python_stretch")
from viplive import stretch as ST  # noqa: E402

SR = 44100


def clicks(n_sec=6, every=0.5):
    x = np.zeros((2, SR * n_sec), np.float32)
    for k in range(int(n_sec / every)):
        i = int(k * every * SR)
        x[:, i:i + 200] = np.hanning(200)
    return x


@pytest.mark.parametrize("rate", [0.92, 1.0, 1.06])
def test_length_and_alignment(rate):
    x = clicks()
    y = ST.stretch(x, rate)
    assert y.shape == (2, int(round(x.shape[1] / rate)))
    env = np.abs(y).max(0)
    for k in range(2, 10):
        c = int(k * 0.5 / rate * SR) + 100
        pk = c - 1500 + int(np.argmax(env[c - 1500:c + 1500]))
        assert abs(pk - c) < 0.004 * SR        # el golpe sigue en su sitio (±4 ms)


def test_pitch_shift_keeps_length_and_moves_pitch():
    t = np.arange(SR * 3) / SR
    x = np.tile(0.3 * np.sin(2 * np.pi * 440 * t), (2, 1)).astype(np.float32)
    y = ST.stretch(x, 1.0, 12)
    assert y.shape == x.shape
    seg = y[0, SR:2 * SR]
    f = np.fft.rfftfreq(len(seg), 1 / SR)[np.argmax(np.abs(np.fft.rfft(seg)))]
    assert abs(f - 880) < 10


def test_semitones_between():
    assert ST.semitones_between("8A", "8A") == 0
    assert ST.semitones_between("8A", "9A") == -5       # una quinta arriba = 7 ≡ −5
    assert ST.semitones_between("8A", "7A") == 5
    assert ST.semitones_between("8A", "10A") == 2
    assert ST.semitones_between("8A", None) is None
