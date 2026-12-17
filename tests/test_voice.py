"""Modelo de voz (Mel-Band RoFormer): el troceado con solape y la puesta al día de las
pistas guardadas, sin torch (se sustituye el modelo por una función)."""
import numpy as np
import pytest
import soundfile as sf

from viplive import models as M
from viplive import separation as S
from viplive import voice as V

SR = 44100


def test_overlap_add_identity_and_gain():
    rng = np.random.default_rng(0)
    x = rng.standard_normal((2, SR * 20)).astype(np.float32) * 0.1
    y = V.overlap_add(x, lambda b: b)
    assert y.shape == x.shape and np.abs(y - x).max() < 1e-5
    y = V.overlap_add(x, lambda b: 0.5 * b, batch=3)
    assert np.abs(y - 0.5 * x).max() < 1e-5
    short = x[:, :SR]                                   # más corto que un trozo
    assert np.abs(V.overlap_add(short, lambda b: b) - short).max() < 1e-5


def test_kim_file_is_pinned_and_optional():
    f = M.kim_file()
    assert f.revision == M.KIM_REVISION and not f.required and f.label == "voz"
    assert M.KIM_REVISION in f.url


def _cache(tmp_path, monkeypatch, n=SR * 3):
    monkeypatch.setattr(S, "CACHE_DIR", tmp_path / "cache")
    song = tmp_path / "tema.wav"
    rng = np.random.default_rng(1)
    mix = (rng.standard_normal((2, n)) * 0.1).astype(np.float32)
    sf.write(song, mix.T, SR)
    stems = {"vocals": 0.4 * mix, "drums": 0.3 * mix, "bass": 0.2 * mix, "other": 0.1 * mix}
    cdir = S.cache_dir(str(song), "htdemucs_ft")
    S._write(cdir, stems)
    return str(song), mix, cdir


def test_old_demucs_stems_get_the_new_voice(tmp_path, monkeypatch):
    song, mix, cdir = _cache(tmp_path, monkeypatch)
    monkeypatch.setattr(S, "voice_ready", lambda: True)
    monkeypatch.setattr(V, "separate_vocals", lambda a, progress=None: 0.25 * a)
    st = S.separate(song, mix)
    assert S.vocals_ok(cdir)
    assert np.abs(st["vocals"] - 0.25 * mix).max() < 1e-4
    # las cuatro siguen sumando la canción: la melodía es lo que queda
    total = st["vocals"] + st["drums"] + st["bass"] + st["other"]
    assert np.abs(total - mix).max() < 1e-4
    # ya puesta al día: no se vuelve a separar
    monkeypatch.setattr(V, "separate_vocals", lambda *a, **k: 1 / 0)
    st2 = S.separate(song, mix)
    assert np.abs(st2["vocals"] - 0.25 * mix).max() < 1e-4


def test_failed_voice_keeps_the_old_stems(tmp_path, monkeypatch):
    song, mix, cdir = _cache(tmp_path, monkeypatch)
    monkeypatch.setattr(S, "voice_ready", lambda: True)
    monkeypatch.setattr(V, "separate_vocals", lambda *a, **k: 1 / 0)
    st = S.separate(song, mix)
    assert not S.vocals_ok(cdir)
    assert np.abs(st["vocals"] - 0.4 * mix).max() < 1e-4


def test_without_voice_model_nothing_changes(tmp_path, monkeypatch):
    song, mix, cdir = _cache(tmp_path, monkeypatch)
    monkeypatch.setattr(S, "voice_ready", lambda: False)
    st = S.separate(song, mix)
    assert not S.vocals_ok(cdir) and np.abs(st["vocals"] - 0.4 * mix).max() < 1e-4


def test_prepared_song_without_new_voice_is_prepared_again(tmp_path, monkeypatch):
    pytest.importorskip("PySide6")
    from viplive import workers as W
    song, mix, cdir = _cache(tmp_path, monkeypatch)
    (cdir / "analysis.json").write_text("{}")
    monkeypatch.setattr(W, "VOICE_UNAVAILABLE", False)
    assert W.cached_analysis(song, "htdemucs_ft", None) is None
