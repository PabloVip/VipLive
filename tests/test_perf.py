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


def test_cache_eviction_keeps_songs_in_list(tmp_path, monkeypatch):
    """Al pasar del límite se borran las menos usadas, pero nunca una canción de la
    lista abierta (aunque lleve horas sin tocarse) ni la recién separada."""
    import os
    import time
    from viplive import separation as S
    cache = tmp_path / "cache"
    cache.mkdir()
    monkeypatch.setattr(S, "CACHE_DIR", cache)
    songs, dirs = [], []
    for i in range(4):
        f = tmp_path / f"song{i}.mp3"
        f.write_bytes(os.urandom(1000) + bytes([i]))
        d = S.cache_dir(str(f), S.MODEL)
        d.mkdir()
        (d / "vocals.flac").write_bytes(b"x" * 400_000)
        (d / "source.txt").write_text(str(f))
        (d / "last_used").touch()
        old = time.time() - 86400 * (10 - i)          # song0, la más antigua
        os.utime(d / "last_used", (old, old))
        songs.append(str(f))
        dirs.append(d)
    monkeypatch.setattr(S, "IN_USE", lambda: [songs[0]])
    S.clean_cache(keep=dirs[3], limit_gb=0.0009)       # caben ~2 de 4
    left = {d for d in dirs if d.exists()}
    assert dirs[0] in left                              # en la lista: no se toca
    assert dirs[3] in left                              # la que se acaba de separar
    assert dirs[1] not in left                          # la menos usada de las demás
    assert S.cache_size_gb() <= 0.0009 + 1e-9 or len(left) == 2


def test_stale_tmp_dirs_are_removed(tmp_path):
    """Las carpetas temporales de sesiones cerradas de golpe se borran; la de una sesión
    abierta (y las recientes sin dueño conocido) se quedan."""
    import os
    import subprocess
    import time
    from viplive import tmpfiles as T
    dead = subprocess.Popen(["true"])
    dead.wait()
    mine = tmp_path / "viplive-mine"
    gone = tmp_path / "viplive-gone"
    legacy_old = tmp_path / "viplive-legacy-old"
    legacy_new = tmp_path / "viplive-legacy-new"
    other = tmp_path / "otra-cosa"
    for d in (mine, gone, legacy_old, legacy_new, other):
        d.mkdir()
        (d / "preview1.wav").write_bytes(b"0" * 10)
    (mine / "pid").write_text(str(os.getpid()))
    (gone / "pid").write_text(str(dead.pid))
    old = time.time() - 2 * T.OLD_S
    os.utime(legacy_old, (old, old))
    assert T.clean_stale(tmp_path) == 2
    assert mine.exists() and legacy_new.exists() and other.exists()
    assert not gone.exists() and not legacy_old.exists()


def _fake_cached_song(tmp_path, monkeypatch, var_checked=True):
    from viplive import analysis as A
    from viplive import separation as S
    monkeypatch.setattr(S, "CACHE_DIR", tmp_path / "cache")
    f = tmp_path / "Artista - Tema (Extended) [100] [8A].mp3"
    f.write_bytes(b"no es audio de verdad")
    cdir = S.cache_dir(str(f), S.MODEL)
    cdir.mkdir(parents=True)
    for s in S.STEMS:
        (cdir / f"{s}.flac").write_bytes(b"")
    g = A.Grid(bpm=100.0, t0=0.3)
    a = A.Analysis(version=A.ANALYSIS_VERSION, duration=120.0, grid=g, auto_grid=g,
                   rb_grid=None, rb_dynamic=False, key="C", camelot="8B", key_from_tags=False,
                   tempo_variable=False, tempo_range=None, segments=[], hooks=[],
                   vocal_env=[0.0] * 100)
    a.rebuild_bars()
    a.var_checked = var_checked
    (cdir / "analysis.json").write_text(a.to_json())
    return str(f), cdir


def test_cached_analysis_same_as_full_load(tmp_path, monkeypatch):
    """Una canción ya preparada se da por lista leyendo solo su análisis: el resultado
    es el mismo que el de load_or_analyze (con las pistas y el audio)."""
    pytest.importorskip("PySide6")
    from viplive import analysis as A
    from viplive import filehints as FH
    from viplive import separation as S
    from viplive import workers as W
    path, cdir = _fake_cached_song(tmp_path, monkeypatch)
    (cdir / "voice.txt").write_text(S.VOICE_TAG)       # con la voz del modelo de voz
    got = W.cached_analysis(path, S.MODEL, FH.from_file(path))
    ref = A.load_or_analyze(path, None, None, S.MODEL, FH.from_file(path))
    assert got is not None and got.to_json() == ref.to_json()
    assert (cdir / "last_used").exists()
    # sin las pistas, o con la rejilla sin revisar, se prepara como siempre
    (cdir / "drums.flac").unlink()
    assert W.cached_analysis(path, S.MODEL, None) is None


def test_cached_analysis_needs_checked_grid(tmp_path, monkeypatch):
    pytest.importorskip("PySide6")
    from viplive import separation as S
    from viplive import workers as W
    path, _ = _fake_cached_song(tmp_path, monkeypatch, var_checked=False)
    assert W.cached_analysis(path, S.MODEL, None) is None
